"""GENESIS Phase 4 Stage 3 Step 0 — Real llama-server GBNF grammar conformance test.

No simulation runs, no seeds 401-408, no changes to frozen code or proposer_params_v1..v6.
Talks to local llama-server over 127.0.0.1 HTTP using Python stdlib only.

Modes:
  --mode pilot  : Confirm GPU layers offloaded, compare tok/s with vs without grammar,
                  run 10 outputs with n_predict=2048 using the pre-registered Arm A prompt.
  --mode full   : Run >= 300 outputs (with up to 3 structured correction retries on G1 failure),
                  saving every raw output and metadata incrementally to JSONL.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.abspath("."))

from genesis.agents.loader import load_agents
from genesis.ecosystem import load_ecosystem_resources, load_ecosystem_schemas
from genesis.proposer.grammar import build_closed_grammar, emit_gbnf
from genesis.proposer.params import load_proposer_params
from genesis.proposer.policy import gate_g1_schema_parse
from genesis.substrate.world_state import WorldState

DEFAULT_EXE = r"C:\Users\VANSH\llama\bin\llama-server.exe"
DEFAULT_MODEL = r"C:\Users\VANSH\llama\models\Qwen2.5-7B-Instruct-Q4_K_M.gguf"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18080


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def extract_prompt_templates(prompt_md_path: str = "docs/proposer-stage3-prompt.md") -> Tuple[str, str, str]:
    """Load verbatim System Prompt, User Prompt (Arm A), and Retry Template from markdown."""
    txt = Path(prompt_md_path).read_text(encoding="utf-8")
    blocks = re.findall(r"```text\n(.*?)\n```", txt, flags=re.DOTALL)
    if len(blocks) < 3:
        raise ValueError(f"Expected >= 3 ```text blocks in {prompt_md_path}, found {len(blocks)}")
    sys_prompt = blocks[0].strip()
    user_arm_a = blocks[1].replace("{ARM_B_SENTENCE_SLOT}\n", "").replace("{ARM_B_SENTENCE_SLOT}", "").strip()
    retry_tmpl = blocks[2].strip()
    return sys_prompt, user_arm_a, retry_tmpl


def format_qwen_chat(system_prompt: str, user_prompt: str, assistant_prefix: str = "") -> str:
    return (
        f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
        f"<|im_start|>user\n{user_prompt}<|im_end|>\n"
        f"<|im_start|>assistant\n{assistant_prefix}"
    )


def format_qwen_retry(system_prompt: str, user_prompt: str, bad_output: str, feedback: str) -> str:
    return (
        f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
        f"<|im_start|>user\n{user_prompt}<|im_end|>\n"
        f"<|im_start|>assistant\n{bad_output}<|im_end|>\n"
        f"<|im_start|>user\n{feedback}<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )


def start_server(exe: str, model: str, host: str, port: int, log_path: Path, n_gpu_layers: int = 99, ctx_size: int = 4096) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_f = open(log_path, "w", encoding="utf-8", errors="replace")
    cmd = [
        exe,
        "-m", model,
        "--host", host,
        "--port", str(port),
        "-ngl", str(n_gpu_layers),
        "-c", str(ctx_size),
    ]
    proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, text=True)
    t0 = time.time()
    url = f"http://{host}:{port}/health"
    while time.time() - t0 < 120:
        if proc.poll() is not None:
            log_f.close()
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
            raise RuntimeError(f"llama-server exited early (rc={proc.returncode}):\n{tail}")
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("llama-server did not become ready within 120s")


def parse_gpu_offload_lines(log_path: Path) -> List[str]:
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    hits = []
    for line in txt.splitlines():
        lo = line.lower()
        if any(k in lo for k in ("offload", "cuda0", "vram", "gpu layers", "load_tensors", "using cuda")):
            hits.append(line.strip())
    return hits


def call_completion(
    host: str,
    port: int,
    prompt: str,
    *,
    seed: int,
    temperature: float,
    top_p: float,
    n_predict: int,
    grammar: Optional[str],
    stop: Optional[List[str]] = None,
    timeout: int = 240,
) -> Dict[str, Any]:
    payload: Dict[str, Any] = {
        "prompt": prompt,
        "n_predict": n_predict,
        "temperature": temperature,
        "top_p": top_p,
        "seed": seed,
        "cache_prompt": False,
    }
    if grammar is not None:
        payload["grammar"] = grammar
    if stop is not None:
        payload["stop"] = stop
    req = urllib.request.Request(
        f"http://{host}:{port}/completion",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            out = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code} from llama-server: {body[:1000]}") from e
    out["_wall_seconds"] = round(time.time() - t0, 3)
    return out


def classify_g1_attempt(resp: Dict[str, Any]) -> Dict[str, Any]:
    content = resp.get("content", "")
    stop_type = resp.get("stop_type", "unknown")
    stop_word = resp.get("stopping_word", "")
    timings = resp.get("timings", {}) or {}
    g1_res, _ = gate_g1_schema_parse(content)
    truncated = (stop_type == "limit")
    if g1_res.passed:
        failure_class = "PASS"
    elif truncated:
        failure_class = "TRUNCATED"
    else:
        failure_class = "PARSE_ERROR"
    return {
        "stop_type": stop_type,
        "stopping_word": stop_word,
        "prompt_n": timings.get("prompt_n"),
        "predicted_n": timings.get("predicted_n"),
        "prompt_per_second": round(float(timings.get("prompt_per_second") or 0.0), 2),
        "predicted_per_second": round(float(timings.get("predicted_per_second") or 0.0), 2),
        "wall_seconds": resp.get("_wall_seconds"),
        "truncated": truncated,
        "failure_class": failure_class,
        "g1_passed": g1_res.passed,
        "g1_reason_code": g1_res.reason_code,
        "g1_details": g1_res.details,
        "raw_output": content,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["pilot", "full"], required=True)
    ap.add_argument("--count", type=int, default=300)
    ap.add_argument("--n-predict", type=int, default=2048)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--top-p", type=float, default=0.9)
    ap.add_argument("--max-retries", type=int, default=3)
    ap.add_argument("--out-prefix", default="proposer_step0")
    ap.add_argument("--exe", default=DEFAULT_EXE)
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = ap.parse_args()

    params = load_proposer_params("v6", verify_hash=True)
    w = WorldState(seed=1)
    load_ecosystem_schemas(w.schema_registry)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v4_2_1")
    grammar_dict = build_closed_grammar(w, params)
    gbnf = emit_gbnf(grammar_dict)
    gbnf_hash = sha256_text(gbnf)

    sys_prompt, user_arm_a, retry_tmpl = extract_prompt_templates()
    chat_prompt = format_qwen_chat(sys_prompt, user_arm_a)
    prompt_hash = sha256_text(chat_prompt)

    log_path = Path(f"experiments/{args.out_prefix}_server_{args.mode}.log")
    stop_tokens = ["<|im_end|>"]

    print(f"GBNF: {len(gbnf)} chars, {len(gbnf.splitlines())} lines, sha256={gbnf_hash[:16]}...", flush=True)
    print(f"Prompt (Arm A): {len(chat_prompt)} chars, sha256={prompt_hash[:16]}...", flush=True)

    proc = start_server(args.exe, args.model, DEFAULT_HOST, args.port, log_path)
    try:
        gpu_lines = parse_gpu_offload_lines(log_path)
        print("=== GPU OFFLOAD LOG LINES ===", flush=True)
        for ln in gpu_lines[:20]:
            print(f"  {ln}", flush=True)

        if args.mode == "pilot":
            # Compare tok/s WITH vs WITHOUT grammar on the same prompt (capped to 512 tokens for apples-to-apples speed)
            bench_n = 512
            r_no_g = call_completion(
                DEFAULT_HOST, args.port, chat_prompt,
                seed=20270300, temperature=args.temperature, top_p=args.top_p,
                n_predict=bench_n, grammar=None, stop=stop_tokens,
            )
            r_with_g = call_completion(
                DEFAULT_HOST, args.port, chat_prompt,
                seed=20270300, temperature=args.temperature, top_p=args.top_p,
                n_predict=bench_n, grammar=gbnf, stop=stop_tokens,
            )
            tps_no_g = round(float((r_no_g.get("timings") or {}).get("predicted_per_second") or 0.0), 2)
            tps_with_g = round(float((r_with_g.get("timings") or {}).get("predicted_per_second") or 0.0), 2)
            print("\n=== TOK/S BENCHMARK (same prompt, seed=20270300, n_predict=512) ===", flush=True)
            print(f"  WITHOUT grammar: {tps_no_g:.2f} tok/s (pred_n={(r_no_g.get('timings') or {}).get('predicted_n')}, stop={r_no_g.get('stop_type')})", flush=True)
            print(f"  WITH    grammar: {tps_with_g:.2f} tok/s (pred_n={(r_with_g.get('timings') or {}).get('predicted_n')}, stop={r_with_g.get('stop_type')})", flush=True)

            print(f"\n=== PILOT: 10 OUTPUTS (n_predict={args.n_predict}, temp={args.temperature}, top_p={args.top_p}) ===", flush=True)
            records = []
            for i in range(1, 11):
                seed = 20270300 + i
                resp = call_completion(
                    DEFAULT_HOST, args.port, chat_prompt,
                    seed=seed, temperature=args.temperature, top_p=args.top_p,
                    n_predict=args.n_predict, grammar=gbnf, stop=stop_tokens,
                )
                rec = classify_g1_attempt(resp)
                rec.update({
                    "index": i,
                    "seed": seed,
                    "temperature": args.temperature,
                    "top_p": args.top_p,
                    "n_predict": args.n_predict,
                    "prompt_sha256": prompt_hash,
                    "grammar_sha256": gbnf_hash,
                })
                records.append(rec)
                print(
                    f"  [{i:2d}/10] seed={seed} stop={rec['stop_type']:5s} prompt_n={rec['prompt_n']} pred_n={rec['predicted_n']:4d} "
                    f"tps={rec['predicted_per_second']:5.1f} class={rec['failure_class']:11s} g1={rec['g1_passed']} code={rec['g1_reason_code']}",
                    flush=True,
                )

            natural_ends = sum(1 for r in records if not r["truncated"])
            g1_pass = sum(1 for r in records if r["g1_passed"])
            trunc_cnt = sum(1 for r in records if r["truncated"])
            other_err = sum(1 for r in records if r["failure_class"] == "PARSE_ERROR")
            summary = {
                "mode": "pilot",
                "n_outputs": len(records),
                "n_predict": args.n_predict,
                "temperature": args.temperature,
                "top_p": args.top_p,
                "prompt_sha256": prompt_hash,
                "grammar_sha256": gbnf_hash,
                "gpu_offload_lines": gpu_lines[:20],
                "tps_without_grammar": tps_no_g,
                "tps_with_grammar": tps_with_g,
                "natural_ends": natural_ends,
                "truncated_count": trunc_cnt,
                "parse_error_count": other_err,
                "g1_pass_count": g1_pass,
                "stop_type_counts": dict(Counter(r["stop_type"] for r in records)),
                "g1_reason_counts": dict(Counter(r["g1_reason_code"] for r in records)),
                "records": records,
            }
            out_path = Path("experiments/proposer_step0_pilot.json")
            out_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print("\n=== PILOT SUMMARY ===", flush=True)
            print(
                f"  natural_ends={natural_ends}/10 | truncated={trunc_cnt}/10 | parse_errors={other_err}/10 | "
                f"g1_pass={g1_pass}/10 | stop_types={summary['stop_type_counts']}",
                flush=True,
            )
            print(f"  Saved {out_path}", flush=True)
            return

        # FULL >= 300 mode
        jsonl_path = Path(f"experiments/{args.out_prefix}_{args.count}.jsonl")
        done_indices = set()
        existing_rows = []
        if jsonl_path.is_file():
            for line in jsonl_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    existing_rows.append(row)
                    done_indices.add(row["index"])

        t_start = time.time()
        print(f"\n=== FULL STEP 0: {args.count} OUTPUTS (resuming {len(done_indices)} done) ===", flush=True)
        with open(jsonl_path, "a", encoding="utf-8") as jf:
            for i in range(1, args.count + 1):
                if i in done_indices:
                    continue
                base_seed = 20270400 + i
                resp0 = call_completion(
                    DEFAULT_HOST, args.port, chat_prompt,
                    seed=base_seed, temperature=args.temperature, top_p=args.top_p,
                    n_predict=args.n_predict, grammar=gbnf, stop=stop_tokens,
                )
                att0 = classify_g1_attempt(resp0)
                att0.update({
                    "attempt": 0,
                    "seed": base_seed,
                    "temperature": args.temperature,
                    "top_p": args.top_p,
                    "n_predict": args.n_predict,
                    "prompt_sha256": prompt_hash,
                    "grammar_sha256": gbnf_hash,
                })
                attempts = [att0]
                cur_att = att0
                for r_idx in range(1, args.max_retries + 1):
                    if cur_att["g1_passed"]:
                        break
                    r_seed = base_seed + r_idx * 1000
                    feedback = retry_tmpl.format(
                        gate_id="G1_SCHEMA_PARSE",
                        reason_code=("TRUNCATED_AT_TOKEN_LIMIT" if cur_att["truncated"] else cur_att["g1_reason_code"]),
                        compact_json_details=json.dumps(cur_att["g1_details"], sort_keys=True)[:300],
                    )
                    r_prompt = format_qwen_retry(sys_prompt, user_arm_a, cur_att["raw_output"][:2000], feedback)
                    r_resp = call_completion(
                        DEFAULT_HOST, args.port, r_prompt,
                        seed=r_seed, temperature=args.temperature, top_p=args.top_p,
                        n_predict=args.n_predict, grammar=gbnf, stop=stop_tokens,
                    )
                    cur_att = classify_g1_attempt(r_resp)
                    cur_att.update({
                        "attempt": r_idx,
                        "seed": r_seed,
                        "temperature": args.temperature,
                        "top_p": args.top_p,
                        "n_predict": args.n_predict,
                        "prompt_sha256": sha256_text(r_prompt),
                        "grammar_sha256": gbnf_hash,
                    })
                    attempts.append(cur_att)

                row = {
                    "index": i,
                    "base_seed": base_seed,
                    "first_attempt_passed": att0["g1_passed"],
                    "first_attempt_class": att0["failure_class"],
                    "first_attempt_reason": att0["g1_reason_code"],
                    "final_passed_with_retries": attempts[-1]["g1_passed"],
                    "final_class": attempts[-1]["failure_class"],
                    "final_reason": attempts[-1]["g1_reason_code"],
                    "n_attempts": len(attempts),
                    "attempts": attempts,
                }
                jf.write(json.dumps(row, sort_keys=True) + "\n")
                jf.flush()
                existing_rows.append(row)
                if i % 10 == 0 or i == args.count:
                    fp_ok = sum(1 for x in existing_rows if x["first_attempt_passed"])
                    rt_ok = sum(1 for x in existing_rows if x["final_passed_with_retries"])
                    tr_1 = sum(1 for x in existing_rows if x["first_attempt_class"] == "TRUNCATED")
                    pe_1 = sum(1 for x in existing_rows if x["first_attempt_class"] == "PARSE_ERROR")
                    print(
                        f"  [{i:3d}/{args.count}] 1st_pass={fp_ok}/{len(existing_rows)} "
                        f"retry_pass={rt_ok}/{len(existing_rows)} 1st_trunc={tr_1} 1st_parse_err={pe_1} "
                        f"elapsed={time.time() - t_start:.1f}s",
                        flush=True,
                    )

        n_tot = len(existing_rows)
        first_pass = sum(1 for x in existing_rows if x["first_attempt_passed"])
        first_trunc = sum(1 for x in existing_rows if x["first_attempt_class"] == "TRUNCATED")
        first_parse_err = sum(1 for x in existing_rows if x["first_attempt_class"] == "PARSE_ERROR")
        final_pass = sum(1 for x in existing_rows if x["final_passed_with_retries"])
        final_trunc = sum(1 for x in existing_rows if x["final_class"] == "TRUNCATED")
        final_parse_err = sum(1 for x in existing_rows if x["final_class"] == "PARSE_ERROR")

        pred_ns = [x["attempts"][0]["predicted_n"] for x in existing_rows if x["attempts"][0].get("predicted_n") is not None]
        tps_vals = [x["attempts"][0]["predicted_per_second"] for x in existing_rows if x["attempts"][0].get("predicted_per_second") is not None]

        summary = {
            "mode": "full",
            "n_outputs": n_tot,
            "n_predict": args.n_predict,
            "max_retries": args.max_retries,
            "temperature": args.temperature,
            "top_p": args.top_p,
            "prompt_sha256": prompt_hash,
            "grammar_sha256": gbnf_hash,
            "gpu_offload_lines": gpu_lines[:20],
            "first_attempt": {
                "g1_pass": first_pass,
                "g1_pass_rate_pct": round(first_pass / n_tot * 100.0, 2),
                "truncated_count": first_trunc,
                "parse_error_count": first_parse_err,
                "stop_type_counts": dict(Counter(x["attempts"][0]["stop_type"] for x in existing_rows)),
                "reason_code_counts": dict(Counter(x["first_attempt_reason"] for x in existing_rows)),
            },
            "after_up_to_3_retries": {
                "g1_pass": final_pass,
                "g1_pass_rate_pct": round(final_pass / n_tot * 100.0, 2),
                "truncated_count": final_trunc,
                "parse_error_count": final_parse_err,
                "reason_code_counts": dict(Counter(x["final_reason"] for x in existing_rows)),
                "attempts_histogram": dict(Counter(x["n_attempts"] for x in existing_rows)),
            },
            "first_attempt_predicted_n_mean": round(sum(pred_ns) / len(pred_ns), 1) if pred_ns else 0.0,
            "first_attempt_predicted_n_max": max(pred_ns) if pred_ns else 0,
            "first_attempt_tps_mean": round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else 0.0,
            "jsonl_path": str(jsonl_path),
            "elapsed_seconds": round(time.time() - t_start, 1),
        }
        sum_path = Path(f"experiments/{args.out_prefix}_{args.count}_summary.json")
        sum_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print("\n=== FULL STEP 0 SUMMARY ===", flush=True)
        print(json.dumps(summary, indent=2), flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        print("Server stopped cleanly.", flush=True)


if __name__ == "__main__":
    main()

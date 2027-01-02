"""GENESIS Phase 4 Stage 3b Runner (Pilot & Future 20-Proposal Second Trial).

Bundled Stage 3b changes (second trial, informed by Stage 3's 0/20 result):
  - Prompt v4 (docs/proposer-stage3b-prompt.md): binding order, empty FIND_ENTITY, eager AND/OR, bounds
  - New rejection condition: G4B_STATIC_BINDING_SAFETY (enable_binding_safety_gate=True)
  - Specific retry feedback (path, variable, phase, hint)
  - Authorized interpreter.py None -> GRLExecutionError exception
  - Separate SCREENING_RUNTIME_ERROR vs SCREENING_QUOTA_FAILURE reason codes
  - ctx_size = 8192

Seeds (disjoint from Stage 3 20270301-20270620, pilots 20271001-20271010, and sealed 401-408):
  - Pilot (10 outputs): 20272101..20272110
  - Trial (20 proposals, Arm A 1-10 / Arm B 11-20): 20272001..20272020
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
import urllib.request
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.abspath("."))

from genesis.agents.loader import load_agents
from genesis.ecosystem import load_ecosystem_resources, load_ecosystem_schemas
from genesis.grl.ast import rule_to_canonical_dict
from genesis.grl.parser import GRLParser
from genesis.proposer.evaluator import ensure_control_run, run_window_from_snapshot
from genesis.proposer.grammar import build_closed_grammar, emit_gbnf
from genesis.proposer.params import compute_canonical_params_hash, load_proposer_params
from genesis.proposer.pipeline import evaluate_proposal
from genesis.proposer.policy import gate_g1_schema_parse
from genesis.substrate.world_state import WorldState

DEFAULT_EXE = r"C:\Users\VANSH\llama\bin\llama-server.exe"
DEFAULT_MODEL = r"C:\Users\VANSH\llama\models\Qwen2.5-7B-Instruct-Q4_K_M.gguf"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 18080
EXPECTED_GBNF_HASH = "8f828f0b2efca0548656a96300086eb18e0b65a581660a6df3d1f223d7678858"
ARM_B_SENTENCE = "Agents linked by parent_of can transfer energy, and newborns start with little energy."
MODEL_SHA256 = "65b8fcd92af6b4fefa935c625d1ac27ea29dcb6ee14589c55a8f115ceaaa1423"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_prompts(prompt_md_path: str = "docs/proposer-stage3b-prompt.md") -> Tuple[str, str, str, str, str]:
    raw_bytes = Path(prompt_md_path).read_bytes().replace(b"\r\n", b"\n")
    file_sha = hashlib.sha256(raw_bytes).hexdigest()
    txt = raw_bytes.decode("utf-8")
    blocks = re.findall(r"```text\n(.*?)\n```", txt, flags=re.DOTALL)
    if len(blocks) < 3:
        raise ValueError(f"Expected >= 3 ```text blocks in {prompt_md_path}, found {len(blocks)}")
    sys_prompt = blocks[0].strip()
    user_a = blocks[1].replace("{ARM_B_SENTENCE_SLOT}\n", "").replace("{ARM_B_SENTENCE_SLOT}", "").strip()
    user_b = blocks[1].replace("{ARM_B_SENTENCE_SLOT}", ARM_B_SENTENCE).strip()
    retry_tmpl = blocks[2].strip()
    return file_sha, sys_prompt, user_a, user_b, retry_tmpl


def format_qwen_chat(system_prompt: str, user_prompt: str) -> str:
    return (
        f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
        f"<|im_start|>user\n{user_prompt}<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )


def format_qwen_retry(system_prompt: str, user_prompt: str, bad_output: str, feedback: str) -> str:
    return (
        f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
        f"<|im_start|>user\n{user_prompt}<|im_end|>\n"
        f"<|im_start|>assistant\n{bad_output}<|im_end|>\n"
        f"<|im_start|>user\n{feedback}<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )


def start_server(exe: str, model: str, host: str, port: int, log_path: Path, ctx_size: int = 8192) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_f = open(log_path, "w", encoding="utf-8", errors="replace")
    cmd = [exe, "-m", model, "--host", host, "--port", str(port), "-ngl", "99", "-c", str(ctx_size)]
    proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, text=True)
    t0 = time.time()
    url = f"http://{host}:{port}/health"
    while time.time() - t0 < 120:
        if proc.poll() is not None:
            log_f.close()
            raise RuntimeError(f"llama-server exited early (rc={proc.returncode})")
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("llama-server did not become ready in 120s")


def call_completion(host: str, port: int, prompt: str, *, seed: int, temperature: float, top_p: float, n_predict: int, grammar: str, timeout: int = 240) -> Dict[str, Any]:
    payload = {
        "prompt": prompt,
        "n_predict": n_predict,
        "temperature": temperature,
        "top_p": top_p,
        "seed": seed,
        "grammar": grammar,
        "stop": ["<|im_end|>"],
        "cache_prompt": False,
    }
    req = urllib.request.Request(
        f"http://{host}:{port}/completion",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        out = json.loads(resp.read().decode("utf-8"))
    out["_wall_seconds"] = round(time.time() - t0, 3)
    return out


def _compact_details(details: Dict[str, Any]) -> str:
    try:
        return json.dumps(details, sort_keys=True)[:500]
    except Exception:
        return str(details)[:500]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["pilot"], required=True)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--ctx-size", type=int, default=8192)
    ap.add_argument("--n-predict", type=int, default=2048)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--top-p", type=float, default=0.9)
    ap.add_argument("--max-retries", type=int, default=3)
    args = ap.parse_args()

    params = load_proposer_params("v6", verify_hash=True)
    params_hash = compute_canonical_params_hash(params)

    w = WorldState(seed=1)
    load_ecosystem_schemas(w.schema_registry)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v4_2_1")
    grammar_dict = build_closed_grammar(w, params)
    gbnf = emit_gbnf(grammar_dict)
    gbnf_hash = sha256_text(gbnf)
    if gbnf_hash != EXPECTED_GBNF_HASH:
        raise RuntimeError(f"GBNF hash mismatch! expected={EXPECTED_GBNF_HASH} got={gbnf_hash}")

    prompt_file_sha, sys_prompt, user_a, user_b, retry_tmpl = load_prompts()
    chat_a = format_qwen_chat(sys_prompt, user_a)
    chat_b = format_qwen_chat(sys_prompt, user_b)
    hash_a = sha256_text(chat_a)
    hash_b = sha256_text(chat_b)

    print(f"Params v6 SHA-256  : {params_hash}", flush=True)
    print(f"GBNF v2 SHA-256    : {gbnf_hash}", flush=True)
    print(f"Prompt v4 SHA-256  : {prompt_file_sha}", flush=True)
    print(f"Arm A chat SHA-256 : {hash_a} ({len(chat_a)} chars)", flush=True)
    print(f"Arm B chat SHA-256 : {hash_b} ({len(chat_b)} chars)", flush=True)

    log_path = Path("experiments/proposer_stage3b_pilot_server.log")
    proc = start_server(DEFAULT_EXE, DEFAULT_MODEL, DEFAULT_HOST, args.port, log_path, ctx_size=args.ctx_size)
    try:
        pilot_seeds = list(range(20272101, 20272111))
        print(f"\n=== STAGE 3b PILOT: 10 OUTPUTS (seeds {pilot_seeds[0]}..{pilot_seeds[-1]}, ctx={args.ctx_size}, n_predict={args.n_predict}) ===", flush=True)
        records = []
        for idx, base_seed in enumerate(pilot_seeds, 1):
            attempts = []
            cur_prompt = chat_a
            for r_idx in range(args.max_retries + 1):
                sd = base_seed + r_idx * 100
                resp = call_completion(
                    DEFAULT_HOST, args.port, cur_prompt,
                    seed=sd, temperature=args.temperature, top_p=args.top_p,
                    n_predict=args.n_predict, grammar=gbnf,
                )
                content = resp.get("content", "")
                timings = resp.get("timings", {}) or {}
                p_n = int(timings.get("prompt_n") or 0)
                g_n = int(timings.get("predicted_n") or 0)
                stop_type = resp.get("stop_type", "unknown")
                if stop_type == "limit":
                    att = {
                        "attempt": r_idx, "seed": sd, "prompt_n": p_n, "predicted_n": g_n,
                        "total_ctx_used": p_n + g_n, "stop_type": stop_type, "truncated": True,
                        "g1_passed": False, "g1_reason_code": "TRUNCATED_AT_TOKEN_LIMIT",
                        "g4b_passed": None, "g4b_reason_code": None,
                        "raw_output": content,
                    }
                    attempts.append(att)
                    if r_idx < args.max_retries:
                        fb = retry_tmpl.format(
                            gate_id="G1_SCHEMA_PARSE",
                            reason_code="TRUNCATED_AT_TOKEN_LIMIT",
                            compact_json_details=json.dumps({"predicted_n": g_n, "limit": args.n_predict}),
                        )
                        cur_prompt = format_qwen_retry(sys_prompt, user_a, content[:2000], fb)
                    continue

                g1, _ = gate_g1_schema_parse(content)
                ev_b = evaluate_proposal(
                    f"S3B_PILOT_{idx:02d}", content, params,
                    stop_after_gate="G4B_STATIC_BINDING_SAFETY",
                    enable_binding_safety_gate=True,
                ) if g1.passed else None
                g4b_gate = next((g for g in (ev_b["gates"] if ev_b else []) if g["gate_id"] == "G4B_STATIC_BINDING_SAFETY"), None)
                att = {
                    "attempt": r_idx, "seed": sd, "prompt_n": p_n, "predicted_n": g_n,
                    "total_ctx_used": p_n + g_n, "stop_type": stop_type, "truncated": False,
                    "g1_passed": g1.passed, "g1_reason_code": g1.reason_code,
                    "g4b_passed": g4b_gate["passed"] if g4b_gate else None,
                    "g4b_reason_code": g4b_gate["reason_code"] if g4b_gate else (ev_b["failing_code"] if ev_b else None),
                    "failing_gate": ev_b["failing_gate"] if ev_b else "G1_SCHEMA_PARSE",
                    "failing_code": ev_b["failing_code"] if ev_b else g1.reason_code,
                    "raw_output": content,
                }
                attempts.append(att)
                if g1.passed:
                    break
                if r_idx < args.max_retries:
                    fb = retry_tmpl.format(
                        gate_id="G1_SCHEMA_PARSE",
                        reason_code=g1.reason_code,
                        compact_json_details=_compact_details(g1.details),
                    )
                    cur_prompt = format_qwen_retry(sys_prompt, user_a, content[:2000], fb)

            a0, af = attempts[0], attempts[-1]
            records.append({
                "index": idx, "base_seed": base_seed, "n_attempts": len(attempts),
                "first_attempt_g1": a0["g1_passed"], "first_attempt_stop": a0["stop_type"],
                "final_g1": af["g1_passed"], "final_truncated": af["truncated"],
                "final_g4b_passed": af["g4b_passed"], "final_g4b_code": af["g4b_reason_code"],
                "max_ctx_used": max(a["total_ctx_used"] for a in attempts),
                "attempts": attempts,
            })
            print(
                f"  [{idx:2d}/10] seed={base_seed} att={len(attempts)} 1st_stop={a0['stop_type']:5s} "
                f"p_n={a0['prompt_n']} g_n={a0['predicted_n']:4d} ctx={a0['total_ctx_used']}/{args.ctx_size} "
                f"g1={af['g1_passed']} g4b={af['g4b_passed']} ({af['g4b_reason_code']})",
                flush=True,
            )

        summary = {
            "mode": "stage3b_pilot",
            "params_v6_sha256": params_hash,
            "gbnf_sha256": gbnf_hash,
            "prompt_file_sha256": prompt_file_sha,
            "arm_a_chat_sha256": hash_a,
            "arm_b_chat_sha256": hash_b,
            "model_sha256": MODEL_SHA256,
            "ctx_size": args.ctx_size,
            "n_predict": args.n_predict,
            "temperature": args.temperature,
            "top_p": args.top_p,
            "seeds": pilot_seeds,
            "first_attempt_g1_pass": sum(1 for r in records if r["first_attempt_g1"]),
            "first_attempt_truncations": sum(1 for r in records if r["first_attempt_stop"] == "limit"),
            "final_g1_pass": sum(1 for r in records if r["final_g1"]),
            "g4b_pass_count": sum(1 for r in records if r["final_g4b_passed"] is True),
            "g4b_fail_counts": dict(Counter(r["final_g4b_code"] for r in records if r["final_g4b_passed"] is False)),
            "max_prompt_n": max(r["attempts"][0]["prompt_n"] for r in records),
            "max_ctx_used": max(r["max_ctx_used"] for r in records),
            "records": records,
        }
        out_path = Path("experiments/proposer_stage3b_pilot.json")
        out_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(
            f"\nSTAGE 3b PILOT RESULT: 1st_g1={summary['first_attempt_g1_pass']}/10 | "
            f"1st_trunc={summary['first_attempt_truncations']}/10 | final_g1={summary['final_g1_pass']}/10 | "
            f"g4b_pass={summary['g4b_pass_count']}/10 (info) | max_ctx={summary['max_ctx_used']}/{args.ctx_size}",
            flush=True,
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        print("Server stopped cleanly.", flush=True)


if __name__ == "__main__":
    main()

"""GENESIS Phase 4 Stage 3 Runner (Pilot & 20-Proposal Two-Arm Trial).

Talks to local llama-server (C:\\Users\\VANSH\\llama\\bin\\llama-server.exe) over
127.0.0.1 HTTP using Python stdlib only. Zero internet, zero API keys.
Never touches sealed seeds 401-408 or any frozen code/params.

Modes:
  --mode pilot   : 10 outputs on new prompt (v3), seeds 20271001..20271010 (outside 20270301-20270620).
                   Checks G1, truncation, and context size only.
  --mode stage3  : Approved 20-proposal trial (Arm A: 1-10, Arm B: 11-20), GBNF v2 (8f828f0b...),
                   proposer_params_v6.json, cached 4x decorrelated controls (111-121).
                   Duplicates count as 1 of 10 in their arm, are evaluated once, and are not resampled.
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


def strip_labels(obj: Any, drop_keys: set) -> Any:
    if isinstance(obj, dict):
        return {k: strip_labels(v, drop_keys) for k, v in obj.items() if k not in drop_keys}
    if isinstance(obj, list):
        return [strip_labels(x, drop_keys) for x in obj]
    return obj


def load_prompts(prompt_md_path: str = "docs/proposer-stage3-prompt.md") -> Tuple[str, str, str, str, str]:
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


def start_server(exe: str, model: str, host: str, port: int, log_path: Path, ctx_size: int = 4096) -> subprocess.Popen:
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


def call_completion(
    host: str,
    port: int,
    prompt: str,
    *,
    seed: int,
    temperature: float,
    top_p: float,
    n_predict: int,
    grammar: str,
    timeout: int = 240,
) -> Dict[str, Any]:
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


def _sim_worker(args: Tuple[int, Dict[str, Any]]) -> Tuple[int, Dict[str, Any]]:
    seed, rule_dict = args
    p = load_proposer_params("v6", verify_hash=True)
    rule = GRLParser().parse_rule(rule_dict)
    res = run_window_from_snapshot(seed, p, candidate_rule=rule)
    return seed, res


def _run_seeds_parallel(seeds: List[int], rule_dict: Dict[str, Any], max_workers: int = 8) -> Dict[int, Dict[str, Any]]:
    out: Dict[int, Dict[str, Any]] = {}
    with ProcessPoolExecutor(max_workers=min(max_workers, len(seeds))) as ex:
        futs = [ex.submit(_sim_worker, (s, rule_dict)) for s in seeds]
        for fut in as_completed(futs):
            s, res = fut.result()
            out[s] = res
    return out


def _compact_details(details: Dict[str, Any]) -> str:
    try:
        return json.dumps(details, sort_keys=True)[:350]
    except Exception:
        return str(details)[:350]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["pilot", "stage3"], required=True)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--ctx-size", type=int, default=4096)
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

    print(f"Params v6 SHA-256 : {params_hash}", flush=True)
    print(f"GBNF v2 SHA-256   : {gbnf_hash}", flush=True)
    print(f"Prompt v3 SHA-256 : {prompt_file_sha}", flush=True)
    print(f"Arm A chat SHA-256: {hash_a} ({len(chat_a)} chars)", flush=True)
    print(f"Arm B chat SHA-256: {hash_b} ({len(chat_b)} chars)", flush=True)

    log_path = Path(f"experiments/proposer_prompt_v3_{args.mode}_server.log")
    proc = start_server(DEFAULT_EXE, DEFAULT_MODEL, DEFAULT_HOST, args.port, log_path, ctx_size=args.ctx_size)
    try:
        if args.mode == "pilot":
            # Strictly outside 20270301-20270620
            pilot_seeds = list(range(20271001, 20271011))
            print(f"\n=== PROMPT V3 PILOT: 10 OUTPUTS (seeds {pilot_seeds[0]}..{pilot_seeds[-1]}, ctx={args.ctx_size}, n_predict={args.n_predict}) ===", flush=True)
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
                    g1, _ = gate_g1_schema_parse(content)
                    att = {
                        "attempt": r_idx,
                        "seed": sd,
                        "prompt_n": p_n,
                        "predicted_n": g_n,
                        "total_ctx_used": p_n + g_n,
                        "stop_type": stop_type,
                        "truncated": stop_type == "limit",
                        "g1_passed": g1.passed,
                        "g1_reason_code": g1.reason_code,
                        "tps": round(float(timings.get("predicted_per_second") or 0.0), 2),
                        "raw_output": content,
                    }
                    attempts.append(att)
                    if g1.passed:
                        break
                    if r_idx < args.max_retries:
                        fb = retry_tmpl.format(
                            gate_id="G1_SCHEMA_PARSE",
                            reason_code="TRUNCATED_AT_TOKEN_LIMIT" if stop_type == "limit" else g1.reason_code,
                            compact_json_details=_compact_details(g1.details),
                        )
                        cur_prompt = format_qwen_retry(sys_prompt, user_a, content[:2000], fb)

                a0 = attempts[0]
                af = attempts[-1]
                records.append({
                    "index": idx,
                    "base_seed": base_seed,
                    "n_attempts": len(attempts),
                    "first_attempt_g1": a0["g1_passed"],
                    "first_attempt_stop": a0["stop_type"],
                    "first_attempt_ctx": a0["total_ctx_used"],
                    "final_g1": af["g1_passed"],
                    "final_truncated": af["truncated"],
                    "max_ctx_used": max(a["total_ctx_used"] for a in attempts),
                    "attempts": attempts,
                })
                print(
                    f"  [{idx:2d}/10] seed={base_seed} att={len(attempts)} 1st_stop={a0['stop_type']:5s} "
                    f"p_n={a0['prompt_n']} g_n={a0['predicted_n']:4d} ctx={a0['total_ctx_used']}/{args.ctx_size} "
                    f"final_g1={af['g1_passed']} ({af['g1_reason_code']})",
                    flush=True,
                )

            all_pass = all(r["final_g1"] for r in records)
            summary = {
                "mode": "pilot_prompt_v3",
                "prompt_file_sha256": prompt_file_sha,
                "arm_a_chat_sha256": hash_a,
                "gbnf_sha256": gbnf_hash,
                "params_v6_sha256": params_hash,
                "ctx_size": args.ctx_size,
                "n_predict": args.n_predict,
                "temperature": args.temperature,
                "top_p": args.top_p,
                "seeds": pilot_seeds,
                "all_10_passed_within_retry_limit": all_pass,
                "first_attempt_g1_pass": sum(1 for r in records if r["first_attempt_g1"]),
                "first_attempt_truncations": sum(1 for r in records if r["first_attempt_stop"] == "limit"),
                "final_g1_pass": sum(1 for r in records if r["final_g1"]),
                "max_prompt_n": max(r["attempts"][0]["prompt_n"] for r in records),
                "max_ctx_used": max(r["max_ctx_used"] for r in records),
                "records": records,
            }
            out_path = Path("experiments/proposer_prompt_v3_pilot.json")
            out_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(
                f"\nPILOT RESULT: all_pass={all_pass} | 1st_g1={summary['first_attempt_g1_pass']}/10 | "
                f"1st_trunc={summary['first_attempt_truncations']}/10 | final_g1={summary['final_g1_pass']}/10 | "
                f"max_prompt_n={summary['max_prompt_n']} | max_ctx_used={summary['max_ctx_used']}/{args.ctx_size}",
                flush=True,
            )
            if not all_pass:
                sys.exit(2)
            return

        # === FULL 20-PROPOSAL STAGE 3 TRIAL ===
        s_seeds = [int(s) for s in params["evaluation"]["screening_seeds"]]
        c_seeds = [int(s) for s in params["evaluation"]["confirmation_seeds"]]
        ctrls = {s: ensure_control_run(s, params) for s in s_seeds + c_seeds}

        out_path = Path("experiments/proposer_stage3_results.json")
        rec_dir = Path("experiments/proposer_records")
        rec_dir.mkdir(parents=True, exist_ok=True)

        seen_ast_hashes: Dict[str, str] = {}
        seen_label_free_hashes: Dict[str, str] = {}
        cached_sim_evals: Dict[str, Dict[str, Any]] = {}
        proposals: List[Dict[str, Any]] = []

        t_start = time.time()
        print("\n=== STAGE 3: 20 PROPOSALS (Arm A: 1-10, Arm B: 11-20) ===", flush=True)
        for i in range(1, 21):
            arm = "A" if i <= 10 else "B"
            user_prompt = user_a if arm == "A" else user_b
            base_chat = chat_a if arm == "A" else chat_b
            base_prompt_hash = hash_a if arm == "A" else hash_b
            base_seed = 20270300 + i
            prop_id = f"S3_ARM{arm}_{i:02d}"

            print(f"\n--- [{i:2d}/20] {prop_id} (arm={arm}, base_seed={base_seed}) ---", flush=True)
            attempts: List[Dict[str, Any]] = []
            cur_prompt = base_chat
            final_eval: Optional[Dict[str, Any]] = None
            is_dup_exact = False
            dup_exact_of: Optional[str] = None
            is_dup_lf = False
            dup_lf_of: Optional[str] = None
            ast_hash: Optional[str] = None
            lf_hash: Optional[str] = None
            rule_id_out: Optional[str] = None

            for r_idx in range(args.max_retries + 1):
                sd = base_seed + r_idx * 100
                resp = call_completion(
                    DEFAULT_HOST, args.port, cur_prompt,
                    seed=sd, temperature=args.temperature, top_p=args.top_p,
                    n_predict=args.n_predict, grammar=gbnf,
                )
                content = resp.get("content", "")
                stop_type = resp.get("stop_type", "unknown")
                timings = resp.get("timings", {}) or {}
                p_n = int(timings.get("prompt_n") or 0)
                g_n = int(timings.get("predicted_n") or 0)

                if stop_type == "limit":
                    att_rec = {
                        "attempt": r_idx, "seed": sd, "stop_type": stop_type,
                        "prompt_n": p_n, "predicted_n": g_n, "truncated": True,
                        "raw_output": content, "verdict": "REJECTED",
                        "failing_gate": "G1_SCHEMA_PARSE", "failing_code": "TRUNCATED_AT_TOKEN_LIMIT",
                    }
                    attempts.append(att_rec)
                    print(f"  att {r_idx}: TRUNCATED at {g_n} tok (seed={sd})", flush=True)
                    if r_idx < args.max_retries:
                        fb = retry_tmpl.format(
                            gate_id="G1_SCHEMA_PARSE",
                            reason_code="TRUNCATED_AT_TOKEN_LIMIT",
                            compact_json_details=json.dumps({"predicted_n": g_n, "limit": args.n_predict}),
                        )
                        cur_prompt = format_qwen_retry(sys_prompt, user_prompt, content[:2000], fb)
                    continue

                # Run G1-G8 first
                ev8 = evaluate_proposal(prop_id, content, params, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD")
                att_rec = {
                    "attempt": r_idx, "seed": sd, "stop_type": stop_type,
                    "prompt_n": p_n, "predicted_n": g_n, "truncated": False,
                    "raw_output": content,
                    "prompt_sha256": sha256_text(cur_prompt),
                    "verdict": ev8["verdict"],
                    "failing_gate": ev8["failing_gate"],
                    "failing_code": ev8["failing_code"],
                    "parsed_rule_ast_hash": ev8.get("parsed_rule_ast_hash"),
                }
                attempts.append(att_rec)

                if ev8["verdict"] != "PASSED_TO_STOP_GATE":
                    print(f"  att {r_idx}: FAIL {ev8['failing_gate']}:{ev8['failing_code']} (pred_n={g_n})", flush=True)
                    final_eval = ev8
                    if r_idx < args.max_retries:
                        last_g = ev8["gates"][-1] if ev8["gates"] else {}
                        fb = retry_tmpl.format(
                            gate_id=ev8["failing_gate"] or "UNKNOWN",
                            reason_code=ev8["failing_code"] or "UNKNOWN",
                            compact_json_details=_compact_details(last_g.get("details", {})),
                        )
                        cur_prompt = format_qwen_retry(sys_prompt, user_prompt, content[:2000], fb)
                    continue

                # Passed G1-G8! Parse rule & compute AST hashes
                g1_ok, rule_obj = gate_g1_schema_parse(content)
                assert g1_ok.passed and rule_obj is not None
                canon_dict = rule_to_canonical_dict(rule_obj)
                rule_id_out = rule_obj.rule_id
                ast_hash = ev8.get("parsed_rule_ast_hash") or sha256_text(json.dumps(canon_dict, sort_keys=True))
                lf_hash = sha256_text(json.dumps(strip_labels(canon_dict, {"rule_id", "name", "version", "author"}), sort_keys=True))

                if ast_hash in seen_ast_hashes:
                    is_dup_exact = True
                    dup_exact_of = seen_ast_hashes[ast_hash]
                else:
                    seen_ast_hashes[ast_hash] = prop_id
                if lf_hash in seen_label_free_hashes:
                    is_dup_lf = True
                    dup_lf_of = seen_label_free_hashes[lf_hash]
                else:
                    seen_label_free_hashes[lf_hash] = prop_id

                # Do NOT resample duplicates; reuse exact deterministic sim result if label-free AST already ran
                if lf_hash in cached_sim_evals:
                    print(f"  att {r_idx}: PASSED G1-G8 ({rule_id_out}) — DUPLICATE of {dup_lf_of}, reusing deterministic G9/G10 verdict (not resampled)", flush=True)
                    final_eval = json.loads(json.dumps(cached_sim_evals[lf_hash]))
                    final_eval["proposal_id"] = prop_id
                    final_eval["reused_from"] = dup_lf_of
                else:
                    print(f"  att {r_idx}: PASSED G1-G8 ({rule_id_out}, lf_hash={lf_hash[:12]}) — running G9 (3x30y parallel)...", flush=True)
                    raw_rule_dict = json.loads(content)
                    g9_sims = _run_seeds_parallel(s_seeds, raw_rule_dict, max_workers=3)

                    def _g9_run_fn(s: int, _p: Any, _r: Any) -> Dict[str, Any]:
                        return g9_sims[s]

                    ev9 = evaluate_proposal(
                        prop_id, content, params,
                        stop_after_gate="G9_SCREENING_30Y_3SEEDS",
                        run_fn=_g9_run_fn,
                        control_fn=lambda s, _p: ctrls[s],
                    )
                    if ev9["verdict"] != "PASSED_TO_STOP_GATE":
                        final_eval = ev9
                        print(f"  -> G9 FAIL: {ev9['failing_code']}", flush=True)
                    else:
                        print(f"  -> G9 PASS! Running G10 (8x30y parallel)...", flush=True)
                        g10_sims = _run_seeds_parallel(c_seeds, raw_rule_dict, max_workers=8)
                        all_sims = {**g9_sims, **g10_sims}
                        final_eval = evaluate_proposal(
                            prop_id, content, params,
                            skip_g5_subprocess=True,
                            run_fn=lambda s, _p, _r: all_sims[s],
                            control_fn=lambda s, _p: ctrls[s],
                        )
                        print(f"  -> G10 VERDICT: {final_eval['verdict']} (failing={final_eval['failing_gate']}:{final_eval['failing_code']})", flush=True)
                    cached_sim_evals[lf_hash] = final_eval
                break

            if final_eval is None:
                final_eval = {
                    "proposal_id": prop_id,
                    "verdict": "REJECTED",
                    "failing_gate": attempts[-1]["failing_gate"],
                    "failing_code": attempts[-1]["failing_code"],
                    "gates": [],
                    "human_review": None,
                }

            prop_rec = {
                "proposal_index": i,
                "proposal_id": prop_id,
                "arm": arm,
                "base_seed": base_seed,
                "base_prompt_sha256": base_prompt_hash,
                "prompt_file_sha256": prompt_file_sha,
                "grammar_sha256": gbnf_hash,
                "params_v6_sha256": params_hash,
                "model_sha256": MODEL_SHA256,
                "temperature": args.temperature,
                "top_p": args.top_p,
                "n_predict": args.n_predict,
                "rule_id": rule_id_out,
                "n_attempts": len(attempts),
                "parsed_rule_ast_hash": ast_hash,
                "label_free_ast_hash": lf_hash,
                "is_duplicate_exact": is_dup_exact,
                "duplicate_exact_of": dup_exact_of,
                "is_duplicate_label_free": is_dup_lf,
                "duplicate_label_free_of": dup_lf_of,
                "verdict": final_eval["verdict"],
                "failing_gate": final_eval.get("failing_gate"),
                "failing_code": final_eval.get("failing_code"),
                "human_review": final_eval.get("human_review"),
                "attempts": attempts,
                "evaluation_summary": {
                    g["gate_id"]: {"passed": g["passed"], "reason_code": g["reason_code"]}
                    for g in final_eval.get("gates", [])
                },
            }
            # Extract key G10 numbers if present
            g10_gate = next((g for g in final_eval.get("gates", []) if g["gate_id"] == "G10_PAIRED_CONFIRMATION_30Y_8SEEDS"), None)
            if g10_gate:
                gd = g10_gate.get("details", {})
                prop_rec["g10_metrics"] = {
                    "relative_reduction_pct": gd.get("relative_reduction_pct"),
                    "p_value": (gd.get("permutation") or {}).get("p_value_str"),
                    "guard_failures": gd.get("guard_failures"),
                }

            proposals.append(prop_rec)
            (rec_dir / f"{prop_id}.json").write_text(json.dumps(prop_rec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            # Incremental aggregate save
            arm_a = [p for p in proposals if p["arm"] == "A"]
            arm_b = [p for p in proposals if p["arm"] == "B"]
            agg = {
                "params_v6_sha256": params_hash,
                "prompt_file_sha256": prompt_file_sha,
                "arm_a_chat_sha256": hash_a,
                "arm_b_chat_sha256": hash_b,
                "gbnf_sha256": gbnf_hash,
                "model_sha256": MODEL_SHA256,
                "temperature": args.temperature,
                "top_p": args.top_p,
                "n_predict": args.n_predict,
                "duplicate_policy": "duplicate counts as 1 of 10 in its arm, evaluated once (reusing deterministic result if identical label-free AST), not resampled",
                "sealed_401_408_status": "UNUSED",
                "elapsed_seconds": round(time.time() - t_start, 1),
                "counts": {
                    "total": len(proposals),
                    "accepted_total": sum(1 for p in proposals if p["verdict"] == "ACCEPTED_CANDIDATE"),
                    "arm_a_accepted": sum(1 for p in arm_a if p["verdict"] == "ACCEPTED_CANDIDATE"),
                    "arm_b_accepted": sum(1 for p in arm_b if p["verdict"] == "ACCEPTED_CANDIDATE"),
                    "duplicates_exact": sum(1 for p in proposals if p["is_duplicate_exact"]),
                    "duplicates_label_free": sum(1 for p in proposals if p["is_duplicate_label_free"]),
                    "failing_gate_counts": dict(Counter(p["failing_gate"] or "ACCEPTED" for p in proposals)),
                    "failing_code_counts": dict(Counter(p["failing_code"] or "ACCEPTED" for p in proposals)),
                },
                "proposals": proposals,
            }
            out_path.write_text(json.dumps(agg, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        print("\n=== STAGE 3 COMPLETE ===", flush=True)
        print(json.dumps(agg["counts"], indent=2), flush=True)
        for p in proposals:
            g10s = f" | G10={p['g10_metrics']}" if "g10_metrics" in p else ""
            dup = " [DUP]" if p["is_duplicate_label_free"] else ""
            print(
                f"  {p['proposal_id']:10s} | att={p['n_attempts']} | {str(p['rule_id']):30s} | "
                f"{p['verdict']:18s} | {str(p['failing_gate'])}:{str(p['failing_code'])}{dup}{g10s}",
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

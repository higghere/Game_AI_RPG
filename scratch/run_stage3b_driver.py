"""Reproducible file-backed driver for the locked GENESIS Phase 4 Stage 3b trial.

Calls committed code at commit 6c6a912ebf825a24fedbd15960acbe858b69cfab with zero
overrides beyond the pre-registered settings:
  - Seeds: 20272001..20272020 (Arm A: 1-10, Arm B: 11-20), retry stride 100, max 3 retries
  - Params: proposer_params_v6.json (7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125)
  - Grammar: GBNF v2 (8f828f0b2efca0548656a96300086eb18e0b65a581660a6df3d1f223d7678858)
  - Prompt v4: docs/proposer-stage3b-prompt.md (3eb40f0ab1b5e806d006b0f31960c6fb7667f25bf446b6d3d18d2f166ceba499)
  - Context: 8192, n_predict: 2048, temp: 0.7, top_p: 0.9
  - New rejection condition enabled: enable_binding_safety_gate=True (G4B_STATIC_BINDING_SAFETY)
  - Reproduction check: S3B_ARMA_01 attempt 0 must reproduce lf_hash prefix ffc6140621fa
  - Sealed seeds 401-408 remain UNUSED.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.abspath("."))

from experiments.run_proposer_stage3b import (
    DEFAULT_EXE,
    DEFAULT_HOST,
    DEFAULT_MODEL,
    DEFAULT_PORT,
    EXPECTED_GBNF_HASH,
    MODEL_SHA256,
    _compact_details,
    call_completion,
    format_qwen_chat,
    format_qwen_retry,
    load_prompts,
    sha256_text,
    start_server,
)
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

EXPECTED_HEAD = "6c6a912ebf825a24fedbd15960acbe858b69cfab"
EXPECTED_PARAMS_HASH = "7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125"
EXPECTED_PROMPT_HASH = "3eb40f0ab1b5e806d006b0f31960c6fb7667f25bf446b6d3d18d2f166ceba499"
EXPECTED_ARM_A_HASH = "3afbe9ac8c7d15644866d56fc59a931396a6bcf20303e013a4d898b1a1590374"
EXPECTED_ARM_B_HASH = "7bc3cd27ebbc92780248863b37fa87ee18fa20ac97e0a2231fda6a20d9d448e7"
EXPECTED_ARMA01_LF_PREFIX = "ffc6140621fa"

ABORTED_LAUNCH_LOG = {
    "task_id": "baffde4f-08ff-4626-87a9-aa52f9824819/task-12725",
    "cause": "Windows multiprocessing spawn failed under inline 'python -' (<stdin>): OSError [Errno 22] Invalid argument: '<stdin>' -> BrokenProcessPool",
    "extent_reached": "G1-G8 reached for 1 proposal (S3B_ARMA_01 attempt 0: LLM_AID_STARVING_NEWBORN, lf=ffc6140621fa); 0 simulation ticks ran; 0 records saved; 0 repo files modified.",
}


def strip_labels(obj: Any, drop_keys: set) -> Any:
    if isinstance(obj, dict):
        return {k: strip_labels(v, drop_keys) for k, v in obj.items() if k not in drop_keys}
    if isinstance(obj, list):
        return [strip_labels(x, drop_keys) for x in obj]
    return obj


def _sim_worker(args: Tuple[int, Dict[str, Any]]) -> Tuple[int, Dict[str, Any]]:
    seed, rule_dict = args
    p = load_proposer_params("v6", verify_hash=True)
    rule = GRLParser().parse_rule(rule_dict)
    return seed, run_window_from_snapshot(seed, p, candidate_rule=rule)


def run_seeds_parallel(seeds: List[int], rule_dict: Dict[str, Any], max_workers: int = 8) -> Dict[int, Dict[str, Any]]:
    out: Dict[int, Dict[str, Any]] = {}
    with ProcessPoolExecutor(max_workers=min(max_workers, len(seeds))) as ex:
        futs = [ex.submit(_sim_worker, (s, rule_dict)) for s in seeds]
        for fut in as_completed(futs):
            s, res = fut.result()
            out[s] = res
    return out


def main() -> None:
    driver_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if head != EXPECTED_HEAD:
        raise RuntimeError(f"HEAD mismatch: expected {EXPECTED_HEAD}, got {head}")

    params = load_proposer_params("v6", verify_hash=True)
    params_hash = compute_canonical_params_hash(params)
    if params_hash != EXPECTED_PARAMS_HASH:
        raise RuntimeError(f"Params hash mismatch: {params_hash}")

    w = WorldState(seed=1)
    load_ecosystem_schemas(w.schema_registry)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v4_2_1")
    gbnf = emit_gbnf(build_closed_grammar(w, params))
    gbnf_hash = sha256_text(gbnf)
    if gbnf_hash != EXPECTED_GBNF_HASH:
        raise RuntimeError(f"GBNF hash mismatch: {gbnf_hash}")

    prompt_file_sha, sys_prompt, user_a, user_b, retry_tmpl = load_prompts()
    if prompt_file_sha != EXPECTED_PROMPT_HASH:
        raise RuntimeError(f"Prompt file hash mismatch: {prompt_file_sha}")
    chat_a = format_qwen_chat(sys_prompt, user_a)
    chat_b = format_qwen_chat(sys_prompt, user_b)
    hash_a, hash_b = sha256_text(chat_a), sha256_text(chat_b)
    if hash_a != EXPECTED_ARM_A_HASH or hash_b != EXPECTED_ARM_B_HASH:
        raise RuntimeError(f"Chat hash mismatch: A={hash_a} B={hash_b}")

    s_seeds = [int(s) for s in params["evaluation"]["screening_seeds"]]
    c_seeds = [int(s) for s in params["evaluation"]["confirmation_seeds"]]
    ctrls = {s: ensure_control_run(s, params) for s in s_seeds + c_seeds}

    rec_dir = Path("experiments/proposer_records")
    rec_dir.mkdir(parents=True, exist_ok=True)
    out_path = Path("experiments/proposer_stage3b_results.json")

    seen_exact: Dict[str, str] = {}
    seen_lf: Dict[str, str] = {}
    cached_sim: Dict[str, Dict[str, Any]] = {}
    proposals: List[Dict[str, Any]] = []
    t_start = time.time()

    print(
        f"DRIVER_SHA256={driver_sha} | HEAD={head[:12]} | PARAMS={params_hash[:12]} | "
        f"GBNF={gbnf_hash[:12]} | PROMPT={prompt_file_sha[:12]}",
        flush=True,
    )
    proc = start_server(
        DEFAULT_EXE,
        DEFAULT_MODEL,
        DEFAULT_HOST,
        DEFAULT_PORT,
        Path("experiments/proposer_stage3b_trial_server.log"),
        ctx_size=8192,
    )
    try:
        for i in range(1, 21):
            arm = "A" if i <= 10 else "B"
            user_p = user_a if arm == "A" else user_b
            base_chat = chat_a if arm == "A" else chat_b
            base_ph = hash_a if arm == "A" else hash_b
            base_seed = 20272000 + i
            prop_id = f"S3B_ARM{arm}_{i:02d}"
            print(f"\n--- [{i:2d}/20] {prop_id} (arm={arm}, base_seed={base_seed}) ---", flush=True)

            attempts: List[Dict[str, Any]] = []
            cur_prompt = base_chat
            final_eval = None
            ast_hash = lf_hash = rule_id_out = None
            is_dup_exact = is_dup_lf = False
            dup_exact_of = dup_lf_of = None

            for r_idx in range(4):
                sd = base_seed + r_idx * 100
                resp = call_completion(
                    DEFAULT_HOST,
                    DEFAULT_PORT,
                    cur_prompt,
                    seed=sd,
                    temperature=0.7,
                    top_p=0.9,
                    n_predict=2048,
                    grammar=gbnf,
                )
                content = resp.get("content", "")
                stop_type = resp.get("stop_type", "unknown")
                timings = resp.get("timings", {}) or {}
                p_n, g_n = int(timings.get("prompt_n") or 0), int(timings.get("predicted_n") or 0)

                if stop_type == "limit":
                    attempts.append({
                        "attempt": r_idx,
                        "seed": sd,
                        "stop_type": stop_type,
                        "prompt_n": p_n,
                        "predicted_n": g_n,
                        "truncated": True,
                        "raw_output": content,
                        "prompt_sha256": sha256_text(cur_prompt),
                        "verdict": "REJECTED",
                        "failing_gate": "G1_SCHEMA_PARSE",
                        "failing_code": "TRUNCATED_AT_TOKEN_LIMIT",
                    })
                    print(f"  att {r_idx}: TRUNCATED at {g_n} tok", flush=True)
                    if r_idx < 3:
                        fb = retry_tmpl.format(
                            gate_id="G1_SCHEMA_PARSE",
                            reason_code="TRUNCATED_AT_TOKEN_LIMIT",
                            compact_json_details=json.dumps({"predicted_n": g_n, "limit": 2048}),
                        )
                        cur_prompt = format_qwen_retry(sys_prompt, user_p, content[:2000], fb)
                    continue

                ev8 = evaluate_proposal(
                    prop_id,
                    content,
                    params,
                    stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD",
                    enable_binding_safety_gate=True,
                )
                att_rec = {
                    "attempt": r_idx,
                    "seed": sd,
                    "stop_type": stop_type,
                    "prompt_n": p_n,
                    "predicted_n": g_n,
                    "truncated": False,
                    "raw_output": content,
                    "prompt_sha256": sha256_text(cur_prompt),
                    "verdict": ev8["verdict"],
                    "failing_gate": ev8["failing_gate"],
                    "failing_code": ev8["failing_code"],
                    "parsed_rule_ast_hash": ev8.get("parsed_rule_ast_hash"),
                    "failing_details": (
                        ev8["gates"][-1].get("details", {})
                        if ev8.get("gates") and not ev8["gates"][-1]["passed"]
                        else None
                    ),
                }
                attempts.append(att_rec)

                if ev8["verdict"] != "PASSED_TO_STOP_GATE":
                    print(f"  att {r_idx}: FAIL {ev8['failing_gate']}:{ev8['failing_code']} (pred_n={g_n})", flush=True)
                    if i == 1 and r_idx == 0:
                        raise RuntimeError(
                            f"REPRO CHECK FAILED: S3B_ARMA_01 att 0 did not pass G1-G8 "
                            f"({ev8['failing_gate']}:{ev8['failing_code']})"
                        )
                    final_eval = ev8
                    if r_idx < 3:
                        last_g = ev8["gates"][-1] if ev8["gates"] else {}
                        fb = retry_tmpl.format(
                            gate_id=ev8["failing_gate"] or "UNKNOWN",
                            reason_code=ev8["failing_code"] or "UNKNOWN",
                            compact_json_details=_compact_details(last_g.get("details", {})),
                        )
                        cur_prompt = format_qwen_retry(sys_prompt, user_p, content[:2000], fb)
                    continue

                g1_ok, rule_obj = gate_g1_schema_parse(content)
                assert g1_ok.passed and rule_obj is not None
                canon_dict = rule_to_canonical_dict(rule_obj)
                rule_id_out = rule_obj.rule_id
                ast_hash = ev8.get("parsed_rule_ast_hash") or sha256_text(json.dumps(canon_dict, sort_keys=True))
                lf_hash = sha256_text(json.dumps(strip_labels(canon_dict, {"rule_id", "name", "version", "author"}), sort_keys=True))

                if i == 1 and r_idx == 0:
                    if not lf_hash.startswith(EXPECTED_ARMA01_LF_PREFIX):
                        raise RuntimeError(
                            f"REPRO CHECK FAILED: S3B_ARMA_01 att 0 lf_hash={lf_hash[:12]} "
                            f"!= expected {EXPECTED_ARMA01_LF_PREFIX}"
                        )
                    print(f"  REPRO CHECK OK: S3B_ARMA_01 att 0 lf={lf_hash[:12]} matches aborted launch", flush=True)

                if ast_hash in seen_exact:
                    is_dup_exact, dup_exact_of = True, seen_exact[ast_hash]
                else:
                    seen_exact[ast_hash] = prop_id
                if lf_hash in seen_lf:
                    is_dup_lf, dup_lf_of = True, seen_lf[lf_hash]
                else:
                    seen_lf[lf_hash] = prop_id

                if lf_hash in cached_sim:
                    print(f"  att {r_idx}: PASSED G1-G8 ({rule_id_out}) DUP of {dup_lf_of}, reusing verdict", flush=True)
                    final_eval = json.loads(json.dumps(cached_sim[lf_hash]))
                    final_eval["proposal_id"] = prop_id
                    final_eval["reused_from"] = dup_lf_of
                else:
                    print(f"  att {r_idx}: PASSED G1-G8 ({rule_id_out}, lf={lf_hash[:12]}) — running G9 (3x30y)...", flush=True)
                    raw_dict = json.loads(content)
                    g9_sims = run_seeds_parallel(s_seeds, raw_dict, max_workers=3)
                    ev9 = evaluate_proposal(
                        prop_id,
                        content,
                        params,
                        stop_after_gate="G9_SCREENING_30Y_3SEEDS",
                        run_fn=lambda s, _p, _r: g9_sims[s],
                        control_fn=lambda s, _p: ctrls[s],
                        enable_binding_safety_gate=True,
                    )
                    if ev9["verdict"] != "PASSED_TO_STOP_GATE":
                        final_eval = ev9
                        print(
                            f"  -> G9 FAIL: {ev9['failing_code']} | "
                            f"qf={ {s: g9_sims[s]['quota_failures'] for s in s_seeds} } "
                            f"rt={ {s: g9_sims[s].get('runtime_errors', 0) for s in s_seeds} }",
                            flush=True,
                        )
                    else:
                        print("  -> G9 PASS! Running G10 (8x30y)...", flush=True)
                        g10_sims = run_seeds_parallel(c_seeds, raw_dict, max_workers=8)
                        all_sims = {**g9_sims, **g10_sims}
                        final_eval = evaluate_proposal(
                            prop_id,
                            content,
                            params,
                            skip_g5_subprocess=True,
                            run_fn=lambda s, _p, _r: all_sims[s],
                            control_fn=lambda s, _p: ctrls[s],
                            enable_binding_safety_gate=True,
                        )
                        print(
                            f"  -> G10 VERDICT: {final_eval['verdict']} "
                            f"({final_eval['failing_gate']}:{final_eval['failing_code']}) | "
                            f"qf={sum(all_sims[s]['quota_failures'] for s in all_sims)} "
                            f"rt={sum(all_sims[s].get('runtime_errors', 0) for s in all_sims)}",
                            flush=True,
                        )
                    cached_sim[lf_hash] = final_eval
                break

            if final_eval is None:
                final_eval = {
                    "verdict": "REJECTED",
                    "failing_gate": attempts[-1]["failing_gate"],
                    "failing_code": attempts[-1]["failing_code"],
                    "gates": [],
                    "human_review": None,
                }

            prop_rec: Dict[str, Any] = {
                "proposal_index": i,
                "proposal_id": prop_id,
                "arm": arm,
                "base_seed": base_seed,
                "base_prompt_sha256": base_ph,
                "prompt_file_sha256": prompt_file_sha,
                "grammar_sha256": gbnf_hash,
                "params_v6_sha256": params_hash,
                "model_sha256": MODEL_SHA256,
                "temperature": 0.7,
                "top_p": 0.9,
                "n_predict": 2048,
                "ctx_size": 8192,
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
            g9_g = next((g for g in final_eval.get("gates", []) if g["gate_id"] == "G9_SCREENING_30Y_3SEEDS"), None)
            if g9_g:
                gd = g9_g.get("details", {})
                runs = gd.get("rule") or ([gd["rule_run"]] if "rule_run" in gd else [])
                prop_rec["g9_errors"] = {
                    str(r["seed"]): {"quota_failures": r.get("quota_failures", 0), "runtime_errors": r.get("runtime_errors", 0)}
                    for r in runs
                }
            g10_g = next((g for g in final_eval.get("gates", []) if g["gate_id"] == "G10_PAIRED_CONFIRMATION_30Y_8SEEDS"), None)
            if g10_g:
                gd = g10_g.get("details", {})
                prop_rec["g10_metrics"] = {
                    "relative_reduction_pct": gd.get("relative_reduction_pct"),
                    "p_value": (gd.get("permutation") or {}).get("p_value_str"),
                    "guard_failures": gd.get("guard_failures"),
                    "errors": {
                        str(r["seed"]): {"quota_failures": r.get("quota_failures", 0), "runtime_errors": r.get("runtime_errors", 0)}
                        for r in gd.get("rule", [])
                    },
                }

            proposals.append(prop_rec)
            (rec_dir / f"{prop_id}.json").write_text(json.dumps(prop_rec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            arm_a = [p for p in proposals if p["arm"] == "A"]
            arm_b = [p for p in proposals if p["arm"] == "B"]
            agg = {
                "trial": "Stage 3b (second trial)",
                "locked_commit": head,
                "driver_path": "scratch/run_stage3b_driver.py",
                "driver_sha256": driver_sha,
                "aborted_prior_launch": ABORTED_LAUNCH_LOG,
                "params_v6_sha256": params_hash,
                "prompt_file_sha256": prompt_file_sha,
                "arm_a_chat_sha256": hash_a,
                "arm_b_chat_sha256": hash_b,
                "gbnf_sha256": gbnf_hash,
                "model_sha256": MODEL_SHA256,
                "ctx_size": 8192,
                "n_predict": 2048,
                "temperature": 0.7,
                "top_p": 0.9,
                "enable_binding_safety_gate": True,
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

        print("\n=== STAGE 3b COMPLETE ===", flush=True)
        print(json.dumps(agg["counts"], indent=2), flush=True)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        print("Server stopped cleanly.", flush=True)


if __name__ == "__main__":
    main()

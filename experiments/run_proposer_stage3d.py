"""GENESIS Phase 4 Stage 3d Driver (Final Trial — `Qwen2.5-14B-Instruct Q4_K_M`, Prompt v5).

Calls committed Stage 3c/3b helpers and frozen genesis/ code at commit 92e5e82
with NO overrides beyond the pre-registered Stage 3d settings (docs/proposer-stage3d-prereg.md).

Seeds (disjoint from all prior runs and sealed 401-408):
  - Pilot (10 outputs, G1/truncation/VRAM/speed only): 20274101..20274110
  - Trial (20 proposals, Arm A 1-10 / Arm B 11-20):   20274001..20274020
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
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.abspath("."))

from experiments.run_proposer_stage3b import (
    DEFAULT_EXE,
    DEFAULT_HOST,
    DEFAULT_PORT,
    EXPECTED_GBNF_HASH,
    _compact_details,
    call_completion,
    format_qwen_chat,
    format_qwen_retry,
    load_prompts,
    sha256_text,
)
from experiments.run_proposer_stage3c import (
    DEFAULT_MODEL_14B,
    EXPECTED_MODEL_14B_SHA256,
    EXPECTED_PARAMS_HASH,
    extract_offload_lines,
    query_nvidia_smi,
    start_server_14b,
    strip_labels,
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

PROMPT_V5_PATH = "docs/proposer-stage3d-prompt.md"
EXPECTED_PROMPT_V5_HASH = "d37b1448ba2c5d8f7d5062cffd31f1361b4430832dd77a74fb5f0bebe1119fad"
EXPECTED_ARM_A_V5_HASH = "a308157e49e080e057759f7c0aab5eab13f9f3468ef500184508eae94b7a40a7"
EXPECTED_ARM_B_V5_HASH = "7f71ce8dd5587894dc5567de1db6cbcf6b4cfbb82fe942c37dd5990dc19a4be3"


def _sim_worker(args: Tuple[int, Dict[str, Any]]) -> Tuple[int, Dict[str, Any]]:
    seed, rule_dict = args
    p = load_proposer_params("v6", verify_hash=True)
    rule = GRLParser().parse_rule(rule_dict)
    return seed, run_window_from_snapshot(seed, p, candidate_rule=rule)


def _run_seeds_parallel(seeds: List[int], rule_dict: Dict[str, Any], max_workers: int = 8) -> Dict[int, Dict[str, Any]]:
    out: Dict[int, Dict[str, Any]] = {}
    with ProcessPoolExecutor(max_workers=min(max_workers, len(seeds))) as ex:
        futs = [ex.submit(_sim_worker, (s, rule_dict)) for s in seeds]
        for fut in as_completed(futs):
            s, res = fut.result()
            out[s] = res
    return out


def verify_locked_artifacts(model_path: str) -> Tuple[str, str, str, str, str, str, str, str, str, str, str]:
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

    prompt_file_sha, sys_prompt, user_a, user_b, retry_tmpl = load_prompts(PROMPT_V5_PATH)
    if prompt_file_sha != EXPECTED_PROMPT_V5_HASH:
        raise RuntimeError(f"Prompt v5 hash mismatch: {prompt_file_sha}")
    chat_a = format_qwen_chat(sys_prompt, user_a)
    chat_b = format_qwen_chat(sys_prompt, user_b)
    hash_a, hash_b = sha256_text(chat_a), sha256_text(chat_b)
    if hash_a != EXPECTED_ARM_A_V5_HASH or hash_b != EXPECTED_ARM_B_V5_HASH:
        raise RuntimeError(f"Chat v5 hash mismatch: A={hash_a} B={hash_b}")

    mp = Path(model_path)
    if not mp.is_file():
        raise FileNotFoundError(f"Model file not found: {mp}")
    h = hashlib.sha256()
    with open(mp, "rb") as f:
        for chunk in iter(lambda: f.read(16 * 1024 * 1024), b""):
            h.update(chunk)
    model_sha = h.hexdigest()
    if model_sha != EXPECTED_MODEL_14B_SHA256:
        raise RuntimeError(f"Model SHA-256 mismatch: expected {EXPECTED_MODEL_14B_SHA256}, got {model_sha}")

    return params_hash, gbnf, gbnf_hash, prompt_file_sha, sys_prompt, user_a, user_b, retry_tmpl, chat_a, chat_b, model_sha


def _check_all_layers_gpu(offload_lines: List[str]) -> Tuple[bool, str]:
    for ln in offload_lines:
        m = re.search(r"offloaded\s+(\d+)\s*/\s*(\d+)\s+layers\s+to\s+GPU", ln, flags=re.IGNORECASE)
        if m:
            got, total = int(m.group(1)), int(m.group(2))
            return (got == total and total > 0), f"{got}/{total}"
    return False, "not_found"


def _seed_metrics(r: Dict[str, Any], ctrl_r: Dict[str, Any] | None) -> Dict[str, Any]:
    r_nb_raw = r.get("newborn_starvation_per_100_births_raw")
    c_nb_raw = ctrl_r.get("newborn_starvation_per_100_births_raw") if ctrl_r else None
    return {
        "rule_nb_per_100b_raw": r_nb_raw,
        "ctrl_nb_per_100b_raw": c_nb_raw,
        "births": r.get("births"),
        "ctrl_births": ctrl_r.get("births") if ctrl_r else None,
        "newborn_starvation": r.get("newborn_starvation"),
        "ctrl_newborn_starvation": ctrl_r.get("newborn_starvation") if ctrl_r else None,
        "all_starvation": r.get("all_starvation"),
        "ctrl_all_starvation": ctrl_r.get("all_starvation") if ctrl_r else None,
        "senescence_deaths": r.get("senescence_deaths"),
        "ctrl_senescence_deaths": ctrl_r.get("senescence_deaths") if ctrl_r else None,
        "mean_population_raw": r.get("mean_population_raw"),
        "mean_age_at_death_years": r.get("mean_age_at_death_years"),
        "peak_cell_density": r.get("peak_cell_density"),
        "peak_touches": r.get("peak_touches"),
        "quota_failures": r.get("quota_failures", 0),
        "runtime_errors": r.get("runtime_errors", 0),
        "audit": r.get("audit"),
        "improved": (r_nb_raw < c_nb_raw) if (r_nb_raw is not None and c_nb_raw is not None) else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["pilot", "trial"], required=True)
    ap.add_argument("--model", default=DEFAULT_MODEL_14B)
    ap.add_argument("--exe", default=DEFAULT_EXE)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--ctx-size", type=int, default=8192)
    ap.add_argument("--n-predict", type=int, default=2048)
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--top-p", type=float, default=0.9)
    ap.add_argument("--max-retries", type=int, default=3)
    ap.add_argument("--cache-type-k", default="f16")
    ap.add_argument("--cache-type-v", default="f16")
    ap.add_argument("--n-parallel", type=int, default=1)
    args = ap.parse_args()

    if args.ctx_size != 8192:
        raise RuntimeError("ctx_size must remain 8192 per Stage 3d pre-registration.")
    if args.cache_type_k != "f16" or args.cache_type_v != "f16" or args.n_parallel != 1:
        raise RuntimeError("KV cache must remain f16/f16 with -np 1 per Stage 3d pre-registration.")

    params = load_proposer_params("v6", verify_hash=True)
    (
        params_hash, gbnf, gbnf_hash, prompt_file_sha,
        sys_prompt, user_a, user_b, retry_tmpl, chat_a, chat_b, model_sha,
    ) = verify_locked_artifacts(args.model)
    hash_a, hash_b = sha256_text(chat_a), sha256_text(chat_b)
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    driver_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

    print(
        f"STAGE3D [{args.mode}] | HEAD={head[:12]} | DRIVER={driver_sha[:12]} | MODEL={model_sha[:12]} | "
        f"PROMPT={prompt_file_sha[:12]} | KV={args.cache_type_k}/{args.cache_type_v} | CTX={args.ctx_size} | NP={args.n_parallel}",
        flush=True,
    )

    log_path = Path(f"experiments/proposer_stage3d_{args.mode}_server.log")
    proc = start_server_14b(
        args.exe, args.model, DEFAULT_HOST, args.port, log_path,
        ctx_size=args.ctx_size, cache_type_k=args.cache_type_k, cache_type_v=args.cache_type_v, n_parallel=args.n_parallel,
    )
    try:
        offload_lines = extract_offload_lines(log_path)
        all_gpu, gpu_str = _check_all_layers_gpu(offload_lines)
        vram_loaded = query_nvidia_smi()
        print("=== GPU OFFLOAD & VRAM ===", flush=True)
        for ln in offload_lines[:15]:
            print(f"  {ln}", flush=True)
        print(f"  all_layers_on_gpu={all_gpu} ({gpu_str}) | nvidia-smi (loaded): {vram_loaded}", flush=True)

        if args.mode == "pilot":
            pilot_seeds = list(range(20274101, 20274111))
            print(f"\n=== STAGE 3d PILOT: 10 OUTPUTS (seeds {pilot_seeds[0]}..{pilot_seeds[-1]}) ===", flush=True)
            records = []
            vram_samples = [vram_loaded]
            for idx, base_seed in enumerate(pilot_seeds, 1):
                attempts = []
                cur_prompt = chat_a
                for r_idx in range(args.max_retries + 1):
                    sd = base_seed + r_idx * 100
                    resp = call_completion(
                        DEFAULT_HOST, args.port, cur_prompt,
                        seed=sd, temperature=args.temperature, top_p=args.top_p,
                        n_predict=args.n_predict, grammar=gbnf, timeout=360,
                    )
                    if idx == 1 and r_idx == 0:
                        vram_samples.append(query_nvidia_smi())
                    content = resp.get("content", "")
                    timings = resp.get("timings", {}) or {}
                    p_n = int(timings.get("prompt_n") or 0)
                    g_n = int(timings.get("predicted_n") or 0)
                    stop_type = resp.get("stop_type", "unknown")
                    tps = round(float(timings.get("predicted_per_second") or 0.0), 2)
                    g1, _ = gate_g1_schema_parse(content) if stop_type != "limit" else (None, None)
                    g1_ok = bool(g1.passed) if g1 is not None else False
                    g1_code = g1.reason_code if g1 is not None else "TRUNCATED_AT_TOKEN_LIMIT"
                    attempts.append({
                        "attempt": r_idx, "seed": sd, "prompt_n": p_n, "predicted_n": g_n,
                        "total_ctx_used": p_n + g_n, "stop_type": stop_type,
                        "truncated": stop_type == "limit", "tps": tps,
                        "wall_seconds": resp.get("_wall_seconds"),
                        "g1_passed": g1_ok, "g1_reason_code": g1_code, "raw_output": content,
                    })
                    if g1_ok:
                        break
                    if r_idx < args.max_retries:
                        det = g1.details if g1 is not None else {"predicted_n": g_n, "limit": args.n_predict}
                        fb = retry_tmpl.format(gate_id="G1_SCHEMA_PARSE", reason_code=g1_code, compact_json_details=_compact_details(det))
                        cur_prompt = format_qwen_retry(sys_prompt, user_a, content[:2000], fb)

                a0, af = attempts[0], attempts[-1]
                records.append({
                    "index": idx, "base_seed": base_seed, "n_attempts": len(attempts),
                    "first_attempt_g1": a0["g1_passed"], "first_attempt_stop": a0["stop_type"],
                    "final_g1": af["g1_passed"], "final_truncated": af["truncated"],
                    "max_ctx_used": max(a["total_ctx_used"] for a in attempts),
                    "attempts": attempts,
                })
                print(
                    f"  [{idx:2d}/10] seed={base_seed} att={len(attempts)} 1st_stop={a0['stop_type']:5s} "
                    f"p_n={a0['prompt_n']} g_n={a0['predicted_n']:4d} tps={a0['tps']:5.1f} "
                    f"ctx={a0['total_ctx_used']}/{args.ctx_size} final_g1={af['g1_passed']} ({af['g1_reason_code']})",
                    flush=True,
                )

            tps_vals = [r["attempts"][0]["tps"] for r in records if r["attempts"][0]["tps"] > 0]
            summary = {
                "mode": "stage3d_pilot",
                "locked_commit": head,
                "driver_path": "experiments/run_proposer_stage3d.py",
                "driver_sha256": driver_sha,
                "model_path": args.model,
                "model_sha256": model_sha,
                "params_v6_sha256": params_hash,
                "gbnf_sha256": gbnf_hash,
                "prompt_file_sha256": prompt_file_sha,
                "arm_a_chat_sha256": hash_a,
                "arm_b_chat_sha256": hash_b,
                "ctx_size": args.ctx_size,
                "n_parallel": args.n_parallel,
                "cache_type_k": args.cache_type_k,
                "cache_type_v": args.cache_type_v,
                "quantized_kv_second_diff": False,
                "n_predict": args.n_predict,
                "temperature": args.temperature,
                "top_p": args.top_p,
                "seeds": pilot_seeds,
                "all_layers_on_gpu": all_gpu,
                "layers_offloaded": gpu_str,
                "gpu_offload_lines": offload_lines[:15],
                "nvidia_smi_samples": vram_samples,
                "first_attempt_g1_pass": sum(1 for r in records if r["first_attempt_g1"]),
                "first_attempt_truncations": sum(1 for r in records if r["first_attempt_stop"] == "limit"),
                "final_g1_pass": sum(1 for r in records if r["final_g1"]),
                "mean_tps_first_attempt": round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else 0.0,
                "max_ctx_used": max(r["max_ctx_used"] for r in records),
                "records": records,
            }
            Path("experiments/proposer_stage3d_pilot.json").write_text(
                json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            print(
                f"\nSTAGE 3d PILOT: 1st_g1={summary['first_attempt_g1_pass']}/10 | "
                f"1st_trunc={summary['first_attempt_truncations']}/10 | final_g1={summary['final_g1_pass']}/10 | "
                f"mean_tps={summary['mean_tps_first_attempt']} | max_ctx={summary['max_ctx_used']}/{args.ctx_size} | "
                f"all_gpu={all_gpu} ({gpu_str}) | vram={vram_loaded}",
                flush=True,
            )
            return

        # === TRIAL MODE (20 proposals, seeds 20274001..20274020) ===
        if not all_gpu:
            raise RuntimeError(f"Refusing to run trial: not all layers on GPU ({gpu_str})")

        s_seeds = [int(s) for s in params["evaluation"]["screening_seeds"]]
        c_seeds = [int(s) for s in params["evaluation"]["confirmation_seeds"]]
        ctrls = {s: ensure_control_run(s, params) for s in s_seeds + c_seeds}

        rec_dir = Path("experiments/proposer_records")
        rec_dir.mkdir(parents=True, exist_ok=True)
        out_path = Path("experiments/proposer_stage3d_results.json")

        seen_exact: Dict[str, str] = {}
        seen_lf: Dict[str, str] = {}
        cached_sim: Dict[str, Dict[str, Any]] = {}
        proposals: List[Dict[str, Any]] = []
        t_start = time.time()

        print("\n=== STAGE 3d TRIAL: 20 PROPOSALS (Arm A: 1-10, Arm B: 11-20, seeds 20274001..20274020) ===", flush=True)
        for i in range(1, 21):
            arm = "A" if i <= 10 else "B"
            user_p = user_a if arm == "A" else user_b
            base_chat = chat_a if arm == "A" else chat_b
            base_ph = hash_a if arm == "A" else hash_b
            base_seed = 20274000 + i
            prop_id = f"S3D_ARM{arm}_{i:02d}"
            print(f"\n--- [{i:2d}/20] {prop_id} (arm={arm}, base_seed={base_seed}) ---", flush=True)

            attempts: List[Dict[str, Any]] = []
            cur_prompt = base_chat
            final_eval = None
            ast_hash = lf_hash = rule_id_out = None
            is_dup_exact = is_dup_lf = False
            dup_exact_of = dup_lf_of = None

            for r_idx in range(args.max_retries + 1):
                sd = base_seed + r_idx * 100
                resp = call_completion(
                    DEFAULT_HOST, args.port, cur_prompt,
                    seed=sd, temperature=args.temperature, top_p=args.top_p,
                    n_predict=args.n_predict, grammar=gbnf, timeout=360,
                )
                content = resp.get("content", "")
                stop_type = resp.get("stop_type", "unknown")
                timings = resp.get("timings", {}) or {}
                p_n, g_n = int(timings.get("prompt_n") or 0), int(timings.get("predicted_n") or 0)

                if stop_type == "limit":
                    attempts.append({
                        "attempt": r_idx, "seed": sd, "stop_type": stop_type, "prompt_n": p_n, "predicted_n": g_n,
                        "truncated": True, "raw_output": content, "prompt_sha256": sha256_text(cur_prompt),
                        "verdict": "REJECTED", "failing_gate": "G1_SCHEMA_PARSE", "failing_code": "TRUNCATED_AT_TOKEN_LIMIT",
                    })
                    print(f"  att {r_idx}: TRUNCATED at {g_n} tok", flush=True)
                    if r_idx < args.max_retries:
                        fb = retry_tmpl.format(gate_id="G1_SCHEMA_PARSE", reason_code="TRUNCATED_AT_TOKEN_LIMIT", compact_json_details=json.dumps({"predicted_n": g_n, "limit": args.n_predict}))
                        cur_prompt = format_qwen_retry(sys_prompt, user_p, content[:2000], fb)
                    continue

                ev8 = evaluate_proposal(prop_id, content, params, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD", enable_binding_safety_gate=True)
                attempts.append({
                    "attempt": r_idx, "seed": sd, "stop_type": stop_type, "prompt_n": p_n, "predicted_n": g_n,
                    "truncated": False, "raw_output": content, "prompt_sha256": sha256_text(cur_prompt),
                    "verdict": ev8["verdict"], "failing_gate": ev8["failing_gate"], "failing_code": ev8["failing_code"],
                    "parsed_rule_ast_hash": ev8.get("parsed_rule_ast_hash"),
                    "failing_details": (ev8["gates"][-1].get("details", {}) if ev8.get("gates") and not ev8["gates"][-1]["passed"] else None),
                })

                if ev8["verdict"] != "PASSED_TO_STOP_GATE":
                    print(f"  att {r_idx}: FAIL {ev8['failing_gate']}:{ev8['failing_code']} (pred_n={g_n})", flush=True)
                    final_eval = ev8
                    if r_idx < args.max_retries:
                        last_g = ev8["gates"][-1] if ev8["gates"] else {}
                        fb = retry_tmpl.format(gate_id=ev8["failing_gate"] or "UNKNOWN", reason_code=ev8["failing_code"] or "UNKNOWN", compact_json_details=_compact_details(last_g.get("details", {})))
                        cur_prompt = format_qwen_retry(sys_prompt, user_p, content[:2000], fb)
                    continue

                g1_ok, rule_obj = gate_g1_schema_parse(content)
                assert g1_ok.passed and rule_obj is not None
                canon_dict = rule_to_canonical_dict(rule_obj)
                rule_id_out = rule_obj.rule_id
                ast_hash = ev8.get("parsed_rule_ast_hash") or sha256_text(json.dumps(canon_dict, sort_keys=True))
                lf_hash = sha256_text(json.dumps(strip_labels(canon_dict, {"rule_id", "name", "version", "author"}), sort_keys=True))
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
                    g9_sims = _run_seeds_parallel(s_seeds, raw_dict, max_workers=3)
                    ev9 = evaluate_proposal(prop_id, content, params, stop_after_gate="G9_SCREENING_30Y_3SEEDS", run_fn=lambda s, _p, _r: g9_sims[s], control_fn=lambda s, _p: ctrls[s], enable_binding_safety_gate=True)
                    if ev9["verdict"] != "PASSED_TO_STOP_GATE":
                        final_eval = ev9
                        print(f"  -> G9 FAIL: {ev9['failing_code']} | qf={ {s: g9_sims[s]['quota_failures'] for s in s_seeds} } rt={ {s: g9_sims[s].get('runtime_errors', 0) for s in s_seeds} }", flush=True)
                    else:
                        print("  -> G9 PASS! Running G10 (8x30y)...", flush=True)
                        g10_sims = _run_seeds_parallel(c_seeds, raw_dict, max_workers=8)
                        all_sims = {**g9_sims, **g10_sims}
                        final_eval = evaluate_proposal(prop_id, content, params, skip_g5_subprocess=True, run_fn=lambda s, _p, _r: all_sims[s], control_fn=lambda s, _p: ctrls[s], enable_binding_safety_gate=True)
                        print(f"  -> G10 VERDICT: {final_eval['verdict']} ({final_eval['failing_gate']}:{final_eval['failing_code']})", flush=True)
                    cached_sim[lf_hash] = final_eval
                break

            if final_eval is None:
                final_eval = {"verdict": "REJECTED", "failing_gate": attempts[-1]["failing_gate"], "failing_code": attempts[-1]["failing_code"], "gates": [], "human_review": None}

            prop_rec: Dict[str, Any] = {
                "proposal_index": i, "proposal_id": prop_id, "arm": arm, "base_seed": base_seed,
                "base_prompt_sha256": base_ph, "prompt_file_sha256": prompt_file_sha,
                "grammar_sha256": gbnf_hash, "params_v6_sha256": params_hash, "model_sha256": model_sha,
                "cache_type_k": args.cache_type_k, "cache_type_v": args.cache_type_v,
                "temperature": args.temperature, "top_p": args.top_p, "n_predict": args.n_predict, "ctx_size": args.ctx_size,
                "rule_id": rule_id_out, "n_attempts": len(attempts),
                "parsed_rule_ast_hash": ast_hash, "label_free_ast_hash": lf_hash,
                "is_duplicate_exact": is_dup_exact, "duplicate_exact_of": dup_exact_of,
                "is_duplicate_label_free": is_dup_lf, "duplicate_label_free_of": dup_lf_of,
                "verdict": final_eval["verdict"], "failing_gate": final_eval.get("failing_gate"), "failing_code": final_eval.get("failing_code"),
                "human_review": final_eval.get("human_review"), "attempts": attempts,
                "evaluation_summary": {g["gate_id"]: {"passed": g["passed"], "reason_code": g["reason_code"]} for g in final_eval.get("gates", [])},
            }
            g9_g = next((g for g in final_eval.get("gates", []) if g["gate_id"] == "G9_SCREENING_30Y_3SEEDS"), None)
            if g9_g:
                gd = g9_g.get("details", {})
                runs = gd.get("rule") or ([gd["rule_run"]] if "rule_run" in gd else [])
                ctrls_g9 = {str(c["seed"]): c for c in (gd.get("ctrl") or [])}
                prop_rec["g9_errors"] = {str(r["seed"]): {"quota_failures": r.get("quota_failures", 0), "runtime_errors": r.get("runtime_errors", 0)} for r in runs}
                prop_rec["g9_metrics"] = {
                    "improved_seeds": gd.get("improved_seeds"),
                    "required": gd.get("required"),
                    "per_seed": {str(r["seed"]): _seed_metrics(r, ctrls_g9.get(str(r["seed"]))) for r in runs},
                }
            g10_g = next((g for g in final_eval.get("gates", []) if g["gate_id"] == "G10_PAIRED_CONFIRMATION_30Y_8SEEDS"), None)
            if g10_g:
                gd = g10_g.get("details", {})
                runs10 = gd.get("rule") or []
                ctrls10 = {str(c["seed"]): c for c in (gd.get("ctrl") or [])}
                prop_rec["g10_metrics"] = {
                    "relative_reduction_pct": gd.get("relative_reduction_pct"),
                    "p_value": (gd.get("permutation") or {}).get("p_value_str"),
                    "permutation": gd.get("permutation"),
                    "guard_failures": gd.get("guard_failures"),
                    "errors": {str(r["seed"]): {"quota_failures": r.get("quota_failures", 0), "runtime_errors": r.get("runtime_errors", 0)} for r in runs10},
                    "per_seed": {str(r["seed"]): _seed_metrics(r, ctrls10.get(str(r["seed"]))) for r in runs10},
                }

            proposals.append(prop_rec)
            (rec_dir / f"{prop_id}.json").write_text(json.dumps(prop_rec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            arm_a = [p for p in proposals if p["arm"] == "A"]
            arm_b = [p for p in proposals if p["arm"] == "B"]
            agg = {
                "trial": "Stage 3d (final trial — Qwen2.5-14B-Instruct Q4_K_M, prompt v5, bundled fixes)",
                "locked_commit": head, "driver_path": "experiments/run_proposer_stage3d.py", "driver_sha256": driver_sha,
                "model_path": args.model, "model_sha256": model_sha,
                "params_v6_sha256": params_hash, "prompt_file_sha256": prompt_file_sha,
                "arm_a_chat_sha256": hash_a, "arm_b_chat_sha256": hash_b, "gbnf_sha256": gbnf_hash,
                "ctx_size": args.ctx_size, "n_parallel": args.n_parallel,
                "cache_type_k": args.cache_type_k, "cache_type_v": args.cache_type_v,
                "quantized_kv_second_diff": False,
                "n_predict": args.n_predict, "temperature": args.temperature, "top_p": args.top_p,
                "enable_binding_safety_gate": True, "sealed_401_408_status": "UNUSED",
                "s3c_armb_19_status": "DIAGNOSTIC_ONLY_DOES_NOT_COUNT",
                "all_layers_on_gpu": all_gpu, "layers_offloaded": gpu_str,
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

        print("\n=== STAGE 3d COMPLETE ===", flush=True)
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

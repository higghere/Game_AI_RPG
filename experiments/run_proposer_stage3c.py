"""GENESIS Phase 4 Stage 3c Driver (`Qwen2.5-14B-Instruct Q4_K_M`) — Pilot & Trial Modes.

Keeps params v6, GBNF v2, prompt v4, G1-G10 + G4B_STATIC_BINDING_SAFETY, feedback,
sampling (temp=0.7, top_p=0.9, n_predict=2048), ctx_size=8192, duplicate policy,
and stop rule IDENTICAL to Stage 3b. No new fixture added.

Seeds (disjoint from all prior runs and sealed 401-408):
  - Pilot (10 outputs, G1/truncation/VRAM/speed only): 20273101..20273110
  - Trial (20 proposals, Arm A 1-10 / Arm B 11-20):   20273001..20273020
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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

DEFAULT_MODEL_14B = r"C:\Users\VANSH\llama\models\Qwen2.5-14B-Instruct-Q4_K_M.gguf"
EXPECTED_MODEL_14B_SHA256 = "e47ad95dad6ff848b431053b375adb5d39321290ea2c638682577dafca87c008"
EXPECTED_PARAMS_HASH = "7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125"
EXPECTED_PROMPT_HASH = "3eb40f0ab1b5e806d006b0f31960c6fb7667f25bf446b6d3d18d2f166ceba499"
EXPECTED_ARM_A_HASH = "3afbe9ac8c7d15644866d56fc59a931396a6bcf20303e013a4d898b1a1590374"
EXPECTED_ARM_B_HASH = "7bc3cd27ebbc92780248863b37fa87ee18fa20ac97e0a2231fda6a20d9d448e7"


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


def _run_seeds_parallel(seeds: List[int], rule_dict: Dict[str, Any], max_workers: int = 8) -> Dict[int, Dict[str, Any]]:
    out: Dict[int, Dict[str, Any]] = {}
    with ProcessPoolExecutor(max_workers=min(max_workers, len(seeds))) as ex:
        futs = [ex.submit(_sim_worker, (s, rule_dict)) for s in seeds]
        for fut in as_completed(futs):
            s, res = fut.result()
            out[s] = res
    return out


def query_nvidia_smi() -> str:
    try:
        return subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu", "--format=csv,noheader"],
            text=True,
            timeout=10,
        ).strip()
    except Exception as exc:
        return f"error: {exc}"


def start_server_14b(
    exe: str,
    model: str,
    host: str,
    port: int,
    log_path: Path,
    *,
    ctx_size: int = 8192,
    cache_type_k: str = "f16",
    cache_type_v: str = "f16",
    n_parallel: int = 1,
) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_f = open(log_path, "w", encoding="utf-8", errors="replace")
    cmd = [
        exe,
        "-m", model,
        "--host", host,
        "--port", str(port),
        "-ngl", "99",
        "-c", str(ctx_size),
        "-np", str(n_parallel),
        "-ctk", cache_type_k,
        "-ctv", cache_type_v,
        "-lv", "4",
    ]
    if cache_type_k != "f16" or cache_type_v != "f16":
        cmd.append("-fa")
        cmd.append("on")
    proc = subprocess.Popen(cmd, stdout=log_f, stderr=subprocess.STDOUT, text=True)
    t0 = time.time()
    url = f"http://{host}:{port}/health"
    while time.time() - t0 < 180:
        if proc.poll() is not None:
            log_f.close()
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-1500:]
            raise RuntimeError(f"llama-server exited early (rc={proc.returncode}):\n{tail}")
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(0.5)
    proc.terminate()
    raise RuntimeError("llama-server did not become ready within 180s")


def extract_offload_lines(log_path: Path) -> List[str]:
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    return [
        ln.strip()
        for ln in txt.splitlines()
        if any(k in ln.lower() for k in ("offloaded", "cuda0 model buffer", "cuda0 kv buffer", "cuda0 compute buffer", "layers to gpu", "error:"))
    ]


def verify_locked_artifacts(model_path: str) -> Tuple[str, str, str, str, str, str, str, str, str, str]:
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
        raise RuntimeError(f"Prompt hash mismatch: {prompt_file_sha}")
    chat_a = format_qwen_chat(sys_prompt, user_a)
    chat_b = format_qwen_chat(sys_prompt, user_b)
    hash_a, hash_b = sha256_text(chat_a), sha256_text(chat_b)
    if hash_a != EXPECTED_ARM_A_HASH or hash_b != EXPECTED_ARM_B_HASH:
        raise RuntimeError(f"Chat hash mismatch: A={hash_a} B={hash_b}")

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

    return params_hash, gbnf, gbnf_hash, prompt_file_sha, sys_prompt, user_a, user_b, retry_tmpl, chat_a, chat_b, model_sha  # type: ignore[return-value]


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
        raise RuntimeError("ctx_size must remain 8192 per Stage 3c pre-registration.")

    params = load_proposer_params("v6", verify_hash=True)
    (
        params_hash, gbnf, gbnf_hash, prompt_file_sha,
        sys_prompt, user_a, user_b, retry_tmpl, chat_a, chat_b, model_sha,
    ) = verify_locked_artifacts(args.model)
    hash_a, hash_b = sha256_text(chat_a), sha256_text(chat_b)
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()

    print(
        f"STAGE3C [{args.mode}] | HEAD={head[:12]} | MODEL={model_sha[:12]} | "
        f"KV={args.cache_type_k}/{args.cache_type_v} | CTX={args.ctx_size} | NP={args.n_parallel}",
        flush=True,
    )

    log_path = Path(f"experiments/proposer_stage3c_{args.mode}_server.log")
    proc = start_server_14b(
        args.exe, args.model, DEFAULT_HOST, args.port, log_path,
        ctx_size=args.ctx_size, cache_type_k=args.cache_type_k, cache_type_v=args.cache_type_v, n_parallel=args.n_parallel,
    )
    try:
        offload_lines = extract_offload_lines(log_path)
        vram_loaded = query_nvidia_smi()
        print("=== GPU OFFLOAD & VRAM ===", flush=True)
        for ln in offload_lines[:15]:
            print(f"  {ln}", flush=True)
        print(f"  nvidia-smi (loaded): {vram_loaded}", flush=True)

        if args.mode == "pilot":
            pilot_seeds = list(range(20273101, 20273111))
            print(f"\n=== STAGE 3c PILOT: 10 OUTPUTS (seeds {pilot_seeds[0]}..{pilot_seeds[-1]}) ===", flush=True)
            records = []
            vram_peak_info = [vram_loaded]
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
                        vram_peak_info.append(query_nvidia_smi())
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
                "mode": "stage3c_pilot",
                "locked_commit": head,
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
                "quantized_kv_second_diff": (args.cache_type_k != "f16" or args.cache_type_v != "f16"),
                "n_predict": args.n_predict,
                "temperature": args.temperature,
                "top_p": args.top_p,
                "seeds": pilot_seeds,
                "gpu_offload_lines": offload_lines[:15],
                "nvidia_smi_samples": vram_peak_info,
                "first_attempt_g1_pass": sum(1 for r in records if r["first_attempt_g1"]),
                "first_attempt_truncations": sum(1 for r in records if r["first_attempt_stop"] == "limit"),
                "final_g1_pass": sum(1 for r in records if r["final_g1"]),
                "mean_tps_first_attempt": round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else 0.0,
                "max_ctx_used": max(r["max_ctx_used"] for r in records),
                "records": records,
            }
            out_path = Path("experiments/proposer_stage3c_pilot.json")
            out_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            print(
                f"\nSTAGE 3c PILOT: 1st_g1={summary['first_attempt_g1_pass']}/10 | "
                f"1st_trunc={summary['first_attempt_truncations']}/10 | final_g1={summary['final_g1_pass']}/10 | "
                f"mean_tps={summary['mean_tps_first_attempt']} | max_ctx={summary['max_ctx_used']}/{args.ctx_size} | "
                f"vram={vram_loaded}",
                flush=True,
            )
            return

        # === TRIAL MODE (20 proposals, seeds 20273001..20273020) ===
        s_seeds = [int(s) for s in params["evaluation"]["screening_seeds"]]
        c_seeds = [int(s) for s in params["evaluation"]["confirmation_seeds"]]
        ctrls = {s: ensure_control_run(s, params) for s in s_seeds + c_seeds}

        rec_dir = Path("experiments/proposer_records")
        rec_dir.mkdir(parents=True, exist_ok=True)
        out_path = Path("experiments/proposer_stage3c_results.json")

        seen_exact: Dict[str, str] = {}
        seen_lf: Dict[str, str] = {}
        cached_sim: Dict[str, Dict[str, Any]] = {}
        proposals: List[Dict[str, Any]] = []
        t_start = time.time()

        print("\n=== STAGE 3c TRIAL: 20 PROPOSALS (Arm A: 1-10, Arm B: 11-20, seeds 20273001..20273020) ===", flush=True)
        for i in range(1, 21):
            arm = "A" if i <= 10 else "B"
            user_p = user_a if arm == "A" else user_b
            base_chat = chat_a if arm == "A" else chat_b
            base_ph = hash_a if arm == "A" else hash_b
            base_seed = 20273000 + i
            prop_id = f"S3C_ARM{arm}_{i:02d}"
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
                    "per_seed": {
                        str(r["seed"]): {
                            "rule_nb_per_100b_raw": r.get("newborn_starvation_per_100_births_raw"),
                            "ctrl_nb_per_100b_raw": ctrls_g9.get(str(r["seed"]), {}).get("newborn_starvation_per_100_births_raw"),
                            "births": r.get("births"),
                            "newborn_starvation": r.get("newborn_starvation"),
                            "all_starvation": r.get("all_starvation"),
                            "senescence_deaths": r.get("senescence_deaths"),
                            "quota_failures": r.get("quota_failures", 0),
                            "runtime_errors": r.get("runtime_errors", 0),
                            "improved": (
                                r.get("newborn_starvation_per_100_births_raw") < ctrls_g9[str(r["seed"])]["newborn_starvation_per_100_births_raw"]
                                if str(r["seed"]) in ctrls_g9 and r.get("newborn_starvation_per_100_births_raw") is not None
                                else None
                            ),
                        }
                        for r in runs
                    },
                }
            g10_g = next((g for g in final_eval.get("gates", []) if g["gate_id"] == "G10_PAIRED_CONFIRMATION_30Y_8SEEDS"), None)
            if g10_g:
                gd = g10_g.get("details", {})
                prop_rec["g10_metrics"] = {
                    "relative_reduction_pct": gd.get("relative_reduction_pct"),
                    "p_value": (gd.get("permutation") or {}).get("p_value_str"),
                    "guard_failures": gd.get("guard_failures"),
                    "errors": {str(r["seed"]): {"quota_failures": r.get("quota_failures", 0), "runtime_errors": r.get("runtime_errors", 0)} for r in gd.get("rule", [])},
                }

            proposals.append(prop_rec)
            (rec_dir / f"{prop_id}.json").write_text(json.dumps(prop_rec, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            arm_a = [p for p in proposals if p["arm"] == "A"]
            arm_b = [p for p in proposals if p["arm"] == "B"]
            agg = {
                "trial": "Stage 3c (third trial — Qwen2.5-14B-Instruct Q4_K_M)",
                "locked_commit": head, "model_path": args.model, "model_sha256": model_sha,
                "params_v6_sha256": params_hash, "prompt_file_sha256": prompt_file_sha,
                "arm_a_chat_sha256": hash_a, "arm_b_chat_sha256": hash_b, "gbnf_sha256": gbnf_hash,
                "ctx_size": args.ctx_size, "n_parallel": args.n_parallel,
                "cache_type_k": args.cache_type_k, "cache_type_v": args.cache_type_v,
                "quantized_kv_second_diff": (args.cache_type_k != "f16" or args.cache_type_v != "f16"),
                "n_predict": args.n_predict, "temperature": args.temperature, "top_p": args.top_p,
                "enable_binding_safety_gate": True, "sealed_401_408_status": "UNUSED",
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

        print("\n=== STAGE 3c COMPLETE ===", flush=True)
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

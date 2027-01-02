"""GENESIS Phase 4 — Single-Shot Sealed Final Check (Seeds 401-408) for S3D_ARMB_18.

Pre-registered criteria (quoted verbatim):
  - docs/proposer-design.md §6 (L106):
    "Final sealed check: 8 seeds (401-408), single-shot, same direction (rule < control)
     on all 8 / 8 seeds, and all guard metrics passing."
  - genesis/proposer/data/proposer_params_v6.json:
    final_sealed_seeds=[401..408], final_check_single_shot=true,
    final_check_require_same_direction_all_seeds=true,
    control_mode="decorrelated_sym_walk_mean" (4x LLM_CTRL_DECORR_R1..R4).

No edits to rules, thresholds, code, or params. Single-shot, final result.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.abspath("."))

from genesis.grl.ast import rule_to_canonical_dict
from genesis.grl.parser import GRLParser
from genesis.core.arithmetic import FixedPoint
from genesis.persistence.hasher import compute_canonical_hash
from genesis.proposer.evaluator import (
    _aggregate_control_replicates,
    _check_paired_guards,
    _check_single_run_invariants,
    ensure_year30_snapshot,
    exact_paired_permutation_p,
    make_decorrelated_control_rule,
    run_window_from_snapshot,
)
from genesis.proposer.params import compute_canonical_params_hash, load_proposer_params

SEALED_SEEDS = [401, 402, 403, 404, 405, 406, 407, 408]
EXPECTED_PARAMS_HASH = "7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125"
EXPECTED_PROPOSAL_ID = "S3D_ARMB_18"
EXPECTED_RULE_ID = "LLM_NEWBORN_NUTRITION_TRANSFER"
EXPECTED_AST_HASH = "3b91582c21233274b6245f49ba2152032c9c6250146359d44b01beed57a2c4b0"
EXPECTED_LABEL_FREE_HASH = "ea048598f5507f0584d9a487550d31fe49986f1a66322123602bb959f929db03"
RECORD_PATH = Path("experiments/proposer_records/S3D_ARMB_18.json")
OUT_PATH = Path("experiments/proposer_sealed_401_408_S3D_ARMB_18.json")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _snapshot_worker(seed: int) -> Tuple[int, str, float]:
    t0 = time.time()
    p = load_proposer_params("v6", verify_hash=True)
    snap_path = ensure_year30_snapshot(seed, p)
    return seed, str(snap_path), round(time.time() - t0, 2)


def _ctrl_worker(args: Tuple[int, int]) -> Tuple[int, int, Dict[str, Any], float]:
    seed, idx = args
    t0 = time.time()
    p = load_proposer_params("v6", verify_hash=True)
    rep_dir = Path(p["evaluation"].get("control_replicate_cache_dir", "experiments/proposer_decorrelated_controls"))
    rep_dir.mkdir(parents=True, exist_ok=True)
    rp = rep_dir / f"decorr_ctrl_seed_{seed}_r{idx}.json"
    if rp.is_file():
        return seed, idx, json.loads(rp.read_text(encoding="utf-8")), 0.0
    rule = GRLParser().parse_rule(make_decorrelated_control_rule(idx))
    r_obj = run_window_from_snapshot(seed, p, candidate_rule=rule)
    r_obj["replicate_index"] = idx
    r_obj["perturbation_rule_id"] = rule.rule_id
    r_obj["all_starvation_per_100_births_raw"] = (int(r_obj["all_starvation"]) * 100 * 1_000_000) // max(1, int(r_obj["births"]))
    rp.write_text(json.dumps(r_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return seed, idx, r_obj, round(time.time() - t0, 2)


def _cand_worker(args: Tuple[int, Dict[str, Any]]) -> Tuple[int, Dict[str, Any], float]:
    seed, rule_dict = args
    t0 = time.time()
    p = load_proposer_params("v6", verify_hash=True)
    rule = GRLParser().parse_rule(rule_dict)
    r_obj = run_window_from_snapshot(seed, p, candidate_rule=rule)
    return seed, r_obj, round(time.time() - t0, 2)


def _write_progress(state: Dict[str, Any]) -> None:
    OUT_PATH.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> None:
    t_all = time.time()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    driver_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()

    params = load_proposer_params("v6", verify_hash=True)
    params_hash = compute_canonical_params_hash(params)
    if params_hash != EXPECTED_PARAMS_HASH:
        raise RuntimeError(f"Params hash mismatch: {params_hash}")

    rec = json.loads(RECORD_PATH.read_text(encoding="utf-8"))
    if rec.get("proposal_id") != EXPECTED_PROPOSAL_ID or rec.get("verdict") != "ACCEPTED_CANDIDATE":
        raise RuntimeError(f"Unexpected record state: {rec.get('proposal_id')} {rec.get('verdict')}")
    if rec.get("parsed_rule_ast_hash") != EXPECTED_AST_HASH:
        raise RuntimeError(f"Record AST hash mismatch: {rec.get('parsed_rule_ast_hash')}")
    if rec.get("label_free_ast_hash") != EXPECTED_LABEL_FREE_HASH:
        raise RuntimeError(f"Record label-free hash mismatch: {rec.get('label_free_ast_hash')}")

    raw_output = rec["attempts"][2]["raw_output"]
    rule_dict = json.loads(raw_output)
    rule_obj = GRLParser().parse_rule(rule_dict)
    if rule_obj.rule_id != EXPECTED_RULE_ID:
        raise RuntimeError(f"Rule ID mismatch: {rule_obj.rule_id}")
    canon_hash = compute_canonical_hash(rule_to_canonical_dict(rule_obj))
    if canon_hash != EXPECTED_AST_HASH:
        raise RuntimeError(f"Canonical AST hash mismatch: {canon_hash} vs {EXPECTED_AST_HASH}")

    ev = params["evaluation"]
    if [int(s) for s in ev["final_sealed_seeds"]] != SEALED_SEEDS:
        raise RuntimeError(f"Sealed seeds mismatch: {ev['final_sealed_seeds']}")

    # Pre-run check: ensure we are not re-running already-run sealed results
    if OUT_PATH.exists():
        raise FileExistsError(f"Sealed output already exists (single-shot policy): {OUT_PATH}")

    state: Dict[str, Any] = {
        "status": "RUNNING",
        "code_commit": head,
        "driver_path": "experiments/run_proposer_sealed_401_408.py",
        "driver_sha256": driver_sha,
        "params_v6_sha256": params_hash,
        "proposal_id": EXPECTED_PROPOSAL_ID,
        "rule_id": EXPECTED_RULE_ID,
        "parsed_rule_ast_hash": EXPECTED_AST_HASH,
        "label_free_ast_hash": EXPECTED_LABEL_FREE_HASH,
        "sealed_seeds": SEALED_SEEDS,
        "criteria_source": {
            "design_doc_L106": "Final sealed check: 8 seeds (401-408), single-shot, same direction (rule < control) on all 8 / 8 seeds, and all guard metrics passing.",
            "params_v6_final_check_single_shot": True,
            "params_v6_require_same_direction_all_seeds": True,
            "params_v6_control_mode": ev["control_mode"],
            "params_v6_primary_min_relative_reduction_pct": ev["primary_metric_min_relative_reduction_pct"],
            "params_v6_alpha": ev["significance_test"]["alpha"],
        },
        "snapshots": {},
        "control_replicates_completed": [],
        "control_means": {},
        "candidate_runs": {},
    }
    _write_progress(state)

    print(
        f"SEALED 401-408 | COMMIT={head[:12]} | PARAMS={params_hash[:12]} | "
        f"AST={EXPECTED_AST_HASH[:12]} | RULE={EXPECTED_RULE_ID} | SINGLE-SHOT",
        flush=True,
    )

    # Phase 1: Year-30 snapshots (401-408)
    print("\n=== PHASE 1: YEAR-30 SNAPSHOTS (401-408) ===", flush=True)
    with ProcessPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(_snapshot_worker, s) for s in SEALED_SEEDS]
        for fut in as_completed(futs):
            s, sp, ws = fut.result()
            state["snapshots"][str(s)] = {"path": sp, "wall_s": ws}
            _write_progress(state)
            print(f"  snapshot seed={s} done in {ws}s -> {sp}", flush=True)

    # Phase 2: 32 decorrelated 1% random-walk controls (401-408 x R1..R4)
    print("\n=== PHASE 2: 4x DECORRELATED CONTROLS (401-408 x R1..R4 = 32 runs) ===", flush=True)
    r_lo, r_hi = (int(v) for v in ev.get("control_replicates_range", [1, 4]))
    ctrl_by_seed: Dict[int, Dict[int, Dict[str, Any]]] = {s: {} for s in SEALED_SEEDS}
    tasks = [(s, idx) for idx in range(r_lo, r_hi + 1) for s in SEALED_SEEDS]
    with ProcessPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(_ctrl_worker, t) for t in tasks]
        for fut in as_completed(futs):
            s, idx, r_obj, ws = fut.result()
            ctrl_by_seed[s][idx] = r_obj
            state["control_replicates_completed"].append({"seed": s, "r": idx, "wall_s": ws, "births": r_obj["births"], "nb": r_obj["newborn_starvation"], "all": r_obj["all_starvation"], "ad": r_obj["adult_starvation_15plus"], "sen": r_obj["senescence_deaths"], "qf": r_obj["quota_failures"], "rt": r_obj.get("runtime_errors", 0)})
            _write_progress(state)
            print(
                f"  ctrl seed={s} r={idx} done in {ws}s | births={r_obj['births']} nb={r_obj['newborn_starvation']} "
                f"all={r_obj['all_starvation']} ad={r_obj['adult_starvation_15plus']} sen={r_obj['senescence_deaths']} "
                f"qf={r_obj['quota_failures']} rt={r_obj.get('runtime_errors', 0)}",
                flush=True,
            )

    rep_dir = Path(ev.get("control_replicate_cache_dir", "experiments/proposer_decorrelated_controls"))
    ctrl_runs: List[Dict[str, Any]] = []
    for s in SEALED_SEEDS:
        rs = [ctrl_by_seed[s][idx] for idx in range(r_lo, r_hi + 1)]
        mean_obj = _aggregate_control_replicates(s, rs, ev["control_mode"])
        (rep_dir / f"decorr_ctrl_mean_seed_{s}.json").write_text(json.dumps(mean_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        state["control_means"][str(s)] = mean_obj
        ctrl_runs.append(mean_obj)
    _write_progress(state)

    # Phase 3: Candidate S3D_ARMB_18 (401-408)
    print("\n=== PHASE 3: CANDIDATE S3D_ARMB_18 (401-408, single-shot) ===", flush=True)
    cand_by_seed: Dict[int, Dict[str, Any]] = {}
    with ProcessPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(_cand_worker, (s, rule_dict)) for s in SEALED_SEEDS]
        for fut in as_completed(futs):
            s, r_obj, ws = fut.result()
            r_obj["wall_s"] = ws
            cand_by_seed[s] = r_obj
            state["candidate_runs"][str(s)] = r_obj
            _write_progress(state)
            print(
                f"  cand seed={s} done in {ws}s | births={r_obj['births']} nb={r_obj['newborn_starvation']} "
                f"all={r_obj['all_starvation']} ad={r_obj['adult_starvation_15plus']} sen={r_obj['senescence_deaths']} "
                f"nb/100b={r_obj['newborn_starvation_per_100_births']} qf={r_obj['quota_failures']} rt={r_obj.get('runtime_errors', 0)}",
                flush=True,
            )

    rule_runs = [cand_by_seed[s] for s in SEALED_SEEDS]

    # Evaluation
    per_seed_invariants: Dict[str, Any] = {}
    same_direction_count = 0
    per_seed_summary: Dict[str, Any] = {}
    age_band_descriptive: Dict[str, Any] = {}
    pooled_rule_bands = {"under_1": 0, "age_1_to_14": 0, "age_15_plus": 0, "all": 0}
    pooled_ctrl_bands = {"under_1": 0.0, "age_1_to_14": 0.0, "age_15_plus": 0.0, "all": 0.0}

    for s, c, r in zip(SEALED_SEEDS, ctrl_runs, rule_runs):
        inv = _check_single_run_invariants(r, params)
        per_seed_invariants[str(s)] = inv
        r_rate = int(r["newborn_starvation_per_100_births_raw"])
        c_rate = int(c["newborn_starvation_per_100_births_raw"])
        improved = r_rate < c_rate
        if improved:
            same_direction_count += 1
        r_mid = int(r["all_starvation"]) - int(r["newborn_starvation"]) - int(r["adult_starvation_15plus"])
        c_mid = float(c["all_starvation"]) - float(c["newborn_starvation"]) - float(c["adult_starvation_15plus"])
        assert int(r["newborn_starvation"]) + r_mid + int(r["adult_starvation_15plus"]) == int(r["all_starvation"])
        pooled_rule_bands["under_1"] += int(r["newborn_starvation"])
        pooled_rule_bands["age_1_to_14"] += r_mid
        pooled_rule_bands["age_15_plus"] += int(r["adult_starvation_15plus"])
        pooled_rule_bands["all"] += int(r["all_starvation"])
        pooled_ctrl_bands["under_1"] += float(c["newborn_starvation"])
        pooled_ctrl_bands["age_1_to_14"] += c_mid
        pooled_ctrl_bands["age_15_plus"] += float(c["adult_starvation_15plus"])
        pooled_ctrl_bands["all"] += float(c["all_starvation"])
        per_seed_summary[str(s)] = {
            "rule_nb_per_100b_raw": r_rate,
            "ctrl_nb_per_100b_raw": c_rate,
            "rule_lt_ctrl": improved,
            "invariant_error": inv,
            "births": r["births"],
            "ctrl_births": c["births"],
            "mean_population": r["mean_population"],
            "ctrl_mean_population_raw": c["mean_population_raw"],
            "mean_age_at_death_years": r["mean_age_at_death_years"],
            "senescence_deaths": r["senescence_deaths"],
            "ctrl_senescence_deaths": c["senescence_deaths"],
            "peak_cell_density": r["peak_cell_density"],
            "peak_touches": r["peak_touches"],
            "max_energy": r["max_energy"],
            "dehydration_deaths": r["dehydration_deaths"],
            "other_deaths": r["other_deaths"],
            "oob_ticks": r["oob_ticks"],
            "skipped_ticks": r["skipped_ticks"],
            "quota_failures": r["quota_failures"],
            "runtime_errors": r.get("runtime_errors", 0),
            "audit": r["audit"],
            "ctrl_distinct_full_state_hashes": c["n_distinct_full_state_hashes"],
        }
        age_band_descriptive[str(s)] = {
            "rule": {"under_1": int(r["newborn_starvation"]), "age_1_to_14": r_mid, "age_15_plus": int(r["adult_starvation_15plus"]), "all": int(r["all_starvation"])},
            "ctrl_mean": {"under_1": float(c["newborn_starvation"]), "age_1_to_14": round(c_mid, 4), "age_15_plus": float(c["adult_starvation_15plus"]), "all": float(c["all_starvation"])},
        }

    guard_failures = _check_paired_guards(ctrl_runs, rule_runs, params)
    sig_cfg = ev["significance_test"]
    ctrl_rates = [int(c["newborn_starvation_per_100_births_raw"]) for c in ctrl_runs]
    rule_rates = [int(r["newborn_starvation_per_100_births_raw"]) for r in rule_runs]
    perm = exact_paired_permutation_p(
        ctrl_rates, rule_rates,
        analysis_seed=int(sig_cfg["analysis_seed"]),
        domain_label=sig_cfg["analysis_stream_domain"],
        exact_max_pairs=int(sig_cfg["exact_enumeration_max_pairs"]),
        mc_perms=int(sig_cfg["monte_carlo_permutations_if_larger"]),
    )
    ctrl_sum = sum(ctrl_rates)
    rule_sum = sum(rule_rates)
    rel_red_raw = ((ctrl_sum - rule_sum) * 100 * 1_000_000) // ctrl_sum if ctrl_sum > 0 else 0
    min_red_raw = FixedPoint.from_decimal_string(str(ev["primary_metric_min_relative_reduction_pct"])).raw_value

    all_invariants_ok = all(v is None for v in per_seed_invariants.values())
    same_dir_all_8 = same_direction_count == len(SEALED_SEEDS)
    guards_ok = len(guard_failures) == 0
    effect_ok = rel_red_raw >= min_red_raw
    sig_ok = bool(perm["pass_alpha_0_01"])

    sealed_pass_design_doc = same_dir_all_8 and guards_ok and all_invariants_ok
    sealed_pass_full_with_effect = sealed_pass_design_doc and effect_ok and sig_ok

    state["status"] = "COMPLETE"
    state["elapsed_seconds"] = round(time.time() - t_all, 1)
    state["results"] = {
        "verdict_sealed_design_doc_criteria": "PASS" if sealed_pass_design_doc else "FAIL",
        "verdict_sealed_plus_g10_effect_floor": "PASS" if sealed_pass_full_with_effect else "FAIL",
        "same_direction_count": same_direction_count,
        "same_direction_all_8": same_dir_all_8,
        "all_invariants_ok": all_invariants_ok,
        "guard_failures": guard_failures,
        "per_seed_invariants": per_seed_invariants,
        "relative_reduction_pct": FixedPoint.from_raw(rel_red_raw).to_decimal_string(),
        "meets_40pct_floor": effect_ok,
        "permutation": perm,
        "per_seed_summary": per_seed_summary,
        "age_band_starvation_descriptive_only": {
            "label": "DESCRIPTIVE ONLY — NOT a pre-registered sealed criterion (adult_starvation_15plus_gating=false; age 1-14 is derived as all - under_1 - 15+).",
            "per_seed": age_band_descriptive,
            "pooled_rule": pooled_rule_bands,
            "pooled_ctrl_mean": {k: round(v, 4) for k, v in pooled_ctrl_bands.items()},
        },
    }
    _write_progress(state)

    print("\n=== SEALED 401-408 COMPLETE ===", flush=True)
    print(json.dumps({
        "verdict_design_doc": state["results"]["verdict_sealed_design_doc_criteria"],
        "verdict_with_40pct_floor": state["results"]["verdict_sealed_plus_g10_effect_floor"],
        "same_direction": f"{same_direction_count}/8",
        "relative_reduction_pct": state["results"]["relative_reduction_pct"],
        "p_value": perm["p_value_str"],
        "guard_failures": guard_failures,
        "all_invariants_ok": all_invariants_ok,
        "elapsed_seconds": state["elapsed_seconds"],
    }, indent=2), flush=True)


if __name__ == "__main__":
    main()

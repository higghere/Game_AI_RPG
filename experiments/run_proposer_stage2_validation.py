"""Stage 2 end-to-end validation runner (no LLM).

Steps:
  1. Print expected-vs-actual table for all 6 good + 21 bad proposals + worst-case N=12 ops.
  2. Test full G5 regression runner on oracle rule (with SKIP_SLOW_TESTS=1).
  3. Build & cache Year-30 snapshots for seeds 111-121 in parallel.
  4. Build & cache 30y control runs (Y31-60) for seeds 111-121 in parallel.
  5. Evaluate oracle rule(s) end-to-end (G1-G10) and null rules (false-accept count).
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, os.path.abspath("."))

from experiments.proposer_stage2_proposals import (
    bad_proposals,
    good_proposals,
    null_rules,
    oracle_alloparent_provision_rule,
    oracle_parent_provision_rule,
)
from genesis.grl.parser import GRLParser
from genesis.proposer.evaluator import (
    ensure_control_run,
    ensure_year30_snapshot,
    gate_g10_confirmation,
    gate_g9_screening,
    run_window_from_snapshot,
)
from genesis.proposer.params import load_proposer_params
from genesis.proposer.pipeline import evaluate_proposal


def _snap_worker(seed: int) -> Dict[str, Any]:
    p = load_proposer_params("v2", verify_hash=True)
    t0 = time.time()
    path = ensure_year30_snapshot(seed, p)
    return {"seed": seed, "path": str(path), "elapsed": round(time.time() - t0, 1)}


def _ctrl_worker(seed: int) -> Dict[str, Any]:
    p = load_proposer_params("v2", verify_hash=True)
    res = ensure_control_run(seed, p)
    return {
        "seed": seed,
        "births": res["births"],
        "nb_st": res["newborn_starvation"],
        "ad_st": res["adult_starvation_15plus"],
        "all_st": res["all_starvation"],
        "rate": res["newborn_starvation_per_100_births"],
        "pop": res["final_population"],
        "elapsed": res["elapsed_seconds"],
    }


def _eval_rule_worker(args: tuple) -> Dict[str, Any]:
    seed, rule_dict = args
    p = load_proposer_params("v2", verify_hash=True)
    rule = GRLParser().parse_rule(rule_dict)
    return run_window_from_snapshot(seed, p, candidate_rule=rule)


def run_stage2_unit_table(params: Dict[str, Any]) -> Dict[str, Any]:
    rows = []
    print("\n=== GOOD PROPOSALS (G1-G8) ===")
    for prop in good_proposals():
        res = evaluate_proposal(prop["rule_id"], prop, params, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD")
        g3 = next((g for g in res["gates"] if g["gate_id"] == "G3_STATIC_AND_MEASURED_OPS_N12"), None)
        ops = g3["details"]["measured_ops"] if g3 else None
        est = g3["details"]["static_estimate"] if g3 else None
        print(f"  {prop['rule_id']:36s} | expected=PASS | actual={res['verdict']:19s} | ops_N12={ops} (est={est})")
        rows.append({"id": prop["rule_id"], "expected": "PASSED_TO_STOP_GATE", "actual": res["verdict"], "ops_n12": ops, "static_est": est})

    print("\n=== BAD PROPOSALS (G1-G8) ===")
    for case in bad_proposals():
        res = evaluate_proposal(case["id"], case["input"], params, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD")
        ok = (
            res["verdict"] == "REJECTED"
            and res["failing_gate"] == case["expected_gate"]
            and res["failing_code"] == case["expected_code"]
        )
        print(
            f"  {case['id']:32s} | exp={case['expected_gate']}:{case['expected_code']} "
            f"| act={res['failing_gate']}:{res['failing_code']} | {'MATCH' if ok else 'MISMATCH'}"
        )
        rows.append({
            "id": case["id"],
            "expected": f"{case['expected_gate']}:{case['expected_code']}",
            "actual": f"{res['failing_gate']}:{res['failing_code']}",
            "match": ok,
        })
    return {"rows": rows}


def run_oracle_and_nulls(params: Dict[str, Any], max_workers: int = 11) -> Dict[str, Any]:
    all_seeds = params["evaluation"]["screening_seeds"] + params["evaluation"]["confirmation_seeds"]
    print(f"\n=== STEP 1: YEAR-30 SNAPSHOTS ({len(all_seeds)} seeds, parallel={max_workers}) ===", flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=max_workers) as ex:
        snap_results = list(ex.map(_snap_worker, all_seeds))
    print(f"Snapshots done in {time.time() - t0:.1f}s", flush=True)
    for sr in snap_results:
        print(f"  seed {sr['seed']}: {sr['path']} ({sr['elapsed']}s)", flush=True)

    print(f"\n=== STEP 2: 30Y CONTROL RUNS Y31-60 ({len(all_seeds)} seeds, parallel={max_workers}) ===", flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=max_workers) as ex:
        ctrl_results = list(ex.map(_ctrl_worker, all_seeds))
    print(f"Controls done in {time.time() - t0:.1f}s", flush=True)
    for cr in ctrl_results:
        print(
            f"  seed {cr['seed']}: B={cr['births']} NbSt={cr['nb_st']} AdSt={cr['ad_st']} AllSt={cr['all_st']} "
            f"Rate={cr['rate']}/100B Pop={cr['pop']} ({cr['elapsed']}s)",
            flush=True,
        )

    out: Dict[str, Any] = {"snapshots": snap_results, "controls": ctrl_results, "oracles": {}, "nulls": {}}

    # Evaluate Oracle rule(s) across all 11 seeds in parallel, then feed cached results into G1-G10
    for oracle_dict in (oracle_parent_provision_rule(), oracle_alloparent_provision_rule()):
        oid = oracle_dict["rule_id"]
        print(f"\n=== ORACLE: {oid} ({len(all_seeds)} seeds, parallel={max_workers}) ===", flush=True)
        t0 = time.time()
        with ProcessPoolExecutor(max_workers=max_workers) as ex:
            runs = list(ex.map(_eval_rule_worker, [(s, oracle_dict) for s in all_seeds]))
        by_seed = {r["seed"]: r for r in runs}
        print(f"  finished in {time.time() - t0:.1f}s", flush=True)
        res = evaluate_proposal(
            oid, oracle_dict, params,
            skip_g5_subprocess=True,
            run_fn=lambda s, p, r, m=by_seed: m[s],
            control_fn=ensure_control_run,
        )
        print(f"  VERDICT: {res['verdict']} (fail={res['failing_gate']}:{res['failing_code']})", flush=True)
        for g in res["gates"]:
            if g["gate_id"] in ("G3_STATIC_AND_MEASURED_OPS_N12", "G9_SCREENING_30Y_3SEEDS", "G10_PAIRED_CONFIRMATION_30Y_8SEEDS"):
                extra = ""
                if g["gate_id"] == "G3_STATIC_AND_MEASURED_OPS_N12":
                    extra = f" ops={g['details']['measured_ops']}"
                elif g["gate_id"] == "G10_PAIRED_CONFIRMATION_30Y_8SEEDS":
                    extra = f" rel_red={g['details']['relative_reduction_pct']}% p={g['details']['permutation']['p_value_str']} ({g['details']['permutation']['p_numerator']}/{g['details']['permutation']['p_denominator']}) guards={g['details']['guard_failures']}"
                elif g["gate_id"] == "G9_SCREENING_30Y_3SEEDS":
                    extra = f" improved={g['details'].get('improved_seeds')}/3"
                print(f"    {g['gate_id']}: {'PASS' if g['passed'] else 'FAIL'} ({g['reason_code']}){extra}", flush=True)
        out["oracles"][oid] = {"verdict": res["verdict"], "failing_gate": res["failing_gate"], "failing_code": res["failing_code"], "gates": res["gates"]}

    # Evaluate Null Rules through the full pipeline (false-accept check)
    print(f"\n=== NULL RULES FULL-PIPELINE FALSE-ACCEPT CHECK ===", flush=True)
    false_accepts = 0
    for nd in null_rules():
        nid = nd["rule_id"]
        pre = evaluate_proposal(nid, nd, params, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD")
        if pre["verdict"] == "REJECTED":
            print(f"  {nid:32s}: REJECTED at {pre['failing_gate']}:{pre['failing_code']}", flush=True)
            out["nulls"][nid] = {"verdict": "REJECTED", "failing_gate": pre["failing_gate"], "failing_code": pre["failing_code"]}
            continue
        # Only rules surviving G1-G8 need 30y screening/confirmation
        with ProcessPoolExecutor(max_workers=3) as ex:
            sruns = list(ex.map(_eval_rule_worker, [(s, nd) for s in params["evaluation"]["screening_seeds"]]))
        sby = {r["seed"]: r for r in sruns}
        full = evaluate_proposal(
            nid, nd, params,
            skip_g5_subprocess=True,
            run_fn=lambda s, p, r, m=sby: m[s] if s in m else run_window_from_snapshot(s, p, candidate_rule=r),
            control_fn=ensure_control_run,
        )
        if full["verdict"] == "ACCEPTED_CANDIDATE":
            false_accepts += 1
        print(f"  {nid:32s}: {full['verdict']} ({full['failing_gate']}:{full['failing_code']})", flush=True)
        out["nulls"][nid] = {"verdict": full["verdict"], "failing_gate": full["failing_gate"], "failing_code": full["failing_code"]}
    out["null_false_accepts"] = false_accepts
    print(f"NULL FALSE-ACCEPT COUNT: {false_accepts} / {len(null_rules())}", flush=True)

    out_path = Path("experiments/proposer_stage2_results.json")
    out_path.write_text(json.dumps(out, indent=2, sort_keys=True), encoding="utf-8")
    print(f"\nSaved Stage 2 results to {out_path}", flush=True)
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--table-only", action="store_true")
    ap.add_argument("--workers", type=int, default=11)
    args = ap.parse_args()
    params = load_proposer_params("v2", verify_hash=True)
    run_stage2_unit_table(params)
    if not args.table_only:
        run_oracle_and_nulls(params, max_workers=args.workers)

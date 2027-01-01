"""Run 8 neutral-but-effectful null rules through G9/G10 on cached Y30 controls.

Flattens all (rule, seed) jobs across one ProcessPoolExecutor for high CPU
utilization and writes incremental progress to experiments/proposer_null_noise_results.json.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.abspath("."))

from experiments.proposer_null_rules import effectful_null_rules
from genesis.grl.parser import GRLParser
from genesis.proposer.evaluator import (
    ensure_control_run,
    exact_paired_permutation_p,
    gate_g10_confirmation,
    gate_g9_screening,
    run_window_from_snapshot,
)
from genesis.proposer.params import load_proposer_params


def _worker(args: Tuple[str, int, Dict[str, Any]]) -> Tuple[str, int, Dict[str, Any]]:
    rid, seed, rule_dict = args
    p = load_proposer_params("v2", verify_hash=True)
    rule = GRLParser().parse_rule(rule_dict)
    res = run_window_from_snapshot(seed, p, candidate_rule=rule)
    return rid, seed, res


def _summarize_rule(rule_dict: Dict[str, Any], by_seed: Dict[int, Dict[str, Any]], params: Dict[str, Any]) -> Dict[str, Any]:
    s_seeds = [int(s) for s in params["evaluation"]["screening_seeds"]]
    c_seeds = [int(s) for s in params["evaluation"]["confirmation_seeds"]]
    ctrls = {s: ensure_control_run(s, params) for s in s_seeds + c_seeds}

    rule = GRLParser().parse_rule(rule_dict)
    g9 = gate_g9_screening(rule, params, run_fn=lambda s, p, r: by_seed[s], control_fn=lambda s, p: ctrls[s])
    g10 = gate_g10_confirmation(rule, params, run_fn=lambda s, p, r: by_seed[s], control_fn=lambda s, p: ctrls[s])

    c_nb_rates = [ctrls[s]["newborn_starvation_per_100_births_raw"] for s in c_seeds]
    r_nb_rates = [by_seed[s]["newborn_starvation_per_100_births_raw"] for s in c_seeds]
    nb_perm = exact_paired_permutation_p(c_nb_rates, r_nb_rates)
    nb_rel_change_pct = (sum(r_nb_rates) - sum(c_nb_rates)) / sum(c_nb_rates) * 100.0 if sum(c_nb_rates) else 0.0

    c_aa_rates = [(ctrls[s]["all_starvation"] * 100 * 1_000_000) // max(1, ctrls[s]["births"]) for s in c_seeds]
    r_aa_rates = [(by_seed[s]["all_starvation"] * 100 * 1_000_000) // max(1, by_seed[s]["births"]) for s in c_seeds]
    aa_perm = exact_paired_permutation_p(c_aa_rates, r_aa_rates)
    aa_rel_change_pct = (sum(r_aa_rates) - sum(c_aa_rates)) / sum(c_aa_rates) * 100.0 if sum(c_aa_rates) else 0.0

    c_sen = sum(ctrls[s]["senescence_deaths"] for s in c_seeds)
    r_sen = sum(by_seed[s]["senescence_deaths"] for s in c_seeds)
    sen_rel_change_pct = (r_sen - c_sen) / c_sen * 100.0 if c_sen else 0.0

    c_ad = sum(ctrls[s]["adult_starvation_15plus"] for s in c_seeds)
    r_ad = sum(by_seed[s]["adult_starvation_15plus"] for s in c_seeds)
    ad_rel_change_pct = (r_ad - c_ad) / c_ad * 100.0 if c_ad else 0.0

    sc_improved = g9.details.get("improved_seeds", 0)
    return {
        "rule_id": rule_dict["rule_id"],
        "g9_passed": g9.passed,
        "g9_reason": g9.reason_code,
        "g9_improved_seeds": sc_improved,
        "g10_passed_v2": g10.passed,
        "g10_reason_v2": g10.reason_code,
        "g10_guard_failures_v2": g10.details.get("guard_failures", []),
        "full_v2_accept": bool(g9.passed and g10.passed),
        "newborn_rel_change_pct": round(nb_rel_change_pct, 4),
        "newborn_p_one_sided": nb_perm["p_value_str"],
        "newborn_p_num": nb_perm["p_numerator"],
        "newborn_p_den": nb_perm["p_denominator"],
        "all_age_rel_change_pct": round(aa_rel_change_pct, 4),
        "all_age_p_one_sided": aa_perm["p_value_str"],
        "all_age_p_num": aa_perm["p_numerator"],
        "all_age_p_den": aa_perm["p_denominator"],
        "senescence_ctrl": c_sen,
        "senescence_rule": r_sen,
        "senescence_rel_change_pct": round(sen_rel_change_pct, 4),
        "adult_st_ctrl": c_ad,
        "adult_st_rule": r_ad,
        "adult_st_rel_change_pct": round(ad_rel_change_pct, 4),
        "births_ctrl": sum(ctrls[s]["births"] for s in c_seeds),
        "births_rule": sum(by_seed[s]["births"] for s in c_seeds),
        "per_seed": {str(s): by_seed[s] for s in sorted(by_seed)},
    }


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--count", type=int, default=8)
    args = ap.parse_args()

    params = load_proposer_params("v2", verify_hash=True)
    all_seeds = [int(s) for s in params["evaluation"]["screening_seeds"] + params["evaluation"]["confirmation_seeds"]]
    rules = effectful_null_rules()[: args.count]
    rule_map = {rd["rule_id"]: rd for rd in rules}
    out_path = Path("experiments/proposer_null_noise_results.json")

    data: Dict[str, Any] = {"rules": {}, "partial_runs": {}, "noise_summary": {}}
    if out_path.is_file():
        data = json.loads(out_path.read_text(encoding="utf-8"))
        data.setdefault("partial_runs", {})

    jobs: List[Tuple[str, int, Dict[str, Any]]] = []
    for rd in rules:
        rid = rd["rule_id"]
        if rid in data["rules"]:
            continue
        done_seeds = set(data["partial_runs"].get(rid, {}).keys())
        for s in all_seeds:
            if str(s) not in done_seeds:
                jobs.append((rid, s, rd))

    t_start = time.time()
    print(f"Launching {len(jobs)} null-rule runs across {args.workers} workers ({len(rules)} rules x {len(all_seeds)} seeds)", flush=True)
    if jobs:
        done_cnt = 0
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(_worker, j) for j in jobs]
            for fut in as_completed(futs):
                rid, seed, res = fut.result()
                done_cnt += 1
                data["partial_runs"].setdefault(rid, {})[str(seed)] = res
                if len(data["partial_runs"][rid]) == len(all_seeds):
                    by_seed = {int(k): v for k, v in data["partial_runs"][rid].items()}
                    summary = _summarize_rule(rule_map[rid], by_seed, params)
                    data["rules"][rid] = summary
                    print(
                        f"  [{done_cnt}/{len(jobs)}] RULE DONE {rid:28s} | G9={summary['g9_passed']} ({summary['g9_improved_seeds']}/3) "
                        f"| G10_v2={summary['g10_passed_v2']} ({summary['g10_reason_v2']}) "
                        f"| NbChg={summary['newborn_rel_change_pct']:+.2f}% (p={summary['newborn_p_one_sided']}) "
                        f"| AllChg={summary['all_age_rel_change_pct']:+.2f}% (p={summary['all_age_p_one_sided']}) "
                        f"| SenChg={summary['senescence_rel_change_pct']:+.2f}%",
                        flush=True,
                    )
                elif done_cnt % 11 == 0 or done_cnt == len(jobs):
                    print(f"  [{done_cnt}/{len(jobs)}] elapsed={time.time() - t_start:.1f}s", flush=True)
                out_path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")

    # Clean partial_runs once all rules finalized
    if len(data["rules"]) == len(rules):
        data.pop("partial_runs", None)

    rs = [data["rules"][rd["rule_id"]] for rd in rules if rd["rule_id"] in data["rules"]]
    nb_vals = [x["newborn_rel_change_pct"] for x in rs]
    aa_vals = [x["all_age_rel_change_pct"] for x in rs]
    sn_vals = [x["senescence_rel_change_pct"] for x in rs]
    ad_vals = [x["adult_st_rel_change_pct"] for x in rs]
    false_acc_v2 = sum(1 for x in rs if x["full_v2_accept"])

    data["noise_summary"] = {
        "n_rules": len(rs),
        "false_accept_count_v2": false_acc_v2,
        "newborn_rel_change_mean_pct": round(statistics.mean(nb_vals), 4),
        "newborn_rel_change_sd_pct": round(statistics.stdev(nb_vals), 4) if len(nb_vals) > 1 else 0.0,
        "all_age_rel_change_mean_pct": round(statistics.mean(aa_vals), 4),
        "all_age_rel_change_sd_pct": round(statistics.stdev(aa_vals), 4) if len(aa_vals) > 1 else 0.0,
        "senescence_rel_change_mean_pct": round(statistics.mean(sn_vals), 4),
        "senescence_rel_change_sd_pct": round(statistics.stdev(sn_vals), 4) if len(sn_vals) > 1 else 0.0,
        "adult_st_rel_change_mean_pct": round(statistics.mean(ad_vals), 4),
        "adult_st_rel_change_sd_pct": round(statistics.stdev(ad_vals), 4) if len(ad_vals) > 1 else 0.0,
        "total_elapsed_seconds": round(time.time() - t_start, 1),
    }
    out_path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    print("\n=== NULL NOISE SUMMARY ===", flush=True)
    print(json.dumps(data["noise_summary"], indent=2), flush=True)


if __name__ == "__main__":
    main()

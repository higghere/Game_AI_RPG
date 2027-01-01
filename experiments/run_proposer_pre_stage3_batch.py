"""Run 4 symmetric random-walk nulls + 4 remaining good proposals across 11 seeds.

Incremental persistence to experiments/proposer_pre_stage3_batch_results.json.
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.abspath("."))

from experiments.proposer_null_rules import symmetric_walk_null_rules
from experiments.proposer_stage2_proposals import good_proposals
from genesis.grl.parser import GRLParser
from genesis.proposer.evaluator import (
    ensure_control_run,
    exact_paired_permutation_p,
    gate_g9_screening,
    run_window_from_snapshot,
)
from genesis.proposer.params import load_proposer_params


def _worker(args: Tuple[str, int, Dict[str, Any]]) -> Tuple[str, int, Dict[str, Any]]:
    rid, seed, rule_dict = args
    p = load_proposer_params("v3", verify_hash=True)
    rule = GRLParser().parse_rule(rule_dict)
    res = run_window_from_snapshot(seed, p, candidate_rule=rule)
    return rid, seed, res


def _summarize(rule_dict: Dict[str, Any], by_seed: Dict[int, Dict[str, Any]], params: Dict[str, Any], group: str) -> Dict[str, Any]:
    s_seeds = [int(s) for s in params["evaluation"]["screening_seeds"]]
    c_seeds = [int(s) for s in params["evaluation"]["confirmation_seeds"]]
    ctrls = {s: ensure_control_run(s, params) for s in s_seeds + c_seeds}

    rule = GRLParser().parse_rule(rule_dict)
    g9 = gate_g9_screening(rule, params, run_fn=lambda s, p, r: by_seed[s], control_fn=lambda s, p: ctrls[s])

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

    c_b = sum(ctrls[s]["births"] for s in c_seeds)
    r_b = sum(by_seed[s]["births"] for s in c_seeds)
    c_mp = sum(ctrls[s]["mean_population_raw"] for s in c_seeds) / (len(c_seeds) * 1_000_000)
    r_mp = sum(by_seed[s]["mean_population_raw"] for s in c_seeds) / (len(c_seeds) * 1_000_000)
    c_mda = sum(ctrls[s]["mean_age_at_death_ticks_raw"] for s in c_seeds) / (len(c_seeds) * 365 * 1_000_000)
    r_mda = sum(by_seed[s]["mean_age_at_death_ticks_raw"] for s in c_seeds) / (len(c_seeds) * 365 * 1_000_000)

    return {
        "group": group,
        "rule_id": rule_dict["rule_id"],
        "g9_passed": g9.passed,
        "g9_reason": g9.reason_code,
        "g9_improved_seeds": g9.details.get("improved_seeds", 0),
        "newborn_rel_change_pct": round(nb_rel_change_pct, 4),
        "newborn_p_one_sided": nb_perm["p_value_str"],
        "newborn_p_num": nb_perm["p_numerator"],
        "newborn_p_den": nb_perm["p_denominator"],
        "all_age_rel_change_pct": round(aa_rel_change_pct, 4),
        "all_age_p_one_sided": aa_perm["p_value_str"],
        "senescence_ctrl": c_sen,
        "senescence_rule": r_sen,
        "senescence_rel_change_pct": round(sen_rel_change_pct, 4),
        "adult_st_ctrl": c_ad,
        "adult_st_rule": r_ad,
        "adult_st_rel_change_pct": round(ad_rel_change_pct, 4),
        "births_ctrl": c_b,
        "births_rule": r_b,
        "mean_pop_ctrl": round(c_mp, 2),
        "mean_pop_rule": round(r_mp, 2),
        "mda_ctrl_y": round(c_mda, 2),
        "mda_rule_y": round(r_mda, 2),
        "nb_st_ctrl": sum(ctrls[s]["newborn_starvation"] for s in c_seeds),
        "nb_st_rule": sum(by_seed[s]["newborn_starvation"] for s in c_seeds),
        "all_st_ctrl": sum(ctrls[s]["all_starvation"] for s in c_seeds),
        "all_st_rule": sum(by_seed[s]["all_starvation"] for s in c_seeds),
        "per_seed": {str(s): by_seed[s] for s in sorted(by_seed)},
    }


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()

    params = load_proposer_params("v3", verify_hash=True)
    all_seeds = [int(s) for s in params["evaluation"]["screening_seeds"] + params["evaluation"]["confirmation_seeds"]]

    walk_rules = [("sym_walk_null", r) for r in symmetric_walk_null_rules()]
    rem_good = [
        ("good_proposal", r)
        for r in good_proposals()
        if r["rule_id"] not in ("LLM_ORACLE_PARENT_PROVISION", "LLM_ORACLE_ADULT_PROVISION")
    ]
    all_rules = walk_rules + rem_good
    meta_map = {r["rule_id"]: (grp, r) for grp, r in all_rules}

    out_path = Path("experiments/proposer_pre_stage3_batch_results.json")
    data: Dict[str, Any] = {"rules": {}, "partial_runs": {}}
    if out_path.is_file():
        data = json.loads(out_path.read_text(encoding="utf-8"))
        data.setdefault("partial_runs", {})

    jobs: List[Tuple[str, int, Dict[str, Any]]] = []
    for grp, rd in all_rules:
        rid = rd["rule_id"]
        if rid in data["rules"]:
            continue
        done_seeds = set(data["partial_runs"].get(rid, {}).keys())
        for s in all_seeds:
            if str(s) not in done_seeds:
                jobs.append((rid, s, rd))

    t0 = time.time()
    print(f"Launching {len(jobs)} runs across {args.workers} workers ({len(all_rules)} rules x {len(all_seeds)} seeds)", flush=True)
    if jobs:
        done_cnt = 0
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(_worker, j) for j in jobs]
            for fut in as_completed(futs):
                rid, seed, res = fut.result()
                done_cnt += 1
                data["partial_runs"].setdefault(rid, {})[str(seed)] = res
                if len(data["partial_runs"][rid]) == len(all_seeds):
                    grp, rd = meta_map[rid]
                    by_seed = {int(k): v for k, v in data["partial_runs"][rid].items()}
                    s_obj = _summarize(rd, by_seed, params, grp)
                    data["rules"][rid] = s_obj
                    print(
                        f"  [{done_cnt}/{len(jobs)}] DONE ({grp}) {rid:32s} | G9={s_obj['g9_passed']} ({s_obj['g9_improved_seeds']}/3) "
                        f"| NbChg={s_obj['newborn_rel_change_pct']:+.2f}% (p={s_obj['newborn_p_one_sided']}) "
                        f"| AllChg={s_obj['all_age_rel_change_pct']:+.2f}% | SenChg={s_obj['senescence_rel_change_pct']:+.2f}% "
                        f"| Pop={s_obj['mean_pop_rule']:.1f}",
                        flush=True,
                    )
                elif done_cnt % 11 == 0 or done_cnt == len(jobs):
                    print(f"  [{done_cnt}/{len(jobs)}] elapsed={time.time() - t0:.1f}s", flush=True)
                out_path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")

    if len(data["rules"]) == len(all_rules):
        data.pop("partial_runs", None)
    data["total_elapsed_seconds"] = round(time.time() - t0, 1)
    out_path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
    print(f"BATCH COMPLETE in {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()

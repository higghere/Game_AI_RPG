"""Generate 4 decorrelated control replicates per seed (111-121) using 1% symmetric random-walk rules.

Each replicate uses a distinct rule_id (LLM_CTRL_DECORR_R1..R4), which gives each replicate
an independent derive_rule_stream() PRNG perturbation seed from the exact same Year-30 snapshot.

Steps:
  1. Verify all 4 rules pass G1-G8 (stop_after_gate='G8_DETERMINISM_AND_SAVE_RELOAD').
  2. Run 44 x 30-year simulations (seeds 111-121 x R1..R4) with incremental persistence under
     experiments/proposer_decorrelated_controls/ (saving full_state_hash, simulation_state_hash, journal_hash).
  3. Build per-seed 4-replicate means and verify hash distinctness and variance vs unmodified controls.
  4. Re-score the 9 non-advecting neutral nulls AND the 6 good proposals against the decorrelated means.
  5. Compute mean offset, SD, SD/sqrt(9), Poisson diff 2*SD, and sigma distance from the -40% effect floor.
"""

from __future__ import annotations

import json
import math
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.abspath("."))

from genesis.grl.parser import GRLParser
from genesis.proposer.evaluator import (
    _aggregate_control_replicates,
    exact_paired_permutation_p,
    make_decorrelated_control_rule,
    run_window_from_snapshot,
)
from genesis.proposer.params import load_proposer_params
from genesis.proposer.pipeline import evaluate_proposal


def _run_decorr_worker(args: Tuple[int, int]) -> Tuple[int, int, Dict[str, Any]]:
    seed, rep_idx = args
    params = load_proposer_params("v5", verify_hash=True)
    rule_dict = make_decorrelated_control_rule(rep_idx)
    rule = GRLParser().parse_rule(rule_dict)
    res = run_window_from_snapshot(seed, params, candidate_rule=rule)
    res["replicate_index"] = rep_idx
    res["perturbation_rule_id"] = rule.rule_id
    res["all_starvation_per_100_births_raw"] = (int(res["all_starvation"]) * 100 * 1_000_000) // max(1, int(res["births"]))
    return seed, rep_idx, res


def _extract_saved_proposals() -> Tuple[Dict[str, Dict[int, Dict[str, Any]]], Dict[str, Dict[int, Dict[str, Any]]]]:
    """Load already-saved 11-seed per_seed records for all 9 nulls and all 6 good proposals."""
    ns = json.loads(Path("experiments/proposer_null_noise_results.json").read_text(encoding="utf-8"))
    ps3 = json.loads(Path("experiments/proposer_pre_stage3_batch_results.json").read_text(encoding="utf-8"))
    s2 = json.loads(Path("experiments/proposer_stage2_results.json").read_text(encoding="utf-8"))

    five_null_ids = [
        "LLM_NULL_ADULT_E_SWAP_2",
        "LLM_NULL_ADULT_E_SWAP_5",
        "LLM_NULL_ADULT_H_SWAP_2",
        "LLM_NULL_ADULT_H_SWAP_5",
        "LLM_NULL_ADULT_FATIGUE_01",
    ]
    four_walk_null_ids = [
        "LLM_NULL_SYM_WALK_X_5PCT",
        "LLM_NULL_SYM_WALK_Y_5PCT",
        "LLM_NULL_SYM_WALK_XY_5PCT",
        "LLM_NULL_SYM_WALK_DIAG_5PCT",
    ]
    null_by_seed: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for rid in five_null_ids:
        null_by_seed[rid] = {int(k): v for k, v in ns["rules"][rid]["per_seed"].items()}
    for rid in four_walk_null_ids:
        null_by_seed[rid] = {int(k): v for k, v in ps3["rules"][rid]["per_seed"].items()}

    good_by_seed: Dict[str, Dict[int, Dict[str, Any]]] = {}
    for oracle_id in ("LLM_ORACLE_PARENT_PROVISION", "LLM_ORACLE_ADULT_PROVISION"):
        o = s2["oracles"][oracle_id]
        merged: Dict[int, Dict[str, Any]] = {}
        for g in o["gates"]:
            if g["gate_id"] in ("G9_SCREENING_30Y_3SEEDS", "G10_PAIRED_CONFIRMATION_30Y_8SEEDS"):
                for item in g["details"]["rule"]:
                    merged[int(item["seed"])] = item
        good_by_seed[oracle_id] = merged
    for rid in (
        "LLM_GOOD_INFANT_PLANT_FEED",
        "LLM_GOOD_PARENT_HUNGER_SHARE",
        "LLM_GOOD_BOUNDARY_PRIO30_DISP2",
        "LLM_GOOD_BOUNDARY_PRIO79_LOOP4",
    ):
        good_by_seed[rid] = {int(k): v for k, v in ps3["rules"][rid]["per_seed"].items()}

    return null_by_seed, good_by_seed


def _score_against_means(
    rid: str,
    ps: Dict[int, Dict[str, Any]],
    means: Dict[int, Dict[str, Any]],
    s_seeds: List[int],
    c_seeds: List[int],
) -> Dict[str, Any]:
    g9_imp = sum(
        1 for s in s_seeds
        if ps[s]["newborn_starvation_per_100_births_raw"] < means[s]["newborn_starvation_per_100_births_raw"]
    )
    c_nb = [means[s]["newborn_starvation_per_100_births_raw"] for s in c_seeds]
    r_nb = [ps[s]["newborn_starvation_per_100_births_raw"] for s in c_seeds]
    nb_p = exact_paired_permutation_p(c_nb, r_nb)
    nb_chg = (sum(r_nb) - sum(c_nb)) / sum(c_nb) * 100.0

    c_aa = [means[s]["all_starvation_per_100_births_raw"] for s in c_seeds]
    r_aa = [(ps[s]["all_starvation"] * 100 * 1_000_000) // max(1, ps[s]["births"]) for s in c_seeds]
    aa_p = exact_paired_permutation_p(c_aa, r_aa)
    aa_chg = (sum(r_aa) - sum(c_aa)) / sum(c_aa) * 100.0

    c_sn = sum(means[s]["senescence_deaths"] for s in c_seeds)
    r_sn = sum(ps[s]["senescence_deaths"] for s in c_seeds)
    sn_chg = (r_sn - c_sn) / c_sn * 100.0

    c_ad = sum(means[s]["adult_starvation_15plus"] for s in c_seeds)
    r_ad = sum(ps[s]["adult_starvation_15plus"] for s in c_seeds)
    ad_chg = (r_ad - c_ad) / c_ad * 100.0

    c_b = sum(means[s]["births"] for s in c_seeds)
    r_b = sum(ps[s]["births"] for s in c_seeds)
    b_chg = (r_b - c_b) / c_b * 100.0

    c_mp = sum(means[s]["mean_population_raw"] for s in c_seeds) / (len(c_seeds) * 1_000_000)
    r_mp = sum(ps[s]["mean_population_raw"] for s in c_seeds) / (len(c_seeds) * 1_000_000)
    mp_chg = (r_mp - c_mp) / c_mp * 100.0

    c_mda = sum(means[s]["mean_age_at_death_ticks_raw"] for s in c_seeds) / (len(c_seeds) * 365 * 1_000_000)
    r_mda = sum(ps[s]["mean_age_at_death_ticks_raw"] for s in c_seeds) / (len(c_seeds) * 365 * 1_000_000)
    mda_chg = (r_mda - c_mda) / c_mda * 100.0

    pop_oos = any(ps[s]["final_population"] < 100 or ps[s]["final_population"] > 300 for s in c_seeds)
    g9_ok = g9_imp >= 2
    return {
        "rule_id": rid,
        "g9_improved_seeds": g9_imp,
        "g9_passed": g9_ok,
        "nb_rel_change_pct": round(nb_chg, 4),
        "nb_p_one_sided": nb_p["p_value_str"],
        "nb_p_num": nb_p["p_numerator"],
        "nb_p_den": nb_p["p_denominator"],
        "nb_p_pass_0_01": nb_p["pass_alpha_0_01"],
        "all_rel_change_pct": round(aa_chg, 4),
        "all_p_one_sided": aa_p["p_value_str"],
        "sen_rel_change_pct": round(sn_chg, 4),
        "ad_rel_change_pct": round(ad_chg, 4),
        "births_ctrl": round(c_b, 2),
        "births_rule": r_b,
        "births_rel_change_pct": round(b_chg, 4),
        "mean_pop_ctrl": round(c_mp, 2),
        "mean_pop_rule": round(r_mp, 2),
        "mean_pop_rel_change_pct": round(mp_chg, 4),
        "mda_ctrl_y": round(c_mda, 2),
        "mda_rule_y": round(r_mda, 2),
        "mda_rel_change_pct": round(mda_chg, 4),
        "pop_out_of_range": pop_oos,
        "nb_st_ctrl": round(sum(means[s]["newborn_starvation"] for s in c_seeds), 2),
        "nb_st_rule": sum(ps[s]["newborn_starvation"] for s in c_seeds),
        "all_st_ctrl": round(sum(means[s]["all_starvation"] for s in c_seeds), 2),
        "all_st_rule": sum(ps[s]["all_starvation"] for s in c_seeds),
        "sen_ctrl": round(c_sn, 2),
        "sen_rule": r_sn,
        "ad_st_ctrl": round(c_ad, 2),
        "ad_st_rule": r_ad,
    }


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()

    params = load_proposer_params("v5", verify_hash=True)
    # 1. Verify all 4 decorrelation rules pass G1-G8
    print("=== STEP 1: VERIFY 4 DECORRELATION RULES PASS G1-G8 ===", flush=True)
    g1_g8_reports = {}
    for rep_idx in (1, 2, 3, 4):
        rd = make_decorrelated_control_rule(rep_idx)
        res = evaluate_proposal(rd["rule_id"], rd, params, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD")
        g3 = next((g for g in res["gates"] if g["gate_id"] == "G3_STATIC_AND_MEASURED_OPS_N12"), None)
        g6 = next((g for g in res["gates"] if g["gate_id"] == "G6_NON_VACUITY_FIXTURE"), None)
        g8 = next((g for g in res["gates"] if g["gate_id"] == "G8_DETERMINISM_AND_SAVE_RELOAD"), None)
        ops = g3["details"]["measured_ops"] if g3 else None
        print(
            f"  {rd['rule_id']}: verdict={res['verdict']} failing={res['failing_gate']}:{res['failing_code']} "
            f"ops_n12={ops} g6={g6['passed'] if g6 else None} g8={g8['passed'] if g8 else None}",
            flush=True,
        )
        g1_g8_reports[rd["rule_id"]] = {
            "verdict": res["verdict"],
            "failing_gate": res["failing_gate"],
            "failing_code": res["failing_code"],
            "measured_ops_n12": ops,
        }
        if res["verdict"] != "PASSED_TO_STOP_GATE":
            raise RuntimeError(f"Decorrelation rule {rd['rule_id']} failed G1-G8: {res['failing_gate']}:{res['failing_code']}")

    if args.verify_only:
        return

    all_seeds = [int(s) for s in params["evaluation"]["screening_seeds"] + params["evaluation"]["confirmation_seeds"]]
    s_seeds = [int(s) for s in params["evaluation"]["screening_seeds"]]
    c_seeds = [int(s) for s in params["evaluation"]["confirmation_seeds"]]

    out_dir = Path("experiments/proposer_decorrelated_controls")
    out_dir.mkdir(parents=True, exist_ok=True)

    jobs: List[Tuple[int, int]] = []
    replicates: Dict[int, Dict[int, Dict[str, Any]]] = {}
    for s in all_seeds:
        replicates[s] = {}
        for r_idx in (1, 2, 3, 4):
            rp = out_dir / f"decorr_ctrl_seed_{s}_r{r_idx}.json"
            if rp.is_file():
                replicates[s][r_idx] = json.loads(rp.read_text(encoding="utf-8"))
            else:
                jobs.append((s, r_idx))

    t0 = time.time()
    print(f"\n=== STEP 2: RUNNING {len(jobs)} DECORRELATED CONTROL RUNS ({args.workers} workers) ===", flush=True)
    if jobs:
        done = 0
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(_run_decorr_worker, j) for j in jobs]
            for fut in as_completed(futs):
                seed, r_idx, res = fut.result()
                done += 1
                replicates[seed][r_idx] = res
                (out_dir / f"decorr_ctrl_seed_{seed}_r{r_idx}.json").write_text(
                    json.dumps(res, indent=2, sort_keys=True) + "\n", encoding="utf-8"
                )
                if done % 4 == 0 or done == len(jobs):
                    print(
                        f"  [{done}/{len(jobs)}] seed={seed} r={r_idx} "
                        f"births={res['births']} nb={res['newborn_starvation']} all={res['all_starvation']} "
                        f"sen={res['senescence_deaths']} hash={res['full_state_hash'][:10]} "
                        f"elapsed={time.time() - t0:.1f}s",
                        flush=True,
                    )

    # 3. Build per-seed means and verify distinct hashes
    means: Dict[int, Dict[str, Any]] = {}
    orig = {s: json.loads(Path(f"experiments/proposer_controls/ctrl_v4_2_1_seed_{s}_30y.json").read_text(encoding="utf-8")) for s in all_seeds}
    all_distinct = True
    print("\n=== STEP 3: PER-SEED HASH DISTINCTNESS & COUNTS (DECORRELATED R1..R4 vs ORIG C) ===", flush=True)
    for s in all_seeds:
        rs = [replicates[s][i] for i in (1, 2, 3, 4)]
        mean_obj = _aggregate_control_replicates(s, rs, "decorrelated_sym_walk_mean")
        means[s] = mean_obj
        (out_dir / f"decorr_ctrl_mean_seed_{s}.json").write_text(
            json.dumps(mean_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        n_df = mean_obj["n_distinct_full_state_hashes"]
        n_ds = mean_obj["n_distinct_simulation_state_hashes"]
        orig_diff = all(r["simulation_state_hash"] != orig[s]["simulation_state_hash"] for r in rs)
        if n_df != 4 or n_ds != 4 or not orig_diff:
            all_distinct = False
        print(
            f"  seed {s}: distinct_full={n_df}/4 distinct_sim={n_ds}/4 all_diff_from_C={orig_diff} | "
            f"C(B={orig[s]['births']},Nb={orig[s]['newborn_starvation']},All={orig[s]['all_starvation']},Sen={orig[s]['senescence_deaths']}) | "
            f"Mean(B={mean_obj['births']:.2f},Nb={mean_obj['newborn_starvation']:.2f},All={mean_obj['all_starvation']:.2f},Sen={mean_obj['senescence_deaths']:.2f})",
            flush=True,
        )

    orig_nb = sum(orig[s]["newborn_starvation_per_100_births_raw"] for s in c_seeds)
    dec_nb = sum(means[s]["newborn_starvation_per_100_births_raw"] for s in c_seeds)
    orig_aa = sum((orig[s]["all_starvation"] * 100 * 1_000_000) // max(1, orig[s]["births"]) for s in c_seeds)
    dec_aa = sum(means[s]["all_starvation_per_100_births_raw"] for s in c_seeds)
    orig_sen = sum(orig[s]["senescence_deaths"] for s in c_seeds)
    dec_sen = sum(means[s]["senescence_deaths"] for s in c_seeds)
    dec_nb_sum = sum(means[s]["newborn_starvation"] for s in c_seeds)
    dec_all_sum = sum(means[s]["all_starvation"] for s in c_seeds)

    print("\n=== DECORRELATED MEAN vs ORIGINAL UNMODIFIED CONTROL (114-121) ===", flush=True)
    print(f"  NbSt/100B sum:  orig={orig_nb/1e6:.2f} -> dec_mean={dec_nb/1e6:.2f} ({(dec_nb-orig_nb)/orig_nb*100:+.2f}%)", flush=True)
    print(f"  AllSt/100B sum: orig={orig_aa/1e6:.2f} -> dec_mean={dec_aa/1e6:.2f} ({(dec_aa-orig_aa)/orig_aa*100:+.2f}%)", flush=True)
    print(f"  Senescence sum: orig={orig_sen:.2f} -> dec_mean={dec_sen:.2f} ({(dec_sen-orig_sen)/orig_sen*100:+.2f}%)", flush=True)
    print(f"  Counts sum:     NbSt={dec_nb_sum:.2f}, AllSt={dec_all_sum:.2f}, Sen={dec_sen:.2f}", flush=True)

    # 4. Re-score 9 non-advecting nulls and 6 good proposals
    null_by_seed, good_by_seed = _extract_saved_proposals()

    print("\n=== STEP 4A: 9 NON-ADVECTING NULLS VS DECORRELATED 4-REP CONTROL MEAN ===", flush=True)
    null_scores: Dict[str, Any] = {}
    nb_chgs, aa_chgs, sn_chgs, ad_chgs = [], [], [], []
    for rid, ps in null_by_seed.items():
        sc = _score_against_means(rid, ps, means, s_seeds, c_seeds)
        null_scores[rid] = sc
        nb_chgs.append(sc["nb_rel_change_pct"])
        aa_chgs.append(sc["all_rel_change_pct"])
        sn_chgs.append(sc["sen_rel_change_pct"])
        ad_chgs.append(sc["ad_rel_change_pct"])
        print(
            f"  {rid:30s} | G9={sc['g9_improved_seeds']}/3 | Nb={sc['nb_rel_change_pct']:+6.2f}% (p={sc['nb_p_one_sided']}) "
            f"| All={sc['all_rel_change_pct']:+6.2f}% (p={sc['all_p_one_sided']}) | Sen={sc['sen_rel_change_pct']:+6.2f}% | Ad={sc['ad_rel_change_pct']:+6.2f}%",
            flush=True,
        )

    nb_mean, nb_sd = statistics.mean(nb_chgs), statistics.stdev(nb_chgs)
    aa_mean, aa_sd = statistics.mean(aa_chgs), statistics.stdev(aa_chgs)
    sn_mean, sn_sd = statistics.mean(sn_chgs), statistics.stdev(sn_chgs)
    ad_mean, ad_sd = statistics.mean(ad_chgs), statistics.stdev(ad_chgs)
    nb_se, aa_se, sn_se = nb_sd / 3.0, aa_sd / 3.0, sn_sd / 3.0

    # Poisson 2-sample diff 2*sd using decorrelated control sums
    # Var(rule/ctrl - 1) ≈ 1/N_rule + 1/(4*N_ctrl) when control is mean of 4 independent replicates!
    # Also compute conservative 2/N_ctrl (unreplicated) for full transparency.
    p2sd_aa_unrep = 2.0 * math.sqrt(2.0 / dec_all_sum) * 100.0
    p2sd_aa_4rep = 2.0 * math.sqrt(1.25 / dec_all_sum) * 100.0
    p2sd_sn_unrep = 2.0 * math.sqrt(2.0 / dec_sen) * 100.0
    p2sd_sn_4rep = 2.0 * math.sqrt(1.25 / dec_sen) * 100.0
    p2sd_nb_unrep = 2.0 * math.sqrt(2.0 / dec_nb_sum) * 100.0
    p2sd_nb_4rep = 2.0 * math.sqrt(1.25 / dec_nb_sum) * 100.0

    # Decision rule from user: if |mean_offset| <= sd/sqrt(9) (= sd/3), drop offset term; else keep |mean_offset| + 2*sd
    aa_offset_persists = abs(aa_mean) > aa_se
    sn_offset_persists = abs(sn_mean) > sn_se
    nb_offset_persists = abs(nb_mean) > nb_se

    aa_emp_tol = (abs(aa_mean) + 2.0 * aa_sd) if aa_offset_persists else (2.0 * aa_sd)
    sn_emp_tol = (abs(sn_mean) + 2.0 * sn_sd) if sn_offset_persists else (2.0 * sn_sd)

    chosen_aa_tol = max(aa_emp_tol, p2sd_aa_4rep)
    chosen_sn_tol = max(sn_emp_tol, p2sd_sn_4rep)

    # Distance from -40% effect floor in sigma units
    sigma_dist_from_mean = (-40.0 - nb_mean) / nb_sd  # negative means floor is below mean
    abs_sigma_from_mean = abs(-40.0 - nb_mean) / nb_sd
    abs_sigma_from_zero = 40.0 / nb_sd

    print("\n=== NULL OFFSET & TOLERANCE DIAGNOSTICS ===", flush=True)
    print(f"  NbSt/100B: mean={nb_mean:+.4f}% sd={nb_sd:.4f}% se(sd/3)={nb_se:.4f}% persists={nb_offset_persists}", flush=True)
    print(f"  AllSt/100B: mean={aa_mean:+.4f}% sd={aa_sd:.4f}% se(sd/3)={aa_se:.4f}% persists={aa_offset_persists} emp_tol={aa_emp_tol:.4f}% poisson_4rep_2sd={p2sd_aa_4rep:.4f}% poisson_unrep_2sd={p2sd_aa_unrep:.4f}% -> CHOSEN={chosen_aa_tol:.4f}%", flush=True)
    print(f"  Senescence: mean={sn_mean:+.4f}% sd={sn_sd:.4f}% se(sd/3)={sn_se:.4f}% persists={sn_offset_persists} emp_tol={sn_emp_tol:.4f}% poisson_4rep_2sd={p2sd_sn_4rep:.4f}% poisson_unrep_2sd={p2sd_sn_unrep:.4f}% -> CHOSEN={chosen_sn_tol:.4f}%", flush=True)
    print(f"  AdSt (diag): mean={ad_mean:+.4f}% sd={ad_sd:.4f}%", flush=True)
    print(f"  Distance to -40% floor: ({-40.0:+.1f}% - {nb_mean:+.2f}%) / {nb_sd:.2f}% = {sigma_dist_from_mean:.2f} sigma ({abs_sigma_from_mean:.2f} sd below mean; {abs_sigma_from_zero:.2f} sd from 0%)", flush=True)

    # Evaluate false accepts under proposed v6 tolerances
    null_fa = 0
    for rid, sc in null_scores.items():
        pass_eff = sc["nb_rel_change_pct"] <= -40.0
        pass_sig = sc["nb_p_pass_0_01"]
        pass_aa = sc["all_rel_change_pct"] <= chosen_aa_tol
        pass_sn = sc["sen_rel_change_pct"] >= -chosen_sn_tol
        pass_mda = sc["mda_rel_change_pct"] >= -10.0
        pass_b = sc["births_rel_change_pct"] >= -10.0
        pass_mp = sc["mean_pop_rel_change_pct"] >= -10.0
        if sc["g9_passed"] and pass_eff and pass_sig and pass_aa and pass_sn and pass_mda and pass_b and pass_mp and not sc["pop_out_of_range"]:
            null_fa += 1

    print(f"  Null false accepts under v6: {null_fa}/9", flush=True)

    print("\n=== STEP 4B: 6 GOOD PROPOSALS VS DECORRELATED 4-REP CONTROL MEAN ===", flush=True)
    good_scores: Dict[str, Any] = {}
    for rid, ps in good_by_seed.items():
        sc = _score_against_means(rid, ps, means, s_seeds, c_seeds)
        g_fails = []
        if sc["pop_out_of_range"]:
            g_fails.append("POP_OUT_OF_RANGE")
        if sc["mean_pop_rel_change_pct"] < -10.0:
            g_fails.append("POP_DROPPED_OVER_10PCT")
        if sc["births_rel_change_pct"] < -10.0:
            g_fails.append("BIRTHS_DROPPED_OVER_10PCT")
        if sc["mda_rel_change_pct"] < -10.0:
            g_fails.append("MEAN_DEATH_AGE_DROPPED_OVER_10PCT")
        if sc["all_rel_change_pct"] > chosen_aa_tol:
            g_fails.append("ALL_AGE_STARVATION_EXCEEDED_NET_GUARD")
        if sc["sen_rel_change_pct"] < -chosen_sn_tol:
            g_fails.append("SENESCENCE_DEATHS_REDUCED_BEYOND_NOISE")

        if not sc["g9_passed"]:
            verdict = "REJECTED (G9)"
        elif g_fails:
            verdict = f"REJECTED (GUARD:{','.join(g_fails)})"
        elif sc["nb_rel_change_pct"] > -40.0:
            verdict = "REJECTED (EFFECT_TOO_SMALL)"
        elif not sc["nb_p_pass_0_01"]:
            verdict = "REJECTED (NOT_SIGNIFICANT)"
        else:
            verdict = "ACCEPTED_CANDIDATE"
        sc["guard_failures_v6"] = g_fails
        sc["verdict_v6"] = verdict
        good_scores[rid] = sc
        print(
            f"  {rid:32s} | G9={sc['g9_improved_seeds']}/3 | Nb={sc['nb_rel_change_pct']:+7.2f}% (p={sc['nb_p_one_sided']}) "
            f"| All={sc['all_rel_change_pct']:+8.2f}% | Sen={sc['sen_rel_change_pct']:+6.2f}% | Pop={sc['mean_pop_rule']:6.2f} | {verdict}",
            flush=True,
        )

    summary = {
        "g1_g8_verification": g1_g8_reports,
        "all_seeds_4_distinct_hashes_and_diff_from_C": all_distinct,
        "control_comparison_114_121": {
            "orig_nb_sum": round(orig_nb / 1e6, 4),
            "dec_nb_sum": round(dec_nb / 1e6, 4),
            "nb_shift_pct": round((dec_nb - orig_nb) / orig_nb * 100.0, 4),
            "orig_aa_sum": round(orig_aa / 1e6, 4),
            "dec_aa_sum": round(dec_aa / 1e6, 4),
            "aa_shift_pct": round((dec_aa - orig_aa) / orig_aa * 100.0, 4),
            "orig_sen_sum": orig_sen,
            "dec_sen_sum": dec_sen,
            "sen_shift_pct": round((dec_sen - orig_sen) / orig_sen * 100.0, 4),
            "dec_newborn_starvation_sum": dec_nb_sum,
            "dec_all_starvation_sum": dec_all_sum,
        },
        "nulls_vs_decorrelated_mean": {
            "n_rules": 9,
            "false_accepts": null_fa,
            "nb_mean_pct": round(nb_mean, 4),
            "nb_sd_pct": round(nb_sd, 4),
            "nb_se_pct": round(nb_se, 4),
            "nb_offset_persists": nb_offset_persists,
            "all_mean_pct": round(aa_mean, 4),
            "all_sd_pct": round(aa_sd, 4),
            "all_se_pct": round(aa_se, 4),
            "all_offset_persists": aa_offset_persists,
            "all_emp_tol_pct": round(aa_emp_tol, 4),
            "all_poisson_4rep_2sd_pct": round(p2sd_aa_4rep, 4),
            "all_poisson_unrep_2sd_pct": round(p2sd_aa_unrep, 4),
            "chosen_all_max_increase_pct": f"{chosen_aa_tol:.6f}",
            "sen_mean_pct": round(sn_mean, 4),
            "sen_sd_pct": round(sn_sd, 4),
            "sen_se_pct": round(sn_se, 4),
            "sen_offset_persists": sn_offset_persists,
            "sen_emp_tol_pct": round(sn_emp_tol, 4),
            "sen_poisson_4rep_2sd_pct": round(p2sd_sn_4rep, 4),
            "sen_poisson_unrep_2sd_pct": round(p2sd_sn_unrep, 4),
            "chosen_sen_max_drop_pct": f"{chosen_sn_tol:.6f}",
            "nb_poisson_4rep_2sd_pct": round(p2sd_nb_4rep, 4),
            "nb_poisson_unrep_2sd_pct": round(p2sd_nb_unrep, 4),
            "ad_mean_pct": round(ad_mean, 4),
            "ad_sd_pct": round(ad_sd, 4),
            "floor_minus_40_sigma_from_mean": round(sigma_dist_from_mean, 4),
            "floor_minus_40_abs_sigma_from_mean": round(abs_sigma_from_mean, 4),
            "floor_minus_40_abs_sigma_from_zero": round(abs_sigma_from_zero, 4),
        },
        "per_null_rule": null_scores,
        "per_good_proposal": good_scores,
        "total_elapsed_seconds": round(time.time() - t0, 1),
    }
    Path("experiments/proposer_decorrelated_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print("\nSaved experiments/proposer_decorrelated_summary.json", flush=True)


if __name__ == "__main__":
    main()

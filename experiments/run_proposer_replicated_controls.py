"""Generate 4 replicate controls per seed using 1, 2, 3, and 4 spatial no-op rules.

Saves individual replicates and per-seed replicate means under
experiments/proposer_replicated_controls/ (incremental persistence).
Also re-scores the 9 non-advecting neutral null rules against the replicated
control means and reports mean offset, SD, and exact p-values.
"""

from __future__ import annotations

import copy
import json
import math
import os
import statistics
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.abspath("."))

from genesis.core.arithmetic import FixedPoint
from genesis.grl.parser import GRLParser
from genesis.persistence.snapshot import SnapshotManager
from genesis.proposer.evaluator import (
    ensure_year30_snapshot,
    exact_paired_permutation_p,
    run_window_from_snapshot,
)
from genesis.proposer.params import load_proposer_params


def _make_noop_spatial_rules(k: int) -> List[Dict[str, Any]]:
    return [
        {
            "rule_id": f"LLM_CTRL_NOOP_SP_{i}",
            "name": f"Control Replicate Spatial No-Op {i}",
            "version": "1.0.0",
            "priority": 50,
            "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 1},
            "preconditions": [{"op": "LITERAL", "type": "BOOLEAN", "value": False}],
            "effects": [],
        }
        for i in range(1, k + 1)
    ]


def _run_replicate_worker(args: Tuple[int, int]) -> Tuple[int, int, Dict[str, Any]]:
    seed, k_noops = args
    params = load_proposer_params("v4", verify_hash=True)
    eval_years = int(params["evaluation"]["eval_years"])
    ticks_to_run = eval_years * 365
    snap_path = ensure_year30_snapshot(seed, params)
    repl_fp = FixedPoint.from_decimal_string(str(params["base_world"]["plant_replenishment_per_tick"]))
    cap_fp = FixedPoint.from_int(25)
    min_x, min_y, max_x, max_y = (int(v) for v in params["base_world"]["world_extent"])

    with tempfile.TemporaryDirectory() as jdir:
        mgr = SnapshotManager(str(snap_path.parent))
        world = mgr.load_snapshot(str(snap_path), journal_dir=jdir)
        parser = GRLParser()
        for rd in _make_noop_spatial_rules(k_noops):
            world.rule_registry.register_rule(parser.parse_rule(rd), world=world)

        plants = [e for e in world.entities.all_entities() if e.is_active and e.entity_type == "autotroph"]
        living_agents: Dict[int, int] = {
            e.id: int(e.get_property("age_ticks") or 0)
            for e in world.entities.all_entities()
            if e.is_active and e.entity_type == "agent" and e.get_property("is_alive") == 1
        }

        births = 0
        newborn_st = 0
        adult_st = 0
        all_st = 0
        sen_d = 0
        de_d = 0
        oth_d = 0
        death_ages: List[int] = []
        pop_samples: List[int] = []
        t0 = time.time()

        for step in range(1, ticks_to_run + 1):
            for p in plants:
                if p.is_active:
                    bm = p.get_property("biomass")
                    if bm < cap_fp:
                        nbm = bm + repl_fp
                        p.set_property("biomass", cap_fp if nbm > cap_fp else nbm)

            prev_ages: Dict[int, int] = {}
            pre_stats: Dict[int, Tuple[int, int, int, int]] = {}
            for eid in living_agents:
                ent = world.entities.get_entity(eid)
                if ent and ent.is_active and ent.get_property("is_alive") == 1:
                    prev_ages[eid] = int(ent.get_property("age_ticks") or 0)
                    hp = ent.get_property("hunger")
                    tp = ent.get_property("thirst")
                    ep = ent.get_property("energy")
                    mp = ent.get_property("metabolic_rate")
                    pre_stats[eid] = (
                        hp.raw_value if isinstance(hp, FixedPoint) else int(hp or 0) * 1_000_000,
                        tp.raw_value if isinstance(tp, FixedPoint) else int(tp or 0) * 1_000_000,
                        ep.raw_value if isinstance(ep, FixedPoint) else int(ep or 0) * 1_000_000,
                        mp.raw_value if isinstance(mp, FixedPoint) else 1_000_000,
                    )

            prev_seg = len(world.event_journal._committed_segments)
            prev_rec = len(world.event_journal._records)
            world.advance_tick()
            tick = world.clock.current_tick

            if len(world.event_journal._committed_segments) > prev_seg:
                last_seg = world.event_journal._committed_segments[-1]
                new_evs = [r for r in world.event_journal.read_segment_records(last_seg) if r.tick == tick] + list(world.event_journal._records)
            else:
                new_evs = world.event_journal._records[prev_rec:]
            destroy_prio = {
                int(ev.payload["entity_id"]): ev.priority
                for ev in new_evs
                if ev.event_type == "entity_destroyed" and ev.payload.get("entity_type") == "agent"
            }

            cur_living: Dict[int, int] = {}
            for e in world.entities.get_entities_by_type("agent"):
                if e.is_active and e.get_property("is_alive") == 1:
                    age = int(e.get_property("age_ticks") or 0)
                    cur_living[e.id] = age
                    if e.id not in living_agents:
                        births += 1

            for eid, prev_age in living_agents.items():
                if eid not in cur_living:
                    age_d = prev_ages.get(eid, prev_age)
                    death_ages.append(age_d)
                    prio = destroy_prio.get(eid, -1)
                    if prio == 86 and eid in pre_stats:
                        hr, tr, er, mr = pre_stats[eid]
                        if (tr + 1_000_000) >= 100_000_000 and not (hr + mr >= 100_000_000 or max(0, er - mr) <= 0):
                            de_d += 1
                        elif hr + mr >= 100_000_000 or max(0, er - mr) <= 0:
                            all_st += 1
                            if age_d < 365:
                                newborn_st += 1
                            elif age_d >= 5475:
                                adult_st += 1
                        else:
                            oth_d += 1
                    elif prio == 85:
                        sen_d += 1
                    else:
                        oth_d += 1

            living_agents = cur_living
            if step % 365 == 0:
                pop_samples.append(len(living_agents))

        nb_rate_raw = (newborn_st * 100 * 1_000_000) // max(1, births)
        aa_rate_raw = (all_st * 100 * 1_000_000) // max(1, births)
        mp_raw = (sum(pop_samples) * 1_000_000) // max(1, len(pop_samples))
        mda_raw = (sum(death_ages) * 1_000_000) // max(1, len(death_ages))
        return seed, k_noops, {
            "seed": seed,
            "k_noop_spatial_rules": k_noops,
            "births": births,
            "newborn_starvation": newborn_st,
            "adult_starvation_15plus": adult_st,
            "all_starvation": all_st,
            "senescence_deaths": sen_d,
            "dehydration_deaths": de_d,
            "other_deaths": oth_d,
            "newborn_starvation_per_100_births_raw": nb_rate_raw,
            "all_starvation_per_100_births_raw": aa_rate_raw,
            "mean_population_raw": mp_raw,
            "final_population": len(living_agents),
            "mean_age_at_death_ticks_raw": mda_raw,
            "elapsed_seconds": round(time.time() - t0, 1),
        }


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()

    params = load_proposer_params("v4", verify_hash=True)
    all_seeds = [int(s) for s in params["evaluation"]["screening_seeds"] + params["evaluation"]["confirmation_seeds"]]
    c_seeds = [int(s) for s in params["evaluation"]["confirmation_seeds"]]
    s_seeds = [int(s) for s in params["evaluation"]["screening_seeds"]]

    out_dir = Path("experiments/proposer_replicated_controls")
    out_dir.mkdir(parents=True, exist_ok=True)

    jobs: List[Tuple[int, int]] = []
    replicates: Dict[int, Dict[int, Dict[str, Any]]] = {}
    for s in all_seeds:
        replicates[s] = {}
        for k in (1, 2, 3, 4):
            rp = out_dir / f"rep_ctrl_seed_{s}_k{k}.json"
            if rp.is_file():
                replicates[s][k] = json.loads(rp.read_text(encoding="utf-8"))
            else:
                jobs.append((s, k))

    t0 = time.time()
    print(f"Running {len(jobs)} replicate control runs across {args.workers} workers", flush=True)
    if jobs:
        done = 0
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(_run_replicate_worker, j) for j in jobs]
            for fut in as_completed(futs):
                seed, k, res = fut.result()
                done += 1
                replicates[seed][k] = res
                (out_dir / f"rep_ctrl_seed_{seed}_k{k}.json").write_text(
                    json.dumps(res, indent=2, sort_keys=True) + "\n", encoding="utf-8"
                )
                if done % 4 == 0 or done == len(jobs):
                    print(f"  [{done}/{len(jobs)}] seed={seed} k={k} elapsed={time.time() - t0:.1f}s", flush=True)

    # Build per-seed replicate means
    means: Dict[int, Dict[str, Any]] = {}
    for s in all_seeds:
        rs = [replicates[s][k] for k in (1, 2, 3, 4)]
        mean_obj = {
            "seed": s,
            "n_replicates": 4,
            "births_mean_raw": (sum(r["births"] for r in rs) * 1_000_000) // 4,
            "births": sum(r["births"] for r in rs) / 4.0,
            "newborn_starvation": sum(r["newborn_starvation"] for r in rs) / 4.0,
            "adult_starvation_15plus": sum(r["adult_starvation_15plus"] for r in rs) / 4.0,
            "all_starvation": sum(r["all_starvation"] for r in rs) / 4.0,
            "senescence_deaths": sum(r["senescence_deaths"] for r in rs) / 4.0,
            "newborn_starvation_per_100_births_raw": sum(r["newborn_starvation_per_100_births_raw"] for r in rs) // 4,
            "all_starvation_per_100_births_raw": sum(r["all_starvation_per_100_births_raw"] for r in rs) // 4,
            "mean_population_raw": sum(r["mean_population_raw"] for r in rs) // 4,
            "mean_age_at_death_ticks_raw": sum(r["mean_age_at_death_ticks_raw"] for r in rs) // 4,
        }
        means[s] = mean_obj
        (out_dir / f"rep_ctrl_mean_seed_{s}.json").write_text(
            json.dumps(mean_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    # Compare replicate mean vs original unmodified control on 114-121
    orig = {s: json.loads(Path(f"experiments/proposer_controls/ctrl_v4_2_1_seed_{s}_30y.json").read_text(encoding="utf-8")) for s in all_seeds}
    orig_nb = sum(orig[s]["newborn_starvation_per_100_births_raw"] for s in c_seeds)
    rep_nb = sum(means[s]["newborn_starvation_per_100_births_raw"] for s in c_seeds)
    orig_aa = sum((orig[s]["all_starvation"] * 100 * 1_000_000) // max(1, orig[s]["births"]) for s in c_seeds)
    rep_aa = sum(means[s]["all_starvation_per_100_births_raw"] for s in c_seeds)
    orig_sen = sum(orig[s]["senescence_deaths"] for s in c_seeds)
    rep_sen = sum(means[s]["senescence_deaths"] for s in c_seeds)
    print("\n=== REPLICATE MEAN vs ORIGINAL UNMODIFIED CONTROL (114-121) ===", flush=True)
    print(f"  NbSt/100B sum: orig={orig_nb/1e6:.2f} -> rep_mean={rep_nb/1e6:.2f} ({(rep_nb-orig_nb)/orig_nb*100:+.2f}%)", flush=True)
    print(f"  AllSt/100B sum: orig={orig_aa/1e6:.2f} -> rep_mean={rep_aa/1e6:.2f} ({(rep_aa-orig_aa)/orig_aa*100:+.2f}%)", flush=True)
    print(f"  Senescence sum: orig={orig_sen:.2f} -> rep_mean={rep_sen:.2f} ({(rep_sen-orig_sen)/orig_sen*100:+.2f}%)", flush=True)

    # Re-score all 9 non-advecting neutral nulls against the replicated control mean
    ns = json.loads(Path("experiments/proposer_null_noise_results.json").read_text(encoding="utf-8"))
    ps3 = json.loads(Path("experiments/proposer_pre_stage3_batch_results.json").read_text(encoding="utf-8"))
    five_ids = ["LLM_NULL_ADULT_E_SWAP_2", "LLM_NULL_ADULT_E_SWAP_5", "LLM_NULL_ADULT_H_SWAP_2", "LLM_NULL_ADULT_H_SWAP_5", "LLM_NULL_ADULT_FATIGUE_01"]
    four_ids = ["LLM_NULL_SYM_WALK_X_5PCT", "LLM_NULL_SYM_WALK_Y_5PCT", "LLM_NULL_SYM_WALK_XY_5PCT", "LLM_NULL_SYM_WALK_DIAG_5PCT"]
    null_objs = {k: ns["rules"][k] for k in five_ids}
    null_objs.update({k: ps3["rules"][k] for k in four_ids})

    print("\n=== 9 NON-ADVECTING NULLS RE-SCORED VS REPLICATED CONTROL MEAN ===", flush=True)
    rescored: Dict[str, Any] = {}
    nb_chgs, aa_chgs, sn_chgs, ad_chgs = [], [], [], []
    false_acc = 0
    for rid, robj in null_objs.items():
        ps = {int(k): v for k, v in robj["per_seed"].items()}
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

        nb_chgs.append(nb_chg); aa_chgs.append(aa_chg); sn_chgs.append(sn_chg); ad_chgs.append(ad_chg)
        if nb_chg <= -40.0 and nb_p["pass_alpha_0_01"]:
            false_acc += 1
        print(f"  {rid:30s} | Nb={nb_chg:+6.2f}% (p={nb_p['p_value_str']}) | All={aa_chg:+6.2f}% (p={aa_p['p_value_str']}) | Sen={sn_chg:+6.2f}% | Ad={ad_chg:+6.2f}%", flush=True)
        rescored[rid] = {
            "nb_rel_change_pct": round(nb_chg, 4), "nb_p_one_sided": nb_p["p_value_str"],
            "all_rel_change_pct": round(aa_chg, 4), "all_p_one_sided": aa_p["p_value_str"],
            "sen_rel_change_pct": round(sn_chg, 4), "ad_rel_change_pct": round(ad_chg, 4),
        }

    summary = {
        "control_comparison_114_121": {
            "orig_nb_sum": round(orig_nb / 1e6, 4), "rep_nb_sum": round(rep_nb / 1e6, 4),
            "nb_shift_pct": round((rep_nb - orig_nb) / orig_nb * 100.0, 4),
            "orig_aa_sum": round(orig_aa / 1e6, 4), "rep_aa_sum": round(rep_aa / 1e6, 4),
            "aa_shift_pct": round((rep_aa - orig_aa) / orig_aa * 100.0, 4),
            "orig_sen_sum": orig_sen, "rep_sen_sum": rep_sen,
            "sen_shift_pct": round((rep_sen - orig_sen) / orig_sen * 100.0, 4),
            "rep_all_starvation_sum": sum(means[s]["all_starvation"] for s in c_seeds),
            "rep_newborn_starvation_sum": sum(means[s]["newborn_starvation"] for s in c_seeds),
        },
        "nulls_vs_replicated_mean": {
            "n_rules": 9,
            "false_accepts": false_acc,
            "nb_mean_pct": round(statistics.mean(nb_chgs), 4), "nb_sd_pct": round(statistics.stdev(nb_chgs), 4),
            "all_mean_pct": round(statistics.mean(aa_chgs), 4), "all_sd_pct": round(statistics.stdev(aa_chgs), 4),
            "sen_mean_pct": round(statistics.mean(sn_chgs), 4), "sen_sd_pct": round(statistics.stdev(sn_chgs), 4),
            "ad_mean_pct": round(statistics.mean(ad_chgs), 4), "ad_sd_pct": round(statistics.stdev(ad_chgs), 4),
        },
        "per_rule": rescored,
        "total_elapsed_seconds": round(time.time() - t0, 1),
    }
    Path("experiments/proposer_replicated_null_summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print("\n=== SUMMARY ===", flush=True)
    print(json.dumps(summary["nulls_vs_replicated_mean"], indent=2), flush=True)


if __name__ == "__main__":
    main()

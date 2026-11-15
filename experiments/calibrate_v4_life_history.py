"""GENESIS Phase 3g Calibration & Hold-Out Runner.

Simulates 100 years (36,500 ticks) of human-scale life history across 50 cells (10x5)
seeded with 150 founders sampled from the stationary age distribution quantiles.

Computes:
1. Mean Age at Death (Years 31-100, target 25-50y)
2. Generation Time (Years 31-100, target 20-30y)
3. Period TFR (Years 31-100, target 2.0-3.5)
4. Under-15 Share (Years 31-100, target 20-45%)
5. Share Aged 60+ (Years 31-100, target 2-12%)
6. Oldest Living / At Death (target <= 100y)
7. Population Range (Years 31-100, target 100-300)
8. Quota Failures (target == 0)
9. Peak Touches (target < 1000)
10. Peak Agents Per Cell (target <= 12)
11. Member Jaccard Overlap (Final 5 Years, target >= 0.90)
12. Diagnostics: Observed Mean IBI, Unmated Drive-Ready Females count
"""

from __future__ import annotations
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

sys.path.insert(0, os.path.abspath("."))

from genesis.core.arithmetic import FixedPoint
from genesis.ecosystem import load_ecosystem_schemas, load_ecosystem_resources
from genesis.agents.loader import load_agents
from genesis.substrate.world_state import WorldState
from tests.test_agents_phase3 import create_test_plant
from tests.test_life_history_phase3g import create_v4_test_agent


def run_100y_life_history_simulation(
    seed: int,
    version: str = "v4",
    grid_w: int = 10,
    grid_h: int = 5,
    log_interval_years: int = 10,
) -> Dict[str, Any]:
    """Run a single 100-year simulation under the v4 life history regime."""
    print("=" * 80, flush=True)
    print(f"GENESIS 100-YEAR LIFE HISTORY SIMULATION (Seed {seed}, Version {version})", flush=True)
    print(f"Grid: {grid_w}x{grid_h} (50 cells) | Duration: 100 years (36,500 ticks)", flush=True)
    print("=" * 80, flush=True)

    world = WorldState(seed=seed)
    load_ecosystem_schemas(world.schema_registry)
    load_ecosystem_resources(world.resources)
    load_agents(world, version=version)

    # 1 plant per cell
    auto_eids = []
    for x in range(grid_w):
        for y in range(grid_h):
            eid = create_test_plant(world, cell_x=x, cell_y=y, biomass=25.0, energy=50.0)
            auto_eids.append(eid)

    cap_val = FixedPoint.from_decimal_string("25.000000")
    repl_val = FixedPoint.from_decimal_string("0.800000")
    autos = [world.entities.get_entity(eid) for eid in auto_eids]

    # Load deterministic 150-founder schedule
    params_file = Path("genesis/agents/data/agents_params_v4.json")
    with open(params_file, "r", encoding="utf-8") as f:
        params_data = json.load(f)

    founders = params_data["founder_schedule"]["founders"]
    agent_meta: Dict[int, Dict[str, Any]] = {}
    living_agents: Set[int] = set()

    for i, founder in enumerate(founders):
        cx = i % grid_w
        cy = (i // grid_w) % grid_h
        age = founder["age_ticks"]
        sex = founder["sex"]
        cd = founder["initial_reproduction_cooldown"]
        ppm = 5 if age < 5475 else 50 if age < 16425 else 250 if age < 25550 else 1000 if age < 36500 else 1000000

        eid = create_v4_test_agent(
            world,
            cell_x=cx,
            cell_y=cy,
            sex=sex,
            age_ticks=age,
            biomass=50.0,
            energy=100.0,
            reproduction_cooldown=cd,
            hazard_ppm=ppm,
            repro_ready=0,
        )
        if sex == 1 and 5475 <= age < 16425:
            world.entities.get_entity(eid).set_property("repro_ready_male", 1)

        agent_meta[eid] = {
            "birth_tick": 0,
            "sex": sex,
            "mother_id": None,
            "father_id": None,
            "births": [],
        }
        living_agents.add(eid)

    total_years = 100
    ticks_per_year = 365
    total_ticks = total_years * ticks_per_year
    eval_start_tick = 30 * ticks_per_year  # Day 10,950 (Start of Year 31)

    peak_touches = 0
    peak_agents_per_cell = 0
    quota_failures = 0

    deaths_post_burnin: List[Dict[str, Any]] = []
    births_post_burnin: List[Dict[str, Any]] = []
    unmated_ready_females_count = 0

    annual_snapshots: Dict[int, Dict[str, Any]] = {}
    annual_living_sets: Dict[int, Set[int]] = {}

    t0 = time.time()

    for tick in range(1, total_ticks + 1):
        # 1. Autotroph replenishment
        for auto in autos:
            if auto and auto.is_active:
                cur = auto.get_property("biomass")
                if cur < cap_val:
                    nxt = cur + repl_val
                    auto.set_property("biomass", nxt if nxt < cap_val else cap_val)

        # 2. Advance tick
        try:
            world.advance_tick()
        except Exception as exc:
            quota_failures += 1
            print(f"[ERROR] Quota or execution failure at tick {tick}: {exc}", flush=True)

        # 3. Peak touches
        touches = len(world.entities_touched_this_tick)
        if touches > peak_touches:
            peak_touches = touches

        # 4. Check for births and deaths
        current_living: Set[int] = set()
        cell_density: Dict[Tuple[int, int], int] = {}
        living_females_15_44 = 0

        for eid, ent in list(world.entities._entities.items()):
            if ent.entity_type == "agent" and ent.is_active and ent.get_property("is_alive") == 1:
                current_living.add(eid)
                pos = (ent.get_property("cell_x"), ent.get_property("cell_y"))
                cell_density[pos] = cell_density.get(pos, 0) + 1

                # Track new births
                if eid not in agent_meta:
                    birth_tick = ent.get_property("birth_tick")
                    sex = ent.get_property("sex")
                    # Inspect parent edges
                    mother_id = None
                    father_id = None
                    for edge in world.relationships.get_incoming(eid):
                        if edge.rel_type == "parent_of":
                            p_ent = world.entities.get_entity(edge.source_id)
                            if p_ent:
                                if p_ent.get_property("sex") == 0:
                                    mother_id = edge.source_id
                                else:
                                    father_id = edge.source_id

                    agent_meta[eid] = {
                        "birth_tick": birth_tick,
                        "sex": sex,
                        "mother_id": mother_id,
                        "father_id": father_id,
                        "births": [],
                    }
                    if mother_id and mother_id in agent_meta:
                        agent_meta[mother_id]["births"].append(tick)

                    if tick > eval_start_tick:
                        m_age = (tick - agent_meta[mother_id]["birth_tick"]) if mother_id and mother_id in agent_meta else None
                        f_age = (tick - agent_meta[father_id]["birth_tick"]) if father_id and father_id in agent_meta else None
                        births_post_burnin.append({
                            "child_id": eid,
                            "tick": tick,
                            "mother_id": mother_id,
                            "father_id": father_id,
                            "mother_age_ticks": m_age,
                            "father_age_ticks": f_age,
                        })

                # Check female fertile age
                age = ent.get_property("age_ticks")
                if ent.get_property("sex") == 0 and 5475 <= age < 16425:
                    living_females_15_44 += 1
                    # Diagnostic: Unmated drive-ready female
                    if (
                        ent.get_property("energy") >= FixedPoint.from_int(150)
                        and ent.get_property("biomass") >= FixedPoint.from_int(45)
                        and ent.get_property("reproduction_drive") >= FixedPoint.from_int(95)
                        and ent.get_property("reproduction_cooldown") <= 0
                    ):
                        # Count eligible males in this cell
                        eligible_males = 0
                        cell_eids = world.spatial_index.get_entities_in_cell(*pos)
                        for ceid in cell_eids:
                            cent = world.entities.get_entity(ceid)
                            if (
                                cent
                                and cent.entity_type == "agent"
                                and cent.is_active
                                and cent.get_property("is_alive") == 1
                                and cent.get_property("sex") == 1
                                and cent.get_property("action_taken") == 0
                                and 5475 <= cent.get_property("age_ticks") < 16425
                                and cent.get_property("biomass") >= FixedPoint.from_int(20)
                                and cent.get_property("energy") >= FixedPoint.from_int(30)
                            ):
                                eligible_males += 1
                        if eligible_males == 0:
                            unmated_ready_females_count += 1

        # Track deaths
        dead_this_tick = living_agents - current_living
        for deid in dead_this_tick:
            if tick > eval_start_tick:
                meta = agent_meta.get(deid, {})
                birth_t = meta.get("birth_tick", 0)
                age_at_death = tick - birth_t
                deaths_post_burnin.append({
                    "agent_id": deid,
                    "tick": tick,
                    "age_at_death_ticks": age_at_death,
                    "age_at_death_years": age_at_death / 365.0,
                })

        living_agents = current_living

        # Track peak agents per cell
        max_cell = max(cell_density.values()) if cell_density else 0
        if max_cell > peak_agents_per_cell:
            peak_agents_per_cell = max_cell

        # Annual snapshot
        if tick % ticks_per_year == 0:
            year = tick // ticks_per_year
            annual_living_sets[year] = set(living_agents)

            # Age breakdown
            under_15 = 0
            sixty_plus = 0
            max_age = 0
            for eid in living_agents:
                ent = world.entities.get_entity(eid)
                if ent:
                    age = ent.get_property("age_ticks")
                    if age > max_age:
                        max_age = age
                    if age < 5475:
                        under_15 += 1
                    elif age >= 21900:
                        sixty_plus += 1

            annual_snapshots[year] = {
                "population": len(living_agents),
                "under_15": under_15,
                "sixty_plus": sixty_plus,
                "females_15_44": living_females_15_44,
                "max_age_ticks": max_age,
                "max_age_years": max_age / 365.0,
            }

            if year % log_interval_years == 0 or year == 1:
                elapsed = time.time() - t0
                rate = tick / elapsed if elapsed > 0 else 0
                pop = len(living_agents)
                u15_pct = (under_15 / pop * 100) if pop else 0
                s60_pct = (sixty_plus / pop * 100) if pop else 0
                print(
                    f"Year {year:3d} (tick {tick:5d}): Pop={pop:3d}, <15={u15_pct:4.1f}%, 60+={s60_pct:4.1f}%, "
                    f"MaxAge={max_age/365.0:4.1f}y, Peak/Cell={peak_agents_per_cell:2d}, "
                    f"Touches={peak_touches:3d}, Rate={rate:5.1f} t/s",
                    flush=True,
                )

    # Compute Summary Statistics (Years 31-100)
    post_years = list(range(31, 101))
    pop_post = [annual_snapshots[y]["population"] for y in post_years]
    u15_shares = [annual_snapshots[y]["under_15"] / annual_snapshots[y]["population"] for y in post_years if annual_snapshots[y]["population"] > 0]
    s60_shares = [annual_snapshots[y]["sixty_plus"] / annual_snapshots[y]["population"] for y in post_years if annual_snapshots[y]["population"] > 0]
    max_ages_post = [annual_snapshots[y]["max_age_years"] for y in post_years]

    mean_pop = sum(pop_post) / len(pop_post)
    min_pop = min(pop_post)
    max_pop = max(pop_post)

    mean_u15_share = sum(u15_shares) / len(u15_shares) if u15_shares else 0.0
    mean_s60_share = sum(s60_shares) / len(s60_shares) if s60_shares else 0.0
    overall_max_age = max(max_ages_post) if max_ages_post else 0.0

    # Mean age at death
    if deaths_post_burnin:
        mean_age_at_death_years = sum(d["age_at_death_years"] for d in deaths_post_burnin) / len(deaths_post_burnin)
        oldest_at_death_years = max(d["age_at_death_years"] for d in deaths_post_burnin)
    else:
        mean_age_at_death_years = 0.0
        oldest_at_death_years = 0.0

    # Period TFR
    total_births_post = len(births_post_burnin)
    total_woman_years_15_44 = sum(annual_snapshots[y]["females_15_44"] for y in post_years)
    period_tfr = (30.0 * total_births_post / total_woman_years_15_44) if total_woman_years_15_44 > 0 else 0.0

    # Generation time
    m_ages = [b["mother_age_ticks"] / 365.0 for b in births_post_burnin if b["mother_age_ticks"] is not None]
    f_ages = [b["father_age_ticks"] / 365.0 for b in births_post_burnin if b["father_age_ticks"] is not None]
    mean_m_age = sum(m_ages) / len(m_ages) if m_ages else 0.0
    mean_f_age = sum(f_ages) / len(f_ages) if f_ages else 0.0
    generation_time = ((mean_m_age + mean_f_age) / 2.0) if (m_ages and f_ages) else 0.0

    # Observed Mean Interbirth Interval (Diagnostic)
    ibis: List[float] = []
    for meta in agent_meta.values():
        bs = meta.get("births", [])
        if len(bs) >= 2:
            for k in range(1, len(bs)):
                if bs[k] > eval_start_tick:
                    ibis.append((bs[k] - bs[k - 1]) / 365.0)
    observed_mean_ibi_years = (sum(ibis) / len(ibis)) if ibis else 0.0

    # Final 5-year Member Jaccard
    jaccards: List[float] = []
    for y in range(96, 101):
        s_prev = annual_living_sets.get(y - 1, set())
        s_curr = annual_living_sets.get(y, set())
        union_len = len(s_prev | s_curr)
        if union_len > 0:
            jaccard = len(s_prev & s_curr) / union_len
            jaccards.append(jaccard)
    mean_final_5y_jaccard = sum(jaccards) / len(jaccards) if jaccards else 0.0

    # Target Evaluations
    results = {
        "seed": seed,
        "mean_age_at_death_years": round(mean_age_at_death_years, 2),
        "mean_age_at_death_pass": 25.0 <= mean_age_at_death_years <= 50.0,
        "generation_time_years": round(generation_time, 2),
        "generation_time_pass": 20.0 <= generation_time <= 30.0,
        "period_tfr": round(period_tfr, 2),
        "period_tfr_pass": 2.0 <= period_tfr <= 3.5,
        "under_15_share_pct": round(mean_u15_share * 100, 2),
        "under_15_share_pass": 20.0 <= (mean_u15_share * 100) <= 45.0,
        "sixty_plus_share_pct": round(mean_s60_share * 100, 2),
        "sixty_plus_share_pass": 2.0 <= (mean_s60_share * 100) <= 12.0,
        "oldest_living_years": round(overall_max_age, 2),
        "oldest_at_death_years": round(oldest_at_death_years, 2),
        "oldest_pass": overall_max_age <= 100.0 and oldest_at_death_years <= 100.0,
        "population_min": min_pop,
        "population_max": max_pop,
        "population_mean": round(mean_pop, 1),
        "population_range_pass": (min_pop >= 100 and max_pop <= 300),
        "quota_failures": quota_failures,
        "quota_failures_pass": quota_failures == 0,
        "peak_touches": peak_touches,
        "peak_touches_pass": peak_touches < 1000,
        "peak_agents_per_cell": peak_agents_per_cell,
        "peak_agents_per_cell_pass": peak_agents_per_cell <= 12,
        "member_jaccard_final5y": round(mean_final_5y_jaccard, 4),
        "member_jaccard_pass": mean_final_5y_jaccard >= 0.90,
        # Diagnostics
        "observed_mean_ibi_years": round(observed_mean_ibi_years, 2),
        "unmated_ready_females_total": unmated_ready_females_count,
        "total_births_post_burnin": total_births_post,
        "total_deaths_post_burnin": len(deaths_post_burnin),
    }

    all_targets = [
        results["mean_age_at_death_pass"],
        results["generation_time_pass"],
        results["period_tfr_pass"],
        results["under_15_share_pass"],
        results["sixty_plus_share_pass"],
        results["oldest_pass"],
        results["population_range_pass"],
        results["quota_failures_pass"],
        results["peak_touches_pass"],
        results["peak_agents_per_cell_pass"],
        results["member_jaccard_pass"],
    ]
    results["all_targets_pass"] = all(all_targets)

    print("\n" + "=" * 80, flush=True)
    print(f"RESULTS SUMMARY FOR SEED {seed}:", flush=True)
    print(f"  Mean Age at Death: {results['mean_age_at_death_years']}y (Target 25-50y) -> {'PASS' if results['mean_age_at_death_pass'] else 'FAIL'}")
    print(f"  Generation Time:   {results['generation_time_years']}y (Target 20-30y) -> {'PASS' if results['generation_time_pass'] else 'FAIL'}")
    print(f"  Period TFR:        {results['period_tfr']} (Target 2.0-3.5) -> {'PASS' if results['period_tfr_pass'] else 'FAIL'}")
    print(f"  Under-15 Share:    {results['under_15_share_pct']}% (Target 20-45%) -> {'PASS' if results['under_15_share_pass'] else 'FAIL'}")
    print(f"  Share 60+:         {results['sixty_plus_share_pct']}% (Target 2-12%) -> {'PASS' if results['sixty_plus_share_pass'] else 'FAIL'}")
    print(f"  Oldest Living:     {results['oldest_living_years']}y (Target <= 100y) -> {'PASS' if results['oldest_pass'] else 'FAIL'}")
    print(f"  Population Range:  [{results['population_min']}, {results['population_max']}] (Target 100-300) -> {'PASS' if results['population_range_pass'] else 'FAIL'}")
    print(f"  Quota Failures:    {results['quota_failures']} (Target == 0) -> {'PASS' if results['quota_failures_pass'] else 'FAIL'}")
    print(f"  Peak Touches:      {results['peak_touches']} (Target < 1000) -> {'PASS' if results['peak_touches_pass'] else 'FAIL'}")
    print(f"  Peak/Cell:         {results['peak_agents_per_cell']} (Target <= 12) -> {'PASS' if results['peak_agents_per_cell_pass'] else 'FAIL'}")
    print(f"  Member Jaccard:    {results['member_jaccard_final5y']} (Target >= 0.90) -> {'PASS' if results['member_jaccard_pass'] else 'FAIL'}")
    print(f"  Diagnostic IBI:    {results['observed_mean_ibi_years']}y")
    print(f"  Diagnostic Unmated Ready Females: {results['unmated_ready_females_total']}")
    print(f"  OVERALL VERDICT:   {'ALL TARGETS PASSED' if results['all_targets_pass'] else 'TARGETS FAILED'}")
    print("=" * 80, flush=True)

    return results


if __name__ == "__main__":
    seed_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 101
    res = run_100y_life_history_simulation(seed_arg)
    out_dir = Path("experiments")
    out_file = out_dir / f"calibration_seed_{seed_arg}_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    print(f"Saved results to {out_file}", flush=True)

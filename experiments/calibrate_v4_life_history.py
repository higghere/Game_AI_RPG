"""GENESIS Phase 3g Calibration Simulation Runner.

Executes a 100-year (36,500 ticks) simulation under the human-scale life history architecture (v4).
Computes all pre-registered demographic targets, substrate invariants, cell census,
cell and member Jaccard stability metrics, and the structured score function.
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
from genesis.agents.loader import load_agents, DATA_DIR
from genesis.grl.parser import GRLParser
from genesis.substrate.world_state import WorldState
from tests.test_agents_phase3 import create_test_plant
from tests.test_life_history_phase3g import create_v4_test_agent


def run_calibration_simulation(
    seed: int,
    candidate_id: str = "C-01",
    min_ibi_ticks: int = 1200,
    food_gate_energy: float = 150.0,
    food_gate_biomass: float = 45.0,
    maturity_age_ticks: int = 5475,
    fertility_window_end_ticks: int = 16425,
    grid_w: int = 10,
    grid_h: int = 5,
    log_interval_years: int = 10,
) -> Dict[str, Any]:
    """Execute a single 100-year calibration simulation."""
    drive_increment = 80.0 / float(min_ibi_ticks)
    cooldown = min_ibi_ticks

    print("=" * 80, flush=True)
    print(f"GENESIS PHASE 3g CALIBRATION RUN: Candidate {candidate_id} | Seed {seed}", flush=True)
    print(f"Parameters: IBI={min_ibi_ticks} ticks ({min_ibi_ticks/365.0:.2f}y) | Increment={drive_increment:.6f} | Cooldown={cooldown}", flush=True)
    print(f"Food Gate: Energy>={food_gate_energy:.1f}, Biomass>={food_gate_biomass:.1f} | Maturity={maturity_age_ticks} | FertEnd={fertility_window_end_ticks}", flush=True)
    print(f"Grid: {grid_w}x{grid_h} (50 cells, 50 plants, repl=0.80/tick) | Duration: 100y (36,500 ticks)", flush=True)
    print("=" * 80, flush=True)

    world = WorldState(seed=seed)
    load_ecosystem_schemas(world.schema_registry)
    load_ecosystem_resources(world.resources)
    load_agents(world, version="v4")

    parser = GRLParser()

    # Configure candidate parameters in rules
    # 1. AR_01E_FERTILITY: update drive increment
    with open(DATA_DIR / "rules_v4" / "AR_01E_FERTILITY.json", "r", encoding="utf-8") as f:
        d_01e = json.load(f)
    s_01e = json.dumps(d_01e).replace('"value": "0.080000"', f'"value": "{drive_increment:.6f}"')
    world.rule_registry.register_rule(parser.parse_rule(json.loads(s_01e)), world=world)

    # 2. AR_05_REPRODUCE: update cooldown and food gate
    with open(DATA_DIR / "rules_v4" / "AR_05_REPRODUCE.json", "r", encoding="utf-8") as f:
        d_05 = json.load(f)
    s_05 = json.dumps(d_05)
    s_05 = s_05.replace('"value": "730"', f'"value": "{cooldown}"')
    if food_gate_energy != 150.0:
        s_05 = s_05.replace('"value": "150.000000"', f'"value": "{food_gate_energy:.6f}"')
    if food_gate_biomass != 45.0:
        s_05 = s_05.replace('"value": "45.000000"', f'"value": "{food_gate_biomass:.6f}"')
    world.rule_registry.register_rule(parser.parse_rule(json.loads(s_05)), world=world)

    # 3. Autotrophs: exactly 50 autotroph plants, 1 per cell
    auto_eids = []
    for x in range(grid_w):
        for y in range(grid_h):
            eid = create_test_plant(world, cell_x=x, cell_y=y, biomass=25.0, energy=50.0)
            auto_eids.append(eid)

    cap_val = FixedPoint.from_decimal_string("25.000000")
    repl_val = FixedPoint.from_decimal_string("0.800000")
    autos = [world.entities.get_entity(eid) for eid in auto_eids]

    # 4. Founders: 150 deterministic founders from stationary quantile schedule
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
    total_skipped_agent_ticks = 0

    deaths_post_burnin: List[Dict[str, Any]] = []
    births_post_burnin: List[Dict[str, Any]] = []
    unmated_ready_females_count = 0

    annual_snapshots: Dict[int, Dict[str, Any]] = {}
    annual_living_sets: Dict[int, Set[int]] = {}
    annual_cell_occupancies: Dict[int, Set[Tuple[int, int]]] = {}
    annual_colocated_pairs: Dict[int, Set[Tuple[int, int]]] = {}

    t0 = time.time()

    for tick in range(1, total_ticks + 1):
        # A. Autotroph replenishment
        for auto in autos:
            if auto and auto.is_active:
                cur = auto.get_property("biomass")
                if cur < cap_val:
                    nxt = cur + repl_val
                    auto.set_property("biomass", nxt if nxt < cap_val else cap_val)

        # B. Advance tick
        try:
            world.advance_tick()
        except Exception as exc:
            quota_failures += 1
            print(f"[FATAL] Quota or execution failure at tick {tick}: {exc}", flush=True)

        # C. Peak entities touched
        touches = len(world.entities_touched_this_tick)
        if touches > peak_touches:
            peak_touches = touches

        # D. Living census and density checks
        current_living: Set[int] = set()
        cell_density: Dict[Tuple[int, int], int] = {}
        cell_agent_lists: Dict[Tuple[int, int], List[int]] = {}
        living_females_15_44 = 0

        for eid, ent in list(world.entities._entities.items()):
            if ent.entity_type == "agent" and ent.is_active and ent.get_property("is_alive") == 1:
                current_living.add(eid)
                pos = (int(ent.get_property("cell_x")), int(ent.get_property("cell_y")))
                cell_density[pos] = cell_density.get(pos, 0) + 1
                if pos not in cell_agent_lists:
                    cell_agent_lists[pos] = []
                cell_agent_lists[pos].append(eid)

                # Track new births
                if eid not in agent_meta:
                    birth_tick = ent.get_property("birth_tick")
                    sex = ent.get_property("sex")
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
                if ent.get_property("sex") == 0 and maturity_age_ticks <= age < fertility_window_end_ticks:
                    living_females_15_44 += 1
                    # Diagnostic: Unmated drive-ready female
                    if (
                        ent.get_property("energy") >= FixedPoint.from_decimal_string(str(food_gate_energy))
                        and ent.get_property("biomass") >= FixedPoint.from_decimal_string(str(food_gate_biomass))
                        and ent.get_property("reproduction_drive") >= FixedPoint.from_int(80)
                        and ent.get_property("reproduction_cooldown") <= 0
                    ):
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
                                and cent.get_property("repro_ready_male") == 1
                            ):
                                eligible_males += 1
                        if eligible_males == 0:
                            unmated_ready_females_count += 1

        # Check for skipped agents above cap 12
        for pos, count in cell_density.items():
            if count > 12:
                total_skipped_agent_ticks += (count - 12)

        # Track peak agents per cell
        max_cell = max(cell_density.values()) if cell_density else 0
        if max_cell > peak_agents_per_cell:
            peak_agents_per_cell = max_cell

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

        # Annual snapshot
        if tick % ticks_per_year == 0:
            year = tick // ticks_per_year
            annual_living_sets[year] = set(living_agents)
            annual_cell_occupancies[year] = set(cell_density.keys())

            # Track co-located pairs for Member Jaccard
            colocated_pairs: Set[Tuple[int, int]] = set()
            for pos, e_list in cell_agent_lists.items():
                if len(e_list) >= 2:
                    sorted_e = sorted(e_list)
                    for idx_a in range(len(sorted_e)):
                        for idx_b in range(idx_a + 1, len(sorted_e)):
                            colocated_pairs.add((sorted_e[idx_a], sorted_e[idx_b]))
            annual_colocated_pairs[year] = colocated_pairs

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
    pop_year_100 = annual_snapshots[100]["population"]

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

    # Final 5-year Jaccards (Years 96-100)
    cell_jaccards: List[float] = []
    member_jaccards: List[float] = []

    for y in range(96, 101):
        # Cell-occupancy Jaccard
        c_prev = annual_cell_occupancies.get(y - 1, set())
        c_curr = annual_cell_occupancies.get(y, set())
        c_union = len(c_prev | c_curr)
        cell_jaccards.append((len(c_prev & c_curr) / c_union) if c_union > 0 else 1.0)

        # Member co-location pair Jaccard
        p_prev = annual_colocated_pairs.get(y - 1, set())
        p_curr = annual_colocated_pairs.get(y, set())
        p_union = len(p_prev | p_curr)
        member_jaccards.append((len(p_prev & p_curr) / p_union) if p_union > 0 else 1.0)

    mean_cell_jaccard = sum(cell_jaccards) / len(cell_jaccards) if cell_jaccards else 0.0
    mean_member_jaccard = sum(member_jaccards) / len(member_jaccards) if member_jaccards else 0.0

    # Structured Penalties and Score Calculation
    def calc_penalty(val: float, low: float, high: float) -> float:
        if low <= val <= high:
            return 0.0
        width = high - low
        if val < low:
            return ((low - val) / width) ** 2
        return ((val - high) / width) ** 2

    p_death_age = calc_penalty(mean_age_at_death_years, 25.0, 50.0)
    p_tfr = calc_penalty(period_tfr, 2.0, 3.5)
    p_gen_time = calc_penalty(generation_time, 20.0, 30.0)
    p_u15 = calc_penalty(mean_u15_share * 100.0, 20.0, 45.0)
    p_s60 = calc_penalty(mean_s60_share * 100.0, 2.0, 12.0)
    base_score = p_death_age + p_tfr + p_gen_time + p_u15 + p_s60

    # Pop range penalty
    if pop_year_100 < 100:
        pop_penalty = (((100 - pop_year_100) / 10.0) ** 2) * 100.0
    elif pop_year_100 > 300:
        pop_penalty = (((pop_year_100 - 300) / 10.0) ** 2) * 100.0
    else:
        pop_penalty = 0.0

    # Oldest living penalty (hard cap 100y)
    oldest_penalty = 10000.0 if (overall_max_age > 100.0 or oldest_at_death_years > 100.0) else 0.0

    total_score = base_score + pop_penalty + oldest_penalty

    results = {
        "candidate_id": candidate_id,
        "seed": seed,
        "parameters": {
            "min_ibi_ticks": min_ibi_ticks,
            "min_ibi_years": round(min_ibi_ticks / 365.0, 2),
            "drive_increment": round(drive_increment, 6),
            "reproduction_cooldown": cooldown,
            "food_gate_energy": food_gate_energy,
            "food_gate_biomass": food_gate_biomass,
            "maturity_age_ticks": maturity_age_ticks,
            "fertility_window_end_ticks": fertility_window_end_ticks,
        },
        "demographics": {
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
            "population_year_100": pop_year_100,
            "population_range_pass": (min_pop >= 100 and max_pop <= 300),
        },
        "invariants_and_census": {
            "quota_failures": quota_failures,
            "quota_failures_pass": quota_failures == 0,
            "peak_touches": peak_touches,
            "peak_touches_pass": peak_touches < 1000,
            "peak_agents_per_cell": peak_agents_per_cell,
            "peak_agents_per_cell_pass": peak_agents_per_cell <= 12,
            "total_skipped_agent_ticks": total_skipped_agent_ticks,
            "census_pass": total_skipped_agent_ticks == 0,
        },
        "settlement_jaccard_final5y": {
            "cell_jaccard": round(mean_cell_jaccard, 4),
            "cell_jaccard_pass": mean_cell_jaccard >= 0.90,
            "member_jaccard": round(mean_member_jaccard, 4),
            "member_jaccard_pass": mean_member_jaccard >= 0.90,
        },
        "score_breakdown": {
            "penalty_death_age": round(p_death_age, 4),
            "penalty_tfr": round(p_tfr, 4),
            "penalty_gen_time": round(p_gen_time, 4),
            "penalty_under_15": round(p_u15, 4),
            "penalty_sixty_plus": round(p_s60, 4),
            "base_score": round(base_score, 4),
            "population_penalty": round(pop_penalty, 4),
            "oldest_penalty": round(oldest_penalty, 4),
            "total_score": round(total_score, 4),
        },
        "diagnostics": {
            "observed_mean_ibi_years": round(observed_mean_ibi_years, 2),
            "unmated_ready_females_total": unmated_ready_females_count,
            "total_births_post_burnin": total_births_post,
            "total_deaths_post_burnin": len(deaths_post_burnin),
            "wall_clock_seconds": round(time.time() - t0, 1),
        },
    }

    all_targets = [
        results["demographics"]["mean_age_at_death_pass"],
        results["demographics"]["generation_time_pass"],
        results["demographics"]["period_tfr_pass"],
        results["demographics"]["under_15_share_pass"],
        results["demographics"]["sixty_plus_share_pass"],
        results["demographics"]["oldest_pass"],
        results["demographics"]["population_range_pass"],
        results["invariants_and_census"]["quota_failures_pass"],
        results["invariants_and_census"]["peak_touches_pass"],
        results["invariants_and_census"]["peak_agents_per_cell_pass"],
        results["invariants_and_census"]["census_pass"],
        results["settlement_jaccard_final5y"]["cell_jaccard_pass"],
        results["settlement_jaccard_final5y"]["member_jaccard_pass"],
    ]
    results["all_targets_pass"] = all(all_targets)

    print("\n" + "=" * 80, flush=True)
    print(f"RESULTS SUMMARY FOR CANDIDATE {candidate_id} (SEED {seed}):", flush=True)
    print(f"  Mean Death Age:     {results['demographics']['mean_age_at_death_years']}y (Target 25-50y) -> {'PASS' if results['demographics']['mean_age_at_death_pass'] else 'FAIL'}")
    print(f"  Generation Time:    {results['demographics']['generation_time_years']}y (Target 20-30y) -> {'PASS' if results['demographics']['generation_time_pass'] else 'FAIL'}")
    print(f"  Period TFR:         {results['demographics']['period_tfr']} (Target 2.0-3.5) -> {'PASS' if results['demographics']['period_tfr_pass'] else 'FAIL'}")
    print(f"  Under-15 Share:     {results['demographics']['under_15_share_pct']}% (Target 20-45%) -> {'PASS' if results['demographics']['under_15_share_pass'] else 'FAIL'}")
    print(f"  Share 60+:          {results['demographics']['sixty_plus_share_pct']}% (Target 2-12%) -> {'PASS' if results['demographics']['sixty_plus_share_pass'] else 'FAIL'}")
    print(f"  Oldest Living:      {results['demographics']['oldest_living_years']}y (Target <= 100y) -> {'PASS' if results['demographics']['oldest_pass'] else 'FAIL'}")
    print(f"  Pop Range:          [{results['demographics']['population_min']}, {results['demographics']['population_max']}], Y100={results['demographics']['population_year_100']} (Target 100-300) -> {'PASS' if results['demographics']['population_range_pass'] else 'FAIL'}")
    print(f"  Quota Failures:     {results['invariants_and_census']['quota_failures']} (Target == 0) -> {'PASS' if results['invariants_and_census']['quota_failures_pass'] else 'FAIL'}")
    print(f"  Peak Touches:       {results['invariants_and_census']['peak_touches']} (Target < 1000) -> {'PASS' if results['invariants_and_census']['peak_touches_pass'] else 'FAIL'}")
    print(f"  Peak/Cell:          {results['invariants_and_census']['peak_agents_per_cell']} (Target <= 12) -> {'PASS' if results['invariants_and_census']['peak_agents_per_cell_pass'] else 'FAIL'}")
    print(f"  Census Skips:       {results['invariants_and_census']['total_skipped_agent_ticks']} (Target == 0) -> {'PASS' if results['invariants_and_census']['census_pass'] else 'FAIL'}")
    print(f"  Cell Jaccard:       {results['settlement_jaccard_final5y']['cell_jaccard']} (Target >= 0.90) -> {'PASS' if results['settlement_jaccard_final5y']['cell_jaccard_pass'] else 'FAIL'}")
    print(f"  Member Jaccard:     {results['settlement_jaccard_final5y']['member_jaccard']} (Target >= 0.90) -> {'PASS' if results['settlement_jaccard_final5y']['member_jaccard_pass'] else 'FAIL'}")
    print(f"  STRUCTURED SCORE:   Total = {results['score_breakdown']['total_score']} (Base: {results['score_breakdown']['base_score']}, PopPen: {results['score_breakdown']['population_penalty']}, OldestPen: {results['score_breakdown']['oldest_penalty']})")
    print(f"  OVERALL VERDICT:    {'ALL TARGETS PASSED' if results['all_targets_pass'] else 'TARGETS FAILED'}")
    print("=" * 80, flush=True)

    # Save run artifact under experiments/
    out_dir = Path("experiments")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"calibration_{candidate_id}_seed_{seed}.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Saved run artifact to {out_file}", flush=True)

    return results


if __name__ == "__main__":
    seed_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 101
    cid_arg = sys.argv[2] if len(sys.argv) > 2 else "C-01"
    ibi_arg = int(sys.argv[3]) if len(sys.argv) > 3 else 1200
    res = run_calibration_simulation(seed=seed_arg, candidate_id=cid_arg, min_ibi_ticks=ibi_arg)

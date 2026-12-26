"""Diagnosis of Phase 3 v3 Life History on 100-Founder 100-Year Experiment (Seed 42).

Collects:
1. Cause-of-death breakdown (starvation, dehydration, age/longevity, other).
2. Age-at-death histogram and summary statistics.
3. Age structure over time (share under 15, share 60+).
4. Births per fertile female per year.
5. Mean interval between a female's births (interbirth interval).
"""

import json
import time
import sys
import os
from pathlib import Path
import tempfile

sys.path.insert(0, os.path.abspath("."))

from genesis.core.arithmetic import FixedPoint
from genesis.ecosystem import load_ecosystem_schemas, load_ecosystem_resources
from genesis.agents.loader import load_agents
from genesis.substrate.world_state import WorldState
from tests.test_agents_phase3 import create_test_agent, create_test_plant


def run_diagnosis():
    print("=" * 80, flush=True)
    print("GENESIS PHASE 3g: LIFE HISTORY DIAGNOSIS (100-YEAR RUN, SEED 42)", flush=True)
    print("=" * 80, flush=True)

    with tempfile.TemporaryDirectory() as td:
        world = WorldState(seed=42, journal_dir=Path(td))
        load_ecosystem_schemas(world.schema_registry)
        load_ecosystem_resources(world.resources)
        load_agents(world, version="v3")

        grid_w, grid_h = 10, 5
        autotroph_eids = []
        for x in range(grid_w):
            for y in range(grid_h):
                eid = create_test_plant(world, cell_x=x, cell_y=y, biomass=25.0, energy=50.0)
                autotroph_eids.append(eid)

        agent_meta = {}  # eid -> {'birth_tick': int, 'sex': int, 'births': [ticks]}
        living_agents = set()

        # 100 founders
        for x in range(grid_w):
            for y in range(grid_h):
                f_id = create_test_agent(world, cell_x=x, cell_y=y, sex=0, biomass=50.0, energy=100.0)
                m_id = create_test_agent(world, cell_x=x, cell_y=y, sex=1, biomass=50.0, energy=100.0)
                agent_meta[f_id] = {"birth_tick": 0, "sex": 0, "births": []}
                agent_meta[m_id] = {"birth_tick": 0, "sex": 1, "births": []}
                living_agents.add(f_id)
                living_agents.add(m_id)

        cap_val = FixedPoint.from_decimal_string("25.000000")
        repl_val = FixedPoint.from_decimal_string("0.800000")
        autos = [world.entities.get_entity(eid) for eid in autotroph_eids]

        total_years = 100
        ticks_per_year = 365
        total_ticks = total_years * ticks_per_year

        causes_of_death = {
            "starvation_energy": 0,
            "starvation_hunger": 0,
            "dehydration_thirst": 0,
            "age_longevity": 0,
            "other": 0,
        }
        ages_at_death_ticks = []
        
        # Age structure samples (every year)
        annual_under_15_shares = []
        annual_60_plus_shares = []
        annual_mean_ages = []

        t0 = time.time()
        for tick in range(1, total_ticks + 1):
            # Replenish plants
            for auto in autos:
                if auto and auto.is_active:
                    cur = auto.get_property("biomass")
                    if cur < cap_val:
                        nxt = cur + repl_val
                        auto.set_property("biomass", nxt if nxt < cap_val else cap_val)

            # Before tick advance, check agent states to identify cause of death if AR_02 triggers
            agent_states_pre = {}
            for eid in living_agents:
                ent = world.entities.get_entity(eid)
                if ent and ent.is_active and ent.get_property("is_alive") == 1:
                    agent_states_pre[eid] = {
                        "energy": ent.get_property("energy"),
                        "hunger": ent.get_property("hunger"),
                        "thirst": ent.get_property("thirst"),
                        "age_ticks": ent.get_property("age_ticks"),
                        "longevity": ent.get_property("longevity"),
                    }

            world.advance_tick()

            # Active agents after tick
            current_active = {
                eid for eid, e in world.entities._entities.items()
                if e.is_active and e.entity_type == "agent" and e.get_property("is_alive") == 1
            }

            # New births
            born = current_active - living_agents
            for nid in born:
                nent = world.entities.get_entity(nid)
                nsex = int(nent.get_property("sex")) if nent else 0
                agent_meta[nid] = {"birth_tick": tick, "sex": nsex, "births": []}

                # Find parents
                incoming = world.relationships.get_incoming(nid, rel_type="parent_of")
                for edge in incoming:
                    pid = edge.source_id
                    if pid in agent_meta:
                        if agent_meta[pid]["sex"] == 0:  # mother
                            agent_meta[pid]["births"].append(tick)

            # Deaths
            died = living_agents - current_active
            for did in died:
                b_tick = agent_meta[did]["birth_tick"] if did in agent_meta else 0
                lifespan = tick - b_tick
                ages_at_death_ticks.append(lifespan)

                # Determine cause from pre-state
                st = agent_states_pre.get(did)
                if st:
                    # Priority check matching AR_02: energy <= 0 or hunger >= 100 or thirst >= 100 or age_ticks >= longevity
                    # Check which triggered:
                    e_dead = (st["energy"] <= FixedPoint.from_int(0))
                    h_dead = (st["hunger"] >= FixedPoint.from_int(100))
                    t_dead = (st["thirst"] >= FixedPoint.from_int(100))
                    a_dead = (st["age_ticks"] >= st["longevity"])

                    if h_dead:
                        causes_of_death["starvation_hunger"] += 1
                    elif e_dead:
                        causes_of_death["starvation_energy"] += 1
                    elif t_dead:
                        causes_of_death["dehydration_thirst"] += 1
                    elif a_dead:
                        causes_of_death["age_longevity"] += 1
                    else:
                        causes_of_death["other"] += 1
                else:
                    causes_of_death["other"] += 1

            living_agents = current_active

            # Annual demographic census
            if tick % ticks_per_year == 0:
                year = tick // ticks_per_year
                pop = len(living_agents)
                if pop > 0:
                    ages = []
                    u15 = 0
                    o60 = 0
                    for eid in living_agents:
                        b_tick = agent_meta[eid]["birth_tick"] if eid in agent_meta else 0
                        age_yrs = (tick - b_tick) / ticks_per_year
                        ages.append(age_yrs)
                        if age_yrs < 15.0:
                            u15 += 1
                        if age_yrs >= 60.0:
                            o60 += 1
                    annual_under_15_shares.append(u15 / pop)
                    annual_60_plus_shares.append(o60 / pop)
                    annual_mean_ages.append(sum(ages) / pop)

            if tick % (10 * ticks_per_year) == 0:
                year = tick // ticks_per_year
                elapsed = time.time() - t0
                print(f"Year {year:3d} (tick {tick:5d}): Pop={len(living_agents):3d}, Deaths={len(ages_at_death_ticks):5d}, Elapsed={elapsed:5.1f}s", flush=True)

        # Analysis of births and interbirth intervals
        female_counts = 0
        total_female_years = 0
        total_female_births = 0
        interbirth_intervals_ticks = []
        for eid, meta in agent_meta.items():
            if meta["sex"] == 0:
                female_counts += 1
                b_tick = meta["birth_tick"]
                death_tick = total_ticks  # if alive at end
                # check if died
                # If died, find when
                # Approximate lifespan
                # Or count births
                b_list = sorted(meta["births"])
                total_female_births += len(b_list)
                if len(b_list) > 1:
                    for i in range(len(b_list) - 1):
                        interval = b_list[i + 1] - b_list[i]
                        interbirth_intervals_ticks.append(interval)

        # Age at death histogram (in years, bins of 0.5 years)
        hist_bins = {}
        for a_ticks in ages_at_death_ticks:
            yr = int((a_ticks / ticks_per_year) * 2) / 2.0
            hist_bins[yr] = hist_bins.get(yr, 0) + 1

        results = {
            "total_deaths": len(ages_at_death_ticks),
            "causes_of_death": causes_of_death,
            "mean_age_at_death_ticks": sum(ages_at_death_ticks) / len(ages_at_death_ticks) if ages_at_death_ticks else 0,
            "mean_age_at_death_years": (sum(ages_at_death_ticks) / len(ages_at_death_ticks) / ticks_per_year) if ages_at_death_ticks else 0,
            "min_age_at_death_ticks": min(ages_at_death_ticks) if ages_at_death_ticks else 0,
            "max_age_at_death_ticks": max(ages_at_death_ticks) if ages_at_death_ticks else 0,
            "age_structure": {
                "mean_share_under_15": sum(annual_under_15_shares) / len(annual_under_15_shares) if annual_under_15_shares else 0,
                "mean_share_60_plus": sum(annual_60_plus_shares) / len(annual_60_plus_shares) if annual_60_plus_shares else 0,
                "mean_population_age_years": sum(annual_mean_ages) / len(annual_mean_ages) if annual_mean_ages else 0,
            },
            "reproduction": {
                "total_females": female_counts,
                "total_female_births": total_female_births,
                "mean_births_per_female_lifetime": total_female_births / female_counts if female_counts else 0,
                "interbirth_intervals_count": len(interbirth_intervals_ticks),
                "mean_interbirth_interval_ticks": sum(interbirth_intervals_ticks) / len(interbirth_intervals_ticks) if interbirth_intervals_ticks else 0,
                "mean_interbirth_interval_years": (sum(interbirth_intervals_ticks) / len(interbirth_intervals_ticks) / ticks_per_year) if interbirth_intervals_ticks else 0,
            },
            "age_at_death_histogram_0_5y_bins": {str(k): v for k, v in sorted(hist_bins.items())},
        }

        with open("experiments/100y_diagnosis_results.json", "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)

        print("\nDIAGNOSIS COMPLETE! Results written to experiments/100y_diagnosis_results.json", flush=True)
        print(json.dumps(results, indent=2), flush=True)


if __name__ == "__main__":
    run_diagnosis()

"""Audit v3 100-Founder 100-Year Experiment (Seed 42) for Limit-4 Clock & Mortality Skips."""
import sys, os, time, json
sys.path.insert(0, os.path.abspath('.'))

from genesis.core.arithmetic import FixedPoint
from genesis.ecosystem import load_ecosystem_schemas, load_ecosystem_resources
from genesis.agents.loader import load_agents
from genesis.substrate.world_state import WorldState
from tests.test_agents_phase3 import create_test_agent, create_test_plant

def audit_v3_skips():
    print("=" * 80, flush=True)
    print("AUDIT: V3 100-FOUNDER 100-YEAR RUN (SEED 42) LIMIT-4 SKIPS", flush=True)
    print("=" * 80, flush=True)

    world = WorldState(seed=42)
    load_ecosystem_schemas(world.schema_registry)
    load_ecosystem_resources(world.resources)
    load_agents(world, version="v3")

    grid_w, grid_h = 10, 5
    autotroph_eids = []
    for x in range(grid_w):
        for y in range(grid_h):
            eid = create_test_plant(world, cell_x=x, cell_y=y, biomass=25.0, energy=50.0)
            autotroph_eids.append(eid)
            # Female
            create_test_agent(world, cell_x=x, cell_y=y, sex=0, biomass=50.0, energy=100.0)
            # Male
            create_test_agent(world, cell_x=x, cell_y=y, sex=1, biomass=50.0, energy=100.0)

    total_ticks = 36500
    cap_val = FixedPoint.from_decimal_string("25.000000")
    repl_val = FixedPoint.from_decimal_string("0.800000")
    autos = [world.entities.get_entity(eid) for eid in autotroph_eids]

    total_agent_ticks = 0
    skipped_agent_ticks = 0
    ticks_with_skips = 0
    max_agents_in_cell_ever = 0
    densest_cell_history = {}

    t0 = time.time()
    for tick in range(1, total_ticks + 1):
        for auto in autos:
            if auto and auto.is_active:
                cur = auto.get_property("biomass")
                if cur < cap_val:
                    nxt = cur + repl_val
                    auto.set_property("biomass", nxt if nxt < cap_val else cap_val)

        # Count cell densities using spatial index (O(active agents), fast)
        cell_counts = {}
        living_count = 0
        for cell in world.spatial_index.get_occupied_cells():
            eids = world.spatial_index.get_entities_in_cell(*cell)
            agent_in_cell = 0
            for eid in eids:
                ent = world.entities.get_entity(eid)
                if ent and ent.is_active and ent.entity_type == "agent" and ent.get_property("is_alive") == 1:
                    agent_in_cell += 1
            if agent_in_cell > 0:
                cell_counts[cell] = agent_in_cell
                living_count += agent_in_cell

        total_agent_ticks += living_count

        tick_skips = 0
        for pos, count in cell_counts.items():
            if count > max_agents_in_cell_ever:
                max_agents_in_cell_ever = count
            if count > 4:
                tick_skips += (count - 4)

        if tick_skips > 0:
            skipped_agent_ticks += tick_skips
            ticks_with_skips += 1

        world.advance_tick()

        if tick % 1825 == 0:
            yr = tick // 365
            frac = (skipped_agent_ticks / total_agent_ticks * 100) if total_agent_ticks else 0
            rate = tick / (time.time() - t0)
            print(f"Year {yr:3d} (tick {tick:5d}): Pop={living_count:3d}, TotalAgentTicks={total_agent_ticks:,}, SkippedAgentTicks={skipped_agent_ticks:,} ({frac:.2f}%), PeakCell={max_agents_in_cell_ever}, Rate={rate:.1f} t/s", flush=True)

    dt = time.time() - t0
    frac_skipped = (skipped_agent_ticks / total_agent_ticks * 100) if total_agent_ticks else 0
    frac_ticks = (ticks_with_skips / total_ticks * 100)

    print("\n" + "=" * 80, flush=True)
    print("AUDIT RESULTS: V3 100-FOUNDER RUN (SEED 42)", flush=True)
    print("=" * 80, flush=True)
    print(f"Total Simulated Ticks     : {total_ticks:,} (100 years)")
    print(f"Wall-Clock Duration       : {dt:.2f}s ({total_ticks/dt:.1f} ticks/s)")
    print(f"Total Living Agent-Ticks  : {total_agent_ticks:,}")
    print(f"Skipped Agent-Ticks       : {skipped_agent_ticks:,}")
    print(f"Fraction Agent-Ticks Skip : {frac_skipped:.4f}% ({skipped_agent_ticks} / {total_agent_ticks})")
    print(f"Ticks with >= 1 Skip      : {ticks_with_skips:,} / {total_ticks:,} ({frac_ticks:.2f}%)")
    print(f"Peak Agents in Cell       : {max_agents_in_cell_ever}")
    print("=" * 80, flush=True)

    out = {
        "total_ticks": total_ticks,
        "total_agent_ticks": total_agent_ticks,
        "skipped_agent_ticks": skipped_agent_ticks,
        "fraction_agent_ticks_skipped_pct": frac_skipped,
        "ticks_with_skips": ticks_with_skips,
        "fraction_ticks_with_skips_pct": frac_ticks,
        "peak_agents_in_cell": max_agents_in_cell_ever,
    }
    with open("experiments/v3_100founder_audit.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)

if __name__ == "__main__":
    audit_v3_skips()

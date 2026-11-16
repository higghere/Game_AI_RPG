import sys
sys.path.insert(0, ".")

from genesis.substrate.world_state import WorldState
from genesis.ecosystem.loader import load_ecosystem_resources
from genesis.agents.loader import load_agents
from tests.test_life_history_phase3g import create_v4_test_agent

def main() -> None:
    w = WorldState(seed=42)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v4")

    # Populate 12 test agents in cell (0, 0) representing diverse demographic state
    eids = [
        create_v4_test_agent(
            w, cell_x=0, cell_y=0, sex=i % 2,
            age_ticks=6000, energy=200.0, biomass=50.0,
            hunger=10.0, thirst=10.0, hazard_ppm=50,
            reproduction_drive=85.0, repro_ready=(1 if i == 0 else 0)
        )
        for i in range(12)
    ]
    w.entities.get_entity(eids[1]).set_property("repro_ready_male", 1)

    interp = w.rule_registry.interpreter
    orig = interp._commit_transactions

    hdr = f"{'Rule ID':30s} | {'Priority':8s} | {'Spatial':7s} | {'Measured Ops (N=12)':20s}"
    print(hdr)
    print("-" * len(hdr))

    rules = w.rule_registry.get_active_rules(1)
    for r in rules:
        ops = []
        def hook(ctx, *a, **kw):
            ops.append(ctx.operations_count)
            return orig(ctx, *a, **kw)
        interp._commit_transactions = hook

        succ, msg = interp.execute_rule(r, w, cell=(0, 0))
        measured = ops[0] if ops else 0
        print(f"{r.rule_id:30s} | {r.priority:8d} | {str(r.spatial_partitioned):7s} | {measured:4d} ops")

if __name__ == "__main__":
    main()

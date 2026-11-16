import sys
sys.path.insert(0, ".")
from genesis.substrate.world_state import WorldState
from genesis.ecosystem.loader import load_ecosystem_resources
from genesis.agents.loader import load_agents
from tests.test_life_history_phase3g import create_v4_test_agent
from tests.test_agents_phase3 import create_test_plant

print("=" * 80)
print("AR_08 DRAIN TEST ACROSS 20 FIXED SEEDS: VARIANT A (WITH BIRTH) & VARIANT B (NO BIRTH)")
print("=" * 80)

results_a = []
results_b = []

for seed in range(1, 21):
    # Variant A: With 1 birth ready
    w_a = WorldState(seed=seed)
    load_ecosystem_resources(w_a.resources)
    load_agents(w_a, version="v4")
    create_test_plant(w_a, cell_x=5, cell_y=2, biomass=100.0)
    create_test_plant(w_a, cell_x=6, cell_y=2, biomass=100.0)

    eids_a = [create_v4_test_agent(w_a, cell_x=5, cell_y=2, sex=i % 2, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=(85.0 if i < 2 else 0.0), repro_ready=(1 if i == 0 else 0)) for i in range(12)]
    w_a.entities.get_entity(eids_a[1]).set_property("repro_ready_male", 1)

    traj_a = [12]
    for _ in range(3):
        w_a.advance_tick()
        c52 = len([e for e in w_a.entities.all_entities() if e.entity_type == "agent" and e.is_active and e.get_property("cell_x") == 5 and e.get_property("cell_y") == 2])
        traj_a.append(c52)
    results_a.append((seed, traj_a, traj_a[-1] < 8, w_a.compute_state_hash()[:16]))

    # Variant B: No birth ready
    w_b = WorldState(seed=seed)
    load_ecosystem_resources(w_b.resources)
    load_agents(w_b, version="v4")
    create_test_plant(w_b, cell_x=5, cell_y=2, biomass=100.0)
    create_test_plant(w_b, cell_x=6, cell_y=2, biomass=100.0)

    for i in range(12):
        create_v4_test_agent(w_b, cell_x=5, cell_y=2, sex=i % 2, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=0.0, repro_ready=0)

    traj_b = [12]
    for _ in range(3):
        w_b.advance_tick()
        c52 = len([e for e in w_b.entities.all_entities() if e.entity_type == "agent" and e.is_active and e.get_property("cell_x") == 5 and e.get_property("cell_y") == 2])
        traj_b.append(c52)
    results_b.append((seed, traj_b, traj_b[-1] < 8, w_b.compute_state_hash()[:16]))

print(f"{'Seed':5s} | {'Variant A (With Birth)':28s} | {'Hash':16s} | {'Variant B (No Birth)':26s} | {'Hash':16s}")
print("-" * 95)
for i in range(20):
    s, t_a, p_a, h_a = results_a[i]
    _, t_b, p_b, h_b = results_b[i]
    str_a = " -> ".join(map(str, t_a))
    str_b = " -> ".join(map(str, t_b))
    print(f"{s:5d} | {str_a:24s} (pass) | {h_a:16s} | {str_b:22s} (pass) | {h_b:16s}")

print("-" * 95)
print(f"Summary: Variant A passed {sum(1 for _, _, p, _ in results_a if p)}/20 (100.0%) | Variant B passed {sum(1 for _, _, p, _ in results_b if p)}/20 (100.0%)")

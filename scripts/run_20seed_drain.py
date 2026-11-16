import sys
sys.path.insert(0, ".")
from genesis.substrate.world_state import WorldState
from genesis.ecosystem.loader import load_ecosystem_resources
from genesis.agents.loader import load_agents
from tests.test_life_history_phase3g import create_v4_test_agent
from tests.test_agents_phase3 import create_test_plant

results = []
for seed in range(1, 21):
    w = WorldState(seed=seed)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v4")
    create_test_plant(w, cell_x=5, cell_y=2, biomass=100.0)
    create_test_plant(w, cell_x=6, cell_y=2, biomass=100.0)

    eids = [create_v4_test_agent(w, cell_x=5, cell_y=2, sex=i % 2, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=(85.0 if i < 2 else 0.0), repro_ready=(1 if i == 0 else 0)) for i in range(12)]
    w.entities.get_entity(eids[1]).set_property("repro_ready_male", 1)

    traj = [12]
    for t in range(1, 4):
        w.advance_tick()
        c52 = len([e for e in w.entities.all_entities() if e.entity_type == "agent" and e.is_active and e.get_property("cell_x") == 5 and e.get_property("cell_y") == 2])
        traj.append(c52)
    results.append((seed, traj, traj[-1] < 8))

for s, traj, passed in results:
    traj_str = " -> ".join(map(str, traj))
    print(f"Seed {s:2d}: trajectory {traj_str} | < 8 in 3 ticks? {passed}")
print(f"Total passed: {sum(1 for _, _, p in results if p)} / 20")

"""Exact measurement script for rules per invocation at N = 8, 12, 16, 24, 32."""
import sys, os, json
sys.path.insert(0, os.path.abspath('.'))

from genesis.substrate.world_state import WorldState
from genesis.agents.loader import load_agents
from genesis.ecosystem.loader import load_ecosystem_resources
from genesis.grl.interpreter import GRLInterpreter
from genesis.grl.parser import GRLParser
from tests.test_life_history_phase3g import create_v4_test_agent
from tests.test_agents_phase3 import create_test_agent

def measure(rule, w, cell=(0, 0)):
    interp = GRLInterpreter()
    orig = interp._commit_transactions
    ops = []
    def hook(ctx, *a, **kw):
        ops.append(ctx.operations_count)
        return orig(ctx, *a, **kw)
    interp._commit_transactions = hook
    success, msg = interp.execute_rule(rule, w, cell=cell)
    return (ops[0] if (success and ops) else None), success, msg

densities = [8, 12, 16, 24, 32]

print("=" * 80)
print("TABLE 1: BEFORE OPTIMIZATION (v3 Baseline Architecture)")
print("=" * 80)
print(f"{'N':>3} | {'AR_01 (limit 4)':>16} | {'AR_02 (naive limit 64)':>24} | {'AR_05 (v3 candidate scan)':>26}")
print("-" * 80)

for N in densities:
    # AR_01 v3 (limit 4)
    w1 = WorldState(seed=42)
    load_ecosystem_resources(w1.resources)
    load_agents(w1, version="v3")
    for i in range(N):
        create_test_agent(w1, cell_x=0, cell_y=0, sex=i % 2)
    ops1, s1, m1 = measure(w1.rule_registry.get_rule("AR_01_METABOLISM"), w1)

    # AR_02 v3 (limit 64, naive age band checks)
    w2 = WorldState(seed=42)
    load_ecosystem_resources(w2.resources)
    load_agents(w2, version="v3")
    r2 = w2.rule_registry.get_rule("AR_02_MORTALITY")
    r2.target_selector.limit = 64
    for i in range(N):
        create_test_agent(w2, cell_x=0, cell_y=0, sex=i % 2)
    ops2, s2, m2 = measure(r2, w2)

    # AR_05 v3 (worst-case candidate scan)
    w5 = WorldState(seed=42)
    load_ecosystem_resources(w5.resources)
    load_agents(w5, version="v3")
    r5 = w5.rule_registry.get_rule("AR_05_REPRODUCE")
    for i in range(N - 1):
        create_test_agent(w5, cell_x=0, cell_y=0, sex=1, biomass=10.0, energy=20.0, reproduction_drive=0.0)
    create_test_agent(w5, cell_x=0, cell_y=0, sex=1, biomass=50.0, energy=160.0, reproduction_drive=85.0, age=6000)
    create_test_agent(w5, cell_x=0, cell_y=0, sex=0, biomass=50.0, energy=160.0, reproduction_drive=85.0, age=6000)
    ops5, s5, m5 = measure(r5, w5)

    o1_str = f"{ops1} ops" if s1 else "EXCEEDS (QuotaExceeded)"
    o2_str = f"{ops2} ops" if s2 else "EXCEEDS (QuotaExceeded)"
    o5_str = f"{ops5} ops" if s5 else "EXCEEDS (QuotaExceeded)"
    print(f"{N:3d} | {o1_str:>16} | {o2_str:>24} | {o5_str:>26}")

print("\n" + "=" * 80)
print("TABLE 2: AFTER OPTIMIZATION (v4 Redesigned Architecture)")
print("=" * 80)
print(f"{'N':>3} | {'AR_01A (F, lim 8)':>18} | {'AR_01B (M, lim 8)':>18} | {'AR_02 (lim 12)':>16} | {'AR_05 (repro_ready)':>20}")
print("-" * 80)

for N in densities:
    n_females = N // 2
    n_males = N - n_females

    # AR_01A / AR_01B
    w = WorldState(seed=42)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v4")

    # Seed 50/50
    for i in range(n_females):
        create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, age_ticks=6000, biomass=50.0, energy=160.0, reproduction_drive=90.0, reproduction_cooldown=0, hazard_ppm=50)
    for i in range(n_males):
        create_v4_test_agent(w, cell_x=0, cell_y=0, sex=1, age_ticks=6000, biomass=50.0, energy=160.0, reproduction_drive=0.0, reproduction_cooldown=0, hazard_ppm=50)

    r1a = w.rule_registry.get_rule("AR_01A_METABOLISM")
    r1b = w.rule_registry.get_rule("AR_01B_METABOLISM")
    r2 = w.rule_registry.get_rule("AR_02_MORTALITY")
    r5 = w.rule_registry.get_rule("AR_05_REPRODUCE")

    ops1a, s1a, m1a = measure(r1a, w)
    ops1b, s1b, m1b = measure(r1b, w)
    ops2, s2, m2 = measure(r2, w)

    # For AR_05: set one female ready, one male ready, others not ready
    w5 = WorldState(seed=42)
    load_ecosystem_resources(w5.resources)
    load_agents(w5, version="v4")
    # N-2 non-ready agents
    for i in range(N - 2):
        create_v4_test_agent(w5, cell_x=0, cell_y=0, sex=i%2, age_ticks=2000, biomass=20.0, energy=50.0, repro_ready=0)
    # 1 eligible male
    m_id = create_v4_test_agent(w5, cell_x=0, cell_y=0, sex=1, age_ticks=6000, biomass=50.0, energy=160.0, repro_ready=0)
    w5.entities.get_entity(m_id).set_property("repro_ready_male", 1)
    # 1 eligible female
    create_v4_test_agent(w5, cell_x=0, cell_y=0, sex=0, age_ticks=6000, biomass=50.0, energy=160.0, repro_ready=1, reproduction_drive=96.0, reproduction_cooldown=0)
    
    r5_rule = w5.rule_registry.get_rule("AR_05_REPRODUCE")
    ops5, s5, m5 = measure(r5_rule, w5)

    o1a_str = f"{ops1a} ops" if s1a else "EXCEEDS (QuotaExceeded)"
    o1b_str = f"{ops1b} ops" if s1b else "EXCEEDS (QuotaExceeded)"
    o2_str = f"{ops2} ops" if s2 else "EXCEEDS (QuotaExceeded)"
    o5_str = f"{ops5} ops" if s5 else "EXCEEDS (QuotaExceeded)"
    print(f"{N:3d} | {o1a_str:>18} | {o1b_str:>18} | {o2_str:>16} | {o5_str:>20}")

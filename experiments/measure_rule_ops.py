import sys, os
sys.path.insert(0, os.path.abspath('.'))
import json
from genesis.core.arithmetic import FixedPoint
from genesis.substrate.world_state import WorldState
from genesis.agents.loader import load_agents
from genesis.ecosystem.loader import load_ecosystem_resources
from genesis.grl.interpreter import GRLInterpreter
from genesis.grl.parser import GRLParser
from genesis.substrate.properties import PropertyDefinition, PropertyType
from tests.test_agents_phase3 import create_test_agent

def measure_ops(rule, w, cell=(0, 0)):
    interp = GRLInterpreter()
    orig = interp._commit_transactions
    ops = []
    def hook(ctx, *a, **kw):
        ops.append(ctx.operations_count)
        return orig(ctx, *a, **kw)
    interp._commit_transactions = hook
    success, msg = interp.execute_rule(rule, w, cell=cell)
    return (ops[0] if (success and ops) else None), success, msg

print("=" * 70)
print("TABLE 1: BEFORE OPTIMIZATION (v3 Baseline Rules)")
print("=" * 70)
for N in [8, 16, 24, 32]:
    # AR_01 v3
    w = WorldState(seed=42)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v3")
    for i in range(N):
        create_test_agent(w, cell_x=0, cell_y=0, sex=i % 2)
    ops1, s1, _ = measure_ops(w.rule_registry.get_rule("AR_01_METABOLISM"), w)

    # AR_02 v3 naive all-agent evaluation (limit 64)
    w = WorldState(seed=42)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v3")
    for i in range(N):
        create_test_agent(w, cell_x=0, cell_y=0, sex=i % 2)
    r2 = w.rule_registry.get_rule("AR_02_MORTALITY")
    r2.target_selector.limit = 64
    ops2, s2, _ = measure_ops(r2, w)

    # AR_05 v3 worst-case candidate scan
    w = WorldState(seed=42)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v3")
    for i in range(N - 1):
        create_test_agent(w, cell_x=0, cell_y=0, sex=1, biomass=10.0, energy=20.0, reproduction_drive=0.0)
    create_test_agent(w, cell_x=0, cell_y=0, sex=1, biomass=50.0, energy=160.0, reproduction_drive=85.0, age=6000)
    create_test_agent(w, cell_x=0, cell_y=0, sex=0, biomass=50.0, energy=160.0, reproduction_drive=85.0, age=6000)
    ops5, s5, _ = measure_ops(w.rule_registry.get_rule("AR_05_REPRODUCE"), w)

    ar02_str = str(ops2) if s2 else "EXCEEDS (QuotaExceeded)"
    ar05_str = str(ops5) if s5 else "EXCEEDS (QuotaExceeded)"
    print(f"N = {N:2d} agents | AR_01: {ops1:3d} ops | AR_02: {ar02_str:>23s} | AR_05: {ar05_str:>23s}")

print("\n" + "=" * 70)
print("TABLE 2: AFTER OPTIMIZATION (v4 Redesigned Architecture)")
print("=" * 70)

# Build v4 optimized rules
# AR_02: cached hazard_ppm + clean condition
ar02_v4 = {
    "rule_id": "AR_02_MORTALITY",
    "name": "Agent Starvation and Actuarial Senescence Mortality",
    "version": "2.0.0",
    "author": "genesis_phase3g",
    "priority": 85,
    "spatial_partitioned": True,
    "target_selector": {
        "entity_type": "agent",
        "limit": 12  # Guaranteed cap of 12 agents per cell
    },
    "preconditions": [],
    "effects": [
        {
            "op": "IF",
            "condition": {
                "op": "OR",
                "left": {
                    "op": "OR",
                    "left": {
                        "op": "LESS_THAN_OR_EQUAL",
                        "left": {"op": "GET_PROPERTY", "entity": "target", "property": "energy"},
                        "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.000000"}
                    },
                    "right": {
                        "op": "GREATER_THAN_OR_EQUAL",
                        "left": {"op": "GET_PROPERTY", "entity": "target", "property": "hunger"},
                        "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "100.000000"}
                    }
                },
                "right": {
                    "op": "OR",
                    "left": {
                        "op": "GREATER_THAN_OR_EQUAL",
                        "left": {"op": "GET_PROPERTY", "entity": "target", "property": "thirst"},
                        "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "100.000000"}
                    },
                    "right": {
                        "op": "LESS_THAN",
                        "left": {"op": "RANDOM_INT", "min": 0, "max": 999999},
                        "right": {"op": "GET_PROPERTY", "entity": "target", "property": "hazard_ppm"}
                    }
                }
            },
            "then": [
                {
                    "op": "PRODUCE_RESOURCE",
                    "pool": "detritus",
                    "amount": {"op": "GET_PROPERTY", "entity": "target", "property": "biomass"}
                },
                {"op": "DESTROY_ENTITY", "entity": "target"}
            ],
            "else": []
        }
    ]
}

# AR_05: repro_ready flag (4 ops per non-matching candidate)
with open("genesis/agents/data/rules/AR_05_REPRODUCE.json", "r", encoding="utf-8") as f:
    ar05_v4 = json.load(f)

ar05_v4["target_selector"]["filter"] = {
    "op": "EQUALS",
    "left": {"op": "GET_PROPERTY", "entity": "target", "property": "repro_ready"},
    "right": {"op": "LITERAL", "type": "INT64", "value": "1"}
}

parser = GRLParser()
rule_ar02_v4 = parser.parse_rule(ar02_v4)
rule_ar05_v4 = parser.parse_rule(ar05_v4)

for N in [8, 16, 24, 32]:
    # AR_01 with limit 4 (applied to every living agent up to cell action cap)
    w = WorldState(seed=42)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v3")
    for i in range(N):
        create_test_agent(w, cell_x=0, cell_y=0, sex=i % 2)
    ops1, s1, _ = measure_ops(w.rule_registry.get_rule("AR_01_METABOLISM"), w)

    # AR_02 v4 with limit 12 (evaluates every agent up to N_cap = 12)
    # At N=8: evaluates all 8 agents. At N >= 16: evaluates 12 agents.
    w = WorldState(seed=42)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v3")
    w.schema_registry.get_schema("agent").add_property(
        PropertyDefinition(name="hazard_ppm", prop_type=PropertyType.INT64, default_value=5)
    )
    for i in range(N):
        eid = create_test_agent(w, cell_x=0, cell_y=0, sex=i % 2, energy=100.0, hunger=0.0, thirst=0.0)
        w.entities.get_entity(eid).set_property("hazard_ppm", 50)
    ops2, s2, _ = measure_ops(rule_ar02_v4, w)

    # AR_05 v4 with repro_ready flag
    w = WorldState(seed=42)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v3")
    w.schema_registry.get_schema("agent").add_property(
        PropertyDefinition(name="repro_ready", prop_type=PropertyType.INT64, default_value=0)
    )
    for i in range(N - 1):
        eid = create_test_agent(w, cell_x=0, cell_y=0, sex=1)
        w.entities.get_entity(eid).set_property("repro_ready", 0)
    f_eid = create_test_agent(w, cell_x=0, cell_y=0, sex=0, biomass=50.0, energy=160.0, reproduction_drive=85.0, age=6000)
    w.entities.get_entity(f_eid).set_property("repro_ready", 1)
    m_eid = create_test_agent(w, cell_x=0, cell_y=0, sex=1, biomass=50.0, energy=160.0, reproduction_drive=85.0, age=6000)
    w.entities.get_entity(m_eid).set_property("repro_ready", 0)

    ops5, s5, _ = measure_ops(rule_ar05_v4, w)
    ar05_str = str(ops5) if s5 else "EXCEEDS (QuotaExceeded)"

    print(f"N = {N:2d} agents | AR_01: {ops1:3d} ops | AR_02: {ops2:3d} ops (evaluated min(N,12)) | AR_05: {ar05_str:>23s}")

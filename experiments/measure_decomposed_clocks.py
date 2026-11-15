"""Measure exact operations per invocation for decomposed clock rules at N = 8, 12, 16, 24, 32."""
import sys, os, json
sys.path.insert(0, os.path.abspath('.'))

from genesis.substrate.world_state import WorldState
from genesis.agents.loader import load_agents
from genesis.ecosystem.loader import load_ecosystem_resources
from genesis.grl.interpreter import GRLInterpreter
from genesis.grl.parser import GRLParser
from tests.test_life_history_phase3g import create_v4_test_agent
from tests.test_agents_phase3 import create_test_agent

# 1. AR_01A_AGING_LIFESTAGE
ar_01a_def = {
    "rule_id": "AR_01A_AGING_LIFESTAGE",
    "name": "Agent Chronological Aging and Lifestage Transitions",
    "version": "2.0.0",
    "author": "genesis_phase3g",
    "priority": 95,
    "spatial_partitioned": True,
    "target_selector": {
        "entity_type": "agent",
        "limit": 16,
        "filter": {
            "op": "EQUALS",
            "left": {"op": "GET_PROPERTY", "entity": "target", "property": "is_alive"},
            "right": {"op": "LITERAL", "type": "INT64", "value": "1"}
        }
    },
    "preconditions": [],
    "effects": [
        {
            "op": "ADJUST_PROPERTY",
            "entity": "target",
            "property": "age_ticks",
            "delta": {"op": "LITERAL", "type": "INT64", "value": "1"}
        },
        {
            "op": "SET_PROPERTY",
            "entity": "target",
            "property": "action_taken",
            "value": {"op": "LITERAL", "type": "INT64", "value": "0"}
        },
        {
            "op": "IF",
            "condition": {
                "op": "GREATER_THAN",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "reproduction_cooldown"},
                "right": {"op": "LITERAL", "type": "INT64", "value": "0"}
            },
            "then": [
                {
                    "op": "ADJUST_PROPERTY",
                    "entity": "target",
                    "property": "reproduction_cooldown",
                    "delta": {"op": "LITERAL", "type": "INT64", "value": "-1"}
                }
            ],
            "else": []
        },
        {
            "op": "IF",
            "condition": {
                "op": "EQUALS",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"},
                "right": {"op": "LITERAL", "type": "INT64", "value": "5475"}
            },
            "then": [
                {"op": "SET_PROPERTY", "entity": "target", "property": "hazard_ppm", "value": {"op": "LITERAL", "type": "INT64", "value": "50"}},
                {
                    "op": "IF",
                    "condition": {
                        "op": "EQUALS",
                        "left": {"op": "GET_PROPERTY", "entity": "target", "property": "sex"},
                        "right": {"op": "LITERAL", "type": "INT64", "value": "1"}
                    },
                    "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "repro_ready_male", "value": {"op": "LITERAL", "type": "INT64", "value": "1"}}],
                    "else": []
                }
            ],
            "else": []
        },
        {
            "op": "IF",
            "condition": {
                "op": "EQUALS",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"},
                "right": {"op": "LITERAL", "type": "INT64", "value": "16425"}
            },
            "then": [
                {"op": "SET_PROPERTY", "entity": "target", "property": "hazard_ppm", "value": {"op": "LITERAL", "type": "INT64", "value": "250"}},
                {
                    "op": "IF",
                    "condition": {
                        "op": "EQUALS",
                        "left": {"op": "GET_PROPERTY", "entity": "target", "property": "sex"},
                        "right": {"op": "LITERAL", "type": "INT64", "value": "1"}
                    },
                    "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "repro_ready_male", "value": {"op": "LITERAL", "type": "INT64", "value": "0"}}],
                    "else": []
                }
            ],
            "else": []
        },
        {
            "op": "IF",
            "condition": {
                "op": "EQUALS",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"},
                "right": {"op": "LITERAL", "type": "INT64", "value": "25550"}
            },
            "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "hazard_ppm", "value": {"op": "LITERAL", "type": "INT64", "value": "1000"}}],
            "else": []
        },
        {
            "op": "IF",
            "condition": {
                "op": "EQUALS",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"},
                "right": {"op": "LITERAL", "type": "INT64", "value": "36500"}
            },
            "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "hazard_ppm", "value": {"op": "LITERAL", "type": "INT64", "value": "1000000"}}],
            "else": []
        }
    ]
}

# 2. AR_01B_METABOLISM_ENERGY
ar_01b_def = {
    "rule_id": "AR_01B_METABOLISM_ENERGY",
    "name": "Agent Basal Respiration and Biomass Catabolism",
    "version": "2.0.0",
    "author": "genesis_phase3g",
    "priority": 94,
    "spatial_partitioned": True,
    "target_selector": {
        "entity_type": "agent",
        "limit": 16,
        "filter": {
            "op": "EQUALS",
            "left": {"op": "GET_PROPERTY", "entity": "target", "property": "is_alive"},
            "right": {"op": "LITERAL", "type": "INT64", "value": "1"}
        }
    },
    "preconditions": [],
    "effects": [
        {
            "op": "IF",
            "condition": {
                "op": "GREATER_THAN_OR_EQUAL",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "energy"},
                "right": {"op": "GET_PROPERTY", "entity": "target", "property": "metabolic_rate"}
            },
            "then": [
                {
                    "op": "ADJUST_PROPERTY",
                    "entity": "target",
                    "property": "energy",
                    "delta": {"op": "NEG", "operand": {"op": "GET_PROPERTY", "entity": "target", "property": "metabolic_rate"}}
                }
            ],
            "else": [
                {"op": "SET_PROPERTY", "entity": "target", "property": "energy", "value": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.000000"}}
            ]
        },
        {
            "op": "IF",
            "condition": {
                "op": "GREATER_THAN_OR_EQUAL",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "biomass"},
                "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.100000"}
            },
            "then": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "biomass", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "-0.100000"}},
                {"op": "PRODUCE_RESOURCE", "pool": "detritus", "amount": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.100000"}}
            ],
            "else": [
                {"op": "PRODUCE_RESOURCE", "pool": "detritus", "amount": {"op": "GET_PROPERTY", "entity": "target", "property": "biomass"}},
                {"op": "SET_PROPERTY", "entity": "target", "property": "biomass", "value": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.000000"}}
            ]
        }
    ]
}

# 3. AR_01C_NEEDS_GROWTH
ar_01c_def = {
    "rule_id": "AR_01C_NEEDS_GROWTH",
    "name": "Agent Hunger Thirst and Fatigue Accumulation",
    "version": "2.0.0",
    "author": "genesis_phase3g",
    "priority": 93,
    "spatial_partitioned": True,
    "target_selector": {
        "entity_type": "agent",
        "limit": 16,
        "filter": {
            "op": "EQUALS",
            "left": {"op": "GET_PROPERTY", "entity": "target", "property": "is_alive"},
            "right": {"op": "LITERAL", "type": "INT64", "value": "1"}
        }
    },
    "preconditions": [],
    "effects": [
        {"op": "ADJUST_PROPERTY", "entity": "target", "property": "hunger", "delta": {"op": "GET_PROPERTY", "entity": "target", "property": "metabolic_rate"}},
        {"op": "ADJUST_PROPERTY", "entity": "target", "property": "thirst", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "1.000000"}},
        {"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.500000"}}
    ]
}

# 4. AR_01D_FERTILITY_DRIVE
ar_01d_def = {
    "rule_id": "AR_01D_FERTILITY_DRIVE",
    "name": "Female Reproduction Drive and Readiness Evaluation",
    "version": "2.0.0",
    "author": "genesis_phase3g",
    "priority": 92,
    "spatial_partitioned": True,
    "target_selector": {
        "entity_type": "agent",
        "limit": 16,
        "filter": {
            "op": "AND",
            "left": {
                "op": "EQUALS",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "is_alive"},
                "right": {"op": "LITERAL", "type": "INT64", "value": "1"}
            },
            "right": {
                "op": "EQUALS",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "sex"},
                "right": {"op": "LITERAL", "type": "INT64", "value": "0"}
            }
        }
    },
    "preconditions": [],
    "effects": [
        {
            "op": "IF",
            "condition": {
                "op": "AND",
                "left": {
                    "op": "GREATER_THAN_OR_EQUAL",
                    "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"},
                    "right": {"op": "LITERAL", "type": "INT64", "value": "5475"}
                },
                "right": {
                    "op": "LESS_THAN",
                    "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"},
                    "right": {"op": "LITERAL", "type": "INT64", "value": "16425"}
                }
            },
            "then": [
                {
                    "op": "ADJUST_PROPERTY",
                    "entity": "target",
                    "property": "reproduction_drive",
                    "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.080000"}
                },
                {
                    "op": "IF",
                    "condition": {
                        "op": "AND",
                        "left": {
                            "op": "AND",
                            "left": {
                                "op": "GREATER_THAN_OR_EQUAL",
                                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "reproduction_drive"},
                                "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "80.000000"}
                            },
                            "right": {
                                "op": "LESS_THAN_OR_EQUAL",
                                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "reproduction_cooldown"},
                                "right": {"op": "LITERAL", "type": "INT64", "value": "0"}
                            }
                        },
                        "right": {
                            "op": "AND",
                            "left": {
                                "op": "GREATER_THAN_OR_EQUAL",
                                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "energy"},
                                "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "150.000000"}
                            },
                            "right": {
                                "op": "GREATER_THAN_OR_EQUAL",
                                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "biomass"},
                                "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "45.000000"}
                            }
                        }
                    },
                    "then": [
                        {"op": "SET_PROPERTY", "entity": "target", "property": "repro_ready", "value": {"op": "LITERAL", "type": "INT64", "value": "1"}}
                    ],
                    "else": [
                        {"op": "SET_PROPERTY", "entity": "target", "property": "repro_ready", "value": {"op": "LITERAL", "type": "INT64", "value": "0"}}
                    ]
                }
            ],
            "else": [
                {"op": "SET_PROPERTY", "entity": "target", "property": "repro_ready", "value": {"op": "LITERAL", "type": "INT64", "value": "0"}}
            ]
        }
    ]
}

# 5. AR_02_MORTALITY (limit 16)
ar_02_def = {
    "rule_id": "AR_02_MORTALITY",
    "name": "Agent Starvation and Actuarial Senescence Mortality",
    "version": "2.0.0",
    "author": "genesis_phase3g",
    "priority": 85,
    "spatial_partitioned": True,
    "target_selector": {
        "entity_type": "agent",
        "limit": 16,
        "filter": {
            "op": "EQUALS",
            "left": {"op": "GET_PROPERTY", "entity": "target", "property": "is_alive"},
            "right": {"op": "LITERAL", "type": "INT64", "value": "1"}
        }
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
                {"op": "PRODUCE_RESOURCE", "pool": "detritus", "amount": {"op": "GET_PROPERTY", "entity": "target", "property": "biomass"}},
                {"op": "DESTROY_ENTITY", "entity": "target"}
            ],
            "else": []
        }
    ]
}

parser = GRLParser()
r_01a = parser.parse_rule(ar_01a_def)
r_01b = parser.parse_rule(ar_01b_def)
r_01c = parser.parse_rule(ar_01c_def)
r_01d = parser.parse_rule(ar_01d_def)
r_02  = parser.parse_rule(ar_02_def)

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
print("=" * 95)
print(f"{'N':>3} | {'AR_01A (Aging)':>15} | {'AR_01B (Energy)':>15} | {'AR_01C (Needs)':>15} | {'AR_01D (Fertility)':>18} | {'AR_02 (Mortality)':>17}")
print("=" * 95)

for N in densities:
    w = WorldState(seed=42)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v4")

    for i in range(N):
        create_v4_test_agent(
            w, cell_x=0, cell_y=0,
            sex=i%2, age_ticks=6000,
            biomass=50.0, energy=160.0,
            hunger=10.0, thirst=10.0, fatigue=10.0,
            reproduction_drive=85.0, reproduction_cooldown=0,
            hazard_ppm=50, repro_ready=0
        )

    op_01a, s_01a, _ = measure(r_01a, w)
    op_01b, s_01b, _ = measure(r_01b, w)
    op_01c, s_01c, _ = measure(r_01c, w)
    op_01d, s_01d, _ = measure(r_01d, w)
    op_02, s_02, _ = measure(r_02, w)

    str_01a = f"{op_01a} ops" if s_01a else "EXCEEDS"
    str_01b = f"{op_01b} ops" if s_01b else "EXCEEDS"
    str_01c = f"{op_01c} ops" if s_01c else "EXCEEDS"
    str_01d = f"{op_01d} ops" if s_01d else "EXCEEDS"
    str_02  = f"{op_02} ops"  if s_02  else "EXCEEDS"

    print(f"{N:3d} | {str_01a:>15} | {str_01b:>15} | {str_01c:>15} | {str_01d:>18} | {str_02:>17}")

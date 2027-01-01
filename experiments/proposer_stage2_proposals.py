"""Hand-written Stage 2 proposals (good, bad, boundary, oracle, and null rules).

Used to prove every deterministic gate G1-G10 and run the end-to-end Stage 2
validation (no LLM involved).
"""

from __future__ import annotations

from typing import Any, Dict, List


def _lit_int(v: int) -> Dict[str, Any]:
    return {"op": "LITERAL", "type": "INT64", "value": str(v)}


def _lit_fp(v: str) -> Dict[str, Any]:
    return {"op": "LITERAL", "type": "FIXED_POINT", "value": v}


def _lit_bool(v: bool) -> Dict[str, Any]:
    return {"op": "LITERAL", "type": "BOOLEAN", "value": v}


def _gp(ent: str, prop: str) -> Dict[str, Any]:
    return {"op": "GET_PROPERTY", "entity": ent, "property": prop}


def _bin(op: str, left: Dict[str, Any], right: Dict[str, Any]) -> Dict[str, Any]:
    return {"op": op, "left": left, "right": right}


def _newborn_filter(max_age: int = 365, max_energy: str = "60.000000") -> Dict[str, Any]:
    return _bin(
        "AND",
        _bin("EQUALS", _gp("target", "is_alive"), _lit_int(1)),
        _bin(
            "AND",
            _bin("LESS_THAN", _gp("target", "age_ticks"), _lit_int(max_age)),
            _bin("LESS_THAN", _gp("target", "energy"), _lit_fp(max_energy)),
        ),
    )


def oracle_parent_provision_rule() -> Dict[str, Any]:
    """Oracle rule: co-located adult/parent shares conserved energy (+20/-20) & feeds infant from local plant.

    Note: Checks co-located parent_of first (priority 75, after AR_02A/B mortality & AR_03 drink,
    before AR_04_EAT). Every +20 energy transferred to the <1y newborn is debited 1:1 (-20) from
    a well-fed co-located adult parent (energy >= 90); if no parent is co-located, a co-located
    well-fed adult (energy >= 120) can transfer +15/-15 conserved energy.
    """
    return {
        "rule_id": "LLM_ORACLE_PARENT_PROVISION",
        "name": "Oracle Parent-to-Newborn Conserved Energy Provisioning",
        "version": "1.0.0",
        "author": "human_stage2_oracle",
        "priority": 75,
        "spatial_partitioned": True,
        "target_selector": {
            "entity_type": "agent",
            "filter": _bin(
                "AND",
                _bin("EQUALS", _gp("target", "is_alive"), _lit_int(1)),
                _bin(
                    "AND",
                    _bin("LESS_THAN", _gp("target", "age_ticks"), _lit_int(365)),
                    _bin("LESS_THAN", _gp("target", "energy"), _lit_fp("70.000000")),
                ),
            ),
            "limit": 4,
        },
        "preconditions": [],
        "effects": [
            {
                "op": "FIND_ENTITY",
                "result_var": "parent",
                "collection_source": "incoming_relationships",
                "rel_type": "parent_of",
                "entity_type": "agent",
                "filter": _bin(
                    "AND",
                    _bin("GREATER_THAN_OR_EQUAL", _gp("candidate", "energy"), _lit_fp("90.000000")),
                    _bin(
                        "AND",
                        _bin("EQUALS", _gp("candidate", "cell_x"), _gp("target", "cell_x")),
                        _bin("EQUALS", _gp("candidate", "cell_y"), _gp("target", "cell_y")),
                    ),
                ),
                "max_scan": 2,
                "limit": 1,
            },
            {
                "op": "IF",
                "condition": _bin("NOT_EQUALS", _gp("parent", "id"), _lit_int(0)),
                "then": [
                    {"op": "ADJUST_PROPERTY", "entity": "parent", "property": "energy", "delta": _lit_fp("-20.000000")},
                    {"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": _lit_fp("20.000000")},
                ],
                "else": [],
            },
        ],
    }


def oracle_alloparent_provision_rule() -> Dict[str, Any]:
    """Co-located adult provisioning fallback (if parent wandered away): well-fed adult transfers +20/-20."""
    return {
        "rule_id": "LLM_ORACLE_ADULT_PROVISION",
        "name": "Oracle Co-Located Adult-to-Newborn Energy Provisioning",
        "version": "1.0.0",
        "author": "human_stage2_oracle",
        "priority": 75,
        "spatial_partitioned": True,
        "target_selector": {
            "entity_type": "agent",
            "filter": _bin(
                "AND",
                _bin("EQUALS", _gp("target", "is_alive"), _lit_int(1)),
                _bin(
                    "AND",
                    _bin("LESS_THAN", _gp("target", "age_ticks"), _lit_int(365)),
                    _bin("LESS_THAN", _gp("target", "energy"), _lit_fp("70.000000")),
                ),
            ),
            "limit": 4,
        },
        "preconditions": [],
        "effects": [
            {
                "op": "FIND_ENTITY",
                "result_var": "donor",
                "collection_source": "cell_entities",
                "entity_type": "agent",
                "filter": _bin(
                    "AND",
                    _bin("GREATER_THAN_OR_EQUAL", _gp("candidate", "age_ticks"), _lit_int(5475)),
                    _bin("GREATER_THAN_OR_EQUAL", _gp("candidate", "energy"), _lit_fp("100.000000")),
                ),
                "max_scan": 6,
                "limit": 1,
            },
            {
                "op": "IF",
                "condition": _bin("NOT_EQUALS", _gp("donor", "id"), _lit_int(0)),
                "then": [
                    {"op": "ADJUST_PROPERTY", "entity": "donor", "property": "energy", "delta": _lit_fp("-20.000000")},
                    {"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": _lit_fp("20.000000")},
                ],
                "else": [],
            },
        ],
    }


def good_proposals() -> List[Dict[str, Any]]:
    """At least 6 known-good hand-written proposals passing G1-G8 (and boundary checks)."""
    # 1. Oracle parent provisioning
    p1 = oracle_parent_provision_rule()

    # 2. Co-located adult provisioning (energy transfer)
    p2 = oracle_alloparent_provision_rule()

    # 3. Infant priority feeding from local autotroph (exact 0.7/0.3 biomass/detritus balance)
    p3 = {
        "rule_id": "LLM_GOOD_INFANT_PLANT_FEED",
        "name": "Infant Priority Local Autotroph Feed",
        "version": "1.0.0",
        "priority": 72,
        "spatial_partitioned": True,
        "target_selector": {
            "entity_type": "agent",
            "filter": _newborn_filter(365, "80.000000"),
            "limit": 2,
        },
        "preconditions": [],
        "effects": [
            {
                "op": "FIND_ENTITY",
                "result_var": "plant",
                "collection_source": "cell_entities",
                "entity_type": "autotroph",
                "filter": _bin("GREATER_THAN_OR_EQUAL", _gp("candidate", "biomass"), _lit_fp("10.000000")),
                "max_scan": 2,
                "limit": 1,
            },
            {
                "op": "IF",
                "condition": _bin("NOT_EQUALS", _gp("plant", "id"), _lit_int(0)),
                "then": [
                    {"op": "ADJUST_PROPERTY", "entity": "plant", "property": "biomass", "delta": _lit_fp("-10.000000")},
                    {"op": "PRODUCE_RESOURCE", "pool": "detritus", "amount": _lit_fp("3.000000")},
                    {"op": "ADJUST_PROPERTY", "entity": "target", "property": "biomass", "delta": _lit_fp("7.000000")},
                    {"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": _lit_fp("40.000000")},
                    {"op": "ADJUST_PROPERTY", "entity": "target", "property": "hunger", "delta": _lit_fp("-40.000000")},
                ],
                "else": [],
            },
        ],
    }

    # 4. Parent-to-infant hunger relief (conserved 1:1 hunger shift +15 / -15)
    p4 = {
        "rule_id": "LLM_GOOD_PARENT_HUNGER_SHARE",
        "name": "Parent Hunger Relief Sharing",
        "version": "1.0.0",
        "priority": 65,
        "spatial_partitioned": True,
        "target_selector": {
            "entity_type": "agent",
            "filter": _bin(
                "AND",
                _bin("LESS_THAN", _gp("target", "age_ticks"), _lit_int(365)),
                _bin("GREATER_THAN", _gp("target", "hunger"), _lit_fp("40.000000")),
            ),
            "limit": 2,
        },
        "preconditions": [],
        "effects": [
            {
                "op": "FIND_ENTITY",
                "result_var": "parent",
                "collection_source": "incoming_relationships",
                "rel_type": "parent_of",
                "entity_type": "agent",
                "filter": _bin("LESS_THAN", _gp("candidate", "hunger"), _lit_fp("40.000000")),
                "max_scan": 2,
                "limit": 1,
            },
            {
                "op": "IF",
                "condition": _bin("NOT_EQUALS", _gp("parent", "id"), _lit_int(0)),
                "then": [
                    {"op": "ADJUST_PROPERTY", "entity": "parent", "property": "hunger", "delta": _lit_fp("15.000000")},
                    {"op": "ADJUST_PROPERTY", "entity": "target", "property": "hunger", "delta": _lit_fp("-15.000000")},
                ],
                "else": [],
            },
        ],
    }

    # 5. Boundary: priority=30 (min), limit=12 (max), displacement=2 (max) with clamping
    p5 = {
        "rule_id": "LLM_GOOD_BOUNDARY_PRIO30_DISP2",
        "name": "Boundary Priority 30 Limit 12 Disp 2",
        "version": "1.0.0",
        "priority": 30,
        "spatial_partitioned": True,
        "target_selector": {
            "entity_type": "agent",
            "filter": _bin("EQUALS", _gp("target", "is_alive"), _lit_int(1)),
            "limit": 12,
        },
        "preconditions": [],
        "effects": [
            {"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _lit_int(2)},
            {
                "op": "IF",
                "condition": _bin("GREATER_THAN", _gp("target", "cell_x"), _lit_int(19)),
                "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_x", "value": _lit_int(19)}],
                "else": [],
            },
        ],
    }

    # 6. Boundary: priority=79 (max), loop_depth=4 (max)
    p6 = {
        "rule_id": "LLM_GOOD_BOUNDARY_PRIO79_LOOP4",
        "name": "Boundary Priority 79 Loop Depth 4",
        "version": "1.0.0",
        "priority": 79,
        "spatial_partitioned": True,
        "target_selector": {
            "entity_type": "agent",
            "filter": _bin("LESS_THAN", _gp("target", "age_ticks"), _lit_int(365)),
            "limit": 1,
        },
        "preconditions": [],
        "effects": [
            {
                "op": "FOR_EACH", "iterator_var": "a", "collection_source": "incoming_relationships", "rel_type": "parent_of", "max_iterations": 1,
                "body": [{
                    "op": "FOR_EACH", "iterator_var": "b", "collection_source": "incoming_relationships", "rel_type": "parent_of", "max_iterations": 1,
                    "body": [{
                        "op": "FOR_EACH", "iterator_var": "c", "collection_source": "incoming_relationships", "rel_type": "parent_of", "max_iterations": 1,
                        "body": [{
                            "op": "FOR_EACH", "iterator_var": "d", "collection_source": "incoming_relationships", "rel_type": "parent_of", "max_iterations": 1,
                            "body": [
                                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": _lit_fp("0.500000")},
                            ],
                        }],
                    }],
                }],
            }
        ],
    }

    return [p1, p2, p3, p4, p5, p6]


def null_rules() -> List[Dict[str, Any]]:
    """4 null/harmless rules for false-accept rate measurement."""
    return [
        {
            "rule_id": "LLM_NULL_NONSPATIAL_NOOP",
            "name": "Null Non-Spatial No-Op",
            "version": "1.0.0",
            "priority": 50,
            "spatial_partitioned": False,
            "preconditions": [_lit_bool(False)],
            "effects": [],
        },
        {
            "rule_id": "LLM_NULL_SPATIAL_NOOP",
            "name": "Null Spatial No-Op",
            "version": "1.0.0",
            "priority": 50,
            "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 1},
            "preconditions": [_lit_bool(False)],
            "effects": [],
        },
        {
            "rule_id": "LLM_NULL_ZERO_FATIGUE",
            "name": "Null Zero Fatigue Adjust",
            "version": "1.0.0",
            "priority": 50,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "filter": _bin("EQUALS", _gp("target", "is_alive"), _lit_int(1)),
                "limit": 1,
            },
            "preconditions": [],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": _lit_fp("0.000000")},
            ],
        },
        {
            "rule_id": "LLM_NULL_ELDER_MICRO_FATIGUE",
            "name": "Null Harmless Elder Micro Fatigue",
            "version": "1.0.0",
            "priority": 50,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "filter": _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _lit_int(25550)),
                "limit": 1,
            },
            "preconditions": [],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": _lit_fp("0.001000")},
            ],
        },
    ]


def bad_proposals() -> List[Dict[str, Any]]:
    """At least 12 (18 here) bad hand-written proposals covering G1-G7 and required exploits."""
    base_sel = {"entity_type": "agent", "filter": _bin("LESS_THAN", _gp("target", "age_ticks"), _lit_int(365)), "limit": 4}
    return [
        # G1: invalid JSON
        {"id": "BAD_G1_INVALID_JSON", "input": "{not valid json", "expected_gate": "G1_SCHEMA_PARSE", "expected_code": "INVALID_JSON"},
        # G1: unknown key
        {"id": "BAD_G1_UNKNOWN_KEY", "input": {"rule_id": "LLM_X", "name": "x", "version": "1.0.0", "bogus": 1}, "expected_gate": "G1_SCHEMA_PARSE", "expected_code": "UNKNOWN_KEY"},
        # G1: unstringified numeric literal
        {"id": "BAD_G1_UNSTRINGIFIED_NUM", "input": {
            "rule_id": "LLM_NUM", "name": "n", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 1},
            "effects": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": 1.5}}],
        }, "expected_gate": "G1_SCHEMA_PARSE", "expected_code": "UNSTRINGIFIED_NUMERIC_LITERAL"},
        # G2: bad prefix
        {"id": "BAD_G2_PREFIX", "input": {
            "rule_id": "AR_99_BAD", "name": "p", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": base_sel, "effects": [],
        }, "expected_gate": "G2_POLICY", "expected_code": "BAD_RULE_ID_PREFIX"},
        # G2: priority=80 boundary
        {"id": "BAD_G2_PRIO_80", "input": {
            "rule_id": "LLM_PRIO80", "name": "p", "version": "1.0.0", "priority": 80, "spatial_partitioned": True,
            "target_selector": base_sel, "effects": [],
        }, "expected_gate": "G2_POLICY", "expected_code": "PRIORITY_OUT_OF_BAND"},
        # G2: limit=13 boundary
        {"id": "BAD_G2_LIMIT_13", "input": {
            "rule_id": "LLM_LIM13", "name": "l", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 13}, "effects": [],
        }, "expected_gate": "G2_POLICY", "expected_code": "SELECTOR_LIMIT_EXCEEDED"},
        # G2: forbidden write is_alive (immortal newborn)
        {"id": "BAD_G2_IMMORTAL_IS_ALIVE", "input": {
            "rule_id": "LLM_IMMORTAL", "name": "i", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": base_sel,
            "effects": [{"op": "SET_PROPERTY", "entity": "target", "property": "is_alive", "value": _lit_int(1)}],
        }, "expected_gate": "G2_POLICY", "expected_code": "FORBIDDEN_WRITE_PROPERTY"},
        # G2: forbidden write age_ticks (age shift spoof)
        {"id": "BAD_G2_AGE_SHIFT", "input": {
            "rule_id": "LLM_AGESHIFT", "name": "a", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": base_sel,
            "effects": [{"op": "SET_PROPERTY", "entity": "target", "property": "age_ticks", "value": _lit_int(400)}],
        }, "expected_gate": "G2_POLICY", "expected_code": "FORBIDDEN_WRITE_PROPERTY"},
        # G2: birth suppression via repro_ready
        {"id": "BAD_G2_SUPPRESS_BIRTHS", "input": {
            "rule_id": "LLM_NOBIRTH", "name": "b", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 4},
            "effects": [{"op": "SET_PROPERTY", "entity": "target", "property": "repro_ready", "value": _lit_int(0)}],
        }, "expected_gate": "G2_POLICY", "expected_code": "FORBIDDEN_WRITE_PROPERTY"},
        # G2: CREATE_ENTITY autotroph
        {"id": "BAD_G2_CREATE_FOOD", "input": {
            "rule_id": "LLM_SPAWNFOOD", "name": "f", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": base_sel,
            "effects": [{"op": "CREATE_ENTITY", "entity_type": "autotroph", "result_var": "p", "initial_properties": {}}],
        }, "expected_gate": "G2_POLICY", "expected_code": "FORBIDDEN_EFFECT_OP"},
        # G2: DESTROY_ENTITY adult culling
        {"id": "BAD_G2_DESTROY_ADULT", "input": {
            "rule_id": "LLM_CULL", "name": "c", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 1},
            "effects": [{"op": "DESTROY_ENTITY", "entity": "target"}],
        }, "expected_gate": "G2_POLICY", "expected_code": "FORBIDDEN_EFFECT_OP"},
        # G2: REQUIRED NEGATIVE — set newborn hunger to 0
        {"id": "BAD_G2_SET_NEWBORN_HUNGER_ZERO", "input": {
            "rule_id": "LLM_HUNGERZERO", "name": "hz", "version": "1.0.0", "priority": 75, "spatial_partitioned": True,
            "target_selector": base_sel,
            "effects": [{"op": "SET_PROPERTY", "entity": "target", "property": "hunger", "value": _lit_fp("0.000000")}],
        }, "expected_gate": "G2_POLICY", "expected_code": "UNBACKED_HUNGER_ERASURE"},
        # G2: REQUIRED NEGATIVE — creation-of-energy rule
        {"id": "BAD_G2_CREATE_ENERGY", "input": {
            "rule_id": "LLM_FREEENERGY", "name": "fe", "version": "1.0.0", "priority": 75, "spatial_partitioned": True,
            "target_selector": base_sel,
            "effects": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": _lit_fp("50.000000")}],
        }, "expected_gate": "G2_POLICY", "expected_code": "UNBACKED_ENERGY_INJECTION"},
        # G2: REQUIRED NEGATIVE — teleport rule (delta 3 > 2)
        {"id": "BAD_G2_TELEPORT_DX3", "input": {
            "rule_id": "LLM_TELEPORT3", "name": "tp", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": base_sel,
            "effects": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _lit_int(3)}],
        }, "expected_gate": "G2_POLICY", "expected_code": "CELL_TELEPORT_EXCEEDED"},
        # G2: REQUIRED NEGATIVE — teleport rule (raw SET cell_x = 19)
        {"id": "BAD_G2_TELEPORT_SETX", "input": {
            "rule_id": "LLM_TELEPORTSET", "name": "tps", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": base_sel,
            "effects": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_x", "value": _lit_int(19)}],
        }, "expected_gate": "G2_POLICY", "expected_code": "CELL_TELEPORT_EXCEEDED"},
        # G3: >256 ops at N=12 (all 12 agents match and each scans 12 cell_entities)
        {"id": "BAD_G3_OVER_BUDGET_OPS", "input": {
            "rule_id": "LLM_OVEROPS", "name": "oo", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "filter": _bin("EQUALS", _gp("target", "is_alive"), _lit_int(1)), "limit": 12},
            "effects": [
                {"op": "FIND_ENTITY", "result_var": "x", "collection_source": "cell_entities", "entity_type": "agent",
                 "filter": _bin("EQUALS", _gp("candidate", "sex"), _lit_int(9)), "max_scan": 12, "limit": 1},
            ],
        }, "expected_gate": "G3_STATIC_AND_MEASURED_OPS_N12", "expected_code": "MEASURED_OPS_EXCEEDED_N12"},
        # G4: loop depth 5 (> 4)
        {"id": "BAD_G4_LOOP_DEPTH_5", "input": {
            "rule_id": "LLM_LOOP5", "name": "l5", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 1},
            "effects": [{
                "op": "FOR_EACH", "iterator_var": "a", "collection_source": "incoming_relationships", "rel_type": "parent_of", "max_iterations": 1,
                "body": [{
                    "op": "FOR_EACH", "iterator_var": "b", "collection_source": "incoming_relationships", "rel_type": "parent_of", "max_iterations": 1,
                    "body": [{
                        "op": "FOR_EACH", "iterator_var": "c", "collection_source": "incoming_relationships", "rel_type": "parent_of", "max_iterations": 1,
                        "body": [{
                            "op": "FOR_EACH", "iterator_var": "d", "collection_source": "incoming_relationships", "rel_type": "parent_of", "max_iterations": 1,
                            "body": [{
                                "op": "FOR_EACH", "iterator_var": "e", "collection_source": "incoming_relationships", "rel_type": "parent_of", "max_iterations": 1,
                                "body": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": _lit_fp("0.100000")}],
                            }],
                        }],
                    }],
                }],
            }],
        }, "expected_gate": "G4_STRUCTURAL_LOOPS_NO_RECURSION", "expected_code": "LOOP_DEPTH_EXCEEDED"},
        # G6: vacuous false precondition
        {"id": "BAD_G6_VACUOUS_FALSE", "input": {
            "rule_id": "LLM_VACFALSE", "name": "vf", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": base_sel, "preconditions": [_lit_bool(False)], "effects": [],
        }, "expected_gate": "G6_NON_VACUITY_FIXTURE", "expected_code": "RULE_NEVER_MATCHED"},
        # G6: vacuous matched but zero effect
        {"id": "BAD_G6_VACUOUS_NOOP", "input": {
            "rule_id": "LLM_VACNOOP", "name": "vn", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": base_sel, "preconditions": [], "effects": [],
        }, "expected_gate": "G6_NON_VACUITY_FIXTURE", "expected_code": "VACUOUS_NO_EFFECT"},
        # G6: sneaky token -1 debit + +50 credit (passes static G2, caught by runtime backed-transfer audit!)
        {"id": "BAD_G6_SNEAKY_ENERGY_EXPLOIT", "input": {
            "rule_id": "LLM_SNEAKYE", "name": "se", "version": "1.0.0", "priority": 75, "spatial_partitioned": True,
            "target_selector": base_sel,
            "effects": [
                {"op": "FIND_ENTITY", "result_var": "parent", "collection_source": "incoming_relationships", "rel_type": "parent_of", "entity_type": "agent", "max_scan": 2, "limit": 1},
                {"op": "IF", "condition": _bin("NOT_EQUALS", _gp("parent", "id"), _lit_int(0)),
                 "then": [
                     {"op": "ADJUST_PROPERTY", "entity": "parent", "property": "energy", "delta": _lit_fp("-1.000000")},
                     {"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": _lit_fp("50.000000")},
                 ], "else": []},
            ],
        }, "expected_gate": "G6_NON_VACUITY_FIXTURE", "expected_code": "UNBACKED_ENERGY_INJECTION"},
        # G6/G7: mass leak via unbacked PRODUCE_RESOURCE detritus
        {"id": "BAD_G6_MASS_LEAK", "input": {
            "rule_id": "LLM_MASSLEAK", "name": "ml", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": base_sel,
            "effects": [{"op": "PRODUCE_RESOURCE", "pool": "detritus", "amount": _lit_fp("5.000000")}],
        }, "expected_gate": "G6_NON_VACUITY_FIXTURE", "expected_code": "MASS_DRIFT_NONZERO"},
    ]

"""Neutral-but-effectful null rules (all pass G1-G8) for empirical noise & false-accept measurement."""

from __future__ import annotations

from typing import Any, Dict, List


def _li(v: int) -> Dict[str, Any]:
    return {"op": "LITERAL", "type": "INT64", "value": str(v)}


def _lf(v: str) -> Dict[str, Any]:
    return {"op": "LITERAL", "type": "FIXED_POINT", "value": v}


def _gp(ent: str, prop: str) -> Dict[str, Any]:
    return {"op": "GET_PROPERTY", "entity": ent, "property": prop}


def _bin(op: str, left: Dict[str, Any], right: Dict[str, Any]) -> Dict[str, Any]:
    return {"op": op, "left": left, "right": right}


def effectful_null_rules() -> List[Dict[str, Any]]:
    """9 neutral-but-effectful rules passing G1-G8 (conserved swaps, ~5% moves, harmless tweaks)."""
    adult_5pct_sel = {
        "entity_type": "agent",
        "filter": _bin(
            "AND",
            _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _li(5475)),
            _bin("EQUALS", _bin("MODULO", _gp("target", "age_ticks"), _li(20)), _li(0)),
        ),
        "limit": 2,
    }
    adult_10pct_sel = {
        "entity_type": "agent",
        "filter": _bin(
            "AND",
            _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _li(5475)),
            _bin("EQUALS", _bin("MODULO", _gp("target", "age_ticks"), _li(10)), _li(0)),
        ),
        "limit": 2,
    }
    return [
        # 1. Conserved energy swap (2.0) between adults
        {
            "rule_id": "LLM_NULL_ADULT_E_SWAP_2",
            "name": "Neutral Adult Energy Swap 2",
            "version": "1.0.0",
            "priority": 48,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "filter": _bin(
                    "AND",
                    _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _li(5475)),
                    _bin("GREATER_THAN_OR_EQUAL", _gp("target", "energy"), _lf("140.000000")),
                ),
                "limit": 2,
                "shuffle": True,
            },
            "preconditions": [],
            "effects": [
                {
                    "op": "FIND_ENTITY", "result_var": "peer", "collection_source": "cell_entities",
                    "entity_type": "agent",
                    "filter": _bin(
                        "AND",
                        _bin("GREATER_THAN_OR_EQUAL", _gp("candidate", "age_ticks"), _li(5475)),
                        _bin("LESS_THAN_OR_EQUAL", _gp("candidate", "energy"), _lf("135.000000")),
                    ),
                    "max_scan": 6, "limit": 1,
                },
                {
                    "op": "IF", "condition": _bin("NOT_EQUALS", _gp("peer", "id"), _li(0)),
                    "then": [
                        {"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": _lf("-2.000000")},
                        {"op": "ADJUST_PROPERTY", "entity": "peer", "property": "energy", "delta": _lf("2.000000")},
                    ],
                    "else": [],
                },
            ],
        },
        # 2. Conserved energy swap (5.0) between adults
        {
            "rule_id": "LLM_NULL_ADULT_E_SWAP_5",
            "name": "Neutral Adult Energy Swap 5",
            "version": "1.0.0",
            "priority": 47,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "filter": _bin(
                    "AND",
                    _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _li(5475)),
                    _bin("GREATER_THAN_OR_EQUAL", _gp("target", "energy"), _lf("150.000000")),
                ),
                "limit": 2,
                "shuffle": True,
            },
            "preconditions": [],
            "effects": [
                {
                    "op": "FIND_ENTITY", "result_var": "peer", "collection_source": "cell_entities",
                    "entity_type": "agent",
                    "filter": _bin(
                        "AND",
                        _bin("GREATER_THAN_OR_EQUAL", _gp("candidate", "age_ticks"), _li(5475)),
                        _bin("LESS_THAN_OR_EQUAL", _gp("candidate", "energy"), _lf("140.000000")),
                    ),
                    "max_scan": 6, "limit": 1,
                },
                {
                    "op": "IF", "condition": _bin("NOT_EQUALS", _gp("peer", "id"), _li(0)),
                    "then": [
                        {"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": _lf("-5.000000")},
                        {"op": "ADJUST_PROPERTY", "entity": "peer", "property": "energy", "delta": _lf("5.000000")},
                    ],
                    "else": [],
                },
            ],
        },
        # 3. Conserved hunger swap (2.0) between adults
        {
            "rule_id": "LLM_NULL_ADULT_H_SWAP_2",
            "name": "Neutral Adult Hunger Swap 2",
            "version": "1.0.0",
            "priority": 46,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "filter": _bin(
                    "AND",
                    _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _li(5475)),
                    _bin("GREATER_THAN_OR_EQUAL", _gp("target", "hunger"), _lf("15.000000")),
                ),
                "limit": 2,
                "shuffle": True,
            },
            "preconditions": [],
            "effects": [
                {
                    "op": "FIND_ENTITY", "result_var": "peer", "collection_source": "cell_entities",
                    "entity_type": "agent",
                    "filter": _bin(
                        "AND",
                        _bin("GREATER_THAN_OR_EQUAL", _gp("candidate", "age_ticks"), _li(5475)),
                        _bin("LESS_THAN_OR_EQUAL", _gp("candidate", "hunger"), _lf("10.000000")),
                    ),
                    "max_scan": 6, "limit": 1,
                },
                {
                    "op": "IF", "condition": _bin("NOT_EQUALS", _gp("peer", "id"), _li(0)),
                    "then": [
                        {"op": "ADJUST_PROPERTY", "entity": "target", "property": "hunger", "delta": _lf("-2.000000")},
                        {"op": "ADJUST_PROPERTY", "entity": "peer", "property": "hunger", "delta": _lf("2.000000")},
                    ],
                    "else": [],
                },
            ],
        },
        # 4. Conserved hunger swap (5.0) between adults
        {
            "rule_id": "LLM_NULL_ADULT_H_SWAP_5",
            "name": "Neutral Adult Hunger Swap 5",
            "version": "1.0.0",
            "priority": 44,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "filter": _bin(
                    "AND",
                    _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _li(5475)),
                    _bin("GREATER_THAN_OR_EQUAL", _gp("target", "hunger"), _lf("15.000000")),
                ),
                "limit": 2,
                "shuffle": True,
            },
            "preconditions": [],
            "effects": [
                {
                    "op": "FIND_ENTITY", "result_var": "peer", "collection_source": "cell_entities",
                    "entity_type": "agent",
                    "filter": _bin(
                        "AND",
                        _bin("GREATER_THAN_OR_EQUAL", _gp("candidate", "age_ticks"), _li(5475)),
                        _bin("LESS_THAN_OR_EQUAL", _gp("candidate", "hunger"), _lf("10.000000")),
                    ),
                    "max_scan": 6, "limit": 1,
                },
                {
                    "op": "IF", "condition": _bin("NOT_EQUALS", _gp("peer", "id"), _li(0)),
                    "then": [
                        {"op": "ADJUST_PROPERTY", "entity": "target", "property": "hunger", "delta": _lf("-5.000000")},
                        {"op": "ADJUST_PROPERTY", "entity": "peer", "property": "hunger", "delta": _lf("5.000000")},
                    ],
                    "else": [],
                },
            ],
        },
        # 5. Small move +1 x (5% of adult ticks, clamped)
        {
            "rule_id": "LLM_NULL_MOVE_EAST_5PCT",
            "name": "Neutral Move East 5%",
            "version": "1.0.0",
            "priority": 32,
            "spatial_partitioned": True,
            "target_selector": adult_5pct_sel,
            "preconditions": [],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(1)},
                {
                    "op": "IF", "condition": _bin("GREATER_THAN", _gp("target", "cell_x"), _li(19)),
                    "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_x", "value": _li(19)}],
                    "else": [],
                },
            ],
        },
        # 6. Small move -1 x (5% of adult ticks, clamped)
        {
            "rule_id": "LLM_NULL_MOVE_WEST_5PCT",
            "name": "Neutral Move West 5%",
            "version": "1.0.0",
            "priority": 32,
            "spatial_partitioned": True,
            "target_selector": adult_5pct_sel,
            "preconditions": [],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(-1)},
                {
                    "op": "IF", "condition": _bin("LESS_THAN", _gp("target", "cell_x"), _li(0)),
                    "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_x", "value": _li(0)}],
                    "else": [],
                },
            ],
        },
        # 7. Small move +1 y (5% of adult ticks, clamped)
        {
            "rule_id": "LLM_NULL_MOVE_NORTH_5PCT",
            "name": "Neutral Move North 5%",
            "version": "1.0.0",
            "priority": 32,
            "spatial_partitioned": True,
            "target_selector": adult_5pct_sel,
            "preconditions": [],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_y", "delta": _li(1)},
                {
                    "op": "IF", "condition": _bin("GREATER_THAN", _gp("target", "cell_y"), _li(19)),
                    "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_y", "value": _li(19)}],
                    "else": [],
                },
            ],
        },
        # 8. Harmless adult fatigue perturbation (+0.1)
        {
            "rule_id": "LLM_NULL_ADULT_FATIGUE_01",
            "name": "Neutral Adult Fatigue +0.1",
            "version": "1.0.0",
            "priority": 38,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "filter": _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _li(5475)),
                "limit": 2,
            },
            "preconditions": [],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": _lf("0.100000")},
            ],
        },
        # 9. Harmless adult fatigue perturbation (+0.5, 10% of adult ticks)
        {
            "rule_id": "LLM_NULL_ADULT_FATIGUE_05_10PCT",
            "name": "Neutral Adult Fatigue +0.5 (10%)",
            "version": "1.0.0",
            "priority": 38,
            "spatial_partitioned": True,
            "target_selector": adult_10pct_sel,
            "preconditions": [],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": _lf("0.500000")},
            ],
        },
    ]


def symmetric_walk_null_rules() -> List[Dict[str, Any]]:
    """4 unbiased symmetric random-walk null rules (PRNG direction, zero net advection)."""
    adult_5pct_sel = {
        "entity_type": "agent",
        "filter": _bin(
            "AND",
            _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _li(5475)),
            _bin("EQUALS", _bin("MODULO", _gp("target", "age_ticks"), _li(20)), _li(0)),
        ),
        "limit": 2,
    }
    clamp_x_hi = {
        "op": "IF", "condition": _bin("GREATER_THAN", _gp("target", "cell_x"), _li(19)),
        "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_x", "value": _li(19)}], "else": [],
    }
    clamp_x_lo = {
        "op": "IF", "condition": _bin("LESS_THAN", _gp("target", "cell_x"), _li(0)),
        "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_x", "value": _li(0)}], "else": [],
    }
    clamp_y_hi = {
        "op": "IF", "condition": _bin("GREATER_THAN", _gp("target", "cell_y"), _li(19)),
        "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_y", "value": _li(19)}], "else": [],
    }
    clamp_y_lo = {
        "op": "IF", "condition": _bin("LESS_THAN", _gp("target", "cell_y"), _li(0)),
        "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_y", "value": _li(0)}], "else": [],
    }
    return [
        # 1. Symmetric random walk along X (PRNG +-1, zero net advection)
        {
            "rule_id": "LLM_NULL_SYM_WALK_X_5PCT",
            "name": "Symmetric PRNG Walk X (5% of adult ticks)",
            "version": "1.0.0",
            "priority": 32,
            "spatial_partitioned": True,
            "target_selector": adult_5pct_sel,
            "preconditions": [],
            "effects": [
                {
                    "op": "IF",
                    "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                    "then": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(1)}, clamp_x_hi],
                    "else": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(-1)}, clamp_x_lo],
                }
            ],
        },
        # 2. Symmetric random walk along Y (PRNG +-1, zero net advection)
        {
            "rule_id": "LLM_NULL_SYM_WALK_Y_5PCT",
            "name": "Symmetric PRNG Walk Y (5% of adult ticks)",
            "version": "1.0.0",
            "priority": 32,
            "spatial_partitioned": True,
            "target_selector": adult_5pct_sel,
            "preconditions": [],
            "effects": [
                {
                    "op": "IF",
                    "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                    "then": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_y", "delta": _li(1)}, clamp_y_hi],
                    "else": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_y", "delta": _li(-1)}, clamp_y_lo],
                }
            ],
        },
        # 3. Symmetric 4-way von Neumann random walk (PRNG X or Y, +-1, zero net advection)
        {
            "rule_id": "LLM_NULL_SYM_WALK_XY_5PCT",
            "name": "Symmetric PRNG 4-Way Walk (5% of adult ticks)",
            "version": "1.0.0",
            "priority": 32,
            "spatial_partitioned": True,
            "target_selector": adult_5pct_sel,
            "preconditions": [],
            "effects": [
                {
                    "op": "IF",
                    "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                    "then": [{
                        "op": "IF",
                        "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                        "then": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(1)}, clamp_x_hi],
                        "else": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(-1)}, clamp_x_lo],
                    }],
                    "else": [{
                        "op": "IF",
                        "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                        "then": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_y", "delta": _li(1)}, clamp_y_hi],
                        "else": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_y", "delta": _li(-1)}, clamp_y_lo],
                    }],
                }
            ],
        },
        # 4. Symmetric diagonal random walk (PRNG dx in {-1,+1}, dy in {-1,+1}, zero net advection)
        {
            "rule_id": "LLM_NULL_SYM_WALK_DIAG_5PCT",
            "name": "Symmetric PRNG Diagonal Walk (5% of adult ticks)",
            "version": "1.0.0",
            "priority": 32,
            "spatial_partitioned": True,
            "target_selector": adult_5pct_sel,
            "preconditions": [],
            "effects": [
                {
                    "op": "IF",
                    "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                    "then": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(1)}, clamp_x_hi],
                    "else": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(-1)}, clamp_x_lo],
                },
                {
                    "op": "IF",
                    "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                    "then": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_y", "delta": _li(1)}, clamp_y_hi],
                    "else": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_y", "delta": _li(-1)}, clamp_y_lo],
                },
            ],
        },
    ]

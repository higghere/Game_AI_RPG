"""GENESIS Phase 4 Closed Grammar Builder.

Derives a closed JSON-AST grammar specification from the live GRLParser
tables, live WorldState schema/resource registries, and pinned proposer policy.
Zero external dependencies (stdlib only).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List

from genesis.grl.parser import (
    BINARY_OPS,
    EFFECT_ALLOWED_KEYS,
    EXPRESSION_ALLOWED_KEYS,
    RULE_ALLOWED_KEYS,
    TARGET_SELECTOR_ALLOWED_KEYS,
    UNARY_OPS,
)
from genesis.substrate.world_state import WorldState


def build_closed_grammar(world: WorldState, proposer_params: Dict[str, Any]) -> Dict[str, Any]:
    """Build a closed grammar dictionary enumerated from live registries and policy."""
    policy = proposer_params["policy"]
    allowed_target_types: List[str] = sorted(policy["allowed_target_entity_types"])
    allowed_lookup_types: List[str] = sorted(policy["allowed_lookup_entity_types"])
    allowed_effect_ops: List[str] = sorted(policy["allowed_effect_ops"])
    allowed_pools: List[str] = sorted(
        p for p in world.resources._pools.keys()
        if p in set(policy["allowed_resource_pools"])
    ) if hasattr(world.resources, "_pools") else sorted(policy["allowed_resource_pools"])

    entity_properties: Dict[str, List[str]] = {}
    for etype in sorted(set(allowed_target_types) | set(allowed_lookup_types)):
        schema = world.schema_registry.get_schema(etype)
        if schema is not None:
            entity_properties[etype] = sorted(schema.properties.keys())

    effect_schemas: Dict[str, List[str]] = {
        op: sorted(EFFECT_ALLOWED_KEYS[op])
        for op in allowed_effect_ops
        if op in EFFECT_ALLOWED_KEYS
    }
    expr_schemas: Dict[str, List[str]] = {
        op: sorted(keys)
        for op, keys in sorted(EXPRESSION_ALLOWED_KEYS.items())
    }

    return {
        "grammar_version": "2.0.0",
        "rule_keys": sorted(RULE_ALLOWED_KEYS - {"rule_hash"}),
        "target_selector_keys": sorted(TARGET_SELECTOR_ALLOWED_KEYS - {"spatial_cell"}),
        "rule_id_prefix": policy["rule_id_prefix"],
        "priority_range": [int(policy["priority_min"]), int(policy["priority_max"])],
        "selector_limit_range": [1, int(policy["target_selector_limit_max"])],
        "allowed_target_entity_types": allowed_target_types,
        "allowed_lookup_entity_types": allowed_lookup_types,
        "entity_properties": entity_properties,
        "allowed_agent_write_properties": sorted(policy["allowed_agent_write_properties"]),
        "forbidden_agent_write_properties": sorted(policy["forbidden_agent_write_properties"]),
        "allowed_autotroph_write_properties_decrement_only": sorted(
            policy["allowed_autotroph_write_properties_decrement_only"]
        ),
        "allowed_resource_pools": allowed_pools,
        "readonly_relationship_types": sorted(policy["readonly_relationship_types"]),
        "allowed_relationship_writes": sorted(policy["allowed_relationship_writes"]),
        "binary_ops": sorted(BINARY_OPS),
        "unary_ops": sorted(UNARY_OPS),
        "expression_ops": expr_schemas,
        "effect_ops": effect_schemas,
        "forbidden_effect_ops": sorted(policy["forbidden_effect_ops"]),
        "numeric_encoding": "INT64 and FIXED_POINT literals must be decimal strings",
        "max_loop_depth": int(policy["max_loop_depth"]),
        "max_displacement_per_tick": int(policy["max_displacement_per_tick"]),
    }


def compute_grammar_hash(grammar: Dict[str, Any]) -> str:
    """Compute canonical SHA-256 hash of a derived grammar dictionary."""
    canon = json.dumps(grammar, indent=2, sort_keys=True).replace("\r\n", "\n") + "\n"
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def build_json_schema(grammar: Dict[str, Any]) -> Dict[str, Any]:
    """Build a JSON Schema document suitable for constrained local LLM decoding."""
    all_agent_props = grammar["entity_properties"].get("agent", [])
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "required": ["rule_id", "name", "version", "priority", "spatial_partitioned", "target_selector", "effects"],
        "properties": {
            "rule_id": {"type": "string", "pattern": f"^{grammar['rule_id_prefix']}[A-Z0-9_]+$"},
            "name": {"type": "string", "minLength": 1, "maxLength": 120},
            "version": {"type": "string", "minLength": 1, "maxLength": 32},
            "author": {"type": "string", "maxLength": 64},
            "active_from_tick": {"type": "integer", "minimum": 0},
            "priority": {
                "type": "integer",
                "minimum": grammar["priority_range"][0],
                "maximum": grammar["priority_range"][1],
            },
            "spatial_partitioned": {"const": True},
            "target_selector": {
                "type": "object",
                "additionalProperties": False,
                "required": ["entity_type", "limit"],
                "properties": {
                    "entity_type": {"enum": grammar["allowed_target_entity_types"]},
                    "limit": {
                        "type": "integer",
                        "minimum": grammar["selector_limit_range"][0],
                        "maximum": grammar["selector_limit_range"][1],
                    },
                    "shuffle": {"type": "boolean"},
                    "filter": {"type": "object"},
                },
            },
            "preconditions": {"type": "array", "items": {"type": "object"}},
            "effects": {"type": "array", "minItems": 1, "items": {"type": "object"}},
        },
        "x_genesis_enums": {
            "agent_properties": all_agent_props,
            "agent_write_properties": grammar["allowed_agent_write_properties"],
            "resource_pools": grammar["allowed_resource_pools"],
            "effect_ops": sorted(grammar["effect_ops"].keys()),
        },
    }

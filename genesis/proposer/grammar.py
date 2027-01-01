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


def _gbnf_str_enum(values: List[str]) -> str:
    return " | ".join(f'"\\"{v}\\""' for v in values)


def emit_gbnf(grammar: Dict[str, Any]) -> str:
    """Emit a closed llama.cpp GBNF grammar for Phase 4 JSON-AST proposals.

    Unreachable constructs by construction:
      - Forbidden effect ops (CREATE_ENTITY, DESTROY_ENTITY, SCHEDULE_EVENT)
      - Forbidden agent write properties (27 identity/demographic/genetic/clock/repro fields)
      - Bad rule_id prefixes (must start with LLM_)
      - Priority outside [priority_min, priority_max] (30..79)
      - target_selector.limit outside [1, 12]
      - Unstringified INT64 / FIXED_POINT literals
      - Relationship writes (parent_of is read-only)
      - Unknown JSON object keys
    """
    prefix = grammar["rule_id_prefix"]
    p_min, p_max = int(grammar["priority_range"][0]), int(grammar["priority_range"][1])
    l_min, l_max = int(grammar["selector_limit_range"][0]), int(grammar["selector_limit_range"][1])

    agent_all_props = sorted(grammar["entity_properties"].get("agent", []))
    agent_write_props = sorted(grammar["allowed_agent_write_properties"])
    pools = sorted(grammar["allowed_resource_pools"])
    target_types = sorted(grammar["allowed_target_entity_types"])
    lookup_types = sorted(grammar["allowed_lookup_entity_types"])
    rel_types = sorted(grammar["readonly_relationship_types"])
    cmp_ops = [
        "AND", "EQUALS", "GREATER_THAN", "GREATER_THAN_OR_EQUAL",
        "LESS_THAN", "LESS_THAN_OR_EQUAL", "NOT_EQUALS", "OR",
    ]
    arith_ops = ["ADD", "DIVIDE", "MODULO", "MULTIPLY", "SUBTRACT"]

    # Exact integer priority alternation for [30..79]
    prio_terms = [f'"{v}"' for v in range(p_min, p_max + 1)]
    limit_terms = [f'"{v}"' for v in range(l_min, l_max + 1)]

    lines = [
        "# GENESIS Phase 4 Closed GBNF Grammar (auto-derived from live registries)",
        'root ::= "{" ws rule-fields "}" ws',
        f'rule-fields ::= "\\"rule_id\\"" ws ":" ws rule-id "," ws "\\"name\\"" ws ":" ws rule-name "," ws "\\"version\\"" ws ":" ws ver-str "," ws "\\"priority\\"" ws ":" ws priority "," ws "\\"spatial_partitioned\\"" ws ":" ws "true" "," ws "\\"target_selector\\"" ws ":" ws target-selector "," ws "\\"preconditions\\"" ws ":" ws pre-list "," ws "\\"effects\\"" ws ":" ws effect-list',
        f'rule-id ::= "\\"{prefix}" id-char id-char+ "\\""',
        'id-char ::= [A-Z0-9_]',
        'rule-name ::= "\\"" [A-Za-z0-9 _.-]+ "\\""',
        'ver-str ::= "\\"" [0-9] "." [0-9] "." [0-9] "\\""',
        f'priority ::= {" | ".join(prio_terms)}',
        f'sel-limit ::= {" | ".join(limit_terms)}',
        f'target-type ::= {_gbnf_str_enum(target_types)}',
        f'lookup-type ::= {_gbnf_str_enum(lookup_types)}',
        f'agent-prop ::= {_gbnf_str_enum(agent_all_props)}',
        f'agent-write-prop ::= {_gbnf_str_enum(agent_write_props)}',
        f'pool-name ::= {_gbnf_str_enum(pools)}',
        f'rel-type ::= {_gbnf_str_enum(rel_types)}',
        f'cmp-op ::= {_gbnf_str_enum(cmp_ops)}',
        f'arith-op ::= {_gbnf_str_enum(arith_ops)}',
        'ent-var ::= "\\"target\\"" | "\\"candidate\\"" | "\\"peer\\"" | "\\"parent\\"" | "\\"donor\\""',
        'res-var ::= "\\"peer\\"" | "\\"parent\\"" | "\\"donor\\"" | "\\"plant\\""',
        'coll-src ::= "\\"cell_entities\\"" | "\\"incoming_relationships\\"" | "\\"outgoing_relationships\\""',
        'target-selector ::= "{" ws "\\"entity_type\\"" ws ":" ws target-type "," ws "\\"limit\\"" ws ":" ws sel-limit "," ws "\\"filter\\"" ws ":" ws bool-expr "}" ws',
        'pre-list ::= "[]" | "[" ws bool-expr "]"',
        'effect-list ::= "[" ws effect ("," ws effect)* "]"',
        'effect ::= eff-set | eff-adj | eff-if | eff-find | eff-consume | eff-produce | eff-transfer',
        'eff-set ::= "{" ws "\\"op\\"" ws ":" ws "\\"SET_PROPERTY\\"" "," ws "\\"entity\\"" ws ":" ws ent-var "," ws "\\"property\\"" ws ":" ws agent-write-prop "," ws "\\"value\\"" ws ":" ws num-lit "}" ws',
        'eff-adj ::= "{" ws "\\"op\\"" ws ":" ws "\\"ADJUST_PROPERTY\\"" "," ws "\\"entity\\"" ws ":" ws ent-var "," ws "\\"property\\"" ws ":" ws agent-write-prop "," ws "\\"delta\\"" ws ":" ws num-lit "}" ws',
        'eff-if ::= "{" ws "\\"op\\"" ws ":" ws "\\"IF\\"" "," ws "\\"condition\\"" ws ":" ws bool-expr "," ws "\\"then\\"" ws ":" ws effect-list "," ws "\\"else\\"" ws ":" ws "[]" "}" ws',
        'eff-find ::= "{" ws "\\"op\\"" ws ":" ws "\\"FIND_ENTITY\\"" "," ws "\\"result_var\\"" ws ":" ws res-var "," ws "\\"collection_source\\"" ws ":" ws coll-src "," ws "\\"entity_type\\"" ws ":" ws lookup-type "," ws "\\"max_scan\\"" ws ":" ws sel-limit "," ws "\\"limit\\"" ws ":" ws sel-limit "}" ws',
        'eff-consume ::= "{" ws "\\"op\\"" ws ":" ws "\\"CONSUME_RESOURCE\\"" "," ws "\\"pool\\"" ws ":" ws pool-name "," ws "\\"amount\\"" ws ":" ws fp-lit "}" ws',
        'eff-produce ::= "{" ws "\\"op\\"" ws ":" ws "\\"PRODUCE_RESOURCE\\"" "," ws "\\"pool\\"" ws ":" ws pool-name "," ws "\\"amount\\"" ws ":" ws fp-lit "}" ws',
        'eff-transfer ::= "{" ws "\\"op\\"" ws ":" ws "\\"TRANSFER_RESOURCE\\"" "," ws "\\"from_pool\\"" ws ":" ws pool-name "," ws "\\"to_pool\\"" ws ":" ws pool-name "," ws "\\"amount\\"" ws ":" ws fp-lit "}" ws',
        'bool-expr ::= expr-get-cmp | expr-has-rel | lit-bool',
        'expr-get-cmp ::= "{" ws "\\"op\\"" ws ":" ws cmp-op "," ws "\\"left\\"" ws ":" ws expr-val "," ws "\\"right\\"" ws ":" ws expr-val "}" ws',
        'expr-has-rel ::= "{" ws "\\"op\\"" ws ":" ws "\\"HAS_RELATIONSHIP\\"" "," ws "\\"source\\"" ws ":" ws ent-var "," ws "\\"target\\"" ws ":" ws ent-var "," ws "\\"rel_type\\"" ws ":" ws rel-type "}" ws',
        'expr-val ::= expr-gp | expr-gr | num-lit | expr-arith',
        'expr-gp ::= "{" ws "\\"op\\"" ws ":" ws "\\"GET_PROPERTY\\"" "," ws "\\"entity\\"" ws ":" ws ent-var "," ws "\\"property\\"" ws ":" ws agent-prop "}" ws',
        'expr-gr ::= "{" ws "\\"op\\"" ws ":" ws "\\"GET_RESOURCE\\"" "," ws "\\"pool\\"" ws ":" ws pool-name "}" ws',
        'expr-arith ::= "{" ws "\\"op\\"" ws ":" ws arith-op "," ws "\\"left\\"" ws ":" ws expr-val "," ws "\\"right\\"" ws ":" ws expr-val "}" ws',
        'num-lit ::= int-lit | fp-lit',
        'int-lit ::= "{" ws "\\"op\\"" ws ":" ws "\\"LITERAL\\"" "," ws "\\"type\\"" ws ":" ws "\\"INT64\\"" "," ws "\\"value\\"" ws ":" ws "\\"" "-"? [0-9]+ "\\"" "}" ws',
        'fp-lit ::= "{" ws "\\"op\\"" ws ":" ws "\\"LITERAL\\"" "," ws "\\"type\\"" ws ":" ws "\\"FIXED_POINT\\"" "," ws "\\"value\\"" ws ":" ws "\\"" "-"? [0-9]+ "." [0-9] [0-9] [0-9] [0-9] [0-9] [0-9] "\\"" "}" ws',
        'lit-bool ::= "{" ws "\\"op\\"" ws ":" ws "\\"LITERAL\\"" "," ws "\\"type\\"" ws ":" ws "\\"BOOLEAN\\"" "," ws "\\"value\\"" ws ":" ws ("true" | "false") "}" ws',
        'ws ::= " "?',
    ]
    return "\n".join(lines) + "\n"


"""GENESIS Phase 4 Deterministic Gate Checks G1-G4.

Implements:
  G1_SCHEMA_PARSE                - Closed-grammar JSON AST parsing
  G2_POLICY                      - Allowlist/denylist, priority band, backed-transfer & displacement caps
  G3_STATIC_AND_MEASURED_OPS_N12 - Static scan/iter bounds & measured worst-case ops at 12 agents/cell
  G4_STRUCTURAL_LOOPS_NO_RECURSION - Loop depth <= 4, no recursion (GRLValidator)

Zero external dependencies (stdlib only).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from genesis.core.arithmetic import FixedPoint
from genesis.core.config import DEFAULT_CONFIG
from genesis.core.errors import GRLStructuralValidationError, GRLValidationError
from genesis.grl.ast import (
    AddRelationshipNode,
    AdjustPropertyNode,
    AggregateNode,
    BinaryOpNode,
    ConsumeResourceNode,
    CreateEntityNode,
    DestroyEntityNode,
    FindEntityNode,
    ForEachNode,
    GetPropertyNode,
    GRLNode,
    IfNode,
    LiteralNode,
    ProduceResourceNode,
    RemoveRelationshipNode,
    RuleDefinition,
    ScheduleEventNode,
    SetPropertyNode,
    TransferResourceNode,
    UnaryOpNode,
)
from genesis.grl.interpreter import GRLInterpreter
from genesis.grl.parser import GRLParser
from genesis.grl.validator import GRLValidator
from genesis.substrate.entities import Entity
from genesis.substrate.relationships import RelationshipEdge
from genesis.substrate.world_state import WorldState


@dataclass
class GateResult:
    gate_id: str
    passed: bool
    reason_code: str
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "gate_id": self.gate_id,
            "passed": self.passed,
            "reason_code": self.reason_code,
            "details": self.details,
        }


def _literal_numeric_value(node: GRLNode) -> Optional[FixedPoint]:
    if isinstance(node, LiteralNode):
        if isinstance(node.value, FixedPoint):
            return node.value
        if isinstance(node.value, int) and not isinstance(node.value, bool):
            return FixedPoint.from_int(node.value)
    if isinstance(node, UnaryOpNode) and node.op == "NEG":
        inner = _literal_numeric_value(node.operand)
        if inner is not None:
            return -inner
    return None


def _is_boundary_clamp_if(if_node: IfNode, prop_name: str, max_coord: int) -> bool:
    """Return True if an IF node is a valid grid-edge clamp on cell_x/cell_y."""
    cond = if_node.condition
    if not isinstance(cond, BinaryOpNode):
        return False
    if not isinstance(cond.left, GetPropertyNode) or cond.left.property_name != prop_name:
        return False
    rval = _literal_numeric_value(cond.right)
    if rval is None:
        return False
    if if_node.else_effects or len(if_node.then_effects) != 1:
        return False
    eff = if_node.then_effects[0]
    if not isinstance(eff, SetPropertyNode) or eff.property_name != prop_name:
        return False
    if eff.entity_var != cond.left.entity_var:
        return False
    target_val = _literal_numeric_value(eff.value_expr)
    if target_val is None:
        return False
    if cond.op == "LESS_THAN" and rval == FixedPoint.from_int(0):
        return target_val in (FixedPoint.from_int(0), FixedPoint.from_int(1))
    if cond.op == "GREATER_THAN" and rval == FixedPoint.from_int(max_coord):
        return target_val in (FixedPoint.from_int(max_coord), FixedPoint.from_int(max_coord - 1))
    return False


def gate_g1_schema_parse(raw_input: Any) -> Tuple[GateResult, Optional[RuleDefinition]]:
    """G1: Strict JSON decode + closed-grammar GRLParser check."""
    if isinstance(raw_input, (str, bytes)):
        try:
            raw_dict = json.loads(raw_input)
        except Exception as exc:
            return (
                GateResult("G1_SCHEMA_PARSE", False, "INVALID_JSON", {"error": str(exc)}),
                None,
            )
    elif isinstance(raw_input, dict):
        raw_dict = raw_input
    else:
        return (
            GateResult("G1_SCHEMA_PARSE", False, "INVALID_JSON", {"error": f"Expected dict or JSON str, got {type(raw_input).__name__}"}),
            None,
        )

    # Check stringified numeric encoding on LITERAL nodes before parsing
    bad_num = _find_unstringified_numeric_literal(raw_dict, "root")
    if bad_num is not None:
        return (
            GateResult("G1_SCHEMA_PARSE", False, "UNSTRINGIFIED_NUMERIC_LITERAL", {"path": bad_num}),
            None,
        )

    try:
        rule = GRLParser().parse_rule(raw_dict)
    except GRLValidationError as exc:
        msg = str(exc)
        code = (
            "UNKNOWN_KEY" if "Unknown fields" in msg
            else "INVALID_LIMIT" if "limit must be" in msg
            else "PARSE_ERROR"
        )
        return (
            GateResult("G1_SCHEMA_PARSE", False, code, {"error": msg}),
            None,
        )
    except Exception as exc:
        return (
            GateResult("G1_SCHEMA_PARSE", False, "PARSE_ERROR", {"error": str(exc)}),
            None,
        )

    return GateResult("G1_SCHEMA_PARSE", True, "OK", {"rule_id": rule.rule_id}), rule


def _find_unstringified_numeric_literal(obj: Any, path: str) -> Optional[str]:
    if isinstance(obj, dict):
        if obj.get("op") == "LITERAL" and obj.get("type") in ("INT64", "FIXED_POINT"):
            if not isinstance(obj.get("value"), str):
                return f"{path}.value"
        for k, v in obj.items():
            found = _find_unstringified_numeric_literal(v, f"{path}.{k}")
            if found is not None:
                return found
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            found = _find_unstringified_numeric_literal(item, f"{path}[{i}]")
            if found is not None:
                return found
    return None


def gate_g2_policy(
    rule: RuleDefinition,
    proposer_params: Dict[str, Any],
    allow_non_spatial_noop: bool = False,
) -> GateResult:
    """G2: Enforce Phase 4 allowlist/denylist, priority band, backed transfer, and displacement cap."""
    policy = proposer_params["policy"]
    world_extent = proposer_params["base_world"]["world_extent"]
    max_x, max_y = int(world_extent[2]), int(world_extent[3])
    max_disp = int(policy["max_displacement_per_tick"])

    # 1. rule_id prefix
    prefix = policy["rule_id_prefix"]
    if not rule.rule_id.startswith(prefix) or len(rule.rule_id) <= len(prefix):
        return GateResult("G2_POLICY", False, "BAD_RULE_ID_PREFIX", {"rule_id": rule.rule_id, "required_prefix": prefix})

    # 2. priority band
    p_min, p_max = int(policy["priority_min"]), int(policy["priority_max"])
    if rule.priority < p_min or rule.priority > p_max:
        return GateResult("G2_POLICY", False, "PRIORITY_OUT_OF_BAND", {"priority": rule.priority, "allowed_range": [p_min, p_max]})

    # 3. spatial partitioning & selector
    if policy.get("require_spatial_partitioned", True) and not rule.spatial_partitioned:
        if not allow_non_spatial_noop:
            return GateResult("G2_POLICY", False, "NOT_SPATIAL_PARTITIONED", {"spatial_partitioned": rule.spatial_partitioned})

    allowed_target_types = set(policy["allowed_target_entity_types"])
    allowed_lookup_types = set(policy["allowed_lookup_entity_types"])
    allowed_pools = set(policy["allowed_resource_pools"])
    allowed_agent_writes = set(policy["allowed_agent_write_properties"])
    forbidden_agent_writes = set(policy["forbidden_agent_write_properties"])
    autotroph_dec_writes = set(policy["allowed_autotroph_write_properties_decrement_only"])
    allowed_rel_writes = set(policy["allowed_relationship_writes"])
    forbidden_ops = set(policy["forbidden_effect_ops"])
    allowed_ops = set(policy["allowed_effect_ops"])
    limit_max = int(policy["target_selector_limit_max"])
    max_scan_cap = int(policy["max_find_entity_max_scan"])
    max_iters_cap = int(policy["max_for_each_iterations"])
    max_elems_cap = int(policy["max_aggregate_elements"])

    var_types: Dict[str, str] = {}
    if rule.target_selector is not None:
        sel = rule.target_selector
        if policy.get("forbid_explicit_spatial_cell", True) and sel.spatial_cell is not None:
            return GateResult("G2_POLICY", False, "EXPLICIT_SPATIAL_CELL", {"spatial_cell": list(sel.spatial_cell)})
        if sel.entity_type not in allowed_target_types:
            return GateResult("G2_POLICY", False, "FORBIDDEN_ENTITY_TYPE", {"entity_type": sel.entity_type})
        if sel.limit < 1 or sel.limit > limit_max:
            return GateResult("G2_POLICY", False, "SELECTOR_LIMIT_EXCEEDED", {"limit": sel.limit, "max": limit_max})
        var_types["target"] = sel.entity_type
    elif not allow_non_spatial_noop:
        return GateResult("G2_POLICY", False, "MISSING_TARGET_SELECTOR", {})

    # Track writes & backing signals for static backed-transfer check
    energy_credit_vars: Set[str] = set()
    energy_debit_vars: Set[str] = set()
    hunger_relief_vars: Set[str] = set()
    hunger_debit_vars: Set[str] = set()
    thirst_relief_vars: Set[str] = set()
    thirst_debit_vars: Set[str] = set()
    autotroph_biomass_debited = False
    soil_water_consumed = False
    displacement_sum: Dict[Tuple[str, str], int] = {}

    def _walk_expr(node: GRLNode, path: str) -> Optional[GateResult]:
        if isinstance(node, AggregateNode):
            if node.max_elements > max_elems_cap:
                return GateResult("G2_POLICY", False, "SCAN_BOUND_EXCEEDED", {"path": path, "max_elements": node.max_elements, "max": max_elems_cap})
            if node.entity_type is not None and node.entity_type not in allowed_lookup_types:
                return GateResult("G2_POLICY", False, "FORBIDDEN_ENTITY_TYPE", {"path": path, "entity_type": node.entity_type})
            if node.filter_expr is not None:
                res = _walk_expr(node.filter_expr, f"{path}.filter")
                if res:
                    return res
            if node.expr is not None:
                res = _walk_expr(node.expr, f"{path}.expr")
                if res:
                    return res
        elif isinstance(node, BinaryOpNode):
            res = _walk_expr(node.left, f"{path}.left")
            if res:
                return res
            return _walk_expr(node.right, f"{path}.right")
        elif isinstance(node, UnaryOpNode):
            return _walk_expr(node.operand, f"{path}.operand")
        return None

    def _check_write_target(ent_var: str, prop: str, op_name: str, val_expr: GRLNode, path: str) -> Optional[GateResult]:
        nonlocal autotroph_biomass_debited
        etype = var_types.get(ent_var, "agent")
        if etype == "autotroph":
            if prop not in autotroph_dec_writes:
                return GateResult("G2_POLICY", False, "FORBIDDEN_WRITE_PROPERTY", {"path": path, "entity_type": "autotroph", "property": prop})
            if op_name != "ADJUST_PROPERTY":
                return GateResult("G2_POLICY", False, "FORBIDDEN_AUTOTROPH_SET", {"path": path, "property": prop})
            lval = _literal_numeric_value(val_expr)
            if lval is None or lval >= FixedPoint.from_int(0):
                return GateResult("G2_POLICY", False, "AUTOTROPH_BIOMASS_NOT_DECREMENT", {"path": path, "property": prop})
            autotroph_biomass_debited = True
            return None

        # Agent property checks
        if prop in forbidden_agent_writes or prop not in allowed_agent_writes:
            return GateResult("G2_POLICY", False, "FORBIDDEN_WRITE_PROPERTY", {"path": path, "property": prop})

        lval = _literal_numeric_value(val_expr)
        if prop in ("cell_x", "cell_y"):
            if op_name == "SET_PROPERTY":
                # Raw SET_PROPERTY outside a valid boundary clamp can teleport up to grid width
                return GateResult("G2_POLICY", False, "CELL_TELEPORT_EXCEEDED", {"path": path, "property": prop, "reason": "SET_PROPERTY outside boundary clamp"})
            if lval is None:
                return GateResult("G2_POLICY", False, "CELL_WRITE_UNBOUNDED", {"path": path, "property": prop})
            abs_step = abs(lval.raw_value)
            if abs_step > max_disp * 1_000_000:
                return GateResult("G2_POLICY", False, "CELL_TELEPORT_EXCEEDED", {"path": path, "property": prop, "max_displacement": max_disp})
            key = (ent_var, prop)
            displacement_sum[key] = displacement_sum.get(key, 0) + abs_step
            if displacement_sum[key] > max_disp * 1_000_000:
                return GateResult("G2_POLICY", False, "CELL_TELEPORT_EXCEEDED", {"path": path, "property": prop, "cumulative_step": displacement_sum[key] / 1_000_000})

        if prop == "energy":
            if op_name == "ADJUST_PROPERTY" and lval is not None:
                if lval > FixedPoint.from_int(0):
                    energy_credit_vars.add(ent_var)
                elif lval < FixedPoint.from_int(0):
                    energy_debit_vars.add(ent_var)
            else:
                energy_credit_vars.add(ent_var)
        elif prop == "hunger":
            if op_name == "ADJUST_PROPERTY" and lval is not None:
                if lval < FixedPoint.from_int(0):
                    hunger_relief_vars.add(ent_var)
                elif lval > FixedPoint.from_int(0):
                    hunger_debit_vars.add(ent_var)
            else:
                hunger_relief_vars.add(ent_var)
        elif prop == "thirst":
            if op_name == "ADJUST_PROPERTY" and lval is not None:
                if lval < FixedPoint.from_int(0):
                    thirst_relief_vars.add(ent_var)
                elif lval > FixedPoint.from_int(0):
                    thirst_debit_vars.add(ent_var)
            else:
                thirst_relief_vars.add(ent_var)
        return None

    def _walk_effects(nodes: List[GRLNode], path: str) -> Optional[GateResult]:
        nonlocal soil_water_consumed
        for idx, eff in enumerate(nodes):
            ep = f"{path}[{idx}]"
            if isinstance(eff, (CreateEntityNode, DestroyEntityNode, ScheduleEventNode)):
                op_name = (
                    "CREATE_ENTITY" if isinstance(eff, CreateEntityNode)
                    else "DESTROY_ENTITY" if isinstance(eff, DestroyEntityNode)
                    else "SCHEDULE_EVENT"
                )
                return GateResult("G2_POLICY", False, "FORBIDDEN_EFFECT_OP", {"path": ep, "op": op_name})

            if isinstance(eff, SetPropertyNode):
                if "SET_PROPERTY" not in allowed_ops or "SET_PROPERTY" in forbidden_ops:
                    return GateResult("G2_POLICY", False, "FORBIDDEN_EFFECT_OP", {"path": ep, "op": "SET_PROPERTY"})
                res = _walk_expr(eff.value_expr, f"{ep}.value")
                if res:
                    return res
                res = _check_write_target(eff.entity_var, eff.property_name, "SET_PROPERTY", eff.value_expr, ep)
                if res:
                    return res

            elif isinstance(eff, AdjustPropertyNode):
                res = _walk_expr(eff.delta_expr, f"{ep}.delta")
                if res:
                    return res
                res = _check_write_target(eff.entity_var, eff.property_name, "ADJUST_PROPERTY", eff.delta_expr, ep)
                if res:
                    return res

            elif isinstance(eff, ConsumeResourceNode):
                if eff.pool_name not in allowed_pools:
                    return GateResult("G2_POLICY", False, "FORBIDDEN_RESOURCE_POOL", {"path": ep, "pool": eff.pool_name})
                res = _walk_expr(eff.amount_expr, f"{ep}.amount")
                if res:
                    return res
                if eff.pool_name == "soil_water":
                    soil_water_consumed = True

            elif isinstance(eff, ProduceResourceNode):
                if eff.pool_name not in allowed_pools:
                    return GateResult("G2_POLICY", False, "FORBIDDEN_RESOURCE_POOL", {"path": ep, "pool": eff.pool_name})
                res = _walk_expr(eff.amount_expr, f"{ep}.amount")
                if res:
                    return res

            elif isinstance(eff, TransferResourceNode):
                if eff.from_pool not in allowed_pools or eff.to_pool not in allowed_pools:
                    return GateResult("G2_POLICY", False, "FORBIDDEN_RESOURCE_POOL", {"path": ep, "from_pool": eff.from_pool, "to_pool": eff.to_pool})
                res = _walk_expr(eff.amount_expr, f"{ep}.amount")
                if res:
                    return res

            elif isinstance(eff, (AddRelationshipNode, RemoveRelationshipNode)):
                if eff.rel_type not in allowed_rel_writes:
                    return GateResult("G2_POLICY", False, "FORBIDDEN_REL_WRITE", {"path": ep, "rel_type": eff.rel_type})

            elif isinstance(eff, FindEntityNode):
                if eff.max_scan > max_scan_cap:
                    return GateResult("G2_POLICY", False, "SCAN_BOUND_EXCEEDED", {"path": ep, "max_scan": eff.max_scan, "max": max_scan_cap})
                if eff.limit > max_scan_cap:
                    return GateResult("G2_POLICY", False, "SCAN_BOUND_EXCEEDED", {"path": ep, "limit": eff.limit, "max": max_scan_cap})
                if eff.entity_type is not None and eff.entity_type not in allowed_lookup_types:
                    return GateResult("G2_POLICY", False, "FORBIDDEN_ENTITY_TYPE", {"path": ep, "entity_type": eff.entity_type})
                if eff.filter_expr is not None:
                    res = _walk_expr(eff.filter_expr, f"{ep}.filter")
                    if res:
                        return res
                var_types[eff.result_var] = eff.entity_type or "agent"

            elif isinstance(eff, AggregateNode):
                res = _walk_expr(eff, ep)
                if res:
                    return res

            elif isinstance(eff, ForEachNode):
                if eff.max_iterations > max_iters_cap:
                    return GateResult("G2_POLICY", False, "SCAN_BOUND_EXCEEDED", {"path": ep, "max_iterations": eff.max_iterations, "max": max_iters_cap})
                var_types[eff.iterator_var] = "agent"
                res = _walk_effects(eff.body, f"{ep}.body")
                if res:
                    return res

            elif isinstance(eff, IfNode):
                res = _walk_expr(eff.condition, f"{ep}.condition")
                if res:
                    return res
                if _is_boundary_clamp_if(eff, "cell_x", max_x) or _is_boundary_clamp_if(eff, "cell_y", max_y):
                    continue
                res = _walk_effects(eff.then_effects, f"{ep}.then")
                if res:
                    return res
                res = _walk_effects(eff.else_effects, f"{ep}.else")
                if res:
                    return res
        return None

    for i, pre in enumerate(rule.preconditions):
        res = _walk_expr(pre, f"preconditions[{i}]")
        if res:
            return res

    res = _walk_effects(rule.effects, "effects")
    if res:
        return res

    # Static backed-transfer check
    if policy.get("require_backed_energy_and_hunger_relief", True):
        if energy_credit_vars and not autotroph_biomass_debited:
            # Must have a debit on a DIFFERENT entity variable
            has_other_debit = any(d != c for c in energy_credit_vars for d in energy_debit_vars)
            if not has_other_debit:
                return GateResult(
                    "G2_POLICY",
                    False,
                    "UNBACKED_ENERGY_INJECTION",
                    {"credit_vars": sorted(energy_credit_vars), "debit_vars": sorted(energy_debit_vars)},
                )
        if hunger_relief_vars and not autotroph_biomass_debited:
            has_other_debit = any(d != c for c in hunger_relief_vars for d in hunger_debit_vars)
            if not has_other_debit:
                return GateResult(
                    "G2_POLICY",
                    False,
                    "UNBACKED_HUNGER_ERASURE",
                    {"relief_vars": sorted(hunger_relief_vars), "debit_vars": sorted(hunger_debit_vars)},
                )
        if thirst_relief_vars and not soil_water_consumed:
            has_other_debit = any(d != c for c in thirst_relief_vars for d in thirst_debit_vars)
            if not has_other_debit:
                return GateResult(
                    "G2_POLICY",
                    False,
                    "UNBACKED_THIRST_ERASURE",
                    {"relief_vars": sorted(thirst_relief_vars), "debit_vars": sorted(thirst_debit_vars)},
                )

    return GateResult(
        "G2_POLICY",
        True,
        "OK",
        {
            "rule_id": rule.rule_id,
            "priority": rule.priority,
            "autotroph_biomass_debited": autotroph_biomass_debited,
            "energy_credit_vars": sorted(energy_credit_vars),
            "energy_debit_vars": sorted(energy_debit_vars),
        },
    )


def _build_n12_worst_case_world(version: str = "v4_2_1") -> WorldState:
    """Build a 12-agent single-cell worst-case fixture where ALL 12 agents match."""
    from genesis.agents.loader import load_agent_schemas
    from genesis.ecosystem import load_ecosystem_resources, load_ecosystem_schemas
    from genesis.grl.registry import RuleRegistry
    from tests.test_agents_phase3 import create_test_plant
    from tests.test_life_history_phase3g import create_v4_test_agent

    world = WorldState(seed=99901)
    world.audit_level = "TRACE"
    load_ecosystem_schemas(world.schema_registry)
    load_ecosystem_resources(world.resources)
    load_agent_schemas(world.schema_registry, version=version)
    if world.rule_registry is None:
        world.rule_registry = RuleRegistry(world.config)

    # Plant in cell (5, 5) with ample biomass
    create_test_plant(world, cell_x=5, cell_y=5, biomass=25.0, energy=50.0)

    # 6 hungry newborns + 6 well-fed adult parents co-located in (5, 5)
    parent_ids: List[int] = []
    for i in range(6):
        pid = create_v4_test_agent(
            world, cell_x=5, cell_y=5, sex=i % 2, age_ticks=8000,
            biomass=60.0, energy=180.0, hunger=5.0, thirst=5.0, hazard_ppm=50,
        )
        parent_ids.append(pid)

    for i in range(6):
        cid = create_v4_test_agent(
            world, cell_x=5, cell_y=5, sex=i % 2, age_ticks=60,
            biomass=30.0, energy=20.0, hunger=80.0, thirst=20.0, hazard_ppm=5,
        )
        world.relationships.add_edge(parent_ids[i], cid, "parent_of", FixedPoint.from_int(1))
    return world


def _estimate_ast_ops(nodes: List[GRLNode]) -> int:
    total = 0
    for n in nodes:
        total += 1
        if isinstance(n, BinaryOpNode):
            total += _estimate_ast_ops([n.left, n.right])
        elif isinstance(n, UnaryOpNode):
            total += _estimate_ast_ops([n.operand])
        elif isinstance(n, SetPropertyNode):
            total += _estimate_ast_ops([n.value_expr])
        elif isinstance(n, AdjustPropertyNode):
            total += _estimate_ast_ops([n.delta_expr])
        elif isinstance(n, (ConsumeResourceNode, ProduceResourceNode, TransferResourceNode)):
            total += _estimate_ast_ops([n.amount_expr])
        elif isinstance(n, IfNode):
            total += _estimate_ast_ops([n.condition]) + max(
                _estimate_ast_ops(n.then_effects),
                _estimate_ast_ops(n.else_effects),
            )
        elif isinstance(n, ForEachNode):
            body_ops = _estimate_ast_ops(n.body)
            total += n.max_iterations * (1 + body_ops)
        elif isinstance(n, FindEntityNode):
            f_ops = _estimate_ast_ops([n.filter_expr]) if n.filter_expr else 0
            total += n.max_scan * (1 + f_ops)
        elif isinstance(n, AggregateNode):
            f_ops = _estimate_ast_ops([n.filter_expr]) if n.filter_expr else 0
            e_ops = _estimate_ast_ops([n.expr]) if n.expr else 0
            total += n.max_elements * (1 + f_ops + e_ops)
    return total


def gate_g3_ops_n12(rule: RuleDefinition, proposer_params: Dict[str, Any]) -> GateResult:
    """G3: Static upper-bound analysis + measured worst-case ops at 12 agents/cell (all matching)."""
    max_ops = int(proposer_params["policy"]["max_operations_per_rule_at_n12"])
    # Static estimate for worst-case selector matches
    sel_limit = rule.target_selector.limit if rule.target_selector else 1
    sel_filter_ops = (
        _estimate_ast_ops([rule.target_selector.filter_expr])
        if (rule.target_selector and rule.target_selector.filter_expr)
        else 0
    )
    pre_ops = _estimate_ast_ops(rule.preconditions)
    per_target_ops = _estimate_ast_ops(rule.effects)
    # In a 12-agent cell, selector inspects up to 12 candidates even if limit < 12
    static_ops = pre_ops + 12 * (1 + sel_filter_ops) + sel_limit * per_target_ops

    # Measure on real 12-agent single-cell fixture with interpreter
    world = _build_n12_worst_case_world()
    interp = GRLInterpreter(world.config)
    cell = (5, 5) if rule.spatial_partitioned else None
    try:
        ok, msg = interp.execute_rule(rule, world, cell=cell)
    except Exception as exc:
        return GateResult(
            "G3_STATIC_AND_MEASURED_OPS_N12",
            False,
            "FIXTURE_EXECUTION_FAILED",
            {"measured_ops": 0, "static_estimate": static_ops, "limit": max_ops, "error": f"{type(exc).__name__}: {exc}"[:300]},
        )
    measured_ops = 0
    recs = getattr(world.event_journal, "_records", [])
    if recs:
        measured_ops = int(recs[-1].payload.get("operations_consumed", "0"))
    elif hasattr(world.event_journal, "read_all"):
        events = list(world.event_journal.read_all())
        if events:
            measured_ops = int(events[-1].payload.get("operations_consumed", "0"))

    if not ok and "max_operations_per_rule" in msg:
        return GateResult(
            "G3_STATIC_AND_MEASURED_OPS_N12",
            False,
            "MEASURED_OPS_EXCEEDED_N12",
            {"measured_ops": measured_ops, "static_estimate": static_ops, "limit": max_ops, "error": msg},
        )
    if not ok:
        return GateResult(
            "G3_STATIC_AND_MEASURED_OPS_N12",
            False,
            "FIXTURE_EXECUTION_FAILED",
            {"measured_ops": measured_ops, "static_estimate": static_ops, "error": msg},
        )
    if measured_ops > max_ops:
        return GateResult(
            "G3_STATIC_AND_MEASURED_OPS_N12",
            False,
            "MEASURED_OPS_EXCEEDED_N12",
            {"measured_ops": measured_ops, "static_estimate": static_ops, "limit": max_ops},
        )

    return GateResult(
        "G3_STATIC_AND_MEASURED_OPS_N12",
        True,
        "OK",
        {"measured_ops": measured_ops, "static_estimate": static_ops, "limit": max_ops},
    )


def gate_g4_structural(rule: RuleDefinition, proposer_params: Dict[str, Any]) -> GateResult:
    """G4: Static loop depth <= 4 and no recursion via GRLValidator."""
    validator = GRLValidator(DEFAULT_CONFIG)
    try:
        validator.validate_rule(rule)
    except GRLStructuralValidationError as exc:
        msg = str(exc)
        code = "LOOP_DEPTH_EXCEEDED" if "loop depth" in msg.lower() else "RECURSION_FORBIDDEN"
        return GateResult("G4_STRUCTURAL_LOOPS_NO_RECURSION", False, code, {"error": msg})
    except GRLValidationError as exc:
        return GateResult("G4_STRUCTURAL_LOOPS_NO_RECURSION", False, "STRUCTURAL_BOUND_EXCEEDED", {"error": str(exc)})
    return GateResult("G4_STRUCTURAL_LOOPS_NO_RECURSION", True, "OK", {"max_loop_depth": proposer_params["policy"]["max_loop_depth"]})


def _extract_id_guards(cond: GRLNode) -> Tuple[Set[str], Set[str]]:
    """Return (vars_guaranteed_non_null_when_true, vars_guaranteed_non_null_when_false)."""
    non_null_true: Set[str] = set()
    non_null_false: Set[str] = set()
    if isinstance(cond, BinaryOpNode):
        if cond.op == "AND":
            lt, _ = _extract_id_guards(cond.left)
            rt, _ = _extract_id_guards(cond.right)
            non_null_true |= lt | rt
        elif cond.op in ("NOT_EQUALS", "GREATER_THAN"):
            if isinstance(cond.left, GetPropertyNode) and cond.left.property_name == "id":
                lv = _literal_numeric_value(cond.right)
                if lv is not None and lv == FixedPoint.from_int(0):
                    non_null_true.add(cond.left.entity_var)
            if cond.op == "NOT_EQUALS" and isinstance(cond.right, GetPropertyNode) and cond.right.property_name == "id":
                rv = _literal_numeric_value(cond.left)
                if rv is not None and rv == FixedPoint.from_int(0):
                    non_null_true.add(cond.right.entity_var)
        elif cond.op == "EQUALS":
            if isinstance(cond.left, GetPropertyNode) and cond.left.property_name == "id":
                lv = _literal_numeric_value(cond.right)
                if lv is not None and lv == FixedPoint.from_int(0):
                    non_null_false.add(cond.left.entity_var)
            if isinstance(cond.right, GetPropertyNode) and cond.right.property_name == "id":
                rv = _literal_numeric_value(cond.left)
                if rv is not None and rv == FixedPoint.from_int(0):
                    non_null_false.add(cond.right.entity_var)
    elif isinstance(cond, UnaryOpNode) and cond.op == "NOT":
        it, if_ = _extract_id_guards(cond.operand)
        return if_, it
    return non_null_true, non_null_false


def _check_expr_bindings(
    node: GRLNode,
    path: str,
    bound_non_null: Set[str],
    nullable_vars: Set[str],
    phase: str,
    *,
    allow_vars: Optional[Set[str]] = None,
) -> Optional[GateResult]:
    from genesis.grl.ast import HasRelationshipNode

    if isinstance(node, GetPropertyNode):
        var = node.entity_var
        if phase == "preconditions":
            return GateResult(
                "G4B_STATIC_BINDING_SAFETY",
                False,
                "UNBOUND_VAR_IN_PRECONDITIONS",
                {
                    "path": path,
                    "variable": var,
                    "property": node.property_name,
                    "phase": "preconditions",
                    "hint": f"'{var}' is unbound in preconditions (evaluated before target_selector binds 'target'); move check to target_selector.filter or effects.",
                },
            )
        if allow_vars is not None and var not in allow_vars:
            return GateResult(
                "G4B_STATIC_BINDING_SAFETY",
                False,
                "UNBOUND_VAR_IN_SELECTOR_FILTER",
                {
                    "path": path,
                    "variable": var,
                    "property": node.property_name,
                    "phase": phase,
                    "hint": f"Only {sorted(allow_vars)} may be referenced in {phase}; '{var}' is unbound here.",
                },
            )
        if var in nullable_vars and var not in bound_non_null and node.property_name != "id":
            return GateResult(
                "G4B_STATIC_BINDING_SAFETY",
                False,
                "UNGUARDED_FIND_RESULT_USE",
                {
                    "path": path,
                    "variable": var,
                    "property": node.property_name,
                    "phase": phase,
                    "hint": f"'{var}' comes from FIND_ENTITY and may be None; guard inside IF with NOT_EQUALS(GET_PROPERTY({var}, 'id'), '0') before reading '{node.property_name}'.",
                },
            )
        if var not in bound_non_null and var not in nullable_vars:
            if phase == "find_entity_filter":
                hint = (
                    f"Inside FIND_ENTITY.filter, only 'target' and 'candidate' are bound "
                    f"('candidate' is the element being tested; result_var '{var}' is assigned only after FIND_ENTITY completes). "
                    f"Replace '{var}' with 'candidate' in this filter."
                )
            else:
                hint = f"Variable '{var}' has not been bound by target_selector or an enclosing FIND_ENTITY/FOR_EACH/AGGREGATE."
            return GateResult(
                "G4B_STATIC_BINDING_SAFETY",
                False,
                "UNBOUND_VAR_REF",
                {
                    "path": path,
                    "variable": var,
                    "phase": phase,
                    "hint": hint,
                },
            )
        return None

    if isinstance(node, HasRelationshipNode):
        for field_name, var in (("source", node.source_var), ("target", node.target_var)):
            if phase == "preconditions":
                return GateResult(
                    "G4B_STATIC_BINDING_SAFETY",
                    False,
                    "UNBOUND_VAR_IN_PRECONDITIONS",
                    {
                        "path": f"{path}.{field_name}",
                        "variable": var,
                        "phase": "preconditions",
                        "hint": f"'{var}' is unbound in preconditions (evaluated before target_selector binds 'target'); move HAS_RELATIONSHIP to target_selector.filter or effects.",
                    },
                )
            if allow_vars is not None and var not in allow_vars:
                return GateResult(
                    "G4B_STATIC_BINDING_SAFETY",
                    False,
                    "UNBOUND_VAR_IN_SELECTOR_FILTER",
                    {
                        "path": f"{path}.{field_name}",
                        "variable": var,
                        "phase": phase,
                        "hint": f"Only {sorted(allow_vars)} may be referenced in {phase}; '{var}' is unbound here.",
                    },
                )
            if var in nullable_vars and var not in bound_non_null:
                return GateResult(
                    "G4B_STATIC_BINDING_SAFETY",
                    False,
                    "UNGUARDED_FIND_RESULT_USE",
                    {
                        "path": f"{path}.{field_name}",
                        "variable": var,
                        "phase": phase,
                        "hint": f"'{var}' comes from FIND_ENTITY and may be None; guard HAS_RELATIONSHIP inside IF with NOT_EQUALS(GET_PROPERTY({var}, 'id'), '0').",
                    },
                )
            if var not in bound_non_null and var not in nullable_vars:
                if phase == "find_entity_filter":
                    hint = (
                        f"Inside FIND_ENTITY.filter, only 'target' and 'candidate' are bound "
                        f"('candidate' is the element being tested; result_var '{var}' is assigned only after FIND_ENTITY completes). "
                        f"Use 'candidate' instead of '{var}' in HAS_RELATIONSHIP.{field_name}."
                    )
                else:
                    hint = f"Variable '{var}' is unbound in HAS_RELATIONSHIP.{field_name}."
                return GateResult(
                    "G4B_STATIC_BINDING_SAFETY",
                    False,
                    "UNBOUND_VAR_REF",
                    {
                        "path": f"{path}.{field_name}",
                        "variable": var,
                        "phase": phase,
                        "hint": hint,
                    },
                )
        return None

    if isinstance(node, BinaryOpNode):
        err = _check_expr_bindings(node.left, f"{path}.left", bound_non_null, nullable_vars, phase, allow_vars=allow_vars)
        if err:
            return err
        return _check_expr_bindings(node.right, f"{path}.right", bound_non_null, nullable_vars, phase, allow_vars=allow_vars)

    if isinstance(node, UnaryOpNode):
        return _check_expr_bindings(node.operand, f"{path}.operand", bound_non_null, nullable_vars, phase, allow_vars=allow_vars)

    if isinstance(node, AggregateNode):
        inner_nn = set(bound_non_null) | {node.element_var}
        if node.filter_expr is not None:
            err = _check_expr_bindings(node.filter_expr, f"{path}.filter", inner_nn, nullable_vars, "aggregate_filter")
            if err:
                return err
        if node.expr is not None:
            err = _check_expr_bindings(node.expr, f"{path}.expr", inner_nn, nullable_vars, "aggregate_expr")
            if err:
                return err
        return None

    return None


def _check_effect_list_bindings(
    effects: List[GRLNode],
    path_prefix: str,
    bound_non_null: Set[str],
    nullable_vars: Set[str],
) -> Tuple[Optional[GateResult], Set[str], Set[str]]:
    nn = set(bound_non_null)
    nu = set(nullable_vars)
    for idx, eff in enumerate(effects):
        p = f"{path_prefix}[{idx}]"
        if isinstance(eff, FindEntityNode):
            if eff.filter_expr is not None:
                f_nn = set(nn) | {"candidate"}
                err = _check_expr_bindings(eff.filter_expr, f"{p}.filter", f_nn, nu, "find_entity_filter")
                if err:
                    return err, nn, nu
            nu.add(eff.result_var)
            nn.discard(eff.result_var)
        elif isinstance(eff, (SetPropertyNode, AdjustPropertyNode)):
            var = eff.entity_var
            if var in nu and var not in nn:
                return (
                    GateResult(
                        "G4B_STATIC_BINDING_SAFETY",
                        False,
                        "UNGUARDED_FIND_RESULT_USE",
                        {
                            "path": p,
                            "variable": var,
                            "property": eff.property_name,
                            "phase": "effects",
                            "hint": f"'{var}' comes from FIND_ENTITY and may be None; guard inside IF with NOT_EQUALS(GET_PROPERTY({var}, 'id'), '0') before modifying '{eff.property_name}'.",
                        },
                    ),
                    nn,
                    nu,
                )
            if var not in nn and var not in nu:
                return (
                    GateResult(
                        "G4B_STATIC_BINDING_SAFETY",
                        False,
                        "UNBOUND_VAR_REF",
                        {
                            "path": p,
                            "variable": var,
                            "phase": "effects",
                            "hint": f"Variable '{var}' has not been bound before {p}.",
                        },
                    ),
                    nn,
                    nu,
                )
            val_expr = eff.value_expr if isinstance(eff, SetPropertyNode) else eff.delta_expr
            err = _check_expr_bindings(val_expr, f"{p}.value", nn, nu, "effects")
            if err:
                return err, nn, nu
        elif isinstance(eff, IfNode):
            err = _check_expr_bindings(eff.condition, f"{p}.condition", nn, nu, "effects")
            if err:
                return err, nn, nu
            t_guards, f_guards = _extract_id_guards(eff.condition)
            err_t, _, _ = _check_effect_list_bindings(eff.then_effects, f"{p}.then", nn | t_guards, nu)
            if err_t:
                return err_t, nn, nu
            err_e, _, _ = _check_effect_list_bindings(eff.else_effects, f"{p}.else", nn | f_guards, nu)
            if err_e:
                return err_e, nn, nu
        elif isinstance(eff, ForEachNode):
            err_b, _, _ = _check_effect_list_bindings(eff.body, f"{p}.body", nn | {eff.iterator_var}, nu)
            if err_b:
                return err_b, nn, nu
        elif isinstance(eff, AggregateNode):
            inner_nn = set(nn) | {eff.element_var}
            if eff.filter_expr is not None:
                err = _check_expr_bindings(eff.filter_expr, f"{p}.filter", inner_nn, nu, "aggregate_filter")
                if err:
                    return err, nn, nu
            if eff.expr is not None:
                err = _check_expr_bindings(eff.expr, f"{p}.expr", inner_nn, nu, "aggregate_expr")
                if err:
                    return err, nn, nu
            if eff.result_var:
                # Aggregate result is numeric, not an entity
                pass
    return None, nn, nu


def gate_g4b_binding_safety(rule: RuleDefinition) -> GateResult:
    """NEW Stage 3b rejection condition: static unbound-reference & FIND_ENTITY null-guard check.

    Explicitly recorded as a new rejection condition (NOT an unchanged Stage 2/3 gate).
    """
    for i, pre in enumerate(rule.preconditions):
        err = _check_expr_bindings(pre, f"preconditions[{i}]", set(), set(), "preconditions")
        if err:
            return err

    if rule.target_selector and rule.target_selector.filter_expr is not None:
        err = _check_expr_bindings(
            rule.target_selector.filter_expr,
            "target_selector.filter",
            {"target"},
            set(),
            "target_selector.filter",
            allow_vars={"target"},
        )
        if err:
            return err

    init_nn = {"target"} if rule.target_selector is not None else set()
    err_eff, _, _ = _check_effect_list_bindings(rule.effects, "effects", init_nn, set())
    if err_eff:
        return err_eff

    return GateResult("G4B_STATIC_BINDING_SAFETY", True, "OK", {"checked": "preconditions,selector_filter,effects"})

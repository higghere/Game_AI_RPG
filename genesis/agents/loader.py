"""GENESIS Phase 3 Agent Loader.

Loads declarative JSON agent entity schemas and GRL rules into the runtime
substrate without any agent-specific Python classes.
"""

from __future__ import annotations
import json
from pathlib import Path

from genesis.agents.params import load_agents_params
from genesis.core.arithmetic import FixedPoint
from genesis.grl.parser import GRLParser
from genesis.grl.registry import RuleRegistry
from genesis.substrate.properties import EntityTypeSchema, PropertyDefinition, PropertyType, SchemaRegistry
from genesis.substrate.world_state import WorldState

DATA_DIR = Path(__file__).resolve().parent / "data"


def _normalize_version(version: str) -> str:
    return "v4_1" if version in ("v4_1", "v4.1") else version


def _apply_params_to_rule_dict(rule_dict: dict, params_data: dict) -> dict:
    """Apply canonical agent parameter values structurally into a parsed v4 rule dict."""
    rule_id = rule_dict.get("rule_id")
    repro = params_data["actions"]["reproduction"]
    meta = params_data["actions"]["metabolism"]

    fec_ppm = str(int(repro["fecundability_ppm"]))
    energy_gate = str(repro["food_gate_energy_min"])
    biomass_gate = str(repro["food_gate_biomass_min"])
    hunger_gate = str(repro["food_gate_hunger_max"])
    pat_energy_min = str(repro["paternal_min_energy_for_mating"])
    cooldown = str(int(repro["interbirth_cooldown_ticks"]))
    mat_age = str(int(repro["maturity_age_ticks"]))
    fert_end = str(int(repro["fertility_window_end_ticks"]))
    pat_fert_end = str(int(repro["paternal_fertility_window_end_ticks"]))
    drive_inc = str(meta["reproduction_drive_increment"])
    drive_th = str(repro["reproduction_drive_threshold"])

    if rule_id == "AR_01E_FERTILITY":
        cond = rule_dict["effects"][0]["condition"]
        cond["left"]["right"]["value"] = mat_age
        cond["right"]["right"]["value"] = fert_end
        then_ops = rule_dict["effects"][0]["then"]
        then_ops[0]["then"][0]["delta"]["value"] = drive_inc
        then_ops[1]["condition"]["left"]["right"]["value"] = drive_th
    elif rule_id == "AR_01F_TRANSITIONS":
        # Band 1 maturity (5475) and Band 2 mortality hazard + paternal fertility end (16425).
        rule_dict["effects"][0]["then"][0]["condition"]["right"]["value"] = mat_age
        rule_dict["effects"][0]["else"][0]["then"][0]["condition"]["right"]["value"] = pat_fert_end
    elif rule_id == "AR_01H_FERT_WINDOW_ON":
        age_cond = rule_dict["target_selector"]["filter"]["right"]["right"]
        age_cond["left"]["right"]["value"] = mat_age
        age_cond["right"]["right"]["value"] = fert_end
    elif rule_id == "AR_01H_FERT_WINDOW_OFF":
        rule_dict["name"] = "Clear Female Fertility Window Exit"
        rule_dict["target_selector"]["filter"] = {
            "op": "AND",
            "left": {
                "op": "OR",
                "left": {
                    "op": "EQUALS",
                    "left": {"op": "GET_PROPERTY", "entity": "target", "property": "is_fert_female"},
                    "right": {"op": "LITERAL", "type": "INT64", "value": "1"},
                },
                "right": {
                    "op": "EQUALS",
                    "left": {"op": "GET_PROPERTY", "entity": "target", "property": "repro_ready"},
                    "right": {"op": "LITERAL", "type": "INT64", "value": "1"},
                },
            },
            "right": {
                "op": "GREATER_THAN_OR_EQUAL",
                "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"},
                "right": {"op": "LITERAL", "type": "INT64", "value": fert_end},
            },
        }
        rule_dict["effects"] = [
            {
                "op": "SET_PROPERTY",
                "entity": "target",
                "property": "is_fert_female",
                "value": {"op": "LITERAL", "type": "INT64", "value": "0"},
            },
            {
                "op": "SET_PROPERTY",
                "entity": "target",
                "property": "repro_ready",
                "value": {"op": "LITERAL", "type": "INT64", "value": "0"},
            },
        ]
    elif rule_id == "AR_05_REPRODUCE":
        gate_if = rule_dict["effects"][1]
        gate_if["condition"]["left"]["right"]["value"] = energy_gate
        gate_if["condition"]["right"]["right"]["value"] = biomass_gate
        mate_if = gate_if["then"][0]
        hunger_if = mate_if["then"][0]
        hunger_if["condition"]["left"]["right"]["value"] = hunger_gate
        hunger_if["condition"]["right"]["right"]["value"] = pat_energy_min
        fec_if = hunger_if["then"][0]
        fec_if["condition"]["right"]["value"] = fec_ppm
        for eff in fec_if["then"]:
            if (
                eff.get("op") == "SET_PROPERTY"
                and eff.get("entity") == "target"
                and eff.get("property") == "reproduction_cooldown"
            ):
                eff["value"]["value"] = cooldown
    return rule_dict


def load_agent_schemas(registry: SchemaRegistry, version: str = "v3") -> None:
    """Load and register the agent entity schema from JSON declaration."""
    norm_ver = _normalize_version(version)
    schema_dir_name = "schemas" if norm_ver == "v3" else ("schemas_v4" if norm_ver == "v4_1" else f"schemas_{norm_ver}")
    schemas_dir = DATA_DIR / schema_dir_name
    schema_files = sorted(schemas_dir.glob("*.json"), key=lambda p: p.name)
    for file_path in schema_files:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        type_name = data["entity_type"]
        schema = EntityTypeSchema(type_name)
        props_data = data.get("properties", {})
        for p_name in sorted(props_data.keys()):
            p_info = props_data[p_name]
            p_type = PropertyType(p_info["type"])
            min_v = p_info.get("min")
            max_v = p_info.get("max")
            def_v = p_info.get("default")

            if p_type == PropertyType.FIXED_POINT:
                min_v = FixedPoint.from_decimal_string(str(min_v)) if min_v is not None else None
                max_v = FixedPoint.from_decimal_string(str(max_v)) if max_v is not None else None
                def_v = FixedPoint.from_decimal_string(str(def_v)) if def_v is not None else None
            elif p_type == PropertyType.INT64:
                min_v = int(min_v) if min_v is not None else None
                max_v = int(max_v) if max_v is not None else None
                def_v = int(def_v) if def_v is not None else None

            prop_def = PropertyDefinition(
                name=p_name,
                prop_type=p_type,
                default_value=def_v,
                min_value=min_v,
                max_value=max_v,
            )
            schema.add_property(prop_def)
        registry.register_type(schema)


def load_agent_rules(
    rule_registry: RuleRegistry,
    world: WorldState,
    mutation_rate_per_thousand: int = 10,
    version: str = "v3",
) -> None:
    """Parse and register agent behavior GRL rules."""
    norm_ver = _normalize_version(version)
    rules_dir_name = "rules" if norm_ver == "v3" else ("rules_v4" if norm_ver == "v4_1" else f"rules_{norm_ver}")
    rules_dir = DATA_DIR / rules_dir_name
    params_data = load_agents_params("v4_1", verify_hash=True) if norm_ver == "v4_1" else None
    rule_files = sorted(rules_dir.glob("*.json"), key=lambda p: p.name)
    parser = GRLParser()
    for file_path in rule_files:
        with open(file_path, "r", encoding="utf-8") as f:
            rule_dict = json.load(f)
        if params_data is not None:
            rule_dict = _apply_params_to_rule_dict(rule_dict, params_data)
        if rule_dict.get("rule_id") in ("AR_05_REPRODUCE", "AR_05B_NEWBORN_MUTATION") and mutation_rate_per_thousand != 10:
            rule_str = json.dumps(rule_dict)
            rule_str = rule_str.replace('"value": "10"', f'"value": "{mutation_rate_per_thousand}"')
            rule_dict = json.loads(rule_str)
        rule = parser.parse_rule(rule_dict)
        rule_registry.register_rule(rule, world=world)


def load_agents(
    world: WorldState,
    mutation_rate_per_thousand: int = 10,
    version: str = "v3",
) -> None:
    """Initialize world with full agent definitions: schema and behavior rules."""
    load_agent_schemas(world.schema_registry, version=version)
    if world.rule_registry is None:
        world.rule_registry = RuleRegistry(world.config)
    load_agent_rules(
        world.rule_registry,
        world,
        mutation_rate_per_thousand=mutation_rate_per_thousand,
        version=version,
    )

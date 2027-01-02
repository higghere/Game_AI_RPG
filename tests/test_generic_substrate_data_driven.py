"""End-to-end test proving a novel entity type, bounded properties, and GRL rule
can be defined purely as JSON data files in a temp directory, loaded via existing
runtime functions (zero genesis/ changes, zero manual PropertyDefinition/schema
construction), executed, bounds-checked, and persisted bit-identically across
save and reload.

Note: `EntityTypeSchema.from_dict` / `SchemaRegistry.register_type` load canonical
schema JSON from any path. The domain directory loaders (`load_agent_schemas`,
`load_ecosystem_schemas`) remain hardcoded to their package `DATA_DIR` and use
the authoring JSON format (`entity_type` / `type` / `min` / `max` / `default`).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from genesis.core.arithmetic import FixedPoint
from genesis.core.errors import PropertySchemaValidationError, PropertyValueOutOfBoundsError
from genesis.grl.parser import GRLParser
from genesis.grl.registry import RuleRegistry
from genesis.persistence.snapshot import SnapshotManager
from genesis.proposer.evaluator import compute_full_state_hash
from genesis.substrate.properties import EntityTypeSchema
from genesis.substrate.world_state import WorldState

_NOVEL_SCHEMA_JSON = """{
  "type_name": "quartz_node",
  "properties": {
    "charge": {
      "name": "charge",
      "prop_type": "FIXED_POINT",
      "default_value": "25000000",
      "min_value": "0",
      "max_value": "100000000",
      "read_only": false
    },
    "pulse_count": {
      "name": "pulse_count",
      "prop_type": "INT64",
      "default_value": "0",
      "min_value": "0",
      "max_value": "10",
      "read_only": false
    },
    "phase": {
      "name": "phase",
      "prop_type": "ENUM",
      "default_value": "dormant",
      "allowed_variants": ["dormant", "active"],
      "read_only": false
    }
  }
}
"""

_NOVEL_RULE_JSON = """{
  "rule_id": "QUARTZ_PULSE_STEP",
  "name": "Quartz Node Pulse Step",
  "version": "1.0.0",
  "priority": 50,
  "target_selector": {
    "entity_type": "quartz_node",
    "limit": 10,
    "filter": {
      "op": "AND",
      "left": {
        "op": "LESS_THAN",
        "left": {"op": "GET_PROPERTY", "entity": "target", "property": "charge"},
        "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "100.000000"}
      },
      "right": {
        "op": "LESS_THAN",
        "left": {"op": "GET_PROPERTY", "entity": "target", "property": "pulse_count"},
        "right": {"op": "LITERAL", "type": "INT64", "value": "10"}
      }
    }
  },
  "preconditions": [],
  "effects": [
    {
      "op": "ADJUST_PROPERTY",
      "entity": "target",
      "property": "charge",
      "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "15.000000"}
    },
    {
      "op": "ADJUST_PROPERTY",
      "entity": "target",
      "property": "pulse_count",
      "delta": {"op": "LITERAL", "type": "INT64", "value": "1"}
    },
    {
      "op": "SET_PROPERTY",
      "entity": "target",
      "property": "phase",
      "value": {"op": "LITERAL", "type": "STRING", "value": "active"}
    }
  ]
}
"""


class TestGenericSubstrateDataDriven(unittest.TestCase):
    def test_novel_json_schema_and_rule_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            schema_path = tmp / "novel_schema.json"
            rule_path = tmp / "novel_rule.json"
            schema_path.write_text(_NOVEL_SCHEMA_JSON, encoding="utf-8")
            rule_path.write_text(_NOVEL_RULE_JSON, encoding="utf-8")

            # Load schema and rule exclusively from the temporary JSON files.
            schema_data = json.loads(schema_path.read_text(encoding="utf-8"))
            rule_data = json.loads(rule_path.read_text(encoding="utf-8"))
            type_name = schema_data["type_name"]

            world = WorldState(seed=707)
            self.assertFalse(world.schema_registry.has_type(type_name))

            loaded_schema = EntityTypeSchema.from_dict(schema_data)
            world.schema_registry.register_type(loaded_schema)
            world.rule_registry = RuleRegistry(world.config)
            loaded_rule = GRLParser().parse_rule(rule_data)
            world.rule_registry.register_rule(loaded_rule, world=world)

            # Instantiate using schema defaults only.
            ent = world.entities.create_entity(
                type_name, world.clock.current_tick, {}, world.schema_registry
            )
            self.assertEqual(ent.get_property("charge"), FixedPoint.from_int(25))
            self.assertEqual(ent.get_property("pulse_count"), 0)
            self.assertEqual(ent.get_property("phase"), "dormant")

            # Bounds and enum rejections enforced by the loaded schema.
            with self.assertRaises(PropertyValueOutOfBoundsError):
                world.entities.create_entity(
                    type_name, world.clock.current_tick, {"charge": "150.0"}, world.schema_registry
                )
            with self.assertRaises(PropertyValueOutOfBoundsError):
                world.entities.create_entity(
                    type_name, world.clock.current_tick, {"pulse_count": 11}, world.schema_registry
                )
            with self.assertRaises(PropertySchemaValidationError):
                world.entities.create_entity(
                    type_name, world.clock.current_tick, {"phase": "overloaded"}, world.schema_registry
                )

            # Execute 1 tick and verify rule-driven mutations.
            world.advance_tick()
            self.assertEqual(ent.get_property("charge"), FixedPoint.from_int(40))
            self.assertEqual(ent.get_property("pulse_count"), 1)
            self.assertEqual(ent.get_property("phase"), "active")

            # Save and reload at tick 1, then advance 2 more ticks on both worlds.
            mgr = SnapshotManager(str(tmp / "snapshots"))
            snap_path, _ = mgr.save_snapshot(world, "tick1.json")
            reloaded = mgr.load_snapshot(
                snap_path, config=world.config, journal_dir=world.event_journal.journal_dir
            )

            world.advance_tick()
            world.advance_tick()
            reloaded.advance_tick()
            reloaded.advance_tick()

            self.assertEqual(compute_full_state_hash(reloaded), compute_full_state_hash(world))
            self.assertEqual(reloaded.event_journal.last_hash, world.event_journal.last_hash)

            rel_ent = reloaded.entities.get_entity(ent.id)
            self.assertIsNotNone(rel_ent)
            self.assertEqual(rel_ent.get_property("charge"), FixedPoint.from_int(70))
            self.assertEqual(rel_ent.get_property("pulse_count"), 3)
            self.assertEqual(rel_ent.get_property("phase"), "active")


if __name__ == "__main__":
    unittest.main()

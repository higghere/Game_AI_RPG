"""Tests for authorized interpreter None guards, Stage 3b static binding safety, and separate runtime error codes."""

from __future__ import annotations

import copy
import json
import unittest

from experiments.proposer_stage2_proposals import (
    oracle_alloparent_provision_rule,
    oracle_parent_provision_rule,
)
from genesis.agents.loader import load_agents
from genesis.ecosystem import load_ecosystem_resources, load_ecosystem_schemas
from genesis.grl.parser import GRLParser
from genesis.proposer.evaluator import _check_single_run_invariants
from genesis.proposer.params import load_proposer_params
from genesis.proposer.pipeline import evaluate_proposal
from genesis.proposer.policy import gate_g4b_binding_safety
from genesis.substrate.world_state import WorldState
from tests.test_life_history_phase3g import create_v4_test_agent


def _rename_vars(obj, mapping):
    if isinstance(obj, dict):
        return {
            k: (mapping.get(v, v) if k in ("entity", "result_var", "source", "target", "iterator_var", "element_var") and isinstance(v, str) else _rename_vars(v, mapping))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_rename_vars(x, mapping) for x in obj]
    return obj


def _make_world():
    w = WorldState(seed=42)
    w.audit_level = "SUMMARY"
    load_ecosystem_schemas(w.schema_registry)
    load_ecosystem_resources(w.resources)
    load_agents(w, version="v4_2_1")
    create_v4_test_agent(w, cell_x=5, cell_y=5, sex=0, age_ticks=100, energy=50.0, hunger=20.0)
    return w


class TestStage3bFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.params = load_proposer_params("v6", verify_hash=True)
        cls.parser = GRLParser()

    def test_01_interpreter_ordered_comparison_with_none_raises_grl_execution_error(self) -> None:
        for op in ("LESS_THAN", "LESS_THAN_OR_EQUAL", "GREATER_THAN", "GREATER_THAN_OR_EQUAL"):
            for side in ("left", "right"):
                expr = (
                    {
                        "op": op,
                        "left": {"op": "GET_PROPERTY", "entity": "target", "property": "energy"},
                        "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "10.000000"},
                    }
                    if side == "left"
                    else {
                        "op": op,
                        "left": {"op": "LITERAL", "type": "FIXED_POINT", "value": "10.000000"},
                        "right": {"op": "GET_PROPERTY", "entity": "target", "property": "energy"},
                    }
                )
                rule = self.parser.parse_rule({
                    "rule_id": "LLM_TEST_NONE_CMP",
                    "name": "Test None Cmp",
                    "version": "1.0.0",
                    "priority": 40,
                    "spatial_partitioned": True,
                    "target_selector": {"entity_type": "agent", "limit": 1},
                    "preconditions": [expr],
                    "effects": [],
                })
                w = _make_world()
                ok, msg = w.rule_registry.interpreter.execute_rule(rule, w, cell=(5, 5))
                self.assertFalse(ok)
                self.assertIn("GRLExecutionError", msg)
                self.assertIn("None operand", msg)
                self.assertEqual(w.event_journal._records[-1].event_type, "rule_execution_failed")
                self.assertEqual(w.event_journal._records[-1].payload["error_type"], "GRLExecutionError")

    def test_02_interpreter_has_relationship_with_none_raises_grl_execution_error(self) -> None:
        for src_var, tgt_var in (("ent_1", "target"), ("target", "ent_1")):
            rule = self.parser.parse_rule({
                "rule_id": "LLM_TEST_NONE_REL",
                "name": "Test None Rel",
                "version": "1.0.0",
                "priority": 40,
                "spatial_partitioned": True,
                "target_selector": {"entity_type": "agent", "limit": 1},
                "preconditions": [],
                "effects": [
                    {
                        "op": "FIND_ENTITY", "result_var": "ent_1", "collection_source": "incoming_relationships",
                        "rel_type": "parent_of", "entity_type": "agent", "max_scan": 2, "limit": 1,
                    },
                    {
                        "op": "IF",
                        "condition": {"op": "HAS_RELATIONSHIP", "source": src_var, "target": tgt_var, "rel_type": "parent_of"},
                        "then": [],
                        "else": [],
                    },
                ],
            })
            w = _make_world()
            ok, msg = w.rule_registry.interpreter.execute_rule(rule, w, cell=(5, 5))
            self.assertFalse(ok)
            self.assertIn("GRLExecutionError", msg)
            self.assertIn("HAS_RELATIONSHIP received None operand", msg)
            self.assertEqual(w.event_journal._records[-1].event_type, "rule_execution_failed")

    def test_03_static_binding_safety_accepts_both_renamed_oracles_and_guarded_find(self) -> None:
        for fn in (oracle_parent_provision_rule, oracle_alloparent_provision_rule):
            renamed = _rename_vars(copy.deepcopy(fn()), {"parent": "ent_1", "donor": "ent_1"})
            rule = self.parser.parse_rule(renamed)
            g4b = gate_g4b_binding_safety(rule)
            self.assertTrue(g4b.passed, msg=f"{rule.rule_id} failed G4B: {g4b.reason_code} {g4b.details}")

        # Guarded via nested IF (because interpreter AND is eager, not short-circuiting)
        guarded_nested = self.parser.parse_rule({
            "rule_id": "LLM_GUARDED_NESTED",
            "name": "Guarded Nested IF",
            "version": "1.0.0",
            "priority": 50,
            "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 2},
            "preconditions": [],
            "effects": [
                {"op": "FIND_ENTITY", "result_var": "ent_1", "collection_source": "cell_entities", "entity_type": "agent", "max_scan": 4, "limit": 1},
                {
                    "op": "IF",
                    "condition": {"op": "NOT_EQUALS", "left": {"op": "GET_PROPERTY", "entity": "ent_1", "property": "id"}, "right": {"op": "LITERAL", "type": "INT64", "value": "0"}},
                    "then": [
                        {
                            "op": "IF",
                            "condition": {"op": "GREATER_THAN_OR_EQUAL", "left": {"op": "GET_PROPERTY", "entity": "ent_1", "property": "energy"}, "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "50.000000"}},
                            "then": [
                                {"op": "ADJUST_PROPERTY", "entity": "ent_1", "property": "energy", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "-5.000000"}},
                                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "5.000000"}},
                            ],
                            "else": [],
                        }
                    ],
                    "else": [],
                },
            ],
        })
        self.assertTrue(gate_g4b_binding_safety(guarded_nested).passed)

    def test_04_static_binding_safety_rejects_unbound_and_unguarded_with_var_and_path(self) -> None:
        # 1. target in preconditions
        r_pre = self.parser.parse_rule({
            "rule_id": "LLM_BAD_PRE", "name": "Bad Pre", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 2},
            "preconditions": [{"op": "LESS_THAN", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"}, "right": {"op": "LITERAL", "type": "INT64", "value": "365"}}],
            "effects": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.100000"}}],
        })
        res = gate_g4b_binding_safety(r_pre)
        self.assertFalse(res.passed)
        self.assertEqual(res.reason_code, "UNBOUND_VAR_IN_PRECONDITIONS")
        self.assertEqual(res.details["variable"], "target")
        self.assertIn("preconditions[0]", res.details["path"])

        # 2. unguarded FIND_ENTITY use
        r_ug = self.parser.parse_rule({
            "rule_id": "LLM_BAD_FIND", "name": "Bad Find", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 2},
            "preconditions": [],
            "effects": [
                {"op": "FIND_ENTITY", "result_var": "ent_1", "collection_source": "cell_entities", "entity_type": "agent", "max_scan": 4, "limit": 1},
                {"op": "ADJUST_PROPERTY", "entity": "ent_1", "property": "energy", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "-5.000000"}},
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "5.000000"}},
            ],
        })
        res2 = gate_g4b_binding_safety(r_ug)
        self.assertFalse(res2.passed)
        self.assertEqual(res2.reason_code, "UNGUARDED_FIND_RESULT_USE")
        self.assertEqual(res2.details["variable"], "ent_1")
        self.assertIn("effects[1]", res2.details["path"])

        # 3. pipeline integration exposes G4B_STATIC_BINDING_SAFETY as distinct gate
        p_res = evaluate_proposal("T_G4B", json.dumps({
            "rule_id": "LLM_BAD_PRE", "name": "Bad Pre", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 2},
            "preconditions": [{"op": "LESS_THAN", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"}, "right": {"op": "LITERAL", "type": "INT64", "value": "365"}}],
            "effects": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "fatigue", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.100000"}}],
        }), self.params, enable_binding_safety_gate=True)
        self.assertEqual(p_res["failing_gate"], "G4B_STATIC_BINDING_SAFETY")
        self.assertEqual(p_res["failing_code"], "UNBOUND_VAR_IN_PRECONDITIONS")

    def test_05_separate_quota_and_runtime_error_reason_codes(self) -> None:
        base = {
            "quota_failures": 0, "runtime_errors": 0, "skipped_ticks": 0, "oob_ticks": 0,
            "peak_cell_density": 5, "peak_touches": 100, "max_energy": "180.000000",
            "audit": {"unbacked_energy_raw": 0, "unbacked_hunger_raw": 0, "unbacked_thirst_raw": 0, "max_displacement": 0, "mass_drift_raw": 0},
        }
        self.assertIsNone(_check_single_run_invariants(base, self.params))
        q_bad = {**base, "quota_failures": 1}
        self.assertEqual(_check_single_run_invariants(q_bad, self.params), "SCREENING_QUOTA_FAILURE")
        r_bad = {**base, "runtime_errors": 1}
        self.assertEqual(_check_single_run_invariants(r_bad, self.params), "SCREENING_RUNTIME_ERROR")

    def test_06_cross_cell_audit_accepts_backed_and_rejects_unbacked_gains(self) -> None:
        from genesis.core.arithmetic import FixedPoint
        from genesis.proposer.evaluator import BackedTransferAudit, install_llm_audit_wrapper

        def _setup_pair(child_delta: str, parent_delta: str):
            w = WorldState(seed=7)
            w.audit_level = "SUMMARY"
            load_ecosystem_schemas(w.schema_registry)
            load_ecosystem_resources(w.resources)
            load_agents(w, version="v4_2_1")
            pid = create_v4_test_agent(w, cell_x=12, cell_y=12, sex=0, age_ticks=8000, energy=120.0, hunger=10.0)
            cid = create_v4_test_agent(w, cell_x=5, cell_y=5, sex=1, age_ticks=50, energy=40.0, hunger=40.0)
            w.relationships.add_edge(pid, cid, "parent_of", FixedPoint.from_int(1))
            rule = self.parser.parse_rule({
                "rule_id": "LLM_XCELL_TEST", "name": "Cross Cell Test", "version": "1.0.0",
                "priority": 50, "spatial_partitioned": True,
                "target_selector": {"entity_type": "agent", "limit": 2},
                "preconditions": [],
                "effects": [
                    {"op": "FIND_ENTITY", "result_var": "ent_1", "collection_source": "incoming_relationships", "rel_type": "parent_of", "entity_type": "agent", "max_scan": 2, "limit": 1},
                    {"op": "IF", "condition": {"op": "NOT_EQUALS", "left": {"op": "GET_PROPERTY", "entity": "ent_1", "property": "id"}, "right": {"op": "LITERAL", "type": "INT64", "value": "0"}},
                     "then": [
                         {"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": child_delta}},
                         {"op": "ADJUST_PROPERTY", "entity": "ent_1", "property": "energy", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": parent_delta}},
                     ], "else": []},
                ],
            })
            aud = BackedTransferAudit()
            install_llm_audit_wrapper(w, aud, rule_prefix="LLM_")
            ok, msg = w.rule_registry.interpreter.execute_rule(rule, w, cell=(5, 5))
            return ok, msg, aud

        # Backed cross-cell (+20 child in (5,5), -20 parent in (12,12)) -> ACCEPTED
        ok1, msg1, aud1 = _setup_pair("20.000000", "-20.000000")
        self.assertTrue(ok1, msg=msg1)
        self.assertEqual(aud1.unbacked_energy_raw, 0)

        # Unbacked cross-cell (+20 child in (5,5), -5 parent in (12,12)) -> REJECTED (+15 unbacked)
        ok2, msg2, aud2 = _setup_pair("20.000000", "-5.000000")
        self.assertTrue(ok2, msg=msg2)
        self.assertEqual(aud2.unbacked_energy_raw, 15_000_000)

        # Unbacked same-cell gain (+20 child, no debit) -> REJECTED (+20 unbacked)
        w3 = _make_world()
        r3 = self.parser.parse_rule({
            "rule_id": "LLM_SAMECELL_BAD", "name": "Same Cell Bad", "version": "1.0.0",
            "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 1},
            "preconditions": [],
            "effects": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "energy", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "20.000000"}}],
        })
        aud3 = BackedTransferAudit()
        install_llm_audit_wrapper(w3, aud3, rule_prefix="LLM_")
        w3.rule_registry.interpreter.execute_rule(r3, w3, cell=(5, 5))
        self.assertEqual(aud3.unbacked_energy_raw, 20_000_000)

    def test_07_g4b_find_entity_filter_hint_names_candidate(self) -> None:
        r = self.parser.parse_rule({
            "rule_id": "LLM_BAD_CAND", "name": "Bad Cand", "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 2},
            "preconditions": [],
            "effects": [
                {
                    "op": "FIND_ENTITY", "result_var": "ent_1", "collection_source": "cell_entities", "entity_type": "agent",
                    "filter": {"op": "GREATER_THAN", "left": {"op": "GET_PROPERTY", "entity": "ent_1", "property": "energy"}, "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "50.000000"}},
                    "max_scan": 4, "limit": 1,
                },
            ],
        })
        res = gate_g4b_binding_safety(r)
        self.assertFalse(res.passed)
        self.assertEqual(res.reason_code, "UNBOUND_VAR_REF")
        self.assertIn("candidate", res.details["hint"])
        self.assertIn("ent_1", res.details["hint"])


if __name__ == "__main__":
    unittest.main()

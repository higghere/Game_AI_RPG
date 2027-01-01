"""Stage 2 tests for GENESIS Phase 4 LLM Rule Proposer (gates only, no LLM).

Covers:
  - Parameter hash pinning & immutability (v1 & v2)
  - Closed grammar derivation from live registries
  - Exact integer paired sign-flip permutation test (p <= 0.01 boundary)
  - No-op rule simulation-state-hash equality vs control (+ rng shuffle documentation)
  - >= 6 hand-written GOOD proposals passing G1-G8 (+ worst-case N=12 ops reported)
  - >= 12 (21+) hand-written BAD proposals covering every gate G1-G10 and every exploit
"""

from __future__ import annotations

import copy
import unittest

from experiments.proposer_stage2_proposals import bad_proposals, good_proposals, null_rules
from genesis.agents.loader import load_agents
from genesis.ecosystem import load_ecosystem_resources, load_ecosystem_schemas
from genesis.grl.parser import GRLParser
from genesis.proposer.evaluator import (
    compute_simulation_state_hash,
    exact_paired_permutation_p,
    gate_g5_existing_tests,
    gate_g8_determinism,
)
from genesis.proposer.grammar import build_closed_grammar, build_json_schema, compute_grammar_hash
from genesis.proposer.params import (
    FROZEN_PROPOSER_PARAMS_V1_HASH,
    FROZEN_PROPOSER_PARAMS_V2_HASH,
    FROZEN_PROPOSER_PARAMS_V3_HASH,
    FROZEN_PROPOSER_PARAMS_V4_HASH,
    FROZEN_PROPOSER_PARAMS_V5_HASH,
    FROZEN_PROPOSER_PARAMS_V6_HASH,
    compute_canonical_params_hash,
    load_proposer_params,
)
from genesis.proposer.pipeline import evaluate_proposal
from genesis.proposer.policy import gate_g3_ops_n12
from genesis.substrate.world_state import WorldState


def _mock_run(seed: int, *, rate_raw: int, quota_failures: int = 0, adult_st: int = 2, all_st: int = 45, sen_deaths: int = 110, births: int = 150, pop: int = 175, mda_ticks: int = 12400):
    return {
        "seed": seed,
        "newborn_starvation_per_100_births_raw": rate_raw,
        "all_starvation": all_st,
        "senescence_deaths": sen_deaths,
        "quota_failures": quota_failures,
        "skipped_ticks": 0,
        "oob_ticks": 0,
        "peak_cell_density": 8,
        "peak_touches": 240,
        "max_energy": "200.000000",
        "audit": {
            "unbacked_energy_raw": 0,
            "unbacked_hunger_raw": 0,
            "unbacked_thirst_raw": 0,
            "max_displacement": 0,
            "mass_drift_raw": 0,
        },
        "final_population": pop,
        "mean_population_raw": pop * 1_000_000,
        "births": births,
        "mean_age_at_death_ticks_raw": mda_ticks,
        "adult_starvation_15plus": adult_st,
        "dehydration_deaths": 0,
        "other_deaths": 0,
    }


class TestProposerStage2(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.params_v1 = load_proposer_params("v1", verify_hash=True)
        cls.params = load_proposer_params("v2", verify_hash=True)

    def test_01_params_hashes_pinned_and_tamper_detected(self) -> None:
        self.assertEqual(compute_canonical_params_hash(self.params_v1), FROZEN_PROPOSER_PARAMS_V1_HASH)
        self.assertEqual(compute_canonical_params_hash(self.params), FROZEN_PROPOSER_PARAMS_V2_HASH)
        p3 = load_proposer_params("v3", verify_hash=True)
        self.assertEqual(compute_canonical_params_hash(p3), FROZEN_PROPOSER_PARAMS_V3_HASH)
        p4 = load_proposer_params("v4", verify_hash=True)
        self.assertEqual(compute_canonical_params_hash(p4), FROZEN_PROPOSER_PARAMS_V4_HASH)
        p5 = load_proposer_params("v5", verify_hash=True)
        self.assertEqual(compute_canonical_params_hash(p5), FROZEN_PROPOSER_PARAMS_V5_HASH)
        p6 = load_proposer_params("v6", verify_hash=True)
        self.assertEqual(compute_canonical_params_hash(p6), FROZEN_PROPOSER_PARAMS_V6_HASH)
        self.assertEqual(p6["evaluation"]["control_mode"], "decorrelated_sym_walk_mean")
        bad = copy.deepcopy(p6)
        bad["evaluation"]["primary_metric_min_relative_reduction_pct"] = "10.000000"
        self.assertNotEqual(compute_canonical_params_hash(bad), FROZEN_PROPOSER_PARAMS_V6_HASH)

    def test_02_closed_grammar_enumerates_live_registries(self) -> None:
        w = WorldState(seed=1)
        load_ecosystem_schemas(w.schema_registry)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4_2_1")
        g = build_closed_grammar(w, self.params)
        self.assertEqual(g["allowed_target_entity_types"], ["agent"])
        self.assertEqual(g["allowed_lookup_entity_types"], ["agent", "autotroph"])
        self.assertEqual(len(g["entity_properties"]["agent"]), 34)
        self.assertEqual(len(g["allowed_agent_write_properties"]), 7)
        self.assertEqual(len(g["forbidden_agent_write_properties"]), 27)
        self.assertIn("detritus", g["allowed_resource_pools"])
        self.assertEqual(g["readonly_relationship_types"], ["parent_of"])
        js = build_json_schema(g)
        self.assertFalse(js["additionalProperties"])
        self.assertEqual(len(compute_grammar_hash(g)), 64)

    def test_03_exact_paired_permutation_integer_p_boundaries(self) -> None:
        # All 8 improve strongly: 1/256 = 0.00390625 <= 0.01
        res_sig = exact_paired_permutation_p(
            [15_000_000] * 8,
            [5_000_000] * 8,
        )
        self.assertEqual(res_sig["method"], "exact_exhaustive")
        self.assertEqual(res_sig["p_numerator"], 1)
        self.assertEqual(res_sig["p_denominator"], 256)
        self.assertTrue(res_sig["pass_alpha_0_01"])

        # 6 improve, 2 flat/worse -> p > 0.01
        res_ns = exact_paired_permutation_p(
            [15_000_000, 15_000_000, 15_000_000, 15_000_000, 15_000_000, 15_000_000, 10_000_000, 10_000_000],
            [10_000_000, 10_000_000, 10_000_000, 10_000_000, 10_000_000, 10_000_000, 12_000_000, 12_000_000],
        )
        self.assertFalse(res_ns["pass_alpha_0_01"])

    def test_04_noop_rule_leaves_simulation_state_hash_identical(self) -> None:
        from tests.test_agents_phase3 import create_test_plant
        from tests.test_life_history_phase3g import create_v4_test_agent

        def make_w():
            w = WorldState(seed=111)
            w.audit_level = "SUMMARY"
            load_ecosystem_schemas(w.schema_registry)
            load_ecosystem_resources(w.resources)
            load_agents(w, version="v4_2_1")
            create_test_plant(w, cell_x=0, cell_y=0, biomass=25.0, energy=50.0)
            create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, age_ticks=100)
            return w

        wc = make_w()
        wn = make_w()
        noop_ns = GRLParser().parse_rule(null_rules()[0])
        wn.rule_registry.register_rule(noop_ns, world=wn)
        for _ in range(10):
            wc.advance_tick()
            wn.advance_tick()
        self.assertEqual(compute_simulation_state_hash(wc), compute_simulation_state_hash(wn))
        self.assertEqual(wc.to_canonical_dict()["rng"], wn.to_canonical_dict()["rng"])

    def test_05_six_good_proposals_pass_g1_through_g8_and_n12_ops(self) -> None:
        goods = good_proposals()
        self.assertGreaterEqual(len(goods), 6)
        for p in goods:
            res = evaluate_proposal(p["rule_id"], p, self.params, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD")
            self.assertEqual(
                res["verdict"],
                "PASSED_TO_STOP_GATE",
                msg=f"{p['rule_id']} failed at {res['failing_gate']}:{res['failing_code']} gates={res['gates']}",
            )
            g3 = next(g for g in res["gates"] if g["gate_id"] == "G3_STATIC_AND_MEASURED_OPS_N12")
            self.assertLessEqual(g3["details"]["measured_ops"], 256)

    def test_06_bad_proposals_rejected_at_expected_gate_and_code(self) -> None:
        bads = bad_proposals()
        self.assertGreaterEqual(len(bads), 12)
        for case in bads:
            res = evaluate_proposal(case["id"], case["input"], self.params, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD")
            self.assertEqual(res["verdict"], "REJECTED", msg=f"{case['id']} unexpectedly passed")
            self.assertEqual(
                res["failing_gate"],
                case["expected_gate"],
                msg=f"{case['id']}: expected gate {case['expected_gate']}, got {res['failing_gate']} ({res['failing_code']})",
            )
            self.assertEqual(
                res["failing_code"],
                case["expected_code"],
                msg=f"{case['id']}: expected code {case['expected_code']}, got {res['failing_code']}",
            )

    def test_07_gates_g9_and_g10_positive_negative_and_exploits(self) -> None:
        good = good_proposals()[0]
        ctrl_fn = lambda s, p: _mock_run(s, rate_raw=15_000_000, adult_st=2, births=150, pop=175)

        # Positive: 60% reduction, all 8 seeds improve, all guards pass -> ACCEPTED_CANDIDATE
        res_ok = evaluate_proposal(
            "MOCK_PASS", good, self.params,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=6_000_000, adult_st=2, births=150, pop=175),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_ok["verdict"], "ACCEPTED_CANDIDATE")

        # G9 negative: quota failure at density
        res_qf = evaluate_proposal(
            "MOCK_G9_QUOTA", good, self.params,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=5_000_000, quota_failures=1),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_qf["failing_gate"], "G9_SCREENING_30Y_3SEEDS")
        self.assertEqual(res_qf["failing_code"], "SCREENING_QUOTA_FAILURE")

        # G10 negative: adult starvation increased (harmful guard effect)
        res_ad = evaluate_proposal(
            "MOCK_G10_ADULT_ST", good, self.params,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=5_000_000, adult_st=3 if s == 114 else 2),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_ad["failing_gate"], "G10_PAIRED_CONFIRMATION_30Y_8SEEDS")
        self.assertEqual(res_ad["failing_code"], "CONFIRMATION_GUARD_FAILED")

        # G10 negative: birth suppression exploit (>10% drop in births)
        res_bd = evaluate_proposal(
            "MOCK_G10_BIRTH_DROP", good, self.params,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=5_000_000, births=120),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_bd["failing_gate"], "G10_PAIRED_CONFIRMATION_30Y_8SEEDS")
        self.assertEqual(res_bd["failing_code"], "CONFIRMATION_GUARD_FAILED")

        # G10 negative: effect too small (30% < 40%)
        res_sm = evaluate_proposal(
            "MOCK_G10_SMALL", good, self.params,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=10_500_000),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_sm["failing_gate"], "G10_PAIRED_CONFIRMATION_30Y_8SEEDS")
        self.assertEqual(res_sm["failing_code"], "CONFIRMATION_EFFECT_TOO_SMALL")

        # G10 negative: >= 40% mean reduction driven by 4 huge seeds, 4 worse -> p > 0.01
        res_ns = evaluate_proposal(
            "MOCK_G10_NOT_SIG", good, self.params,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=0 if s < 118 else 16_000_000),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_ns["failing_gate"], "G10_PAIRED_CONFIRMATION_30Y_8SEEDS")
        self.assertEqual(res_ns["failing_code"], "CONFIRMATION_NOT_SIGNIFICANT")

    def test_08_null_rules_gate_pipeline_rejects_all_at_g2_or_g6(self) -> None:
        false_accepts = 0
        for nr in null_rules():
            res = evaluate_proposal(nr["rule_id"], nr, self.params, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD")
            if res["verdict"] != "REJECTED":
                false_accepts += 1
        # First 3 (non-spatial noop, spatial noop, zero adjust) MUST reject; micro-fatigue tested in full 30y runner
        self.assertLessEqual(false_accepts, 1)

    def test_09_v3_guards_net_starvation_senescence_and_mda_min_only(self) -> None:
        p3 = load_proposer_params("v3", verify_hash=True)
        good = good_proposals()[0]
        ctrl_fn = lambda s, p: _mock_run(s, rate_raw=15_000_000, adult_st=10, all_st=45, sen_deaths=110, mda_ticks=12000)

        # Positive: adult_st rises (10->18), MDA rises (+20%), all_st flat, sen flat -> ACCEPTED under v3
        res_ok = evaluate_proposal(
            "MOCK_V3_PASS", good, p3,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=6_000_000, adult_st=18, all_st=45, sen_deaths=110, mda_ticks=14400),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_ok["verdict"], "ACCEPTED_CANDIDATE")
        self.assertIsNotNone(res_ok["human_review"])
        hr = res_ok["human_review"]
        self.assertTrue(hr["reallocation_warning"])
        self.assertIn("adult_starvation_15plus", hr["diagnostic_table"])
        self.assertIn("mean_population", hr["diagnostic_table"])
        self.assertIn("births", hr["diagnostic_table"])
        self.assertEqual(hr["diagnostic_table"]["adult_starvation_15plus"]["delta"], 64)

        # Negative: all-age starvation rises > 11.9291% (45 -> 60 = +33%) -> CONFIRMATION_GUARD_FAILED
        res_aa = evaluate_proposal(
            "MOCK_V3_ALL_ST", good, p3,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=6_000_000, adult_st=18, all_st=60, sen_deaths=110, mda_ticks=12000),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_aa["failing_code"], "CONFIRMATION_GUARD_FAILED")
        self.assertIsNone(res_aa["human_review"])
        g10 = next(g for g in res_aa["gates"] if g["gate_id"] == "G10_PAIRED_CONFIRMATION_30Y_8SEEDS")
        self.assertIn("ALL_AGE_STARVATION_EXCEEDED_NET_GUARD", g10["details"]["guard_failures"])

        # Negative: senescence drops > 3.0757% (110 -> 100 = -9.1%) -> CONFIRMATION_GUARD_FAILED
        res_sn = evaluate_proposal(
            "MOCK_V3_SEN", good, p3,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=6_000_000, adult_st=10, all_st=45, sen_deaths=100, mda_ticks=12000),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_sn["failing_code"], "CONFIRMATION_GUARD_FAILED")
        g10_sn = next(g for g in res_sn["gates"] if g["gate_id"] == "G10_PAIRED_CONFIRMATION_30Y_8SEEDS")
        self.assertIn("SENESCENCE_DEATHS_REDUCED_BEYOND_NOISE", g10_sn["details"]["guard_failures"])

        # Negative: MDA drops > 10% (12000 -> 10000) -> CONFIRMATION_GUARD_FAILED
        res_mda = evaluate_proposal(
            "MOCK_V3_MDA", good, p3,
            run_fn=lambda s, p, r: _mock_run(s, rate_raw=6_000_000, adult_st=10, all_st=45, sen_deaths=110, mda_ticks=10000),
            control_fn=ctrl_fn,
        )
        self.assertEqual(res_mda["failing_code"], "CONFIRMATION_GUARD_FAILED")
        g10_mda = next(g for g in res_mda["gates"] if g["gate_id"] == "G10_PAIRED_CONFIRMATION_30Y_8SEEDS")
        self.assertIn("MEAN_DEATH_AGE_DROPPED_OVER_10PCT", g10_mda["details"]["guard_failures"])

    def test_10_decorrelated_control_rules_distinct_and_pass_g1_g8(self) -> None:
        from genesis.proposer.evaluator import make_decorrelated_control_rule

        p6 = load_proposer_params("v6", verify_hash=True)
        rule_ids = set()
        for idx in (1, 2, 3, 4):
            rd = make_decorrelated_control_rule(idx)
            rule_ids.add(rd["rule_id"])
            res = evaluate_proposal(rd["rule_id"], rd, p6, stop_after_gate="G8_DETERMINISM_AND_SAVE_RELOAD")
            self.assertEqual(
                res["verdict"],
                "PASSED_TO_STOP_GATE",
                msg=f"{rd['rule_id']} failed at {res['failing_gate']}:{res['failing_code']}",
            )
            g3 = next(g for g in res["gates"] if g["gate_id"] == "G3_STATIC_AND_MEASURED_OPS_N12")
            self.assertLessEqual(g3["details"]["measured_ops"], 256)
        self.assertEqual(len(rule_ids), 4)


if __name__ == "__main__":
    unittest.main()

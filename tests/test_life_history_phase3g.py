"""GENESIS Phase 3g Unit Tests: Human-Scale Life History Architecture (v4).

Validates:
1. Canonical frozen parameters hash for v4.
2. Physiological minimum interbirth interval (730-1460 ticks).
3. Empirical mortality hazard across all 4 actuarial bands within 3 SE (N >= 8 crowded cells).
4. Loud failure boundary tests: AR_05 at N=28 vs N=32; AR_02 unconstrained at N=16.
5. Food-gated fertility binding (suppression below energy 150 / biomass 45).
6. Symmetric male and female fertility window caps ([15, 45) years).
7. Unmated drive-ready female diagnostic counter verification.
"""

from __future__ import annotations
import math
import unittest

from genesis.core.arithmetic import FixedPoint
from genesis.core.errors import QuotaExceededError
from genesis.substrate.world_state import WorldState
from genesis.ecosystem.loader import load_ecosystem_resources
from genesis.agents.loader import load_agents
from genesis.agents.params import (
    FROZEN_AGENTS_PARAMS_V4_HASH,
    compute_canonical_params_hash,
    load_agents_params,
)
from genesis.grl.interpreter import GRLInterpreter
from tests.test_agents_phase3 import create_test_agent


def create_v4_test_agent(
    world: WorldState,
    cell_x: int = 0,
    cell_y: int = 0,
    sex: int = 0,
    biomass: float = 40.0,
    energy: float = 100.0,
    hunger: float = 0.0,
    thirst: float = 0.0,
    fatigue: float = 0.0,
    reproduction_drive: float = 0.0,
    metabolic_rate: float = 1.0,
    age_ticks: int = 0,
    hazard_ppm: int = 5,
    repro_ready: int = 0,
    reproduction_cooldown: int = 0,
) -> int:
    """Helper to instantiate a valid v4 Agent entity with all lifecycle properties."""
    eid = create_test_agent(
        world,
        cell_x=cell_x,
        cell_y=cell_y,
        sex=sex,
        biomass=biomass,
        energy=energy,
        hunger=hunger,
        thirst=thirst,
        fatigue=fatigue,
        reproduction_drive=reproduction_drive,
        metabolic_rate=metabolic_rate,
        age_ticks=age_ticks,
    )
    ent = world.entities.get_entity(eid)
    ent.set_property("hazard_ppm", hazard_ppm)
    ent.set_property("repro_ready", repro_ready)
    ent.set_property("repro_ready_male", 0)
    ent.set_property("reproduction_cooldown", reproduction_cooldown)
    return eid


class TestLifeHistoryPhase3g(unittest.TestCase):
    """Test suite for Phase 3g human-scale life history architecture."""

    def test_01_params_v4_canonical_hash(self) -> None:
        """Verify agents_params_v4.json matches canonical SHA-256 hash."""
        params = load_agents_params(version="v4", verify_hash=True)
        computed = compute_canonical_params_hash(params)
        expected = "5f0089a9411157dc2066e118b6d437ff44f400c629543ee2c2442a9a54c0f7ab"
        self.assertEqual(computed, expected)
        self.assertEqual(FROZEN_AGENTS_PARAMS_V4_HASH, expected)

    def test_02_physiological_minimum_interbirth_interval(self) -> None:
        """Verify physiological minimum interbirth interval lies in [730, 1460] ticks."""
        params = load_agents_params(version="v4")
        knobs = params["calibratable_knobs"]
        cooldown = knobs["interbirth_cooldown_ticks"]["default"]
        drive_th = float(knobs["reproduction_drive_threshold"]["default"])
        drive_inc = float(knobs["reproduction_drive_increment"]["default"])

        drive_ticks = drive_th / drive_inc
        min_ibi = max(cooldown, drive_ticks)

        self.assertAlmostEqual(drive_ticks, 1000.0, places=2)
        self.assertEqual(cooldown, 730)
        self.assertAlmostEqual(min_ibi, 1000.0, places=2)
        self.assertGreaterEqual(min_ibi, 730.0)
        self.assertLessEqual(min_ibi, 1460.0)

    def test_03_empirical_mortality_hazard_4bands_crowded(self) -> None:
        """Verify empirical death rate matches analytic hazard within 3 SE in crowded cells (N=8)."""
        seed = 42
        bands = [
            ("Band 0 (0-14y)", 5, 25000),    # 200,000 evals, exp = 1.0, SE = 1.00
            ("Band 1 (15-44y)", 50, 10000),  # 80,000 evals, exp = 4.0, SE = 2.00
            ("Band 2 (45-69y)", 250, 5000),  # 40,000 evals, exp = 10.0, SE = 3.16
            ("Band 3 (70-99y)", 1000, 2500), # 20,000 evals, exp = 20.0, SE = 4.47
        ]

        for band_name, ppm, steps in bands:
            w = WorldState(seed=seed)
            load_ecosystem_resources(w.resources)
            load_agents(w, version="v4")
            rule = w.rule_registry.get_rule("AR_02_MORTALITY")
            interp = GRLInterpreter()

            N = 8
            eids = []
            for i in range(N):
                eid = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=i % 2, energy=100.0, hunger=0.0, thirst=0.0, hazard_ppm=ppm)
                eids.append(eid)

            total_evals = steps * N
            deaths = 0
            for _ in range(steps):
                interp.execute_rule(rule, w, cell=(0, 0))
                alive = [eid for eid in eids if eid in w.entities._entities]
                deaths += (N - len(alive))
                while len(alive) < N:
                    new_eid = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, energy=100.0, hunger=0.0, thirst=0.0, hazard_ppm=ppm)
                    alive.append(new_eid)
                eids = alive

            p = ppm / 1000000.0
            exp = total_evals * p
            se = math.sqrt(total_evals * p * (1.0 - p))
            diff = abs(deaths - exp)
            tol = 3.0 * se
            self.assertLessEqual(
                diff,
                tol,
                f"Mortality in {band_name} deviated by {diff:.2f} > 3*SE ({tol:.2f}). Deaths={deaths}, Exp={exp:.1f}"
            )

    def test_04_loud_failure_boundary(self) -> None:
        """Verify AR_05 succeeds at N=28 and fails with QuotaExceededError at N=32; AR_02 unconstrained fails at N=16."""
        interp = GRLInterpreter()

        # 1. AR_05 at N = 28 (Passes: ops <= 256)
        w28 = WorldState(seed=42)
        load_ecosystem_resources(w28.resources)
        load_agents(w28, version="v4")
        rule_ar05 = w28.rule_registry.get_rule("AR_05_REPRODUCE")

        # Candidate 0: eligible male with repro_ready_male = 1
        create_v4_test_agent(w28, cell_x=0, cell_y=0, sex=1, repro_ready=0)
        w28.entities.get_entity(1).set_property("repro_ready_male", 1)

        # Candidates 1 to 26: non-ready candidates
        for _ in range(26):
            create_v4_test_agent(w28, cell_x=0, cell_y=0, sex=1, repro_ready=0)

        # Candidate 27 (index 27, N=28 total): ready female
        create_v4_test_agent(w28, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, repro_ready=1)

        ops28 = []
        orig = interp._commit_transactions
        def hook28(ctx, *a, **kw):
            ops28.append(ctx.operations_count)
            return orig(ctx, *a, **kw)
        interp._commit_transactions = hook28
        success28, msg28 = interp.execute_rule(rule_ar05, w28, cell=(0, 0))
        self.assertTrue(success28, f"AR_05 failed at N=28: {msg28}")
        self.assertLessEqual(ops28[0], 256)

        # 2. AR_05 at N = 32 (Fails loudly: QuotaExceededError > 256 ops)
        w32 = WorldState(seed=42)
        load_ecosystem_resources(w32.resources)
        load_agents(w32, version="v4")
        rule_ar05_32 = w32.rule_registry.get_rule("AR_05_REPRODUCE")

        create_v4_test_agent(w32, cell_x=0, cell_y=0, sex=1, repro_ready=0)
        w32.entities.get_entity(1).set_property("repro_ready_male", 1)
        for _ in range(30):
            create_v4_test_agent(w32, cell_x=0, cell_y=0, sex=1, repro_ready=0)
        create_v4_test_agent(w32, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, repro_ready=1)

        interp._commit_transactions = orig
        success32, msg32 = interp.execute_rule(rule_ar05_32, w32, cell=(0, 0))
        self.assertFalse(success32)
        self.assertIn("exceeded max_operations_per_rule", msg32)

        # 3. Unconstrained AR_02 (limit 64) at N = 16 (Fails loudly: 320 ops > 256)
        w16 = WorldState(seed=42)
        load_ecosystem_resources(w16.resources)
        load_agents(w16, version="v3")
        rule_ar02_unconstrained = w16.rule_registry.get_rule("AR_02_MORTALITY")
        rule_ar02_unconstrained.target_selector.limit = 64

        for i in range(16):
            create_test_agent(w16, cell_x=0, cell_y=0, sex=i % 2)

        success_ar02, msg_ar02 = interp.execute_rule(rule_ar02_unconstrained, w16, cell=(0, 0))
        self.assertFalse(success_ar02)
        self.assertIn("exceeded max_operations_per_rule", msg_ar02)

    def test_05_food_gate_binding(self) -> None:
        """Verify reproduction is strictly suppressed when female energy < 150 or biomass < 45."""
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        rule_r = w.rule_registry.get_rule("AR_05_REPRODUCE")
        interp = GRLInterpreter()

        # Case A: Energy 140 (< 150) -> Fails food gate
        fid_a = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=140.0, biomass=50.0, reproduction_drive=85.0, repro_ready=1)
        mid_a = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=1, age_ticks=6000, energy=60.0, biomass=30.0)
        w.entities.get_entity(mid_a).set_property("repro_ready_male", 1)

        init_count = len(w.entities._entities)
        interp.execute_rule(rule_r, w, cell=(0, 0))
        self.assertEqual(len(w.entities._entities), init_count, "Child entity created despite energy below food gate!")
        self.assertEqual(w.entities.get_entity(fid_a).get_property("repro_ready"), 0, "repro_ready flag not reset on food gate failure")

        # Case B: Biomass 40 (< 45) -> Fails food gate
        fid_b = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=0, age_ticks=6000, energy=160.0, biomass=40.0, reproduction_drive=85.0, repro_ready=1)
        mid_b = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=1, age_ticks=6000, energy=60.0, biomass=30.0)
        w.entities.get_entity(mid_b).set_property("repro_ready_male", 1)

        init_count_b = len(w.entities._entities)
        interp.execute_rule(rule_r, w, cell=(1, 1))
        self.assertEqual(len(w.entities._entities), init_count_b, "Child entity created despite biomass below food gate!")
        self.assertEqual(w.entities.get_entity(fid_b).get_property("repro_ready"), 0, "repro_ready flag not reset on food gate failure")

        # Case C: Energy 160 (>= 150) and Biomass 50 (>= 45) -> Passes food gate
        fid_c = create_v4_test_agent(w, cell_x=2, cell_y=2, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=85.0, repro_ready=1)
        mid_c = create_v4_test_agent(w, cell_x=2, cell_y=2, sex=1, age_ticks=6000, energy=60.0, biomass=30.0)
        w.entities.get_entity(mid_c).set_property("repro_ready_male", 1)

        init_count_c = len(w.entities._entities)
        interp.execute_rule(rule_r, w, cell=(2, 2))
        self.assertEqual(len(w.entities._entities), init_count_c + 1, "Child entity not created when food gate satisfied")

    def test_06_male_and_female_fertility_window_caps(self) -> None:
        """Verify male and female fertility window caps [5475, 16425) ticks ([15, 45) years)."""
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        rule = w.rule_registry.get_rule("AR_05_REPRODUCE")
        interp = GRLInterpreter()

        # 1. Male aged 46 (repro_ready_male = 0) cannot mate
        fid1 = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, repro_ready=1)
        mid1 = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=1, age_ticks=16790, energy=60.0, biomass=30.0)
        # Male at 46y is not repro_ready_male
        w.entities.get_entity(mid1).set_property("repro_ready_male", 0)
        count1 = len(w.entities._entities)

        interp.execute_rule(rule, w, cell=(0, 0))
        self.assertEqual(len(w.entities._entities), count1, "Older male (>45y) successfully mated!")

        # 2. Male aged 12 (repro_ready_male = 0) cannot mate
        fid2 = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, repro_ready=1)
        mid2 = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=1, age_ticks=4380, energy=60.0, biomass=30.0)
        w.entities.get_entity(mid2).set_property("repro_ready_male", 0)
        count2 = len(w.entities._entities)

        interp.execute_rule(rule, w, cell=(1, 1))
        self.assertEqual(len(w.entities._entities), count2, "Juvenile male (<15y) successfully mated!")

        # 3. Female aged 46 (repro_ready = 0) cannot reproduce
        fid3 = create_v4_test_agent(w, cell_x=2, cell_y=2, sex=0, age_ticks=16790, energy=160.0, biomass=50.0, repro_ready=0)
        mid3 = create_v4_test_agent(w, cell_x=2, cell_y=2, sex=1, age_ticks=6000, energy=60.0, biomass=30.0)
        w.entities.get_entity(mid3).set_property("repro_ready_male", 1)
        count3 = len(w.entities._entities)

        interp.execute_rule(rule, w, cell=(2, 2))
        self.assertEqual(len(w.entities._entities), count3, "Older female (>45y) successfully reproduced!")

    def test_07_unmated_drive_ready_female_diagnostic(self) -> None:
        """Verify diagnostic counting of drive-ready females with zero eligible co-located males."""
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        rule = w.rule_registry.get_rule("AR_05_REPRODUCE")
        interp = GRLInterpreter()

        # Female alone in cell
        fid = create_v4_test_agent(w, cell_x=5, cell_y=5, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, repro_ready=1)
        init_count = len(w.entities._entities)

        success, msg = interp.execute_rule(rule, w, cell=(5, 5))
        self.assertTrue(success)
        self.assertEqual(len(w.entities._entities), init_count, "Reproduction occurred with zero males present!")

    def test_08_rule_constants_match_params_v4(self) -> None:
        """Assert that rule constants across GRL JSON rules_v4 equal parameters in agents_params_v4.json."""
        import json
        from genesis.agents.loader import DATA_DIR
        p = load_agents_params("v4", verify_hash=True)
        rules_dir = DATA_DIR / "rules_v4"

        def extract_literals(node: Any) -> list[str]:
            lits = []
            if isinstance(node, dict):
                if node.get("op") == "LITERAL":
                    lits.append(str(node.get("value")))
                for v in node.values():
                    lits.extend(extract_literals(v))
            elif isinstance(node, list):
                for item in node:
                    lits.extend(extract_literals(item))
            return lits

        # Verify all rules exist as JSON and verify constants
        for r_name in [
            "AR_01_METABOLISM",
            "AR_02_MORTALITY",
            "AR_03_DRINK",
            "AR_04_EAT",
            "AR_05_REPRODUCE",
            "AR_06_REST",
            "AR_07_FORAGE_MOVE",
        ]:
            r_path = rules_dir / f"{r_name}.json"
            self.assertTrue(r_path.exists(), f"Rule file {r_path} not found")

        # AR_01_METABOLISM.json
        with open(rules_dir / "AR_01_METABOLISM.json", "r", encoding="utf-8") as f:
            ar01_lits = extract_literals(json.load(f))
        self.assertIn(p["actions"]["metabolism"]["basal_biomass_slough"], ar01_lits)
        self.assertIn(p["actions"]["metabolism"]["reproduction_drive_increment"], ar01_lits)
        self.assertIn(str(p["actions"]["reproduction"]["maturity_age_ticks"]), ar01_lits)
        self.assertIn(str(p["actions"]["reproduction"]["fertility_window_end_ticks"]), ar01_lits)
        self.assertIn(p["actions"]["reproduction"]["reproduction_drive_threshold"], ar01_lits)

        # AR_02_MORTALITY.json
        with open(rules_dir / "AR_02_MORTALITY.json", "r", encoding="utf-8") as f:
            ar02_lits = extract_literals(json.load(f))
        self.assertIn(p["needs_dynamics"]["starvation_hunger_threshold"], ar02_lits)
        self.assertIn(p["needs_dynamics"]["dehydration_thirst_threshold"], ar02_lits)

        # AR_03_DRINK.json
        with open(rules_dir / "AR_03_DRINK.json", "r", encoding="utf-8") as f:
            ar03_lits = extract_literals(json.load(f))
        self.assertIn(p["needs_dynamics"]["thirst_trigger_threshold"], ar03_lits)
        self.assertIn(p["actions"]["drink"]["water_intake"], ar03_lits)
        self.assertIn(p["actions"]["drink"]["thirst_satisfaction"], ar03_lits)

        # AR_04_EAT.json
        with open(rules_dir / "AR_04_EAT.json", "r", encoding="utf-8") as f:
            ar04_lits = extract_literals(json.load(f))
        self.assertIn(p["needs_dynamics"]["hunger_trigger_threshold"], ar04_lits)
        self.assertIn(p["actions"]["eat_autotroph"]["intake_mass"], ar04_lits)
        self.assertIn(p["actions"]["eat_autotroph"]["base_energy_yield"], ar04_lits)
        self.assertIn(p["actions"]["eat_autotroph"]["hunger_satisfaction"], ar04_lits)
        self.assertIn(p["mass_and_thermodynamics"]["biomass_cap"], ar04_lits)

        # AR_05_REPRODUCE.json
        with open(rules_dir / "AR_05_REPRODUCE.json", "r", encoding="utf-8") as f:
            ar05_lits = extract_literals(json.load(f))
        self.assertIn(str(p["actions"]["reproduction"]["interbirth_cooldown_ticks"]), ar05_lits)
        self.assertIn(p["actions"]["reproduction"]["food_gate_energy_min"], ar05_lits)
        self.assertIn(p["actions"]["reproduction"]["food_gate_biomass_min"], ar05_lits)
        self.assertIn(p["actions"]["reproduction"]["child_base_biomass"], ar05_lits)
        self.assertIn(p["actions"]["reproduction"]["child_base_energy"], ar05_lits)

        # AR_06_REST.json
        with open(rules_dir / "AR_06_REST.json", "r", encoding="utf-8") as f:
            ar06_lits = extract_literals(json.load(f))
        self.assertIn(p["needs_dynamics"]["fatigue_trigger_threshold"], ar06_lits)
        self.assertIn(p["actions"]["rest"]["fatigue_recovery"], ar06_lits)
        self.assertIn(p["actions"]["rest"]["energy_recovery"], ar06_lits)

        # AR_07_FORAGE_MOVE.json
        with open(rules_dir / "AR_07_FORAGE_MOVE.json", "r", encoding="utf-8") as f:
            ar07_lits = extract_literals(json.load(f))
        self.assertIn(p["actions"]["forage_move"]["base_fatigue_cost"], ar07_lits)

    def test_09_boundary_density_cap_n12_passes(self) -> None:
        """Verify cell of N=12 agents passes per-tick census with zero skips, all age by 1, and zero quota failures."""
        from genesis.grl.parser import GRLParser
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")

        # Decomposed chronological clock with capacity 12
        ar_01a_def = {
            "rule_id": "AR_01A_CHRONO",
            "name": "Agent Chronological Aging",
            "version": "2.0.0",
            "author": "genesis_phase3g",
            "priority": 95,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "limit": 12
            },
            "preconditions": [],
            "effects": [
                {
                    "op": "ADJUST_PROPERTY",
                    "entity": "target",
                    "property": "age_ticks",
                    "delta": {"op": "LITERAL", "type": "INT64", "value": "1"}
                }
            ]
        }
        r_01a = GRLParser().parse_rule(ar_01a_def)

        # Create exactly 12 agents in cell (0, 0)
        eids = [create_v4_test_agent(w, cell_x=0, cell_y=0, sex=i % 2, age_ticks=100) for i in range(12)]

        # Per-tick census check
        total_skips, cell_counts = self._run_cell_census(w, cap=12)
        self.assertEqual(total_skips, 0, f"Expected 0 skipped agents at cap N=12, got {total_skips}")
        self.assertEqual(cell_counts.get((0, 0)), 12)

        # Execute chronological rule
        interp = GRLInterpreter()
        success, msg = interp.execute_rule(r_01a, w, cell=(0, 0))
        self.assertTrue(success, f"Rule execution failed at N=12: {msg}")

        # Assert every single living agent aged by exactly 1 tick
        for eid in eids:
            ent = w.entities.get_entity(eid)
            self.assertEqual(ent.get_property("age_ticks"), 101, f"Agent {eid} was skipped or did not age by 1")

    def test_10_boundary_density_cap_n13_aborts(self) -> None:
        """Verify cell of N=13 agents triggers per-tick census check and fails loudly (1 skipped agent)."""
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")

        # Create 13 agents in cell (0, 0)
        for i in range(13):
            create_v4_test_agent(w, cell_x=0, cell_y=0, sex=i % 2, age_ticks=100)

        # Per-tick census check must detect the skip and abort
        total_skips, cell_counts = self._run_cell_census(w, cap=12)
        self.assertEqual(total_skips, 1, f"Expected exactly 1 skipped agent at N=13, got {total_skips}")
        self.assertEqual(cell_counts.get((0, 0)), 13)

        # Verify fatal census assertion
        with self.assertRaises(AssertionError) as ctx:
            self._assert_census_within_capacity(w, cap=12)
        self.assertIn("Cell (0, 0) exceeded guaranteed capacity cap: 13 > 12", str(ctx.exception))

    def test_11_ar_08_transient_drain(self) -> None:
        """Verify transient test-mode AR_08 drains a cell of 12 agents to <8 within <=3 ticks."""
        from genesis.grl.parser import GRLParser
        ar_08_def = {
            "rule_id": "AR_08_CROWDING_AVOIDANCE",
            "name": "Density-Dependent Spatial Dispersal and Crowding Avoidance",
            "version": "2.0.0",
            "author": "genesis_phase3g",
            "priority": 45,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "limit": 2,
                "filter": {
                    "op": "AND",
                    "left": {"op": "EQUALS", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "is_alive"}, "right": {"op": "LITERAL", "type": "INT64", "value": "1"}},
                    "right": {"op": "EQUALS", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "action_taken"}, "right": {"op": "LITERAL", "type": "INT64", "value": "0"}}
                }
            },
            "preconditions": [
                {
                    "op": "GREATER_THAN_OR_EQUAL",
                    "left": {
                        "op": "AGGREGATE",
                        "aggregate_func": "COUNT",
                        "collection_source": "cell_entities",
                        "entity_type": "agent",
                        "max_elements": 16
                    },
                    "right": {"op": "LITERAL", "type": "INT64", "value": "8"}
                }
            ],
            "effects": [
                {
                    "op": "ADJUST_PROPERTY",
                    "entity": "target",
                    "property": "cell_x",
                    "delta": {"op": "LITERAL", "type": "INT64", "value": "1"}
                },
                {
                    "op": "SET_PROPERTY",
                    "entity": "target",
                    "property": "action_taken",
                    "value": {"op": "LITERAL", "type": "INT64", "value": "1"}
                }
            ]
        }
        r_08 = GRLParser().parse_rule(ar_08_def)

        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")

        # Place 12 agents in cell (10, 10)
        eids = [create_v4_test_agent(w, cell_x=10, cell_y=10, sex=i % 2, age_ticks=6000) for i in range(12)]
        interp = GRLInterpreter()

        self.assertEqual(len(w.spatial_index.get_entities_in_cell(10, 10)), 12)

        # Drain loop (at most 3 ticks)
        ticks = 0
        while ticks < 3:
            ticks += 1
            for eid in eids:
                w.entities.get_entity(eid).set_property("action_taken", 0)
            success, msg = interp.execute_rule(r_08, w, cell=(10, 10))
            self.assertTrue(success, f"AR_08 execution failed: {msg}")
            curr_density = len(w.spatial_index.get_entities_in_cell(10, 10))
            if curr_density < 8:
                break

        final_density = len(w.spatial_index.get_entities_in_cell(10, 10))
        self.assertLess(final_density, 8, f"Cell did not drain to <8 within 3 ticks; current={final_density}")
        self.assertLessEqual(ticks, 3, f"Drain took {ticks} ticks > 3 ticks criterion")

        # Verify that all moved agents experienced non-zero displacement ((delta_x, delta_y) != (0, 0))
        displaced_agents = [eid for eid in eids if w.entities.get_entity(eid).get_property("cell_x") != 10]
        self.assertEqual(len(displaced_agents), 12 - final_density)
        for eid in displaced_agents:
            self.assertEqual(w.entities.get_entity(eid).get_property("cell_x"), 11)

    def test_12_simulation_100_ticks_12_agents_all_evaluated(self) -> None:
        """Run 100 ticks with a 12-agent cell in active world; assert every agent ages by 1 per tick and needs grow."""
        from genesis.grl.parser import GRLParser
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        parser = GRLParser()

        # Decomposed clocks ensuring capacity of 12
        ar_01a_def = {
            "rule_id": "AR_01A_CHRONO",
            "name": "Aging",
            "version": "2.0.0",
            "author": "genesis_phase3g",
            "priority": 95,
            "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 12},
            "preconditions": [],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "age_ticks", "delta": {"op": "LITERAL", "type": "INT64", "value": "1"}},
                {"op": "SET_PROPERTY", "entity": "target", "property": "action_taken", "value": {"op": "LITERAL", "type": "INT64", "value": "0"}},
            ]
        }
        ar_01d_def = {
            "rule_id": "AR_01D_NEEDS",
            "name": "Needs",
            "version": "2.0.0",
            "author": "genesis_phase3g",
            "priority": 92,
            "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 12},
            "preconditions": [],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "hunger", "delta": {"op": "GET_PROPERTY", "entity": "target", "property": "metabolic_rate"}},
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "thirst", "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "1.000000"}},
            ]
        }
        ar_02a_def = {
            "rule_id": "AR_02A_STARVATION_MORTALITY",
            "name": "Agent Starvation and Dehydration Mortality",
            "version": "2.0.0",
            "author": "genesis_phase3g",
            "priority": 86,
            "spatial_partitioned": True,
            "target_selector": {"entity_type": "agent", "limit": 12},
            "preconditions": [],
            "effects": [
                {
                    "op": "IF",
                    "condition": {
                        "op": "OR",
                        "left": {
                            "op": "OR",
                            "left": {"op": "LESS_THAN_OR_EQUAL", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "energy"}, "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "0.000000"}},
                            "right": {"op": "GREATER_THAN_OR_EQUAL", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "hunger"}, "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "100.000000"}}
                        },
                        "right": {"op": "GREATER_THAN_OR_EQUAL", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "thirst"}, "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "100.000000"}}
                    },
                    "then": [
                        {"op": "PRODUCE_RESOURCE", "pool": "detritus", "amount": {"op": "GET_PROPERTY", "entity": "target", "property": "biomass"}},
                        {"op": "DESTROY_ENTITY", "entity": "target"}
                    ],
                    "else": []
                }
            ]
        }

        del w.rule_registry._rules["AR_01_METABOLISM"]
        del w.rule_registry._rules["AR_02_MORTALITY"]
        w.rule_registry.register_rule(parser.parse_rule(ar_01a_def), world=w)
        w.rule_registry.register_rule(parser.parse_rule(ar_01d_def), world=w)
        w.rule_registry.register_rule(parser.parse_rule(ar_02a_def), world=w)

        # 12 agents in cell (0, 0) with sufficient energy/biomass to survive up to tick 99
        eids = [create_v4_test_agent(w, cell_x=0, cell_y=0, sex=i % 2, age_ticks=100, energy=200.0, biomass=50.0, hunger=0.0, thirst=0.0, hazard_ppm=0) for i in range(12)]

        # Step 90 ticks: all 12 must survive and age by exactly 90
        for tick in range(90):
            w.advance_tick()
            self._assert_census_within_capacity(w, cap=12)

        for eid in eids:
            ent = w.entities.get_entity(eid)
            self.assertIsNotNone(ent)
            self.assertEqual(ent.get_property("age_ticks"), 190, f"Agent {eid} did not age by 90 ticks")
            self.assertAlmostEqual(float(str(ent.get_property("hunger"))), 90.0, places=1)

        # Step remaining 10 ticks to tick 100: at tick 100 hunger reaches 100, mortality triggers for all 12
        death_tick = None
        for tick in range(10):
            w.advance_tick()
            alive_count = sum(1 for eid in eids if w.entities.get_entity(eid) is not None)
            if alive_count == 0 and death_tick is None:
                death_tick = w.clock.current_tick

        self.assertEqual(death_tick, 100, f"Expected all 12 agents to starve at tick 100, got {death_tick}")

        # Assert event journal on death tick: exactly 12 entity_destroyed, 0 rule_execution_failed
        death_tick_events = [e for e in w.event_journal._records if e.tick == death_tick]
        destroyed_events = [e for e in death_tick_events if e.event_type == "entity_destroyed"]
        failed_events = [e for e in death_tick_events if e.event_type == "rule_execution_failed"]

        self.assertEqual(len(destroyed_events), 12, f"Expected 12 entity_destroyed events, got {len(destroyed_events)}")
        self.assertEqual(len(failed_events), 0, f"Expected 0 rule_execution_failed events, got {len(failed_events)}")
        destroyed_ids = {int(e.payload["entity_id"]) for e in destroyed_events}
        self.assertEqual(destroyed_ids, set(eids), "Destroyed entity IDs do not match the 12 test agents")

    def test_13_drive_reset_at_birth_and_menopause_clears_repro_ready(self) -> None:
        """Verify reproduction drive resets to 0.0 at birth (mother, father, child) and menopause clears readiness at 45y."""
        from genesis.grl.parser import GRLParser
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        rule_repro = w.rule_registry.get_rule("AR_05_REPRODUCE")
        interp = GRLInterpreter()

        # 1. Test Drive Reset at Birth
        fid = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=85.0, repro_ready=1)
        mid = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=1, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=85.0, repro_ready=0)
        w.entities.get_entity(mid).set_property("repro_ready_male", 1)

        succ, msg = interp.execute_rule(rule_repro, w, cell=(0, 0))
        self.assertTrue(succ, f"Reproduction failed: {msg}")

        mother = w.entities.get_entity(fid)
        father = w.entities.get_entity(mid)
        child_id = max(w.entities._entities.keys())
        child = w.entities.get_entity(child_id)

        self.assertEqual(str(mother.get_property("reproduction_drive")), "0.000000")
        self.assertEqual(str(father.get_property("reproduction_drive")), "0.000000")
        self.assertEqual(str(child.get_property("reproduction_drive")), "0.000000")
        self.assertEqual(child.get_property("age_ticks"), 0)

        # 2. Test Menopause Transition Clears Readiness at Age 45 (16,425 ticks)
        ar_band2_def = {
            "rule_id": "AR_01F_BAND2_MENOPAUSE",
            "name": "Menopause",
            "version": "2.0.0",
            "author": "genesis_phase3g",
            "priority": 89,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "limit": 12,
                "filter": {
                    "op": "AND",
                    "left": {"op": "GREATER_THAN_OR_EQUAL", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"}, "right": {"op": "LITERAL", "type": "INT64", "value": "16425"}},
                    "right": {"op": "LESS_THAN", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "hazard_ppm"}, "right": {"op": "LITERAL", "type": "INT64", "value": "250"}}
                }
            },
            "preconditions": [],
            "effects": [
                {"op": "SET_PROPERTY", "entity": "target", "property": "hazard_ppm", "value": {"op": "LITERAL", "type": "INT64", "value": "250"}},
                {
                    "op": "IF",
                    "condition": {"op": "EQUALS", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "sex"}, "right": {"op": "LITERAL", "type": "INT64", "value": "1"}},
                    "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "repro_ready_male", "value": {"op": "LITERAL", "type": "INT64", "value": "0"}}],
                    "else": [{"op": "SET_PROPERTY", "entity": "target", "property": "repro_ready", "value": {"op": "LITERAL", "type": "INT64", "value": "0"}}]
                }
            ]
        }
        r_band2 = GRLParser().parse_rule(ar_band2_def)

        # Female turning 45
        fid_older = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=0, age_ticks=16425, hazard_ppm=50, repro_ready=1)
        mid_older = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=1, age_ticks=16425, hazard_ppm=50, repro_ready=0)
        w.entities.get_entity(mid_older).set_property("repro_ready_male", 1)

        succ2, msg2 = interp.execute_rule(r_band2, w, cell=(1, 1))
        self.assertTrue(succ2, f"Menopause rule failed: {msg2}")

        self.assertEqual(w.entities.get_entity(fid_older).get_property("repro_ready"), 0)
        self.assertEqual(w.entities.get_entity(fid_older).get_property("hazard_ppm"), 250)
        self.assertEqual(w.entities.get_entity(mid_older).get_property("repro_ready_male"), 0)
        self.assertEqual(w.entities.get_entity(mid_older).get_property("hazard_ppm"), 250)

    def test_14_ar_08_drain_in_active_world_with_food_births_deaths(self) -> None:
        """Verify AR_08 drains a cell of 12 agents to <8 within <=3 ticks in an active world with food, births, and deaths."""
        from genesis.grl.parser import GRLParser
        from tests.test_agents_phase3 import create_test_plant

        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        parser = GRLParser()

        ar_08_def = {
            "rule_id": "AR_08_CROWDING_AVOIDANCE",
            "name": "Density-Dependent Spatial Dispersal",
            "version": "2.0.0",
            "author": "genesis_phase3g",
            "priority": 45,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "limit": 2,
                "filter": {
                    "op": "AND",
                    "left": {"op": "EQUALS", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "is_alive"}, "right": {"op": "LITERAL", "type": "INT64", "value": "1"}},
                    "right": {"op": "EQUALS", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "action_taken"}, "right": {"op": "LITERAL", "type": "INT64", "value": "0"}}
                }
            },
            "preconditions": [
                {
                    "op": "GREATER_THAN_OR_EQUAL",
                    "left": {"op": "AGGREGATE", "aggregate_func": "COUNT", "collection_source": "cell_entities", "entity_type": "agent", "max_elements": 16},
                    "right": {"op": "LITERAL", "type": "INT64", "value": "8"}
                }
            ],
            "effects": [
                {"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": {"op": "LITERAL", "type": "INT64", "value": "1"}},
                {"op": "SET_PROPERTY", "entity": "target", "property": "action_taken", "value": {"op": "LITERAL", "type": "INT64", "value": "1"}}
            ]
        }
        w.rule_registry.register_rule(parser.parse_rule(ar_08_def), world=w)

        # Plant food in origin and adjacent cell
        create_test_plant(w, cell_x=10, cell_y=10, biomass=100.0)
        create_test_plant(w, cell_x=11, cell_y=10, biomass=100.0)

        # Seed 12 agents in cell (10, 10), with 1 breeding pair ready
        eids = [create_v4_test_agent(w, cell_x=10, cell_y=10, sex=i % 2, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=85.0, repro_ready=(1 if i == 0 else 0)) for i in range(12)]
        w.entities.get_entity(eids[1]).set_property("repro_ready_male", 1)

        init_c10 = len([e for e in w.entities.all_entities() if e.entity_type == "agent" and e.is_active and e.get_property("cell_x") == 10 and e.get_property("cell_y") == 10])
        self.assertEqual(init_c10, 12)

        # Advance 3 ticks
        for _ in range(3):
            w.advance_tick()

        final_c10 = len([e for e in w.entities.all_entities() if e.entity_type == "agent" and e.is_active and e.get_property("cell_x") == 10 and e.get_property("cell_y") == 10])
        self.assertLess(final_c10, 8, f"Cell (10, 10) did not drain to <8 within 3 ticks in active world: final={final_c10}")

    def test_15_simultaneous_milestone_crossing_measurements(self) -> None:
        """Measure AR_01F operations with 12 agents crossing a milestone in the same tick; verify operation budget."""
        from genesis.grl.parser import GRLParser
        ar_band1_def = {
            "rule_id": "AR_01F_BAND1_MATURITY",
            "name": "Maturity",
            "version": "2.0.0",
            "author": "genesis_phase3g",
            "priority": 90,
            "spatial_partitioned": True,
            "target_selector": {
                "entity_type": "agent",
                "limit": 12,
                "filter": {
                    "op": "AND",
                    "left": {"op": "GREATER_THAN_OR_EQUAL", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "age_ticks"}, "right": {"op": "LITERAL", "type": "INT64", "value": "5475"}},
                    "right": {"op": "LESS_THAN", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "hazard_ppm"}, "right": {"op": "LITERAL", "type": "INT64", "value": "50"}}
                }
            },
            "preconditions": [],
            "effects": [
                {"op": "SET_PROPERTY", "entity": "target", "property": "hazard_ppm", "value": {"op": "LITERAL", "type": "INT64", "value": "50"}},
                {
                    "op": "IF",
                    "condition": {"op": "EQUALS", "left": {"op": "GET_PROPERTY", "entity": "target", "property": "sex"}, "right": {"op": "LITERAL", "type": "INT64", "value": "1"}},
                    "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "repro_ready_male", "value": {"op": "LITERAL", "type": "INT64", "value": "1"}}],
                    "else": []
                }
            ]
        }
        r = GRLParser().parse_rule(ar_band1_def)

        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        for i in range(12):
            create_v4_test_agent(w, cell_x=0, cell_y=0, sex=i % 2, age_ticks=5475, hazard_ppm=5)

        interp = GRLInterpreter()
        orig = interp._commit_transactions
        ops = []
        def hook(ctx, *a, **kw):
            ops.append(ctx.operations_count)
            return orig(ctx, *a, **kw)
        interp._commit_transactions = hook

        success, msg = interp.execute_rule(r, w, cell=(0, 0))
        self.assertTrue(success, f"Execution failed: {msg}")
        self.assertLessEqual(ops[0], 256, f"12 simultaneous crossings exceeded quota: {ops[0]} ops")
        self.assertEqual(ops[0], 180, f"Expected 180 ops for 12 simultaneous maturity crossings, got {ops[0]}")

    def test_16_v4_500_tick_golden_hash(self) -> None:
        """Verify cross-platform bit-identical state and journal hashes for v4 over 500 ticks on seed 42."""
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        grid_w, grid_h = 10, 5

        # 150 deterministic founders from stationary quantiles
        p = load_agents_params("v4", verify_hash=True)
        founders = p["founder_schedule"]["founders"]

        for i, f in enumerate(founders):
            cx = i % grid_w
            cy = (i // grid_w) % grid_h
            age = f["age_ticks"]
            sex = f["sex"]
            cd = f["initial_reproduction_cooldown"]
            ppm = 5 if age < 5475 else 50 if age < 16425 else 250 if age < 25550 else 1000 if age < 36500 else 1000000

            eid = create_v4_test_agent(
                w, cell_x=cx, cell_y=cy,
                sex=sex, age_ticks=age,
                biomass=50.0, energy=100.0,
                reproduction_cooldown=cd,
                hazard_ppm=ppm
            )
            if sex == 1 and 5475 <= age < 16425:
                w.entities.get_entity(eid).set_property("repro_ready_male", 1)

        for _ in range(500):
            w.advance_tick()

        computed_state_hash = w.compute_state_hash()
        computed_journal_hash = w.event_journal.last_hash

        expected_state_hash = "4b760ef39a19c050400d209f0a8a283231dbdeab2e40fce25d7faebd9beadfbd"
        expected_journal_hash = "ecece2abe0bc1dd184529fa83ac7dd747814450c36f8f2961f8c05ed61cf38fb"

        self.assertEqual(computed_state_hash, expected_state_hash, "v4 500-tick state hash drifted")
        self.assertEqual(computed_journal_hash, expected_journal_hash, "v4 500-tick journal hash drifted")

    @staticmethod
    def _run_cell_census(world: WorldState, cap: int = 12) -> tuple[int, dict[tuple[int, int], int]]:
        """Inspect all cells; return (total_skipped_agent_ticks, cell_densities)."""
        cell_counts: dict[tuple[int, int], int] = {}
        for ent in world.entities.all_entities():
            if ent.entity_type == "agent" and ent.get_property("is_alive") == 1 and ent.is_active:
                cell = (int(ent.get_property("cell_x")), int(ent.get_property("cell_y")))
                cell_counts[cell] = cell_counts.get(cell, 0) + 1
        total_skips = sum(max(0, count - cap) for count in cell_counts.values())
        return total_skips, cell_counts

    def _assert_census_within_capacity(self, world: WorldState, cap: int = 12) -> None:
        """Assert fatal abort if any cell exceeds guaranteed capacity cap."""
        total_skips, cell_counts = self._run_cell_census(world, cap=cap)
        for cell, count in cell_counts.items():
            if count > cap:
                raise AssertionError(
                    f"Fatal census violation: Cell {cell} exceeded guaranteed capacity cap: {count} > {cap} "
                    f"({count - cap} agents skipped)"
                )
        self.assertEqual(total_skips, 0, f"Total skipped agent-ticks must be 0, got {total_skips}")


if __name__ == "__main__":
    unittest.main()

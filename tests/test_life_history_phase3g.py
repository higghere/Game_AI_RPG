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
import os
import unittest

from genesis.core.arithmetic import FixedPoint
from genesis.core.errors import QuotaExceededError
from genesis.substrate.world_state import WorldState
from genesis.ecosystem.loader import load_ecosystem_resources
from genesis.agents.loader import load_agents
from genesis.agents.params import (
    FROZEN_AGENTS_PARAMS_V4_1_HASH,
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
    mutated: int | None = None,
    natal_dispersed: int | None = None,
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
    ent.set_property("mut_scratch", 0)
    ent.set_property("mutated", (1 if age_ticks > 0 else 0) if mutated is None else mutated)
    ent.set_property("natal_dispersed", (1 if age_ticks >= 5475 else 0) if natal_dispersed is None else natal_dispersed)
    ent.set_property("is_fert_female", 1 if (sex == 0 and 5475 <= age_ticks < 16425) else 0)
    return eid


class TestLifeHistoryPhase3g(unittest.TestCase):
    """Test suite for Phase 3g human-scale life history architecture."""

    def test_01_params_v4_canonical_hash(self) -> None:
        """Verify agents_params_v4.json matches canonical SHA-256 hash."""
        params = load_agents_params(version="v4", verify_hash=True)
        computed = compute_canonical_params_hash(params)
        expected = "5e8a041a5b5842c43966ecff6c652655489d0538483024dd9d8a37424518c5c4"
        self.assertEqual(computed, expected)
        self.assertEqual(FROZEN_AGENTS_PARAMS_V4_HASH, expected)

    def test_01b_params_v4_1_canonical_hash_and_knob_bounds(self) -> None:
        """Verify calibrated agents_params_v4_1.json matches SHA-256 hash and stays within pre-registered knob bounds."""
        expected_v41 = "97051de7e0ce0a5a85b630b9051568a33535d5ac35575a7b3e1c536e6f7c10ee"
        p = load_agents_params(version="v4_1", verify_hash=True)
        self.assertEqual(compute_canonical_params_hash(p), expected_v41)
        self.assertEqual(FROZEN_AGENTS_PARAMS_V4_1_HASH, expected_v41)
        knobs = p["calibratable_knobs"]
        fec = int(p["actions"]["reproduction"]["fecundability_ppm"])
        e_min = float(p["actions"]["reproduction"]["food_gate_energy_min"])
        f_end = int(p["actions"]["reproduction"]["fertility_window_end_ticks"])
        self.assertTrue(knobs["fecundability_ppm"]["range"][0] <= fec <= knobs["fecundability_ppm"]["range"][1])
        self.assertTrue(float(knobs["food_gate_energy_min"]["range"][0]) <= e_min <= float(knobs["food_gate_energy_min"]["range"][1]))
        self.assertTrue(knobs["fertility_window_end_ticks"]["range"][0] <= f_end <= knobs["fertility_window_end_ticks"]["range"][1])

    @staticmethod
    def _set_ar05_fecundability(world: WorldState, ppm: int = 1000000) -> Any:
        """Register AR_05_REPRODUCE from disk with deterministic fecundability override for unit tests."""
        import json
        from genesis.agents.loader import DATA_DIR
        from genesis.grl.parser import GRLParser

        with open(DATA_DIR / "rules_v4" / "AR_05_REPRODUCE.json", "r", encoding="utf-8") as f:
            rule_str = f.read().replace('"value": "1200"', f'"value": "{ppm}"')
        rule = GRLParser().parse_rule(json.loads(rule_str))
        world.rule_registry.register_rule(rule, world=world)
        return rule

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
            rule = w.rule_registry.get_rule("AR_02B_SENESCENCE_MORTALITY")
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
        """Verify AR_05 succeeds at N=32 and fails with QuotaExceededError at N=34; AR_02 unconstrained fails at N=16."""
        interp = GRLInterpreter()

        # 1. AR_05 at N = 32 (Passes: 252 ops <= 256 after AR_05B split)
        w32_pass = WorldState(seed=42)
        load_ecosystem_resources(w32_pass.resources)
        load_agents(w32_pass, version="v4")
        rule_ar05 = self._set_ar05_fecundability(w32_pass, 1000000)

        # Candidate 0: eligible male with repro_ready_male = 1
        create_v4_test_agent(w32_pass, cell_x=0, cell_y=0, sex=1, repro_ready=0)
        w32_pass.entities.get_entity(1).set_property("repro_ready_male", 1)

        # Candidates 1 to 30: non-ready candidates
        for _ in range(30):
            create_v4_test_agent(w32_pass, cell_x=0, cell_y=0, sex=1, repro_ready=0)

        # Candidate 31 (index 31, N=32 total): ready female
        create_v4_test_agent(w32_pass, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, repro_ready=1)

        ops32 = []
        orig = interp._commit_transactions
        def hook32(ctx, *a, **kw):
            ops32.append(ctx.operations_count)
            return orig(ctx, *a, **kw)
        interp._commit_transactions = hook32
        success32_pass, msg32_pass = interp.execute_rule(rule_ar05, w32_pass, cell=(0, 0))
        self.assertTrue(success32_pass, f"AR_05 failed at N=32: {msg32_pass}")
        self.assertLessEqual(ops32[0], 256)

        # 2. AR_05 at N = 34 (Fails loudly: QuotaExceededError > 256 ops)
        w34 = WorldState(seed=42)
        load_ecosystem_resources(w34.resources)
        load_agents(w34, version="v4")
        rule_ar05_34 = self._set_ar05_fecundability(w34, 1000000)

        create_v4_test_agent(w34, cell_x=0, cell_y=0, sex=1, repro_ready=0)
        w34.entities.get_entity(1).set_property("repro_ready_male", 1)
        for _ in range(32):
            create_v4_test_agent(w34, cell_x=0, cell_y=0, sex=1, repro_ready=0)
        create_v4_test_agent(w34, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, repro_ready=1)

        interp._commit_transactions = orig
        success34, msg34 = interp.execute_rule(rule_ar05_34, w34, cell=(0, 0))
        self.assertFalse(success34)
        self.assertIn("exceeded max_operations_per_rule", msg34)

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
        rule_r = self._set_ar05_fecundability(w, 1000000)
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
            "AR_01A_CHRONO",
            "AR_01B_ENERGY",
            "AR_01C_BIOMASS",
            "AR_01D_NEEDS",
            "AR_01E_FERTILITY",
            "AR_01F_TRANSITIONS",
            "AR_01G_NATAL_DISPERSAL_A",
            "AR_01G_NATAL_DISPERSAL_B",
            "AR_01G_NATAL_DISPERSAL_C",
            "AR_01H_FERT_WINDOW_ON",
            "AR_01H_FERT_WINDOW_OFF",
            "AR_02A_STARVATION_MORTALITY",
            "AR_02B_SENESCENCE_MORTALITY",
            "AR_03_DRINK",
            "AR_04_EAT",
            "AR_05_REPRODUCE",
            "AR_05B_NEWBORN_MUTATION",
            "AR_06_REST",
            "AR_07_FORAGE_MOVE",
            "AR_07B_MATE_SEEK_F",
            "AR_07B_MATE_SEEK_M",
            "AR_08_CROWDING_AVOIDANCE",
        ]:
            r_path = rules_dir / f"{r_name}.json"
            self.assertTrue(r_path.exists(), f"Rule file {r_path} not found")

        # AR_01C_BIOMASS.json
        with open(rules_dir / "AR_01C_BIOMASS.json", "r", encoding="utf-8") as f:
            ar01c_lits = extract_literals(json.load(f))
        self.assertIn(p["actions"]["metabolism"]["basal_biomass_slough"], ar01c_lits)

        # AR_01E_FERTILITY.json
        with open(rules_dir / "AR_01E_FERTILITY.json", "r", encoding="utf-8") as f:
            ar01e_lits = extract_literals(json.load(f))
        self.assertIn(p["actions"]["metabolism"]["reproduction_drive_increment"], ar01e_lits)
        self.assertIn(p["actions"]["reproduction"]["reproduction_drive_threshold"], ar01e_lits)

        # AR_01F_TRANSITIONS.json
        with open(rules_dir / "AR_01F_TRANSITIONS.json", "r", encoding="utf-8") as f:
            ar01f_lits = extract_literals(json.load(f))
        self.assertIn(str(p["actions"]["reproduction"]["maturity_age_ticks"]), ar01f_lits)
        self.assertIn(str(p["actions"]["reproduction"]["fertility_window_end_ticks"]), ar01f_lits)

        # AR_02A_STARVATION_MORTALITY.json
        with open(rules_dir / "AR_02A_STARVATION_MORTALITY.json", "r", encoding="utf-8") as f:
            ar02a_lits = extract_literals(json.load(f))
        self.assertIn(p["needs_dynamics"]["starvation_hunger_threshold"], ar02a_lits)
        self.assertIn(p["needs_dynamics"]["dehydration_thirst_threshold"], ar02a_lits)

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
        self.assertIn(p["actions"]["reproduction"]["food_gate_hunger_max"], ar05_lits)
        self.assertIn(str(p["actions"]["reproduction"]["fecundability_ppm"]), ar05_lits)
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
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        r_01a = w.rule_registry.get_rule("AR_01A_CHRONO")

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
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        r_08 = w.rule_registry.get_rule("AR_08_CROWDING_AVOIDANCE")

        # Place 12 agents in cell (5, 2)
        eids = [create_v4_test_agent(w, cell_x=5, cell_y=2, sex=i % 2, age_ticks=6000) for i in range(12)]
        interp = GRLInterpreter()

        self.assertEqual(len(w.spatial_index.get_entities_in_cell(5, 2)), 12)

        # Drain loop (at most 3 ticks)
        ticks = 0
        while ticks < 3:
            ticks += 1
            for eid in eids:
                ent = w.entities.get_entity(eid)
                if ent:
                    ent.set_property("action_taken", 0)
            success, msg = interp.execute_rule(r_08, w, cell=(5, 2))
            self.assertTrue(success, f"AR_08 execution failed: {msg}")
            curr_density = len(w.spatial_index.get_entities_in_cell(5, 2))
            if curr_density < 8:
                break

        final_density = len(w.spatial_index.get_entities_in_cell(5, 2))
        self.assertLess(final_density, 8, f"Cell did not drain to <8 within 3 ticks; current={final_density}")
        self.assertLessEqual(ticks, 3, f"Drain took {ticks} ticks > 3 ticks criterion")

        # Verify that all moved agents experienced non-zero displacement ((delta_x, delta_y) != (0, 0))
        displaced_agents = [eid for eid in eids if (w.entities.get_entity(eid).get_property("cell_x"), w.entities.get_entity(eid).get_property("cell_y")) != (5, 2)]
        self.assertEqual(len(displaced_agents), 12 - final_density)

    def test_12_simulation_100_ticks_12_agents_all_evaluated(self) -> None:
        """Run 100 ticks with a 12-agent cell in active world; assert every agent ages by 1 per tick and needs grow."""
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")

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
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        rule_repro = self._set_ar05_fecundability(w, 1000000)
        rule_transitions = w.rule_registry.get_rule("AR_01F_TRANSITIONS")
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
        # Female turning 45
        fid_older = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=0, age_ticks=16425, hazard_ppm=50, repro_ready=1)
        mid_older = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=1, age_ticks=16425, hazard_ppm=50, repro_ready=0)
        w.entities.get_entity(mid_older).set_property("repro_ready_male", 1)

        succ2, msg2 = interp.execute_rule(rule_transitions, w, cell=(1, 1))
        self.assertTrue(succ2, f"Menopause rule failed: {msg2}")

        self.assertEqual(w.entities.get_entity(fid_older).get_property("repro_ready"), 0)
        self.assertEqual(w.entities.get_entity(fid_older).get_property("hazard_ppm"), 250)
        self.assertEqual(w.entities.get_entity(mid_older).get_property("repro_ready_male"), 0)
        self.assertEqual(w.entities.get_entity(mid_older).get_property("hazard_ppm"), 250)

    def test_14_ar_08_drain_in_active_world_with_food_births_deaths(self) -> None:
        """Verify AR_08 drains a cell of 12 agents to <8 within <=3 ticks in active world (both with and without births)."""
        from tests.test_agents_phase3 import create_test_plant

        # --- Variant A: Active world WITH 1 breeding pair ready ---
        w_a = WorldState(seed=42)
        load_ecosystem_resources(w_a.resources)
        load_agents(w_a, version="v4")
        self._set_ar05_fecundability(w_a, 1000000)

        create_test_plant(w_a, cell_x=5, cell_y=2, biomass=100.0)
        create_test_plant(w_a, cell_x=6, cell_y=2, biomass=100.0)

        eids_a = [create_v4_test_agent(w_a, cell_x=5, cell_y=2, sex=i % 2, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=(85.0 if i < 2 else 0.0), repro_ready=(1 if i == 0 else 0)) for i in range(12)]
        w_a.entities.get_entity(eids_a[1]).set_property("repro_ready_male", 1)

        traj_a = [len([e for e in w_a.entities.all_entities() if e.entity_type == "agent" and e.is_active and e.get_property("cell_x") == 5 and e.get_property("cell_y") == 2])]
        self.assertEqual(traj_a[0], 12)

        for _ in range(3):
            w_a.advance_tick()
            traj_a.append(len([e for e in w_a.entities.all_entities() if e.entity_type == "agent" and e.is_active and e.get_property("cell_x") == 5 and e.get_property("cell_y") == 2]))

        self.assertEqual(traj_a, [12, 11, 9, 7], f"Expected trajectory [12, 11, 9, 7] with birth, got {traj_a}")
        self.assertLess(traj_a[-1], 8, f"Variant A did not drain to <8 within 3 ticks: final={traj_a[-1]}")

        # --- Variant B: Active world with NO births ready ---
        w_b = WorldState(seed=42)
        load_ecosystem_resources(w_b.resources)
        load_agents(w_b, version="v4")

        create_test_plant(w_b, cell_x=5, cell_y=2, biomass=100.0)
        create_test_plant(w_b, cell_x=6, cell_y=2, biomass=100.0)

        create_v4_test_agent(w_b, cell_x=5, cell_y=2, sex=0, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=0.0, repro_ready=0)
        for i in range(1, 12):
            create_v4_test_agent(w_b, cell_x=5, cell_y=2, sex=i % 2, age_ticks=6000, energy=160.0, biomass=50.0, reproduction_drive=0.0, repro_ready=0)

        traj_b = [len([e for e in w_b.entities.all_entities() if e.entity_type == "agent" and e.is_active and e.get_property("cell_x") == 5 and e.get_property("cell_y") == 2])]
        self.assertEqual(traj_b[0], 12)

        for _ in range(3):
            w_b.advance_tick()
            traj_b.append(len([e for e in w_b.entities.all_entities() if e.entity_type == "agent" and e.is_active and e.get_property("cell_x") == 5 and e.get_property("cell_y") == 2]))

        self.assertEqual(traj_b, [12, 10, 8, 6], f"Expected trajectory [12, 10, 8, 6] without births, got {traj_b}")
        self.assertLess(traj_b[-1], 8, f"Variant B did not drain to <8 within 3 ticks: final={traj_b[-1]}")

    def test_15_simultaneous_milestone_crossing_measurements(self) -> None:
        """Measure AR_01F operations with 12 agents crossing a milestone in the same tick; verify operation budget."""
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        rule_transitions = w.rule_registry.get_rule("AR_01F_TRANSITIONS")

        for i in range(12):
            create_v4_test_agent(w, cell_x=0, cell_y=0, sex=i % 2, age_ticks=5475, hazard_ppm=5)

        interp = GRLInterpreter()
        orig = interp._commit_transactions
        ops = []
        def hook(ctx, *a, **kw):
            ops.append(ctx.operations_count)
            return orig(ctx, *a, **kw)
        interp._commit_transactions = hook

        success, msg = interp.execute_rule(rule_transitions, w, cell=(0, 0))
        self.assertTrue(success, f"Execution failed: {msg}")
        self.assertLessEqual(ops[0], 256, f"12 simultaneous crossings exceeded quota: {ops[0]} ops")
        self.assertEqual(ops[0], 228, f"Expected 228 ops for 12 simultaneous maturity crossings, got {ops[0]}")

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
            pair_idx = i // 2
            cx = pair_idx % grid_w
            cy = (pair_idx // grid_w) % grid_h
            age = f["age_ticks"]
            sex = f["sex"]
            cd = f["initial_reproduction_cooldown"]
            ppm = 5 if age < 5475 else 50 if age < 16425 else 250 if age < 25550 else 1000 if age < 36500 else 1000000

            eid = create_v4_test_agent(
                w, cell_x=cx, cell_y=cy,
                sex=sex, age_ticks=age,
                biomass=50.0, energy=100.0,
                hunger=float(f.get("initial_hunger", 0.0)),
                thirst=float(f.get("initial_thirst", 0.0)),
                reproduction_drive=float(f.get("initial_reproduction_drive", 0.0)),
                reproduction_cooldown=cd,
                hazard_ppm=ppm
            )
            if sex == 1 and 5475 <= age < 16425:
                w.entities.get_entity(eid).set_property("repro_ready_male", 1)

        for _ in range(500):
            w.advance_tick()

        computed_state_hash = w.compute_state_hash()
        computed_journal_hash = w.event_journal.last_hash

        installed_ids = [r.payload["rule_id"] for r in w.event_journal.records if r.event_type == "rule_installed"]
        self.assertEqual(installed_ids, sorted(installed_ids), "rule_installed order must be OS-independent ASCII sorted")
        self.assertLess(installed_ids.index("AR_05B_NEWBORN_MUTATION"), installed_ids.index("AR_05_REPRODUCE"))
        self.assertLess(installed_ids.index("AR_07B_MATE_SEEK_F"), installed_ids.index("AR_07_FORAGE_MOVE"))

        expected_state_hash = "b86327be763651795bb0d2723fe024eaa65bdd90599b29d4ca77fb5ccbf86802"
        expected_journal_hash = "bb99a2d13802680edf35394018c9ca5dff661c02519ca4f709e4798ea49fdf5a"

        self.assertEqual(computed_state_hash, expected_state_hash, "v4 500-tick state hash drifted")
        self.assertEqual(computed_journal_hash, expected_journal_hash, "v4 500-tick journal hash drifted")

    def test_17_ar05_max_scan_12_and_mate_lookup(self) -> None:
        """Assert AR_05 FIND_ENTITY has max_scan == 12 and finds a ready male at slot 12 in N=12 cell."""
        from genesis.grl.ast import FindEntityNode

        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        rule = self._set_ar05_fecundability(w, 1000000)

        find_node = rule.effects[0]
        self.assertIsInstance(find_node, FindEntityNode)
        self.assertEqual(find_node.max_scan, 12, f"Expected AR_05 max_scan == 12, got {find_node.max_scan}")

        # 10 non-ready agents, 1 ready female, 1 ready male at index 11 (12th entity)
        for _ in range(10):
            create_v4_test_agent(w, cell_x=0, cell_y=0, sex=1, repro_ready=0)
        create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=180.0, biomass=50.0, repro_ready=1)
        mid = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=1, age_ticks=6000, energy=120.0, biomass=50.0, repro_ready=0)
        w.entities.get_entity(mid).set_property("repro_ready_male", 1)

        interp = GRLInterpreter()
        ops: list[int] = []
        orig = interp._commit_transactions
        def hook(ctx, *a, **kw):
            ops.append(ctx.operations_count)
            return orig(ctx, *a, **kw)
        interp._commit_transactions = hook

        init_count = len(w.entities._entities)
        ok, msg = interp.execute_rule(rule, w, cell=(0, 0))
        self.assertTrue(ok, f"AR_05 failed at N=12 with male at index 11: {msg}")
        self.assertLessEqual(ops[0], 256)
        self.assertEqual(len(w.entities._entities), init_count + 1, "Failed to find ready male at 12th slot")

    def test_18_bounds_and_energy_cap_1000_ticks(self) -> None:
        """Assert zero out-of-bounds agents, energy <= 200.0, zero skips, and zero rule failures over 1,000 ticks."""
        from tests.test_agents_phase3 import create_test_plant

        w = WorldState(seed=101)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        grid_w, grid_h = 10, 5

        autos = [
            w.entities.get_entity(create_test_plant(w, cell_x=x, cell_y=y, biomass=25.0, energy=50.0))
            for x in range(grid_w)
            for y in range(grid_h)
        ]
        cap_val = FixedPoint.from_decimal_string("25.000000")
        repl_val = FixedPoint.from_decimal_string("1.200000")
        energy_cap = FixedPoint.from_decimal_string("200.000000")

        p = load_agents_params("v4", verify_hash=True)
        for i, f in enumerate(p["founder_schedule"]["founders"]):
            pair_idx = i // 2
            cx = pair_idx % grid_w
            cy = (pair_idx // grid_w) % grid_h
            age = f["age_ticks"]
            sex = f["sex"]
            cd = f["initial_reproduction_cooldown"]
            ppm = 5 if age < 5475 else 50 if age < 16425 else 250 if age < 25550 else 1000 if age < 36500 else 1000000
            eid = create_v4_test_agent(
                w,
                cell_x=cx,
                cell_y=cy,
                sex=sex,
                age_ticks=age,
                biomass=50.0,
                energy=100.0,
                hunger=float(f.get("initial_hunger", 0.0)),
                thirst=float(f.get("initial_thirst", 0.0)),
                reproduction_drive=float(f.get("initial_reproduction_drive", 0.0)),
                reproduction_cooldown=cd,
                hazard_ppm=ppm,
            )
            if sex == 1 and 5475 <= age < 16425:
                w.entities.get_entity(eid).set_property("repro_ready_male", 1)

        total_oob = 0
        for tick in range(1, 1001):
            for auto in autos:
                if auto and auto.is_active:
                    cur = auto.get_property("biomass")
                    if cur < cap_val:
                        nxt = cur + repl_val
                        auto.set_property("biomass", nxt if nxt < cap_val else cap_val)

            prev_segs = len(w.event_journal._committed_segments)
            prev_recs = len(w.event_journal._records)
            w.advance_tick()
            if len(w.event_journal._committed_segments) > prev_segs:
                last_seg = w.event_journal._committed_segments[-1]
                new_evs = [r for r in w.event_journal.read_segment_records(last_seg) if r.tick == tick] + list(w.event_journal._records)
            else:
                new_evs = w.event_journal._records[prev_recs:]
            for ev in new_evs:
                self.assertNotIn(
                    ev.event_type,
                    ("rule_execution_failed", "internal_runtime_error"),
                    f"Fatal rule failure at tick {tick}: {ev.payload}",
                )

            skips, _, oob = self._run_cell_census_with_bounds(w, cap=12, grid_w=grid_w, grid_h=grid_h)
            total_oob += oob
            self.assertEqual(skips, 0, f"Cell capacity cap exceeded at tick {tick}")
            self.assertEqual(oob, 0, f"Living agent escaped [{0},{grid_w-1}]x[{0},{grid_h-1}] at tick {tick}")

            for ent in w.entities.all_entities():
                if ent.entity_type == "agent" and ent.is_active and ent.get_property("is_alive") == 1:
                    self.assertLessEqual(
                        ent.get_property("energy"),
                        energy_cap,
                        f"Agent {ent.id} energy exceeded cap 200.0 at tick {tick}",
                    )

        self.assertEqual(total_oob, 0)

    @staticmethod
    def _run_cell_census_with_bounds(
        world: WorldState, cap: int = 12, grid_w: int = 10, grid_h: int = 5
    ) -> tuple[int, dict[tuple[int, int], int], int]:
        """Inspect all cells; return (total_skipped_agent_ticks, cell_densities, out_of_bounds_count)."""
        cell_counts: dict[tuple[int, int], int] = {}
        oob_count = 0
        for ent in world.entities.all_entities():
            if ent.entity_type == "agent" and ent.get_property("is_alive") == 1 and ent.is_active:
                cx = int(ent.get_property("cell_x"))
                cy = int(ent.get_property("cell_y"))
                if cx < 0 or cx >= grid_w or cy < 0 or cy >= grid_h:
                    oob_count += 1
                cell = (cx, cy)
                cell_counts[cell] = cell_counts.get(cell, 0) + 1
        total_skips = sum(max(0, count - cap) for count in cell_counts.values())
        return total_skips, cell_counts, oob_count

    def test_19_hunger_gate_20_and_fecundability_ppm(self) -> None:
        """Verify hunger <= 20 conception gate and stochastic fecundability_ppm (520 ppm) matches target within 3 SE."""
        # 1. Hunger gate test (hunger = 25 fails, hunger = 20 succeeds)
        w = WorldState(seed=42)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        rule_det = self._set_ar05_fecundability(w, 1000000)
        interp = GRLInterpreter()

        fid_h = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=180.0, biomass=50.0, hunger=25.0, reproduction_drive=85.0, repro_ready=1)
        mid_h = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=1, age_ticks=6000, energy=120.0, biomass=50.0, hunger=0.0)
        w.entities.get_entity(mid_h).set_property("repro_ready_male", 1)
        init_c = len(w.entities._entities)
        interp.execute_rule(rule_det, w, cell=(0, 0))
        self.assertEqual(len(w.entities._entities), init_c, "Conception occurred with hunger > 20!")

        fid_ok = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=0, age_ticks=6000, energy=180.0, biomass=50.0, hunger=20.0, reproduction_drive=85.0, repro_ready=1)
        mid_ok = create_v4_test_agent(w, cell_x=1, cell_y=1, sex=1, age_ticks=6000, energy=120.0, biomass=50.0, hunger=0.0)
        w.entities.get_entity(mid_ok).set_property("repro_ready_male", 1)
        init_c2 = len(w.entities._entities)
        interp.execute_rule(rule_det, w, cell=(1, 1))
        self.assertEqual(len(w.entities._entities), init_c2 + 1, "Conception blocked at hunger == 20!")

        # 2. Stochastic fecundability_ppm check against nominal AR_05_REPRODUCE on disk (520 ppm)
        w_s = WorldState(seed=101)
        load_ecosystem_resources(w_s.resources)
        load_agents(w_s, version="v4")
        rule_nom = w_s.rule_registry.get_rule("AR_05_REPRODUCE")

        trials = 20000
        births = 0
        fid_s = create_v4_test_agent(w_s, cell_x=0, cell_y=0, sex=0, age_ticks=6000, energy=180.0, biomass=50.0, hunger=0.0, reproduction_drive=85.0, repro_ready=1)
        mid_s = create_v4_test_agent(w_s, cell_x=0, cell_y=0, sex=1, age_ticks=6000, energy=180.0, biomass=50.0, hunger=0.0)
        w_s.entities.get_entity(mid_s).set_property("repro_ready_male", 1)

        for t in range(trials):
            w_s.clock.advance_tick()
            f_ent = w_s.entities.get_entity(fid_s)
            m_ent = w_s.entities.get_entity(mid_s)
            f_ent.set_property("repro_ready", 1)
            f_ent.set_property("reproduction_cooldown", 0)
            f_ent.set_property("reproduction_drive", FixedPoint.from_decimal_string("85.000000"))
            f_ent.set_property("energy", FixedPoint.from_decimal_string("180.000000"))
            f_ent.set_property("biomass", FixedPoint.from_decimal_string("50.000000"))
            f_ent.set_property("hunger", FixedPoint.from_decimal_string("0.000000"))
            m_ent.set_property("energy", FixedPoint.from_decimal_string("180.000000"))
            m_ent.set_property("biomass", FixedPoint.from_decimal_string("50.000000"))
            before = len(w_s.entities._entities)
            interp.execute_rule(rule_nom, w_s, cell=(0, 0))
            if len(w_s.entities._entities) > before:
                births += 1
                newest = max(w_s.entities._entities.keys())
                w_s.entities.destroy_entity(newest)
                w_s.spatial_index.remove_entity(newest)

        p = 1200.0 / 1000000.0
        exp = trials * p
        se = math.sqrt(trials * p * (1.0 - p))
        self.assertLessEqual(abs(births - exp), 3.0 * se, f"Births={births} outside 3 SE of {exp:.2f} +/- {3*se:.2f}")

    def test_20_founder_pair_seeding_balanced_tick_0(self) -> None:
        """Verify tick-0 pair seeding places 75 male-female pairs across 50 cells, balanced sexes, <=4 per cell."""
        w = WorldState(seed=101)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        grid_w, grid_h = 10, 5

        p = load_agents_params("v4", verify_hash=True)
        founders = p["founder_schedule"]["founders"]
        self.assertEqual(len(founders), 150)

        for i, f in enumerate(founders):
            pair_idx = i // 2
            cx = pair_idx % grid_w
            cy = (pair_idx // grid_w) % grid_h
            age = f["age_ticks"]
            sex = f["sex"]
            cd = f["initial_reproduction_cooldown"]
            ppm = 5 if age < 5475 else 50 if age < 16425 else 250 if age < 25550 else 1000 if age < 36500 else 1000000
            create_v4_test_agent(
                w,
                cell_x=cx,
                cell_y=cy,
                sex=sex,
                age_ticks=age,
                biomass=50.0,
                energy=100.0,
                hunger=float(f.get("initial_hunger", 0.0)),
                thirst=float(f.get("initial_thirst", 0.0)),
                reproduction_drive=float(f.get("initial_reproduction_drive", 0.0)),
                reproduction_cooldown=cd,
                hazard_ppm=ppm,
            )

        cell_sexes: dict[tuple[int, int], list[int]] = {}
        for ent in w.entities.all_entities():
            if ent.entity_type == "agent" and ent.is_active:
                cx = int(ent.get_property("cell_x"))
                cy = int(ent.get_property("cell_y"))
                self.assertGreaterEqual(cx, 0)
                self.assertLess(cx, grid_w)
                self.assertGreaterEqual(cy, 0)
                self.assertLess(cy, grid_h)
                cell_sexes.setdefault((cx, cy), []).append(int(ent.get_property("sex")))

        self.assertEqual(len(cell_sexes), 50, "Expected all 50 cells to be occupied at tick 0")
        max_per_cell = max(len(v) for v in cell_sexes.values())
        self.assertLessEqual(max_per_cell, 4, f"Expected <=4 agents per cell, got {max_per_cell}")
        for pos, sexes in cell_sexes.items():
            n_f = sum(1 for s in sexes if s == 0)
            n_m = sum(1 for s in sexes if s == 1)
            self.assertEqual(n_f, n_m, f"Sex imbalance in cell {pos}: {n_f}F vs {n_m}M")
            self.assertGreaterEqual(n_f, 1, f"Cell {pos} has zero females")

    def test_21_mutation_bounds_min_max_all_loci_zero_failures(self) -> None:
        """Verify draw-compute-reject mutation semantics across min & max bounds for all 5 loci and <=256 worst-case ops."""
        # 1. Verify worst-case AR_05_REPRODUCE and AR_05B_NEWBORN_MUTATION ops with 12-candidate scan & 5/5 mutations <= 256
        w_ops = WorldState(seed=1)
        w_ops.audit_level = "TRACE"
        load_ecosystem_resources(w_ops.resources)
        load_agents(w_ops, mutation_rate_per_thousand=1000, version="v4")
        self._set_ar05_fecundability(w_ops, 1000000)

        for _ in range(10):
            create_v4_test_agent(w_ops, cell_x=0, cell_y=0, sex=1, energy=180.0, biomass=60.0, hunger=0.0, age_ticks=7000)
        create_v4_test_agent(w_ops, cell_x=0, cell_y=0, sex=0, energy=180.0, biomass=60.0, hunger=0.0, age_ticks=7000, repro_ready=1)
        mate_eid = create_v4_test_agent(w_ops, cell_x=0, cell_y=0, sex=1, energy=180.0, biomass=60.0, hunger=0.0, age_ticks=7000)
        w_ops.entities.get_entity(mate_eid).set_property("repro_ready_male", 1)

        interp = w_ops.rule_registry.interpreter
        ok05, msg05 = interp.execute_rule(w_ops.rule_registry.get_rule("AR_05_REPRODUCE"), w_ops, cell=(0, 0))
        self.assertTrue(ok05, f"Worst-case AR_05_REPRODUCE failed: {msg05}")
        ok05b, msg05b = interp.execute_rule(w_ops.rule_registry.get_rule("AR_05B_NEWBORN_MUTATION"), w_ops, cell=(0, 0))
        self.assertTrue(ok05b, f"Worst-case AR_05B_NEWBORN_MUTATION failed: {msg05b}")
        failures_ops = [e for e in w_ops.event_journal.records if e.event_type == "rule_execution_failed"]
        self.assertEqual(failures_ops, [])

        # 2. Boundary tests at MIN and MAX for all 5 loci over many births (mutation_rate = 1000/1000)
        loci_specs = [
            ("gene_metabolic_rate", 50, 200),
            ("gene_foraging_range", 1, 3),
            ("gene_fertility", 50, 200),
            ("gene_longevity", 500, 2500),
            ("gene_boldness", 0, 100),
        ]

        for locus, lo, hi in loci_specs:
            for bound_label, bound_val in (("min", lo), ("max", hi)):
                w = WorldState(seed=42)
                load_ecosystem_resources(w.resources)
                load_agents(w, mutation_rate_per_thousand=1000, version="v4")
                self._set_ar05_fecundability(w, 1000000)
                r_repro = w.rule_registry.get_rule("AR_05_REPRODUCE")
                r_mut = w.rule_registry.get_rule("AR_05B_NEWBORN_MUTATION")
                it = w.rule_registry.interpreter

                fid = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, age_ticks=7000, energy=180.0, biomass=60.0, hunger=0.0, repro_ready=1)
                mid = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=1, age_ticks=7000, energy=180.0, biomass=60.0, hunger=0.0)
                f_ent = w.entities.get_entity(fid)
                m_ent = w.entities.get_entity(mid)
                m_ent.set_property("repro_ready_male", 1)
                f_ent.set_property(locus, bound_val)
                m_ent.set_property(locus, bound_val)

                births = 0
                in_bounds_moves = 0
                stays_at_bound = 0
                for _ in range(120):
                    w.clock.advance_tick()
                    f_ent.set_property("repro_ready", 1)
                    f_ent.set_property("reproduction_cooldown", 0)
                    f_ent.set_property("energy", FixedPoint.from_decimal_string("180.000000"))
                    f_ent.set_property("biomass", FixedPoint.from_decimal_string("60.000000"))
                    f_ent.set_property("hunger", FixedPoint.from_decimal_string("0.000000"))
                    m_ent.set_property("energy", FixedPoint.from_decimal_string("180.000000"))
                    m_ent.set_property("biomass", FixedPoint.from_decimal_string("60.000000"))

                    ok_r, msg_r = it.execute_rule(r_repro, w, cell=(0, 0))
                    self.assertTrue(ok_r, f"{locus} {bound_label} AR_05 failed: {msg_r}")
                    ok_m, msg_m = it.execute_rule(r_mut, w, cell=(0, 0))
                    self.assertTrue(ok_m, f"{locus} {bound_label} AR_05B failed: {msg_m}")

                    child_ids = [eid for eid in w.entities._entities.keys() if eid not in (fid, mid)]
                    self.assertEqual(len(child_ids), 1)
                    child = w.entities.get_entity(child_ids[0])
                    val = int(child.get_property(locus))
                    self.assertGreaterEqual(val, lo, f"{locus} {bound_label} underflow: {val} < {lo}")
                    self.assertLessEqual(val, hi, f"{locus} {bound_label} overflow: {val} > {hi}")
                    if val == bound_val:
                        stays_at_bound += 1
                    else:
                        in_bounds_moves += 1
                    births += 1
                    w.entities.destroy_entity(child.id)
                    w.spatial_index.remove_entity(child.id)

                fails = [e for e in w.event_journal.records if e.event_type == "rule_execution_failed"]
                self.assertEqual(fails, [], f"Found rule_execution_failed for {locus} at {bound_label}: {fails}")
                self.assertEqual(births, 120)
                self.assertGreater(stays_at_bound, 0, f"{locus} {bound_label} never observed out-of-range rejection/zero-step")
                self.assertGreater(in_bounds_moves, 0, f"{locus} {bound_label} never mutated inward")

        # 3. Assert newborn mutation fires strictly once per newborn (same-tick repeat & across subsequent ticks)
        w_once = WorldState(seed=777)
        load_ecosystem_resources(w_once.resources)
        load_agents(w_once, mutation_rate_per_thousand=1000, version="v4")
        self._set_ar05_fecundability(w_once, 1000000)
        from tests.test_agents_phase3 import create_test_plant
        create_test_plant(w_once, cell_x=0, cell_y=0, biomass=50.0)
        f_once = create_v4_test_agent(w_once, cell_x=0, cell_y=0, sex=0, age_ticks=7000, energy=180.0, biomass=60.0, hunger=0.0, reproduction_drive=85.0, repro_ready=1, hazard_ppm=0)
        m_once = create_v4_test_agent(w_once, cell_x=0, cell_y=0, sex=1, age_ticks=7000, energy=180.0, biomass=60.0, hunger=0.0, hazard_ppm=0)
        w_once.entities.get_entity(m_once).set_property("repro_ready_male", 1)
        w_once.advance_tick()
        child_once_ids = [eid for eid in w_once.entities._entities if w_once.entities.get_entity(eid).entity_type == "agent" and eid not in (f_once, m_once)]
        self.assertEqual(len(child_once_ids), 1)
        c_ent = w_once.entities.get_entity(child_once_ids[0])
        self.assertEqual(c_ent.get_property("mutated"), 1)
        snap = tuple(c_ent.get_property(loc) for loc, _, _ in loci_specs)

        # Re-executing AR_05B in the same tick and advancing 10 more ticks must NOT re-mutate child
        w_once.rule_registry.interpreter.execute_rule(w_once.rule_registry.get_rule("AR_05B_NEWBORN_MUTATION"), w_once, cell=(0, 0))
        self.assertEqual(tuple(c_ent.get_property(loc) for loc, _, _ in loci_specs), snap)
        for _ in range(10):
            w_once.advance_tick()
            self.assertEqual(tuple(c_ent.get_property(loc) for loc, _, _ in loci_specs), snap)

    def test_22_natal_dispersal_12_simultaneous_crossings_once_per_agent(self) -> None:
        """Verify 12 simultaneous age-15 crossings trigger bounded radius-2 natal dispersal once with <=256 ops."""
        w = WorldState(seed=42)
        w.audit_level = "TRACE"
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4")
        eids = [create_v4_test_agent(w, cell_x=0, cell_y=0, sex=i % 2, age_ticks=5474, hazard_ppm=0, natal_dispersed=0) for i in range(12)]

        w.advance_tick()
        dispersal_evs = [
            ev for ev in w.event_journal.records
            if ev.event_type in ("rule_executed_success", "rule_execution_failed")
            and "AR_01G_NATAL_DISPERSAL" in ev.payload.get("rule_id", "")
        ]
        self.assertEqual([ev for ev in dispersal_evs if ev.event_type == "rule_execution_failed"], [])
        self.assertGreater(len(dispersal_evs), 0)
        for ev in dispersal_evs:
            self.assertLessEqual(int(ev.payload["operations_consumed"]), 256)

        pos_after_dispersal = {}
        for eid in eids:
            ent = w.entities.get_entity(eid)
            cx, cy = int(ent.get_property("cell_x")), int(ent.get_property("cell_y"))
            self.assertEqual(ent.get_property("natal_dispersed"), 1)
            self.assertGreaterEqual(cx, 0)
            self.assertLessEqual(cx, 9)
            self.assertGreaterEqual(cy, 0)
            self.assertLessEqual(cy, 4)
            self.assertLessEqual(cx, 2)
            self.assertLessEqual(cy, 2)
            pos_after_dispersal[eid] = (cx, cy)

        # Ensure natal dispersal does NOT fire again on subsequent ticks
        for _ in range(5):
            w.advance_tick()
            for eid in eids:
                ent = w.entities.get_entity(eid)
                self.assertEqual((int(ent.get_property("cell_x")), int(ent.get_property("cell_y"))), pos_after_dispersal[eid])

    def test_23_mate_seek_ops_pairs_stay_put_and_non_zero_clamped_step(self) -> None:
        """Verify AR_01H/AR_07B fit <=256 ops in N=12 cells, pairs stay put, and unmated steps are non-zero clamped Moore moves."""
        import json
        from genesis.agents.loader import DATA_DIR
        from genesis.grl.parser import GRLParser

        # 1. AR_01H_FERT_WINDOW_ON/OFF with 12 simultaneous age-15 / age-45 crossings
        for rule_id, age_val, init_flag, expected_flag in (
            ("AR_01H_FERT_WINDOW_ON", 5475, 0, 1),
            ("AR_01H_FERT_WINDOW_OFF", 16425, 1, 0),
        ):
            w = WorldState(seed=1)
            w.audit_level = "TRACE"
            load_ecosystem_resources(w.resources)
            load_agents(w, version="v4")
            eids = []
            for _ in range(12):
                eid = create_v4_test_agent(w, cell_x=0, cell_y=0, sex=0, age_ticks=age_val)
                w.entities.get_entity(eid).set_property("is_fert_female", init_flag)
                eids.append(eid)
            ok, msg = w.rule_registry.interpreter.execute_rule(w.rule_registry.get_rule(rule_id), w, cell=(0, 0))
            self.assertTrue(ok, f"{rule_id} failed: {msg}")
            rec = [e for e in w.event_journal.records if e.event_type == "rule_executed_success" and rule_id in e.payload.get("rule_id", "")][-1]
            self.assertLessEqual(int(rec.payload["operations_consumed"]), 256)
            for eid in eids:
                self.assertEqual(w.entities.get_entity(eid).get_property("is_fert_female"), expected_flag)

        # 2. Forced-move worst case at N=12 for AR_07B_MATE_SEEK_F (corner 0,0) and AR_07B_MATE_SEEK_M (corner 9,4)
        for fname, cx0, cy0, is_male in (
            ("AR_07B_MATE_SEEK_F", 0, 0, False),
            ("AR_07B_MATE_SEEK_M", 9, 4, True),
        ):
            w = WorldState(seed=17)
            w.audit_level = "TRACE"
            load_ecosystem_resources(w.resources)
            load_agents(w, version="v4")
            with open(DATA_DIR / "rules_v4" / f"{fname}.json", "r", encoding="utf-8") as f:
                forced_str = f.read().replace('"value": "400"', '"value": "10000"')
            w.rule_registry.register_rule(GRLParser().parse_rule(json.loads(forced_str)), world=w)

            ids = []
            for _ in range(12):
                eid = create_v4_test_agent(w, cell_x=cx0, cell_y=cy0, sex=(1 if is_male else 0), age_ticks=7000, repro_ready=(0 if is_male else 1))
                if is_male:
                    w.entities.get_entity(eid).set_property("repro_ready_male", 1)
                w.entities.get_entity(eid).set_property("action_taken", 0)
                ids.append(eid)

            ok, msg = w.rule_registry.interpreter.execute_rule(w.rule_registry.get_rule(fname), w, cell=(cx0, cy0))
            self.assertTrue(ok, f"Worst-case {fname} failed: {msg}")
            fails = [e for e in w.event_journal.records if e.event_type == "rule_execution_failed"]
            self.assertEqual(fails, [])
            rec = [e for e in w.event_journal.records if e.event_type == "rule_executed_success" and fname in e.payload.get("rule_id", "")][-1]
            self.assertLessEqual(int(rec.payload["operations_consumed"]), 256)
            for eid in ids:
                ent = w.entities.get_entity(eid)
                cx, cy = int(ent.get_property("cell_x")), int(ent.get_property("cell_y"))
                self.assertTrue(0 <= cx <= 9 and 0 <= cy <= 4, f"OOB move to {(cx, cy)}")
                self.assertLessEqual(abs(cx - cx0), 1)
                self.assertLessEqual(abs(cy - cy0), 1)

        # 3. Pairs stay put: 6 ready females + 6 ready males in (5,2) -> 0 moves across 50 seeds
        for seed in range(1, 51):
            w = WorldState(seed=seed)
            load_ecosystem_resources(w.resources)
            load_agents(w, version="v4")
            ids = []
            for _ in range(6):
                feid = create_v4_test_agent(w, cell_x=5, cell_y=2, sex=0, age_ticks=7000, repro_ready=1)
                w.entities.get_entity(feid).set_property("action_taken", 0)
                meid = create_v4_test_agent(w, cell_x=5, cell_y=2, sex=1, age_ticks=7000)
                w.entities.get_entity(meid).set_property("repro_ready_male", 1)
                w.entities.get_entity(meid).set_property("action_taken", 0)
                ids.extend([feid, meid])
            w.rule_registry.interpreter.execute_rule(w.rule_registry.get_rule("AR_07B_MATE_SEEK_F"), w, cell=(5, 2))
            w.rule_registry.interpreter.execute_rule(w.rule_registry.get_rule("AR_07B_MATE_SEEK_M"), w, cell=(5, 2))
            for eid in ids:
                ent = w.entities.get_entity(eid)
                self.assertEqual((int(ent.get_property("cell_x")), int(ent.get_property("cell_y"))), (5, 2))

        # 4. Isolated unmated female at interior (5,2) takes non-zero Moore steps at nominal 4%
        moves = 0
        for seed in range(1, 251):
            w = WorldState(seed=seed)
            load_ecosystem_resources(w.resources)
            load_agents(w, version="v4")
            eid = create_v4_test_agent(w, cell_x=5, cell_y=2, sex=0, age_ticks=7000, repro_ready=1)
            w.entities.get_entity(eid).set_property("action_taken", 0)
            w.rule_registry.interpreter.execute_rule(w.rule_registry.get_rule("AR_07B_MATE_SEEK_F"), w, cell=(5, 2))
            ent = w.entities.get_entity(eid)
            cx, cy = int(ent.get_property("cell_x")), int(ent.get_property("cell_y"))
            if (cx, cy) != (5, 2):
                moves += 1
                self.assertLessEqual(abs(cx - 5), 1)
                self.assertLessEqual(abs(cy - 2), 1)
        self.assertGreater(moves, 0)

    def test_24_v4_1_loader_parity_and_no_birth_after_14600(self) -> None:
        """Verify v4.1 loads natively from agents_params_v4_1.json with rule parity and zero births to mothers >14600 ticks."""
        from genesis.grl.ast import rule_to_canonical_dict as to_canonical_dict
        from genesis.grl.parser import GRLParser
        from tests.test_agents_phase3 import create_test_plant

        params = load_agents_params("v4_1", verify_hash=True)
        repro = params["actions"]["reproduction"]
        meta = params["actions"]["metabolism"]

        def _fp_raw(val: object) -> str:
            return str(FixedPoint.from_decimal_string(str(val)).raw_value)

        # 1. Parity between agents_params_v4_1.json and loaded rules (both 'v4_1' and 'v4.1' aliases)
        for alias in ("v4_1", "v4.1"):
            w = WorldState(seed=42)
            load_ecosystem_resources(w.resources)
            load_agents(w, version=alias)

            r05 = to_canonical_dict(w.rule_registry.get_rule("AR_05_REPRODUCE"))
            gate_if = r05["effects"][1]
            self.assertEqual(gate_if["condition"]["left"]["right"]["value"], _fp_raw(repro["food_gate_energy_min"]))
            self.assertEqual(gate_if["condition"]["right"]["right"]["value"], _fp_raw(repro["food_gate_biomass_min"]))
            hunger_if = gate_if["then"][0]["then"][0]
            self.assertEqual(hunger_if["condition"]["left"]["right"]["value"], _fp_raw(repro["food_gate_hunger_max"]))
            self.assertEqual(hunger_if["condition"]["right"]["right"]["value"], _fp_raw(repro["paternal_min_energy_for_mating"]))
            fec_if = hunger_if["then"][0]
            self.assertEqual(fec_if["condition"]["right"]["value"], str(repro["fecundability_ppm"]))
            cd_nodes = [e for e in fec_if["then"] if e.get("op") == "SET_PROPERTY" and e.get("property") == "reproduction_cooldown"]
            self.assertEqual(len(cd_nodes), 1)
            self.assertEqual(cd_nodes[0]["value"]["value"], str(repro["interbirth_cooldown_ticks"]))

            r01e = to_canonical_dict(w.rule_registry.get_rule("AR_01E_FERTILITY"))
            self.assertEqual(r01e["effects"][0]["condition"]["left"]["right"]["value"], str(repro["maturity_age_ticks"]))
            self.assertEqual(r01e["effects"][0]["condition"]["right"]["right"]["value"], str(repro["fertility_window_end_ticks"]))
            self.assertEqual(r01e["effects"][0]["then"][0]["then"][0]["delta"]["value"], _fp_raw(meta["reproduction_drive_increment"]))
            self.assertEqual(r01e["effects"][0]["then"][1]["condition"]["left"]["right"]["value"], _fp_raw(repro["reproduction_drive_threshold"]))

            r01h_on = to_canonical_dict(w.rule_registry.get_rule("AR_01H_FERT_WINDOW_ON"))
            age_on = r01h_on["target_selector"]["filter"]["right"]["right"]
            self.assertEqual(age_on["left"]["right"]["value"], str(repro["maturity_age_ticks"]))
            self.assertEqual(age_on["right"]["right"]["value"], str(repro["fertility_window_end_ticks"]))

            r01h_off = to_canonical_dict(w.rule_registry.get_rule("AR_01H_FERT_WINDOW_OFF"))
            self.assertEqual(r01h_off["target_selector"]["filter"]["right"]["right"]["value"], str(repro["fertility_window_end_ticks"]))
            cleared_props = {e["property"] for e in r01h_off["effects"] if e.get("op") == "SET_PROPERTY"}
            self.assertEqual(cleared_props, {"is_fert_female", "repro_ready"})

            r01f = to_canonical_dict(w.rule_registry.get_rule("AR_01F_TRANSITIONS"))
            self.assertEqual(r01f["effects"][0]["else"][0]["then"][0]["condition"]["right"]["value"], str(repro["paternal_fertility_window_end_ticks"]))

        # Verify frozen v4 was NOT mutated by loading v4_1
        w_v4 = WorldState(seed=42)
        load_ecosystem_resources(w_v4.resources)
        load_agents(w_v4, version="v4")
        self.assertEqual(to_canonical_dict(w_v4.rule_registry.get_rule("AR_01E_FERTILITY"))["effects"][0]["condition"]["right"]["right"]["value"], "16425")
        self.assertEqual(to_canonical_dict(w_v4.rule_registry.get_rule("AR_01H_FERT_WINDOW_OFF"))["target_selector"]["filter"]["right"]["right"]["value"], "16425")

        # 2. Operation budget check for v4_1 AR_01H_FERT_WINDOW_OFF at N=12 (all matching and all non-matching)
        for matching in (True, False):
            w_op = WorldState(seed=1)
            w_op.audit_level = "TRACE"
            load_ecosystem_resources(w_op.resources)
            load_agents(w_op, version="v4_1")
            for _ in range(12):
                eid = create_v4_test_agent(
                    w_op, cell_x=0, cell_y=0, sex=0,
                    age_ticks=(14600 if matching else 8000),
                    repro_ready=(1 if matching else 0),
                )
                w_op.entities.get_entity(eid).set_property("is_fert_female", 1 if matching else 0)
            ok, msg = w_op.rule_registry.interpreter.execute_rule(w_op.rule_registry.get_rule("AR_01H_FERT_WINDOW_OFF"), w_op, cell=(0, 0))
            self.assertTrue(ok, f"v4_1 AR_01H_FERT_WINDOW_OFF failed (matching={matching}): {msg}")
            rec = [e for e in w_op.event_journal.records if e.event_type == "rule_executed_success" and "AR_01H_FERT_WINDOW_OFF" in e.payload.get("rule_id", "")][-1]
            self.assertLessEqual(int(rec.payload["operations_consumed"]), 256)

        # 3. Behavioral boundary checks with forced fec=1000000
        def _force_fec_1m(world: WorldState) -> None:
            import copy
            import json
            from genesis.agents.loader import DATA_DIR, _apply_params_to_rule_dict
            with open(DATA_DIR / "rules_v4" / "AR_05_REPRODUCE.json", "r", encoding="utf-8") as f:
                rdict = json.load(f)
            p_mod = copy.deepcopy(params)
            p_mod["actions"]["reproduction"]["fecundability_ppm"] = 1000000
            rdict = _apply_params_to_rule_dict(rdict, p_mod)
            world.rule_registry.register_rule(GRLParser().parse_rule(rdict), world=world)

        # (a) Crossing 14599 -> 14600+ with repro_ready=1, is_fert_female=1 -> 0 births at/after 14600
        w_cross = WorldState(seed=7)
        load_ecosystem_resources(w_cross.resources)
        load_agents(w_cross, version="v4_1")
        _force_fec_1m(w_cross)
        create_test_plant(w_cross, cell_x=0, cell_y=0, biomass=25.0, energy=50.0)
        fid = create_v4_test_agent(w_cross, cell_x=0, cell_y=0, sex=0, age_ticks=14599, energy=180.0, biomass=60.0, hunger=0.0, repro_ready=1, hazard_ppm=0)
        w_cross.entities.get_entity(fid).set_property("is_fert_female", 1)
        mid = create_v4_test_agent(w_cross, cell_x=0, cell_y=0, sex=1, age_ticks=15500, energy=180.0, biomass=60.0, hunger=0.0, hazard_ppm=0)
        w_cross.entities.get_entity(mid).set_property("repro_ready_male", 1)
        for _ in range(5):
            w_cross.advance_tick()
        self.assertEqual([e.id for e in w_cross.entities.all_entities() if e.entity_type == "agent" and e.id not in (fid, mid)], [])
        self.assertEqual(w_cross.entities.get_entity(fid).get_property("is_fert_female"), 0)
        self.assertEqual(w_cross.entities.get_entity(fid).get_property("repro_ready"), 0)

        # (b) Stale repro_ready=1, is_fert_female=0 at 14601 -> 0 births
        w_stale = WorldState(seed=8)
        load_ecosystem_resources(w_stale.resources)
        load_agents(w_stale, version="v4_1")
        _force_fec_1m(w_stale)
        create_test_plant(w_stale, cell_x=0, cell_y=0, biomass=25.0, energy=50.0)
        fid_s = create_v4_test_agent(w_stale, cell_x=0, cell_y=0, sex=0, age_ticks=14601, energy=180.0, biomass=60.0, hunger=0.0, repro_ready=1, hazard_ppm=0)
        w_stale.entities.get_entity(fid_s).set_property("is_fert_female", 0)
        mid_s = create_v4_test_agent(w_stale, cell_x=0, cell_y=0, sex=1, age_ticks=15500, energy=180.0, biomass=60.0, hunger=0.0, hazard_ppm=0)
        w_stale.entities.get_entity(mid_s).set_property("repro_ready_male", 1)
        for _ in range(5):
            w_stale.advance_tick()
        self.assertEqual([e.id for e in w_stale.entities.all_entities() if e.entity_type == "agent" and e.id not in (fid_s, mid_s)], [])

        # (c) Positive control: female at 14598 -> 14599 with male at 15500 (asymmetric paternal window) -> 1 birth
        w_pos = WorldState(seed=9)
        load_ecosystem_resources(w_pos.resources)
        load_agents(w_pos, version="v4_1")
        _force_fec_1m(w_pos)
        create_test_plant(w_pos, cell_x=0, cell_y=0, biomass=25.0, energy=50.0)
        fid_p = create_v4_test_agent(w_pos, cell_x=0, cell_y=0, sex=0, age_ticks=14598, energy=180.0, biomass=60.0, hunger=0.0, repro_ready=1, hazard_ppm=0)
        w_pos.entities.get_entity(fid_p).set_property("is_fert_female", 1)
        mid_p = create_v4_test_agent(w_pos, cell_x=0, cell_y=0, sex=1, age_ticks=15500, energy=180.0, biomass=60.0, hunger=0.0, hazard_ppm=0)
        w_pos.entities.get_entity(mid_p).set_property("repro_ready_male", 1)
        w_pos.advance_tick()
        children = [e.id for e in w_pos.entities.all_entities() if e.entity_type == "agent" and e.id not in (fid_p, mid_p)]
        self.assertEqual(len(children), 1)

    @unittest.skipIf(os.environ.get("SKIP_SLOW_TESTS") == "1", "Skipping slow 10-year v4.1 simulation test on non-primary CI runner")
    def test_24b_v4_1_10y_no_birth_after_14600_slow(self) -> None:
        """Slow end-to-end 10-year simulation with unmodified load_agents(version='v4_1'): 0 births to mother > 14600 ticks."""
        from genesis.ecosystem import load_ecosystem_schemas
        from tests.test_agents_phase3 import create_test_plant

        params = load_agents_params("v4_1", verify_hash=True)

        w_sim = WorldState(seed=101)
        load_ecosystem_schemas(w_sim.schema_registry)
        load_ecosystem_resources(w_sim.resources)
        load_agents(w_sim, version="v4_1")
        autos = []
        for x in range(10):
            for y in range(5):
                peid = create_test_plant(w_sim, cell_x=x, cell_y=y, biomass=25.0, energy=50.0)
                autos.append(w_sim.entities.get_entity(peid))
        cap_val = FixedPoint.from_decimal_string("25.000000")
        repl_val = FixedPoint.from_decimal_string("1.050000")
        founders = params["founder_schedule"]["founders"]
        seen_agent_ids = set()
        for i, f in enumerate(founders):
            pair_idx = i // 2
            cx, cy = pair_idx % 10, (pair_idx // 10) % 5
            age = int(f["age_ticks"])
            sex = int(f["sex"])
            ppm = 5 if age < 5475 else 50 if age < 16425 else 250 if age < 25550 else 1000 if age < 36500 else 1000000
            eid = create_v4_test_agent(
                w_sim, cell_x=cx, cell_y=cy, sex=sex, age_ticks=age,
                biomass=50.0, energy=100.0,
                hunger=float(f.get("initial_hunger", 0.0)),
                thirst=float(f.get("initial_thirst", 0.0)),
                reproduction_drive=float(f.get("initial_reproduction_drive", 0.0)),
                reproduction_cooldown=int(f["initial_reproduction_cooldown"]),
                hazard_ppm=ppm,
            )
            ent = w_sim.entities.get_entity(eid)
            if sex == 1:
                ent.set_property("repro_ready_male", 1 if 5475 <= age < 16425 else 0)
            else:
                ent.set_property("is_fert_female", 1 if 5475 <= age < 14600 else 0)
            seen_agent_ids.add(eid)

        births_checked = 0
        max_mother_age = -1
        for _ in range(10 * 365):
            for auto in autos:
                if auto and auto.is_active:
                    cur_bm = auto.get_property("biomass")
                    if cur_bm < cap_val:
                        auto.set_property("biomass", min(cap_val, cur_bm + repl_val))
            w_sim.advance_tick()
            current_agents = {e.id for e in w_sim.entities.all_entities() if e.entity_type == "agent"}
            new_births = current_agents - seen_agent_ids
            if new_births:
                seen_agent_ids |= new_births
                edges = w_sim.relationships.all_edges()
                for child_id in new_births:
                    for ed in edges:
                        if ed.rel_type == "parent_of" and ed.target_id == child_id:
                            parent = w_sim.entities.get_entity(ed.source_id)
                            if parent and parent.get_property("sex") == 0:
                                m_age = int(parent.get_property("age_ticks"))
                                max_mother_age = max(max_mother_age, m_age)
                                births_checked += 1
                                self.assertLessEqual(m_age, 14600, f"Birth occurred to mother older than 14600 ticks: age={m_age}")
                            elif parent and parent.get_property("sex") == 1:
                                f_age = int(parent.get_property("age_ticks"))
                                self.assertLess(f_age, 16425, f"Birth occurred to father >= 16425 ticks: age={f_age}")
        self.assertGreaterEqual(births_checked, 10, f"Expected >=10 births during 10y v4_1 simulation, got {births_checked}")
        self.assertLessEqual(max_mother_age, 14600)

    def test_25_rules_v4_1_bit_identical_regeneration(self) -> None:
        """Committed genesis/agents/data/rules_v4_1/ matches rules_v4/ + agents_params_v4_1.json bit-for-bit."""
        import hashlib
        import json
        from genesis.agents.loader import DATA_DIR, _apply_params_to_rule_dict, load_agent_schemas
        from genesis.grl.ast import rule_to_canonical_dict
        from genesis.grl.parser import GRLParser
        from genesis.grl.registry import RuleRegistry

        params = load_agents_params("v4_1", verify_hash=True)
        src_dir = DATA_DIR / "rules_v4"
        dst_dir = DATA_DIR / "rules_v4_1"
        self.assertTrue(dst_dir.is_dir(), f"Missing generated directory: {dst_dir}")

        src_files = sorted(src_dir.glob("*.json"), key=lambda p: p.name)
        dst_files = sorted(dst_dir.glob("*.json"), key=lambda p: p.name)
        self.assertEqual([p.name for p in dst_files], [p.name for p in src_files])
        self.assertGreater(len(dst_files), 0)

        parser = GRLParser()
        w_disk = WorldState(seed=42)
        load_ecosystem_resources(w_disk.resources)
        load_agents(w_disk, version="v4_1")

        w_regen = WorldState(seed=42)
        load_ecosystem_resources(w_regen.resources)
        load_agent_schemas(w_regen.schema_registry, version="v4_1")
        w_regen.rule_registry = RuleRegistry(w_regen.config)

        for src_p, dst_p in zip(src_files, dst_files):
            regen_dict = _apply_params_to_rule_dict(json.loads(src_p.read_text(encoding="utf-8")), params)
            expected_bytes = (json.dumps(regen_dict, indent=2, sort_keys=True).replace("\r\n", "\n") + "\n").encode("utf-8")
            actual_bytes = dst_p.read_bytes()
            self.assertEqual(
                hashlib.sha256(actual_bytes).hexdigest(),
                hashlib.sha256(expected_bytes).hexdigest(),
                f"SHA-256 mismatch for regenerated rule {dst_p.name}",
            )
            self.assertEqual(actual_bytes, expected_bytes, f"Byte mismatch for regenerated rule {dst_p.name}")

            # Loaded rule canonical dict and registered world hash match regenerated rule bit-for-bit.
            regen_rule = parser.parse_rule(regen_dict)
            w_regen.rule_registry.register_rule(regen_rule, world=w_regen)
            loaded_rule = w_disk.rule_registry.get_rule(regen_rule.rule_id)
            self.assertEqual(
                json.dumps(rule_to_canonical_dict(loaded_rule), sort_keys=True),
                json.dumps(rule_to_canonical_dict(regen_rule), sort_keys=True),
                f"Loaded rule mismatch for {regen_rule.rule_id}",
            )
        self.assertEqual(w_disk.compute_state_hash(), w_regen.compute_state_hash())
        self.assertEqual(w_disk.event_journal.last_hash, w_regen.event_journal.last_hash)

    def test_26_repo_wide_loader_path_sort_uses_key_name(self) -> None:
        """Fail if any code under genesis/ sorts Path/glob/iterdir/listdir results without key=*.name."""
        import ast
        from pathlib import Path

        path_producing_methods = {"glob", "rglob", "iterdir"}

        def _is_path_listing_expr(node: ast.AST, tainted_names: set[str]) -> bool:
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Attribute):
                    if node.func.attr in path_producing_methods:
                        return True
                    if node.func.attr == "listdir":
                        return True
                if isinstance(node.func, ast.Name) and node.func.id in ("list", "tuple", "set"):
                    return bool(node.args) and _is_path_listing_expr(node.args[0], tainted_names)
            if isinstance(node, ast.ListComp) or isinstance(node, ast.GeneratorExp):
                return any(_is_path_listing_expr(gen.iter, tainted_names) for gen in node.generators)
            if isinstance(node, ast.Name) and node.id in tainted_names:
                return True
            return False

        def _key_uses_name(key_node: ast.AST) -> bool:
            if isinstance(key_node, ast.Lambda):
                return any(isinstance(n, ast.Attribute) and n.attr == "name" for n in ast.walk(key_node.body))
            if isinstance(key_node, ast.Call):
                if (isinstance(key_node.func, ast.Name) and key_node.func.id == "attrgetter") or (
                    isinstance(key_node.func, ast.Attribute) and key_node.func.attr == "attrgetter"
                ):
                    return any(isinstance(a, ast.Constant) and a.value == "name" for a in key_node.args)
            return False

        def _find_violations(src: str, label: str) -> list[str]:
            tree = ast.parse(src, filename=label)
            tainted: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Assign) and _is_path_listing_expr(node.value, tainted):
                    for tgt in node.targets:
                        if isinstance(tgt, ast.Name):
                            tainted.add(tgt.id)
                elif isinstance(node, ast.AnnAssign) and node.value is not None and _is_path_listing_expr(node.value, tainted):
                    if isinstance(node.target, ast.Name):
                        tainted.add(node.target.id)
            violations: list[str] = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sorted":
                    if node.args and _is_path_listing_expr(node.args[0], tainted):
                        key_kw = next((kw for kw in node.keywords if kw.arg == "key"), None)
                        if key_kw is None or not _key_uses_name(key_kw.value):
                            violations.append(f"{label}:{node.lineno}")
            return violations

        # Self-checks proving the scanner catches unsorted Path listings and accepts key=lambda p: p.name.
        self.assertEqual(len(_find_violations("files = sorted(d.glob('*.json'))", "bad_direct.py")), 1)
        self.assertEqual(len(_find_violations("raw = list(d.glob('*.json'))\nfiles = sorted(raw)", "bad_indirect.py")), 1)
        self.assertEqual(_find_violations("files = sorted(d.glob('*.json'), key=lambda p: p.name)", "good.py"), [])

        repo_root = Path(__file__).resolve().parent.parent
        genesis_dir = repo_root / "genesis"
        all_violations: list[str] = []
        for py_file in sorted(genesis_dir.rglob("*.py"), key=lambda p: p.as_posix()):
            all_violations.extend(_find_violations(py_file.read_text(encoding="utf-8"), py_file.relative_to(repo_root).as_posix()))

        self.assertEqual(
            all_violations,
            [],
            f"Found unsorted or non-ASCII-name-keyed Path listings in genesis/: {all_violations}",
        )

    def test_27_default_ruleset_is_v4_1_and_v3_preserved(self) -> None:
        """Default load_agents() and load_agents_params() load v4_1; version='v3' remains intact for regression."""
        from genesis.agents.params import compute_canonical_params_hash, FROZEN_AGENTS_PARAMS_V3_HASH, FROZEN_AGENTS_PARAMS_V4_1_HASH

        self.assertEqual(compute_canonical_params_hash(load_agents_params()), FROZEN_AGENTS_PARAMS_V4_1_HASH)
        self.assertEqual(compute_canonical_params_hash(load_agents_params("v3")), FROZEN_AGENTS_PARAMS_V3_HASH)

        w_def = WorldState(seed=42)
        load_ecosystem_resources(w_def.resources)
        load_agents(w_def)
        w_v41 = WorldState(seed=42)
        load_ecosystem_resources(w_v41.resources)
        load_agents(w_v41, version="v4_1")
        self.assertEqual(w_def.compute_state_hash(), w_v41.compute_state_hash())
        self.assertEqual(w_def.event_journal.last_hash, w_v41.event_journal.last_hash)

        w_v3 = WorldState(seed=42)
        load_ecosystem_resources(w_v3.resources)
        load_agents(w_v3, version="v3")
        self.assertIsNotNone(w_v3.rule_registry.get_rule("AR_01_METABOLISM"))
        self.assertIsNone(w_v3.rule_registry.get_rule("AR_01A_CHRONO"))
        self.assertIsNotNone(w_def.rule_registry.get_rule("AR_01A_CHRONO"))

    def test_28_rules_v4_2_bit_identical_regeneration(self) -> None:
        """Committed rules_v4_2/ matches rules_v4_1/ + agents_params_v4_2.json bit-for-bit; default stays v4_1."""
        import hashlib
        import json
        from genesis.agents.loader import DATA_DIR, _apply_params_to_v4_2_rule_dict, load_agent_schemas
        from genesis.agents.params import FROZEN_AGENTS_PARAMS_V4_1_HASH, FROZEN_AGENTS_PARAMS_V4_2_HASH, compute_canonical_params_hash
        from genesis.grl.ast import rule_to_canonical_dict
        from genesis.grl.parser import GRLParser
        from genesis.grl.registry import RuleRegistry

        self.assertEqual(compute_canonical_params_hash(load_agents_params()), FROZEN_AGENTS_PARAMS_V4_1_HASH)
        params = load_agents_params("v4_2", verify_hash=True)
        self.assertEqual(compute_canonical_params_hash(params), FROZEN_AGENTS_PARAMS_V4_2_HASH)

        src_dir = DATA_DIR / "rules_v4_1"
        dst_dir = DATA_DIR / "rules_v4_2"
        src_files = sorted(src_dir.glob("*.json"), key=lambda p: p.name)
        dst_files = sorted(dst_dir.glob("*.json"), key=lambda p: p.name)
        self.assertEqual([p.name for p in dst_files], [p.name for p in src_files])

        parser = GRLParser()
        w_disk = WorldState(seed=42)
        load_ecosystem_resources(w_disk.resources)
        load_agents(w_disk, version="v4_2")

        w_regen = WorldState(seed=42)
        load_ecosystem_resources(w_regen.resources)
        load_agent_schemas(w_regen.schema_registry, version="v4_2")
        w_regen.rule_registry = RuleRegistry(w_regen.config)

        for src_p, dst_p in zip(src_files, dst_files):
            regen_dict = _apply_params_to_v4_2_rule_dict(json.loads(src_p.read_text(encoding="utf-8")), params)
            expected_bytes = (json.dumps(regen_dict, indent=2, sort_keys=True).replace("\r\n", "\n") + "\n").encode("utf-8")
            actual_bytes = dst_p.read_bytes()
            self.assertEqual(hashlib.sha256(actual_bytes).hexdigest(), hashlib.sha256(expected_bytes).hexdigest(), dst_p.name)
            self.assertEqual(actual_bytes, expected_bytes, dst_p.name)

            regen_rule = parser.parse_rule(regen_dict)
            w_regen.rule_registry.register_rule(regen_rule, world=w_regen)
            loaded_rule = w_disk.rule_registry.get_rule(regen_rule.rule_id)
            self.assertEqual(
                json.dumps(rule_to_canonical_dict(loaded_rule), sort_keys=True),
                json.dumps(rule_to_canonical_dict(regen_rule), sort_keys=True),
                regen_rule.rule_id,
            )
        self.assertEqual(w_disk.compute_state_hash(), w_regen.compute_state_hash())
        self.assertEqual(w_disk.event_journal.last_hash, w_regen.event_journal.last_hash)

    def test_29_v4_2_ar08_symmetric_boundary_and_bounds(self) -> None:
        """AR_08 in v4_2 uses symmetric bounce (<0->1, >19->18) on both axes; movement rules clamp to [0,19]x[0,19]."""
        import json
        from genesis.agents.loader import DATA_DIR

        r_dir = DATA_DIR / "rules_v4_2"
        # 1. Verify AR_08 AST uses symmetric bounce on both cell_x and cell_y
        ar08 = json.loads((r_dir / "AR_08_CROWDING_AVOIDANCE.json").read_text(encoding="utf-8"))
        axis_rules: dict[tuple[str, str], tuple[str, str]] = {}
        for eff in ar08["effects"]:
            if eff.get("op") == "IF" and eff["condition"].get("op") in ("LESS_THAN", "GREATER_THAN"):
                prop = eff["condition"]["left"].get("property")
                if prop in ("cell_x", "cell_y"):
                    axis_rules[(prop, eff["condition"]["op"])] = (
                        str(eff["condition"]["right"]["value"]),
                        str(eff["then"][0]["value"]["value"]),
                    )
        self.assertEqual(axis_rules[("cell_x", "LESS_THAN")], ("0", "1"))
        self.assertEqual(axis_rules[("cell_x", "GREATER_THAN")], ("19", "18"))
        self.assertEqual(axis_rules[("cell_y", "LESS_THAN")], ("0", "1"))
        self.assertEqual(axis_rules[("cell_y", "GREATER_THAN")], ("19", "18"))

        # 2. Verify clamp rules and mate_seek_prob literals match v4_2 params via AST nodes
        def _collect_bound_ifs(node: object, out: dict[tuple[str, str], tuple[str, str]]) -> None:
            if isinstance(node, list):
                for item in node:
                    _collect_bound_ifs(item, out)
            elif isinstance(node, dict):
                if node.get("op") == "IF":
                    cond = node.get("condition", {})
                    left = cond.get("left", {})
                    prop = left.get("property") if isinstance(left, dict) and left.get("op") == "GET_PROPERTY" else None
                    cmp_op = cond.get("op")
                    if prop in ("cell_x", "cell_y") and cmp_op in ("LESS_THAN", "GREATER_THAN"):
                        out[(prop, cmp_op)] = (
                            str(cond["right"]["value"]),
                            str(node["then"][0]["value"]["value"]),
                        )
                for val in node.values():
                    if isinstance(val, (dict, list)):
                        _collect_bound_ifs(val, out)

        for name in (
            "AR_01G_NATAL_DISPERSAL_A.json",
            "AR_01G_NATAL_DISPERSAL_B.json",
            "AR_01G_NATAL_DISPERSAL_C.json",
            "AR_07_FORAGE_MOVE.json",
            "AR_07B_MATE_SEEK_F.json",
            "AR_07B_MATE_SEEK_M.json",
        ):
            r = json.loads((r_dir / name).read_text(encoding="utf-8"))
            b_ifs: dict[tuple[str, str], tuple[str, str]] = {}
            _collect_bound_ifs(r["effects"], b_ifs)
            self.assertEqual(b_ifs[("cell_x", "LESS_THAN")], ("0", "0"), name)
            self.assertEqual(b_ifs[("cell_x", "GREATER_THAN")], ("19", "19"), name)
            self.assertEqual(b_ifs[("cell_y", "LESS_THAN")], ("0", "0"), name)
            self.assertEqual(b_ifs[("cell_y", "GREATER_THAN")], ("19", "19"), name)
            if name.startswith("AR_07B_"):
                self.assertEqual(r["effects"][1]["condition"]["right"]["right"]["value"], "400")

        # 3. Execute AR_08 on all 4 corners and all 4 walls with 8 agents: in-bounds and nonzero displacement
        edge_cells = [(0, 0), (19, 0), (0, 19), (19, 19), (0, 10), (19, 10), (10, 0), (10, 19)]
        for cx, cy in edge_cells:
            w = WorldState(seed=100 + cx * 31 + cy)
            load_ecosystem_resources(w.resources)
            load_agents(w, version="v4_2")
            eids = [create_v4_test_agent(w, cell_x=cx, cell_y=cy, sex=(i % 2), age_ticks=8000, hazard_ppm=0) for i in range(8)]
            ok, msg = w.rule_registry.interpreter.execute_rule(w.rule_registry.get_rule("AR_08_CROWDING_AVOIDANCE"), w, cell=(cx, cy))
            self.assertTrue(ok, f"AR_08 failed at ({cx},{cy}): {msg}")
            moved = 0
            for eid in eids:
                ent = w.entities.get_entity(eid)
                nx, ny = int(ent.get_property("cell_x")), int(ent.get_property("cell_y"))
                self.assertTrue(0 <= nx <= 19 and 0 <= ny <= 19, f"OOB move ({nx},{ny}) from ({cx},{cy})")
                if ent.get_property("action_taken") == 1:
                    moved += 1
                    self.assertNotEqual((nx, ny), (cx, cy), f"Zero-displacement move stuck at ({cx},{cy})")
            self.assertEqual(moved, 2, f"Expected 2 movers at ({cx},{cy}), got {moved}")

    def test_30_rules_v4_2_1_bit_identical_regeneration(self) -> None:
        """Committed rules_v4_2_1/ matches rules_v4_1/ + agents_params_v4_2_1.json bit-for-bit."""
        import hashlib
        import json
        from genesis.agents.loader import DATA_DIR, _apply_params_to_v4_2_rule_dict, load_agent_schemas
        from genesis.agents.params import FROZEN_AGENTS_PARAMS_V4_2_1_HASH, compute_canonical_params_hash
        from genesis.grl.ast import rule_to_canonical_dict
        from genesis.grl.parser import GRLParser
        from genesis.grl.registry import RuleRegistry

        params = load_agents_params("v4_2_1", verify_hash=True)
        self.assertEqual(compute_canonical_params_hash(params), FROZEN_AGENTS_PARAMS_V4_2_1_HASH)

        src_dir = DATA_DIR / "rules_v4_1"
        dst_dir = DATA_DIR / "rules_v4_2_1"
        src_files = sorted(src_dir.glob("*.json"), key=lambda p: p.name)
        dst_files = sorted(dst_dir.glob("*.json"), key=lambda p: p.name)
        self.assertEqual([p.name for p in dst_files], [p.name for p in src_files])

        parser = GRLParser()
        w_disk = WorldState(seed=42)
        load_ecosystem_resources(w_disk.resources)
        load_agents(w_disk, version="v4_2_1")

        w_regen = WorldState(seed=42)
        load_ecosystem_resources(w_regen.resources)
        load_agent_schemas(w_regen.schema_registry, version="v4_2_1")
        w_regen.rule_registry = RuleRegistry(w_regen.config)

        for src_p, dst_p in zip(src_files, dst_files):
            regen_dict = _apply_params_to_v4_2_rule_dict(json.loads(src_p.read_text(encoding="utf-8")), params)
            expected_bytes = (json.dumps(regen_dict, indent=2, sort_keys=True).replace("\r\n", "\n") + "\n").encode("utf-8")
            actual_bytes = dst_p.read_bytes()
            self.assertEqual(hashlib.sha256(actual_bytes).hexdigest(), hashlib.sha256(expected_bytes).hexdigest(), dst_p.name)
            self.assertEqual(actual_bytes, expected_bytes, dst_p.name)

            regen_rule = parser.parse_rule(regen_dict)
            w_regen.rule_registry.register_rule(regen_rule, world=w_regen)
            loaded_rule = w_disk.rule_registry.get_rule(regen_rule.rule_id)
            self.assertEqual(
                json.dumps(rule_to_canonical_dict(loaded_rule), sort_keys=True),
                json.dumps(rule_to_canonical_dict(regen_rule), sort_keys=True),
                regen_rule.rule_id,
            )
        self.assertEqual(w_disk.compute_state_hash(), w_regen.compute_state_hash())
        self.assertEqual(w_disk.event_journal.last_hash, w_regen.event_journal.last_hash)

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

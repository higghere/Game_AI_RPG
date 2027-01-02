"""Tests for experimental opt-in derived ruleset v4_2_1_llm_S3D_ARMB_18."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from genesis.agents.loader import DATA_DIR, load_agents
from genesis.agents.params import load_agents_params
from genesis.core.arithmetic import FixedPoint
from genesis.ecosystem import load_ecosystem_resources, load_ecosystem_schemas
from genesis.grl.ast import rule_to_canonical_dict
from genesis.grl.parser import GRLParser
from genesis.persistence.hasher import compute_canonical_hash
from genesis.persistence.snapshot import SnapshotManager
from genesis.proposer.evaluator import compute_full_state_hash
from genesis.substrate.world_state import WorldState
from tests.test_agents_phase3 import create_test_plant
from tests.test_life_history_phase3g import create_v4_test_agent

EXPECTED_RULE_AST_HASH = "3b91582c21233274b6245f49ba2152032c9c6250146359d44b01beed57a2c4b0"
EXPECTED_BASELINE_S106_200T_STATE = "f89822dbf385baa1b8fba59636da2d2834ec7b2a70b66550512ce163da358617"
EXPECTED_BASELINE_S106_200T_JOURNAL = "b6ba9d71bcbb10edbbc9523dd5d4a9e1b4b0ea54ff8b0460233c445d5a84d035"
DERIVED_VERSION = "v4_2_1_llm_S3D_ARMB_18"


def _make_world(version: str, seed: int, add_cross_cell_pair: bool = False):
    params = load_agents_params("v4_2_1", verify_hash=True)
    wc = params["world"]
    gw, gh = int(wc["grid_width"]), int(wc["grid_height"])
    world = WorldState(seed=seed)
    world.audit_level = "SUMMARY"
    load_ecosystem_schemas(world.schema_registry)
    load_ecosystem_resources(world.resources)
    load_agents(world, version=version)

    plants = []
    for cx in range(gw):
        for cy in range(gh):
            eid = create_test_plant(world, cell_x=cx, cell_y=cy, biomass=25.0, energy=50.0)
            plants.append(world.entities.get_entity(eid))

    repro = params["actions"]["reproduction"]
    mat_age = int(repro["maturity_age_ticks"])
    fert_end = int(repro["fertility_window_end_ticks"])
    pat_end = int(repro["paternal_fertility_window_end_ticks"])
    founders = params["founder_schedule"]["founders"]
    target_pairs = len(founders) // 2
    for i, f in enumerate(founders):
        pair_idx = i // 2
        cell_idx = (pair_idx * (gw * gh)) // target_pairs
        cx = cell_idx % gw
        cy = cell_idx // gw
        slot = i // (gw * gh)
        age = int(f["age_ticks"])
        sex = int(f["sex"])
        cd = int(f["initial_reproduction_cooldown"])
        hunger = float(f.get("initial_hunger", (slot * 10 + (i % 7)) % 30))
        thirst = float(f.get("initial_thirst", (slot * 10 + 15 + (i % 5)) % 30))
        drive = float(f.get("initial_reproduction_drive", 0.0))
        ppm = (
            5 if age < 5475
            else 50 if age < 16425
            else 250 if age < 25550
            else 1000 if age < 36500
            else 1000000
        )
        eid = create_v4_test_agent(
            world,
            cell_x=cx,
            cell_y=cy,
            sex=sex,
            age_ticks=age,
            biomass=50.0,
            energy=100.0,
            hunger=hunger,
            thirst=thirst,
            reproduction_drive=drive,
            reproduction_cooldown=cd,
            hazard_ppm=ppm,
            repro_ready=0,
        )
        ent = world.entities.get_entity(eid)
        if sex == 1:
            ent.set_property("repro_ready_male", 1 if mat_age <= age < pat_end else 0)
        else:
            ent.set_property("is_fert_female", 1 if mat_age <= age < fert_end else 0)

    if add_cross_cell_pair:
        p_id = create_v4_test_agent(
            world, cell_x=2, cell_y=2, sex=0, age_ticks=8000,
            biomass=50.0, energy=140.0, hunger=5.0, thirst=5.0, hazard_ppm=50, repro_ready=0,
        )
        c_id = create_v4_test_agent(
            world, cell_x=5, cell_y=5, sex=1, age_ticks=20,
            biomass=30.0, energy=20.0, hunger=5.0, thirst=5.0, hazard_ppm=5, repro_ready=0,
        )
        world.relationships.add_edge(p_id, c_id, "parent_of")
    return world, plants


def _advance_with_replenish(world: WorldState, plants, ticks: int) -> None:
    repl = FixedPoint.from_decimal_string("0.131250")
    cap = FixedPoint.from_int(25)
    for _ in range(ticks):
        world.advance_tick()
        for pl in plants:
            if pl.is_active:
                b = pl.get_property("biomass")
                if isinstance(b, FixedPoint) and b < cap:
                    nb = b + repl
                    pl.set_property("biomass", cap if nb > cap else nb)


class TestDerivedS3DArmB18(unittest.TestCase):
    def test_01_exported_rule_matches_ast_hash_and_baseline_unchanged(self) -> None:
        base_dir = DATA_DIR / "rules_v4_2_1"
        derived_dir = DATA_DIR / f"rules_{DERIVED_VERSION}"
        params_path = DATA_DIR / f"agents_params_{DERIVED_VERSION}.json"

        self.assertTrue(derived_dir.is_dir())
        self.assertTrue(params_path.is_file())
        self.assertTrue((derived_dir / "ORIGIN.md").is_file())

        rule_path = derived_dir / "LLM_NEWBORN_NUTRITION_TRANSFER.json"
        parsed = GRLParser().parse_rule(json.loads(rule_path.read_text(encoding="utf-8")))
        self.assertEqual(compute_canonical_hash(rule_to_canonical_dict(parsed)), EXPECTED_RULE_AST_HASH)

        # Every baseline rule file must be byte-identical in the derived ruleset.
        base_files = sorted(base_dir.glob("*.json"), key=lambda p: p.name)
        for bf in base_files:
            df = derived_dir / bf.name
            self.assertTrue(df.is_file(), f"Missing baseline rule {bf.name} in derived ruleset")
            self.assertEqual(bf.read_bytes(), df.read_bytes(), f"Baseline rule {bf.name} was modified")

        derived_files = sorted(derived_dir.glob("*.json"), key=lambda p: p.name)
        self.assertEqual(len(derived_files), len(base_files) + 1)

        meta = json.loads(params_path.read_text(encoding="utf-8"))
        self.assertEqual(meta["status"], "experimental")
        self.assertTrue(meta["opt_in"])
        self.assertFalse(meta["default_ruleset"])
        origin = meta["origin"]
        self.assertEqual(origin["proposal_id"], "S3D_ARMB_18")
        self.assertEqual(origin["arm"], "B")
        self.assertEqual(origin["rule_ast_sha256"], EXPECTED_RULE_AST_HASH)
        self.assertEqual(origin["alpha_result_note"], "docs/proposer-alpha-result-note.md")
        for key in ("model", "trial", "seeds", "code_commit_trial", "code_commit_sealed_check", "proposer_params_sha256", "baseline_params_sha256"):
            self.assertIn(key, origin)
        self.assertTrue(any("Age-band starvation trade-off" in s for s in meta["known_limitations"]))

    def test_02_baseline_v4_2_1_state_hash_unchanged(self) -> None:
        world, plants = _make_world("v4_2_1", seed=106, add_cross_cell_pair=False)
        _advance_with_replenish(world, plants, 200)
        self.assertEqual(compute_full_state_hash(world), EXPECTED_BASELINE_S106_200T_STATE)
        self.assertEqual(world.event_journal.last_hash, EXPECTED_BASELINE_S106_200T_JOURNAL)

    def test_03_derived_ruleset_deterministic_and_save_reload(self) -> None:
        # Non-sealed seed 106 with a cross-cell parent_of pair so the derived rule fires.
        wb, pb = _make_world("v4_2_1", seed=106, add_cross_cell_pair=True)
        _advance_with_replenish(wb, pb, 200)
        base_hash = compute_full_state_hash(wb)

        wd1, pd1 = _make_world(DERIVED_VERSION, seed=106, add_cross_cell_pair=True)
        _advance_with_replenish(wd1, pd1, 200)
        h1_s = compute_full_state_hash(wd1)
        h1_j = wd1.event_journal.last_hash
        self.assertNotEqual(h1_s, base_hash, "Derived rule should alter simulation state when eligible pair exists")

        wd2, pd2 = _make_world(DERIVED_VERSION, seed=106, add_cross_cell_pair=True)
        _advance_with_replenish(wd2, pd2, 200)
        self.assertEqual(compute_full_state_hash(wd2), h1_s)
        self.assertEqual(wd2.event_journal.last_hash, h1_j)

        with tempfile.TemporaryDirectory() as td:
            mgr = SnapshotManager(td)
            wd3, pd3 = _make_world(DERIVED_VERSION, seed=106, add_cross_cell_pair=True)
            _advance_with_replenish(wd3, pd3, 100)
            snap_path, _ = mgr.save_snapshot(wd3, "mid.json")
            wd3r = mgr.load_snapshot(snap_path, config=wd3.config, journal_dir=wd3.event_journal.journal_dir)
            pd3r = [e for e in wd3r.entities.all_entities() if e.entity_type == "autotroph"]
            _advance_with_replenish(wd3r, pd3r, 100)
            self.assertEqual(compute_full_state_hash(wd3r), h1_s)
            self.assertEqual(wd3r.event_journal.last_hash, h1_j)


if __name__ == "__main__":
    unittest.main()

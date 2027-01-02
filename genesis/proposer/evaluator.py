"""GENESIS Phase 4 Deterministic Evaluator (Gates G5-G10, Caching & Records).

Implements:
  G5_EXISTING_TESTS_GREEN             - Fast 200-test regression suite with candidate loaded
  G6_NON_VACUITY_FIXTURE              - Rule fires and creates non-zero valid delta + backed transfer
  G7_MASS_CONSERVATION_EXACT          - 500-tick closed-system mass drift == 0.000000
  G8_DETERMINISM_AND_SAVE_RELOAD      - 500-tick repeat + tick-250 save/reload bit-identical hashes
  G9_SCREENING_30Y_3SEEDS             - Paired Y31-60 screening on seeds 111-113 from Y30 snapshots
  G10_PAIRED_CONFIRMATION_30Y_8SEEDS  - Paired Y31-60 confirmation on seeds 114-121 (p<=0.01, >=40%)

Also provides:
  - Exact integer-arithmetic paired sign-flip permutation test (derive_analysis_stream fallback)
  - Runtime backed-transfer and displacement (<= 2 cells/tick) auditing wrapper
  - Year-30 snapshot caching and control-run caching
  - Immutable proposal record writer and derived ruleset/params exporter

Zero external dependencies (stdlib only).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from genesis.agents.loader import DATA_DIR as AGENTS_DATA_DIR, load_agents
from genesis.agents.params import compute_canonical_params_hash, load_agents_params
from genesis.analysis.stream import derive_analysis_stream
from genesis.core.arithmetic import FixedPoint
from genesis.ecosystem import load_ecosystem_resources, load_ecosystem_schemas
from genesis.grl.ast import RuleDefinition, rule_to_canonical_dict
from genesis.grl.interpreter import GRLInterpreter
from genesis.grl.parser import GRLParser
from genesis.persistence.hasher import compute_canonical_hash
from genesis.persistence.snapshot import SnapshotManager
from genesis.proposer.policy import GateResult
from genesis.substrate.entities import Entity
from genesis.substrate.relationships import RelationshipEdge
from genesis.substrate.world_state import WorldState


@dataclass
class BackedTransferAudit:
    invocations_executed: int = 0
    unbacked_energy_raw: int = 0
    unbacked_hunger_raw: int = 0
    unbacked_thirst_raw: int = 0
    max_displacement: int = 0
    mass_drift_raw: int = 0


def compute_simulation_state_hash(world: WorldState) -> str:
    """Hash core simulation world state (excluding rules, event_journal, sequence_id, rng)."""
    d = world.to_canonical_dict()
    sim_only = {
        "clock": d.get("clock"),
        "entities": d.get("entities"),
        "relationships": d.get("relationships"),
        "resources": d.get("resources"),
        "spatial_index": d.get("spatial_index"),
    }
    return compute_canonical_hash(sim_only)


def compute_full_state_hash(world: WorldState) -> str:
    return compute_canonical_hash(world.to_canonical_dict())


def compute_closed_mass_raw(world: WorldState) -> int:
    """Compute closed-system dry mass in FixedPoint raw units (10^6 scale)."""
    total = 0
    for ent in world.entities.all_entities():
        if not ent.is_active:
            continue
        b = ent.get_property("biomass")
        if isinstance(b, FixedPoint):
            total += b.raw_value
        elif isinstance(b, int):
            total += b * 1_000_000
    for pool_name in ("detritus", "soil_minerals", "soil_water"):
        pool = world.resources.get_pool(pool_name)
        if pool is not None:
            total += pool.balance.raw_value
    return total


def _snapshot_cell_state(world: WorldState, cell: Optional[Tuple[int, int]]) -> Dict[str, Any]:
    if cell is not None:
        base_eids = list(world.spatial_index.get_entities_in_cell(cell[0], cell[1]))
        eid_set: Set[int] = set(base_eids)
        # Include 1-hop relationship neighbors (incoming/outgoing) so backed cross-cell
        # transfers via relationship-based FIND_ENTITY/FOR_EACH/AGGREGATE audit both sides.
        for eid in base_eids:
            for edge in world.relationships.get_incoming(eid):
                eid_set.add(edge.source_id)
            for edge in world.relationships.get_outgoing(eid):
                eid_set.add(edge.target_id)
        eids = sorted(eid_set)
    else:
        eids = [e.id for e in world.entities.all_entities() if e.is_active]
    agents: Dict[int, Tuple[int, int, int, int, int, int]] = {}
    plants: Dict[int, int] = {}
    for eid in eids:
        ent = world.entities.get_entity(eid)
        if ent is None or not ent.is_active:
            continue
        if ent.entity_type == "agent":
            e = ent.get_property("energy")
            h = ent.get_property("hunger")
            t = ent.get_property("thirst")
            b = ent.get_property("biomass")
            x = int(ent.get_property("cell_x") or 0)
            y = int(ent.get_property("cell_y") or 0)
            agents[eid] = (
                e.raw_value if isinstance(e, FixedPoint) else int(e or 0) * 1_000_000,
                h.raw_value if isinstance(h, FixedPoint) else int(h or 0) * 1_000_000,
                t.raw_value if isinstance(t, FixedPoint) else int(t or 0) * 1_000_000,
                b.raw_value if isinstance(b, FixedPoint) else int(b or 0) * 1_000_000,
                x,
                y,
            )
        elif ent.entity_type == "autotroph":
            b = ent.get_property("biomass")
            plants[eid] = b.raw_value if isinstance(b, FixedPoint) else int(b or 0) * 1_000_000
    det = world.resources.get_pool("detritus")
    wat = world.resources.get_pool("soil_water")
    minr = world.resources.get_pool("soil_minerals")
    return {
        "agents": agents,
        "plants": plants,
        "detritus": det.balance.raw_value if det else 0,
        "soil_water": wat.balance.raw_value if wat else 0,
        "soil_minerals": minr.balance.raw_value if minr else 0,
    }


def install_llm_audit_wrapper(world: WorldState, audit: BackedTransferAudit, rule_prefix: str = "LLM_") -> None:
    """Wrap world.rule_registry.interpreter.execute_rule in-process to audit LLM_* invocations."""
    interp = world.rule_registry.interpreter
    orig_exec = interp.execute_rule

    def wrapped_execute_rule(
        rule: RuleDefinition,
        w: WorldState,
        cell: Optional[Tuple[int, int]] = None,
        defer_spatial_sync: bool = False,
        invocation_index: Optional[int] = None,
    ) -> Tuple[bool, str]:
        if not rule.rule_id.startswith(rule_prefix):
            return orig_exec(rule, w, cell=cell, defer_spatial_sync=defer_spatial_sync, invocation_index=invocation_index)

        before = _snapshot_cell_state(w, cell)
        ok, msg = orig_exec(rule, w, cell=cell, defer_spatial_sync=defer_spatial_sync, invocation_index=invocation_index)
        if not ok:
            return ok, msg

        after = _snapshot_cell_state(w, cell)
        audit.invocations_executed += 1

        # Food consumed from autotrophs (raw biomass units)
        food_consumed = 0
        for pid, b_bef in before["plants"].items():
            b_aft = after["plants"].get(pid, b_bef)
            if b_aft < b_bef:
                food_consumed += (b_bef - b_aft)

        # Soil water consumed
        water_consumed = max(0, before["soil_water"] - after["soil_water"])

        # Net changes across agents in cell
        d_energy = 0
        d_hunger_relief = 0
        d_thirst_relief = 0
        d_biomass = 0
        for eid, (e0, h0, t0, b0, x0, y0) in before["agents"].items():
            if eid not in after["agents"]:
                continue
            e1, h1, t1, b1, x1, y1 = after["agents"][eid]
            d_energy += (e1 - e0)
            d_hunger_relief += (h0 - h1)
            d_thirst_relief += (t0 - t1)
            d_biomass += (b1 - b0)
            disp = max(abs(x1 - x0), abs(y1 - y0))
            if disp > audit.max_displacement:
                audit.max_displacement = disp

        # Exact exchange-rate inequalities:
        #   dE_net <= 4 * dB_food
        #   dH_relief <= 4 * dB_food
        #   dT_relief <= 25 * dW_water
        if d_energy > 4 * food_consumed:
            audit.unbacked_energy_raw += (d_energy - 4 * food_consumed)
        if d_hunger_relief > 4 * food_consumed:
            audit.unbacked_hunger_raw += (d_hunger_relief - 4 * food_consumed)
        if d_thirst_relief > 25 * water_consumed:
            audit.unbacked_thirst_raw += (d_thirst_relief - 25 * water_consumed)

        # Check closed mass change across cell entities + resource pools
        d_plants = sum(after["plants"].get(pid, b0) - b0 for pid, b0 in before["plants"].items())
        d_pools = (
            (after["detritus"] - before["detritus"])
            + (after["soil_water"] - before["soil_water"])
            + (after["soil_minerals"] - before["soil_minerals"])
        )
        drift = d_biomass + d_plants + d_pools
        if drift != 0:
            audit.mass_drift_raw += abs(drift)
        return ok, msg

    interp.execute_rule = wrapped_execute_rule  # type: ignore[method-assign]


def exact_paired_permutation_p(
    control_rates_raw: List[int],
    rule_rates_raw: List[int],
    analysis_seed: int = 20270102,
    domain_label: str = "proposer_paired_permutation_v2",
    exact_max_pairs: int = 12,
    mc_perms: int = 10000,
) -> Dict[str, Any]:
    """One-sided paired sign-flip permutation test in pure integer arithmetic.

    Tests H1: rule_rate < control_rate (positive diff d_i = ctrl_i - rule_i).
    Returns exact numerator/denominator and decimal string (no float in test decision).
    """
    if len(control_rates_raw) != len(rule_rates_raw) or len(control_rates_raw) == 0:
        raise ValueError("control_rates_raw and rule_rates_raw must be equal non-empty lists")

    diffs = [int(c) - int(r) for c, r in zip(control_rates_raw, rule_rates_raw)]
    n = len(diffs)
    observed = sum(diffs)

    if n <= exact_max_pairs:
        total = 1 << n
        ge_count = 0
        for mask in range(total):
            s = 0
            for i in range(n):
                s += diffs[i] if (mask & (1 << i)) else -diffs[i]
            if s >= observed:
                ge_count += 1
        method = "exact_exhaustive"
    else:
        rng = derive_analysis_stream(analysis_seed, domain_label, 0, f"n={n}")
        total = mc_perms + 1
        ge_count = 1  # Include observed permutation
        for _ in range(mc_perms):
            s = 0
            for d in diffs:
                s += d if rng.next_int_range(0, 1) == 1 else -d
            if s >= observed:
                ge_count += 1
        method = "analysis_stream_mc"

    p_fp = FixedPoint.from_raw((ge_count * 1_000_000) // total)
    return {
        "method": method,
        "n_pairs": n,
        "diffs_raw": diffs,
        "observed_sum_diff_raw": observed,
        "p_numerator": ge_count,
        "p_denominator": total,
        "p_value_str": f"{ge_count / total:.8f}",
        "p_value_floor_fp": p_fp.to_decimal_string(),
        "pass_alpha_0_01": (ge_count * 100 <= total),
        "pass_alpha_0_05": (ge_count * 20 <= total),
    }


def _build_non_vacuity_world() -> Tuple[WorldState, Entity, Entity, Entity]:
    """Minimal v4_2_1 fixture with a hungry <1y newborn, co-located parent (parent_of), and plant."""
    from genesis.agents.loader import load_agent_schemas
    from genesis.grl.registry import RuleRegistry
    from tests.test_agents_phase3 import create_test_plant
    from tests.test_life_history_phase3g import create_v4_test_agent

    world = WorldState(seed=88801)
    world.audit_level = "TRACE"
    load_ecosystem_schemas(world.schema_registry)
    load_ecosystem_resources(world.resources)
    load_agent_schemas(world.schema_registry, version="v4_2_1")
    if world.rule_registry is None:
        world.rule_registry = RuleRegistry(world.config)

    plant_id = create_test_plant(world, cell_x=5, cell_y=5, biomass=20.0, energy=50.0)
    parent_id = create_v4_test_agent(
        world, cell_x=5, cell_y=5, sex=0, age_ticks=8000,
        biomass=60.0, energy=180.0, hunger=5.0, thirst=5.0, hazard_ppm=50,
    )
    # Second co-located adult so adult-to-adult swap rules can match realistically
    create_v4_test_agent(
        world, cell_x=5, cell_y=5, sex=1, age_ticks=8200,
        biomass=55.0, energy=130.0, hunger=20.0, thirst=10.0, hazard_ppm=50,
    )
    child_id = create_v4_test_agent(
        world, cell_x=5, cell_y=5, sex=1, age_ticks=60,
        biomass=30.0, energy=20.0, hunger=80.0, thirst=20.0, hazard_ppm=5,
    )
    world.relationships.add_edge(parent_id, child_id, "parent_of", FixedPoint.from_int(1))
    return (
        world,
        world.entities.get_entity(parent_id),
        world.entities.get_entity(child_id),
        world.entities.get_entity(plant_id),
    )


def gate_g5_existing_tests(
    rule: RuleDefinition,
    proposer_params: Dict[str, Any],
    skip_subprocess: bool = False,
) -> GateResult:
    """G5: Verify existing fast regression suite passes with candidate rule registered in a derived temp dir."""
    if skip_subprocess:
        # Fast in-process smoke check: candidate parses & registers cleanly alongside full v4_2_1 ruleset
        world = WorldState(seed=77701)
        load_ecosystem_schemas(world.schema_registry)
        load_ecosystem_resources(world.resources)
        load_agents(world, version="v4_2_1")
        try:
            world.rule_registry.register_rule(copy.deepcopy(rule), world=world)
        except Exception as exc:
            return GateResult("G5_EXISTING_TESTS_GREEN", False, "REGRESSION_TEST_FAILED", {"error": str(exc)})
        return GateResult("G5_EXISTING_TESTS_GREEN", True, "OK", {"mode": "in_process_registration_check"})

    # Full subprocess test run verifying fast tests stay green with the candidate rule injected
    with tempfile.TemporaryDirectory() as td:
        rule_path = Path(td) / f"{rule.rule_id}.json"
        rule_path.write_text(json.dumps(rule_to_canonical_dict(rule), indent=2, sort_keys=True), encoding="utf-8")
        runner = (
            "import json, os, sys, unittest; "
            "from pathlib import Path; "
            "import genesis.agents.loader as ld; "
            "from genesis.grl.parser import GRLParser; "
            "_orig = ld.load_agent_rules; "
            "_cand = json.loads(Path(os.environ['GENESIS_LLM_RULE_FILE']).read_text(encoding='utf-8')); "
            "def _wrapped(rr, w, mutation_rate_per_thousand=10, version='v4_1'): "
            "  _orig(rr, w, mutation_rate_per_thousand=mutation_rate_per_thousand, version=version); "
            "  if version in ('v4_2_1', 'v4.2.1'): "
            "    rr.register_rule(GRLParser().parse_rule(_cand), world=w); "
            "ld.load_agent_rules = _wrapped; "
            "suite = unittest.defaultTestLoader.discover('tests', pattern='test_*.py'); "
            "res = unittest.TextTestRunner(verbosity=0).run(suite); "
            "print(f'TESTS_RUN={res.testsRun} FAIL={len(res.failures)} ERR={len(res.errors)}'); "
            "sys.exit(0 if res.wasSuccessful() else 1)"
        )
        env = dict(os.environ)
        env["SKIP_SLOW_TESTS"] = "1"
        env["GENESIS_LLM_RULE_FILE"] = str(rule_path)
        proc = subprocess.run([sys.executable, "-c", runner], env=env, capture_output=True, text=True, timeout=600)
        tail = (proc.stdout + "\n" + proc.stderr).strip().splitlines()[-5:]
        if proc.returncode != 0:
            return GateResult("G5_EXISTING_TESTS_GREEN", False, "REGRESSION_TEST_FAILED", {"returncode": proc.returncode, "tail": tail})
        return GateResult("G5_EXISTING_TESTS_GREEN", True, "OK", {"mode": "full_fast_suite", "tail": tail})


def gate_g6_non_vacuity(rule: RuleDefinition, proposer_params: Dict[str, Any]) -> GateResult:
    """G6: Execute on minimal hungry-newborn fixture; assert non-zero delta and backed transfer."""
    world, parent, child, plant = _build_non_vacuity_world()
    before_hash = compute_simulation_state_hash(world)
    audit = BackedTransferAudit()
    install_llm_audit_wrapper(world, audit, rule_prefix=proposer_params["policy"]["rule_id_prefix"])

    cell = (5, 5) if rule.spatial_partitioned else None
    try:
        ok, msg = world.rule_registry.interpreter.execute_rule(copy.deepcopy(rule), world, cell=cell)
    except Exception as exc:
        return GateResult("G6_NON_VACUITY_FIXTURE", False, "FIXTURE_EXECUTION_FAILED", {"error": f"{type(exc).__name__}: {exc}"[:300]})
    if not ok:
        return GateResult("G6_NON_VACUITY_FIXTURE", False, "FIXTURE_EXECUTION_FAILED", {"error": msg})

    after_hash = compute_simulation_state_hash(world)
    if audit.unbacked_energy_raw > 0:
        return GateResult("G6_NON_VACUITY_FIXTURE", False, "UNBACKED_ENERGY_INJECTION", {"unbacked_energy": audit.unbacked_energy_raw / 1_000_000})
    if audit.unbacked_hunger_raw > 0:
        return GateResult("G6_NON_VACUITY_FIXTURE", False, "UNBACKED_HUNGER_ERASURE", {"unbacked_hunger": audit.unbacked_hunger_raw / 1_000_000})
    if audit.unbacked_thirst_raw > 0:
        return GateResult("G6_NON_VACUITY_FIXTURE", False, "UNBACKED_THIRST_ERASURE", {"unbacked_thirst": audit.unbacked_thirst_raw / 1_000_000})
    max_disp = int(proposer_params["policy"]["max_displacement_per_tick"])
    if audit.max_displacement > max_disp:
        return GateResult("G6_NON_VACUITY_FIXTURE", False, "CELL_TELEPORT_EXCEEDED", {"max_displacement": audit.max_displacement, "cap": max_disp})
    if audit.mass_drift_raw != 0:
        return GateResult("G6_NON_VACUITY_FIXTURE", False, "MASS_DRIFT_NONZERO", {"drift_raw": audit.mass_drift_raw})

    if "Preconditions not satisfied" in msg:
        return GateResult("G6_NON_VACUITY_FIXTURE", False, "RULE_NEVER_MATCHED", {"message": msg})
    if after_hash == before_hash:
        return GateResult("G6_NON_VACUITY_FIXTURE", False, "VACUOUS_NO_EFFECT", {"before_hash": before_hash[:16]})

    return GateResult(
        "G6_NON_VACUITY_FIXTURE",
        True,
        "OK",
        {"before_hash": before_hash[:16], "after_hash": after_hash[:16], "audit": audit.__dict__},
    )


def _build_closed_world_for_g7_g8(seed: int, candidate_rule: Optional[RuleDefinition], rule_prefix: str = "LLM_") -> Tuple[WorldState, BackedTransferAudit]:
    """Build a small closed v4_2_1 world (zero external plant replenishment) for G7/G8."""
    from tests.test_agents_phase3 import create_test_plant
    from tests.test_life_history_phase3g import create_v4_test_agent

    world = WorldState(seed=seed)
    world.audit_level = "SUMMARY"
    load_ecosystem_schemas(world.schema_registry)
    load_ecosystem_resources(world.resources)
    load_agents(world, version="v4_2_1")
    audit = BackedTransferAudit()
    if candidate_rule is not None:
        world.rule_registry.register_rule(copy.deepcopy(candidate_rule), world=world)
        install_llm_audit_wrapper(world, audit, rule_prefix=rule_prefix)

    # 3x3 patch with 9 plants and 4 co-located adult-newborn pairs
    for cx in range(3):
        for cy in range(3):
            create_test_plant(world, cell_x=cx, cell_y=cy, biomass=25.0, energy=50.0)
    for i in range(4):
        cx, cy = i % 3, (i // 3) % 3
        parent_id = create_v4_test_agent(
            world, cell_x=cx, cell_y=cy, sex=0, age_ticks=7000,
            biomass=60.0, energy=170.0, hunger=10.0, thirst=10.0, hazard_ppm=50,
        )
        child_id = create_v4_test_agent(
            world, cell_x=cx, cell_y=cy, sex=1, age_ticks=50,
            biomass=30.0, energy=30.0, hunger=70.0, thirst=10.0, hazard_ppm=5,
        )
        world.relationships.add_edge(parent_id, child_id, "parent_of", FixedPoint.from_int(1))
    return world, audit


def gate_g7_mass_conservation(rule: RuleDefinition, proposer_params: Dict[str, Any], ticks: int = 500) -> GateResult:
    """G7: Run 500 ticks in closed world (no external replenishment); assert |M(t)-M(0)| == 0."""
    world, audit = _build_closed_world_for_g7_g8(seed=70001, candidate_rule=rule, rule_prefix=proposer_params["policy"]["rule_id_prefix"])
    m0 = compute_closed_mass_raw(world)
    for t in range(1, ticks + 1):
        try:
            world.advance_tick()
        except Exception as exc:
            return GateResult("G7_MASS_CONSERVATION_EXACT", False, "FIXTURE_EXECUTION_FAILED", {"tick": t, "error": f"{type(exc).__name__}: {exc}"[:300]})
        if audit.mass_drift_raw != 0:
            return GateResult("G7_MASS_CONSERVATION_EXACT", False, "MASS_DRIFT_NONZERO", {"tick": t, "llm_drift_raw": audit.mass_drift_raw})
        mt = compute_closed_mass_raw(world)
        if mt != m0:
            # Distinguish baseline drift vs LLM rule drift
            if audit.mass_drift_raw != 0:
                return GateResult("G7_MASS_CONSERVATION_EXACT", False, "MASS_DRIFT_NONZERO", {"tick": t, "drift_raw": mt - m0})
            return GateResult("G7_MASS_CONSERVATION_EXACT", False, "MASS_DRIFT_NONZERO", {"tick": t, "drift_raw": mt - m0, "note": "total_closed_mass"})
    return GateResult("G7_MASS_CONSERVATION_EXACT", True, "OK", {"ticks": ticks, "m0_raw": m0, "llm_invocations": audit.invocations_executed})


def gate_g8_determinism(rule: RuleDefinition, proposer_params: Dict[str, Any], ticks: int = 500) -> GateResult:
    """G8: Same seed twice + save/reload at tick 250 must yield bit-identical state & journal hashes."""
    prefix = proposer_params["policy"]["rule_id_prefix"]
    try:
        w1, _ = _build_closed_world_for_g7_g8(seed=80001, candidate_rule=rule, rule_prefix=prefix)
        for _ in range(ticks):
            w1.advance_tick()
        h1_s = compute_full_state_hash(w1)
        h1_j = w1.event_journal.last_hash

        w2, _ = _build_closed_world_for_g7_g8(seed=80001, candidate_rule=rule, rule_prefix=prefix)
        for _ in range(ticks):
            w2.advance_tick()
        h2_s = compute_full_state_hash(w2)
        h2_j = w2.event_journal.last_hash
    except Exception as exc:
        return GateResult("G8_DETERMINISM_AND_SAVE_RELOAD", False, "FIXTURE_EXECUTION_FAILED", {"error": f"{type(exc).__name__}: {exc}"[:300]})

    if h1_s != h2_s:
        return GateResult("G8_DETERMINISM_AND_SAVE_RELOAD", False, "NONDETERMINISTIC_STATE_HASH", {"h1": h1_s[:16], "h2": h2_s[:16]})
    if h1_j != h2_j:
        return GateResult("G8_DETERMINISM_AND_SAVE_RELOAD", False, "NONDETERMINISTIC_JOURNAL_HASH", {"h1": h1_j[:16], "h2": h2_j[:16]})

    with tempfile.TemporaryDirectory() as td:
        mgr = SnapshotManager(td)
        w3, _ = _build_closed_world_for_g7_g8(seed=80001, candidate_rule=rule, rule_prefix=prefix)
        for _ in range(ticks // 2):
            w3.advance_tick()
        snap_path, _ = mgr.save_snapshot(w3, "mid.json")
        w3r = mgr.load_snapshot(snap_path, config=w3.config, journal_dir=w3.event_journal.journal_dir)
        for _ in range(ticks - ticks // 2):
            w3r.advance_tick()
        h3_s = compute_full_state_hash(w3r)
        h3_j = w3r.event_journal.last_hash

    if h3_s != h1_s or h3_j != h1_j:
        return GateResult(
            "G8_DETERMINISM_AND_SAVE_RELOAD",
            False,
            "SAVE_RELOAD_MISMATCH",
            {"h1_s": h1_s[:16], "h3_s": h3_s[:16], "h1_j": h1_j[:16], "h3_j": h3_j[:16]},
        )
    return GateResult("G8_DETERMINISM_AND_SAVE_RELOAD", True, "OK", {"state_hash": h1_s, "journal_hash": h1_j})


def _seed_v4_2_1_world(seed: int) -> Tuple[WorldState, List[Entity]]:
    """Initialize a fresh v4_2_1 20x20 world matching calibrate_v4_life_history.py exactly."""
    from tests.test_agents_phase3 import create_test_plant
    from tests.test_life_history_phase3g import create_v4_test_agent

    params = load_agents_params("v4_2_1", verify_hash=True)
    world_cfg = params["world"]
    grid_w, grid_h = int(world_cfg["grid_width"]), int(world_cfg["grid_height"])
    repro = params["actions"]["reproduction"]
    mat_age = int(repro["maturity_age_ticks"])
    fert_end = int(repro["fertility_window_end_ticks"])
    pat_fert_end = int(repro["paternal_fertility_window_end_ticks"])

    world = WorldState(seed=seed)
    world.audit_level = "SUMMARY"
    load_ecosystem_schemas(world.schema_registry)
    load_ecosystem_resources(world.resources)
    load_agents(world, version="v4_2_1")

    plants: List[Entity] = []
    for cx in range(grid_w):
        for cy in range(grid_h):
            eid = create_test_plant(world, cell_x=cx, cell_y=cy, biomass=25.0, energy=50.0)
            plants.append(world.entities.get_entity(eid))

    selected_founders = params["founder_schedule"]["founders"]
    target_pairs = len(selected_founders) // 2
    for i, founder in enumerate(selected_founders):
        pair_idx = i // 2
        cell_idx = (pair_idx * (grid_w * grid_h)) // target_pairs
        cx = cell_idx % grid_w
        cy = cell_idx // grid_w
        slot = i // (grid_w * grid_h)
        age = int(founder["age_ticks"])
        sex = int(founder["sex"])
        cd = int(founder["initial_reproduction_cooldown"])
        init_h = float(founder.get("initial_hunger", (slot * 10 + (i % 7)) % 30))
        init_t = float(founder.get("initial_thirst", (slot * 10 + 15 + (i % 5)) % 30))
        init_drive = float(founder.get("initial_reproduction_drive", 0.0))
        if age < 5475:
            ppm = 5
        elif age < 16425:
            ppm = 50
        elif age < 25550:
            ppm = 250
        elif age < 36500:
            ppm = 1000
        else:
            ppm = 1000000

        eid = create_v4_test_agent(
            world,
            cell_x=cx,
            cell_y=cy,
            sex=sex,
            age_ticks=age,
            biomass=50.0,
            energy=100.0,
            hunger=init_h,
            thirst=init_t,
            reproduction_drive=init_drive,
            reproduction_cooldown=cd,
            hazard_ppm=ppm,
            repro_ready=0,
        )
        ent = world.entities.get_entity(eid)
        if sex == 1:
            ent.set_property("repro_ready_male", 1 if mat_age <= age < pat_fert_end else 0)
        else:
            ent.set_property("is_fert_female", 1 if mat_age <= age < fert_end else 0)
    return world, plants


def ensure_year30_snapshot(
    seed: int,
    proposer_params: Dict[str, Any],
) -> Path:
    """Create (once) or return the cached Year-30 unmodified v4_2_1 snapshot for seed."""
    snap_dir = Path(proposer_params["evaluation"]["snapshot_cache_dir"])
    snap_dir.mkdir(parents=True, exist_ok=True)
    snap_name = f"v4_2_1_y30_seed_{seed}.json"
    snap_path = snap_dir / snap_name
    if snap_path.is_file():
        return snap_path

    branch_tick = int(proposer_params["evaluation"]["branch_from_tick"])
    repl_fp = FixedPoint.from_decimal_string(str(proposer_params["base_world"]["plant_replenishment_per_tick"]))
    cap_fp = FixedPoint.from_int(25)

    world, plants = _seed_v4_2_1_world(seed)
    t0 = time.time()
    for tick in range(1, branch_tick + 1):
        for p in plants:
            if p.is_active:
                bm = p.get_property("biomass")
                if bm < cap_fp:
                    nbm = bm + repl_fp
                    p.set_property("biomass", cap_fp if nbm > cap_fp else nbm)
        world.advance_tick()
    mgr = SnapshotManager(str(snap_dir))
    saved_path, file_hash = mgr.save_snapshot(world, snap_name)
    meta = {
        "seed": seed,
        "branch_tick": branch_tick,
        "snapshot_sha256": file_hash,
        "baseline_params_sha256": proposer_params["base_world"]["baseline_params_sha256"],
        "elapsed_seconds": round(time.time() - t0, 1),
    }
    (snap_dir / f"v4_2_1_y30_seed_{seed}.info.json").write_text(
        json.dumps(meta, indent=2, sort_keys=True), encoding="utf-8"
    )
    return Path(saved_path)


def run_window_from_snapshot(
    seed: int,
    proposer_params: Dict[str, Any],
    candidate_rule: Optional[RuleDefinition] = None,
    years: Optional[int] = None,
) -> Dict[str, Any]:
    """Branch from cached Year-30 snapshot and simulate eval_years (default 30y = Y31-60)."""
    eval_years = int(years if years is not None else proposer_params["evaluation"]["eval_years"])
    ticks_to_run = eval_years * 365
    snap_path = ensure_year30_snapshot(seed, proposer_params)
    repl_fp = FixedPoint.from_decimal_string(str(proposer_params["base_world"]["plant_replenishment_per_tick"]))
    cap_fp = FixedPoint.from_int(25)
    world_extent = proposer_params["base_world"]["world_extent"]
    min_x, min_y, max_x, max_y = (int(v) for v in world_extent)

    with tempfile.TemporaryDirectory() as jdir:
        mgr = SnapshotManager(str(snap_path.parent))
        world = mgr.load_snapshot(str(snap_path), journal_dir=jdir)
        audit = BackedTransferAudit()
        if candidate_rule is not None:
            world.rule_registry.register_rule(copy.deepcopy(candidate_rule), world=world)
            install_llm_audit_wrapper(world, audit, rule_prefix=proposer_params["policy"]["rule_id_prefix"])

        plants = [e for e in world.entities.all_entities() if e.is_active and e.entity_type == "autotroph"]
        living_agents: Dict[int, Dict[str, int]] = {}
        for e in world.entities.all_entities():
            if e.is_active and e.entity_type == "agent" and e.get_property("is_alive") == 1:
                living_agents[e.id] = {
                    "age": int(e.get_property("age_ticks") or 0),
                    "birth_tick": int(e.get_property("birth_tick") or 0),
                }

        births = 0
        newborn_starvation = 0
        adult_starvation_15plus = 0
        all_starvation = 0
        dehydration_deaths = 0
        other_deaths = 0
        senescence_deaths = 0
        death_ages_ticks: List[int] = []
        peak_cell_density = 0
        peak_touches = 0
        oob_ticks = 0
        skipped_ticks = 0
        quota_failures = 0
        runtime_errors = 0
        max_energy_raw = 0
        pop_samples: List[int] = []
        t0 = time.time()

        for step in range(1, ticks_to_run + 1):
            for p in plants:
                if p.is_active:
                    bm = p.get_property("biomass")
                    if bm < cap_fp:
                        nbm = bm + repl_fp
                        p.set_property("biomass", cap_fp if nbm > cap_fp else nbm)

            prev_ages: Dict[int, int] = {}
            pre_tick_stats: Dict[int, Tuple[int, int, int, int]] = {}
            for eid in living_agents:
                ent = world.entities.get_entity(eid)
                if ent and ent.is_active and ent.get_property("is_alive") == 1:
                    prev_ages[eid] = int(ent.get_property("age_ticks") or 0)
                    hp = ent.get_property("hunger")
                    tp = ent.get_property("thirst")
                    ep = ent.get_property("energy")
                    mp = ent.get_property("metabolic_rate")
                    pre_tick_stats[eid] = (
                        hp.raw_value if isinstance(hp, FixedPoint) else int(hp or 0) * 1_000_000,
                        tp.raw_value if isinstance(tp, FixedPoint) else int(tp or 0) * 1_000_000,
                        ep.raw_value if isinstance(ep, FixedPoint) else int(ep or 0) * 1_000_000,
                        mp.raw_value if isinstance(mp, FixedPoint) else 1_000_000,
                    )

            prev_seg_count = len(world.event_journal._committed_segments)
            prev_rec_count = len(world.event_journal._records)
            try:
                world.advance_tick()
            except Exception as exc:
                runtime_errors += 1
                break
            tick = world.clock.current_tick

            # Check journal for rule_execution_failed / internal_runtime_error and death rule priority
            if len(world.event_journal._committed_segments) > prev_seg_count:
                last_seg = world.event_journal._committed_segments[-1]
                new_events = [
                    r for r in world.event_journal.read_segment_records(last_seg)
                    if r.tick == tick
                ] + list(world.event_journal._records)
            else:
                new_events = world.event_journal._records[prev_rec_count:]
            destroy_rule_priority: Dict[int, int] = {}
            for ev in new_events:
                if ev.event_type == "internal_runtime_error":
                    runtime_errors += 1
                elif ev.event_type == "rule_execution_failed":
                    err_type = str(ev.payload.get("error_type", ""))
                    if err_type == "QuotaExceededError":
                        quota_failures += 1
                    else:
                        runtime_errors += 1
                elif ev.event_type == "entity_destroyed" and ev.payload.get("entity_type") == "agent":
                    destroy_rule_priority[int(ev.payload["entity_id"])] = ev.priority

            touches = len(world.entities_touched_this_tick)
            if touches > peak_touches:
                peak_touches = touches

            # Scan current active agents
            cell_counts: Dict[Tuple[int, int], int] = {}
            cur_living: Dict[int, Dict[str, int]] = {}
            for e in world.entities.get_entities_by_type("agent"):
                if e.is_active and e.get_property("is_alive") == 1:
                    eid = e.id
                    age = int(e.get_property("age_ticks") or 0)
                    cur_living[eid] = {"age": age, "birth_tick": int(e.get_property("birth_tick") or tick)}
                    if eid not in living_agents:
                        births += 1
                    elif eid in prev_ages and age != prev_ages[eid] + 1:
                        skipped_ticks += 1
                    cx = int(e.get_property("cell_x") or 0)
                    cy = int(e.get_property("cell_y") or 0)
                    if cx < min_x or cx > max_x or cy < min_y or cy > max_y:
                        oob_ticks += 1
                    key = (cx, cy)
                    c = cell_counts.get(key, 0) + 1
                    cell_counts[key] = c
                    if c > peak_cell_density:
                        peak_cell_density = c
                    en = e.get_property("energy")
                    er = en.raw_value if isinstance(en, FixedPoint) else int(en or 0) * 1_000_000
                    if er > max_energy_raw:
                        max_energy_raw = er

            # Deaths classified using exact entity_destroyed rule priority (matches calibrate_v4_life_history.py)
            for eid, info in living_agents.items():
                if eid not in cur_living:
                    age_at_death = prev_ages.get(eid, info["age"])
                    death_ages_ticks.append(age_at_death)
                    prio = destroy_rule_priority.get(eid, -1)
                    if prio == 86 and eid in pre_tick_stats:
                        h_pre_r, th_pre_r, en_pre_r, mr_pre_r = pre_tick_stats[eid]
                        h_chk = h_pre_r + mr_pre_r
                        th_chk = th_pre_r + 1_000_000
                        en_chk = max(0, en_pre_r - mr_pre_r)
                        if th_chk >= 100_000_000 and not (h_chk >= 100_000_000 or en_chk <= 0):
                            dehydration_deaths += 1
                        elif h_chk >= 100_000_000 or en_chk <= 0:
                            all_starvation += 1
                            if age_at_death < 365:
                                newborn_starvation += 1
                            elif age_at_death >= 5475:
                                adult_starvation_15plus += 1
                        else:
                            other_deaths += 1
                    elif prio == 85:
                        senescence_deaths += 1
                    else:
                        other_deaths += 1

            living_agents = cur_living
            if step % 365 == 0:
                pop_samples.append(len(living_agents))

        final_pop = len(living_agents)
        mean_pop_raw = (sum(pop_samples) * 1_000_000) // max(1, len(pop_samples))
        nb_rate_raw = (newborn_starvation * 100 * 1_000_000) // max(1, births)
        mda_ticks_raw = (sum(death_ages_ticks) * 1_000_000) // max(1, len(death_ages_ticks))
        return {
            "seed": seed,
            "rule_id": candidate_rule.rule_id if candidate_rule else "CONTROL_v4_2_1",
            "eval_years": eval_years,
            "births": births,
            "newborn_starvation": newborn_starvation,
            "adult_starvation_15plus": adult_starvation_15plus,
            "all_starvation": all_starvation,
            "dehydration_deaths": dehydration_deaths,
            "senescence_deaths": senescence_deaths,
            "other_deaths": other_deaths,
            "newborn_starvation_per_100_births_raw": nb_rate_raw,
            "newborn_starvation_per_100_births": FixedPoint.from_raw(nb_rate_raw).to_decimal_string(),
            "final_population": final_pop,
            "mean_population_raw": mean_pop_raw,
            "mean_population": FixedPoint.from_raw(mean_pop_raw).to_decimal_string(),
            "mean_age_at_death_ticks_raw": mda_ticks_raw,
            "mean_age_at_death_years": f"{mda_ticks_raw / (365 * 1_000_000):.2f}",
            "peak_cell_density": peak_cell_density,
            "peak_touches": peak_touches,
            "oob_ticks": oob_ticks,
            "skipped_ticks": skipped_ticks,
            "quota_failures": quota_failures,
            "runtime_errors": runtime_errors,
            "max_energy": FixedPoint.from_raw(max_energy_raw).to_decimal_string(),
            "audit": audit.__dict__,
            "simulation_state_hash": compute_simulation_state_hash(world),
            "full_state_hash": compute_full_state_hash(world),
            "journal_hash": world.event_journal.last_hash,
            "elapsed_seconds": round(time.time() - t0, 1),
        }


def make_decorrelated_control_rule(rep_index: int) -> Dict[str, Any]:
    """Return a 1% unbiased 4-way symmetric random-walk control rule for replicate rep_index.

    Distinct rule_id (LLM_CTRL_DECORR_R{i}) gives each replicate an independent
    derive_rule_stream() PRNG perturbation seed without modifying the frozen substrate.
    """
    if rep_index < 1:
        raise ValueError(f"rep_index must be >= 1, got {rep_index}")

    def _li(v: int) -> Dict[str, Any]:
        return {"op": "LITERAL", "type": "INT64", "value": str(v)}

    def _gp(ent: str, prop: str) -> Dict[str, Any]:
        return {"op": "GET_PROPERTY", "entity": ent, "property": prop}

    def _bin(op: str, left: Dict[str, Any], right: Dict[str, Any]) -> Dict[str, Any]:
        return {"op": op, "left": left, "right": right}

    clamp_x_hi = {
        "op": "IF",
        "condition": _bin("GREATER_THAN", _gp("target", "cell_x"), _li(19)),
        "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_x", "value": _li(19)}],
        "else": [],
    }
    clamp_x_lo = {
        "op": "IF",
        "condition": _bin("LESS_THAN", _gp("target", "cell_x"), _li(0)),
        "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_x", "value": _li(0)}],
        "else": [],
    }
    clamp_y_hi = {
        "op": "IF",
        "condition": _bin("GREATER_THAN", _gp("target", "cell_y"), _li(19)),
        "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_y", "value": _li(19)}],
        "else": [],
    }
    clamp_y_lo = {
        "op": "IF",
        "condition": _bin("LESS_THAN", _gp("target", "cell_y"), _li(0)),
        "then": [{"op": "SET_PROPERTY", "entity": "target", "property": "cell_y", "value": _li(0)}],
        "else": [],
    }
    return {
        "rule_id": f"LLM_CTRL_DECORR_R{rep_index}",
        "name": f"Decorrelated Control 1% Symmetric 4-Way Walk R{rep_index}",
        "version": "1.0.0",
        "priority": 32,
        "spatial_partitioned": True,
        "target_selector": {
            "entity_type": "agent",
            "filter": _bin(
                "AND",
                _bin("GREATER_THAN_OR_EQUAL", _gp("target", "age_ticks"), _li(5475)),
                _bin("EQUALS", _bin("MODULO", _gp("target", "age_ticks"), _li(100)), _li(0)),
            ),
            "limit": 2,
        },
        "preconditions": [],
        "effects": [
            {
                "op": "IF",
                "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                "then": [
                    {
                        "op": "IF",
                        "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                        "then": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(1)}, clamp_x_hi],
                        "else": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_x", "delta": _li(-1)}, clamp_x_lo],
                    }
                ],
                "else": [
                    {
                        "op": "IF",
                        "condition": _bin("EQUALS", {"op": "RANDOM_INT", "min": "0", "max": "1"}, _li(0)),
                        "then": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_y", "delta": _li(1)}, clamp_y_hi],
                        "else": [{"op": "ADJUST_PROPERTY", "entity": "target", "property": "cell_y", "delta": _li(-1)}, clamp_y_lo],
                    }
                ],
            }
        ],
    }


def _aggregate_control_replicates(seed: int, rs: List[Dict[str, Any]], control_mode: str) -> Dict[str, Any]:
    n_rep = len(rs)
    return {
        "seed": seed,
        "control_mode": control_mode,
        "n_replicates": n_rep,
        "births_mean_raw": (sum(int(r["births"]) for r in rs) * 1_000_000) // n_rep,
        "births": sum(r["births"] for r in rs) / n_rep,
        "newborn_starvation": sum(r["newborn_starvation"] for r in rs) / n_rep,
        "adult_starvation_15plus": sum(r["adult_starvation_15plus"] for r in rs) / n_rep,
        "all_starvation": sum(r["all_starvation"] for r in rs) / n_rep,
        "senescence_deaths": sum(r["senescence_deaths"] for r in rs) / n_rep,
        "newborn_starvation_per_100_births_raw": sum(int(r["newborn_starvation_per_100_births_raw"]) for r in rs) // n_rep,
        "all_starvation_per_100_births_raw": sum(
            int(r.get("all_starvation_per_100_births_raw", (int(r["all_starvation"]) * 100 * 1_000_000) // max(1, int(r["births"]))))
            for r in rs
        ) // n_rep,
        "mean_population_raw": sum(int(r["mean_population_raw"]) for r in rs) // n_rep,
        "mean_age_at_death_ticks_raw": sum(int(r["mean_age_at_death_ticks_raw"]) for r in rs) // n_rep,
        "replicate_full_state_hashes": [r.get("full_state_hash") for r in rs],
        "replicate_simulation_state_hashes": [r.get("simulation_state_hash") for r in rs],
        "n_distinct_full_state_hashes": len({r.get("full_state_hash") for r in rs if r.get("full_state_hash")}),
        "n_distinct_simulation_state_hashes": len({r.get("simulation_state_hash") for r in rs if r.get("simulation_state_hash")}),
    }


def ensure_control_run(seed: int, proposer_params: Dict[str, Any]) -> Dict[str, Any]:
    """Load cached control run (4x decorrelated 1% walk under v6, 4x spatial no-op under v5, single unmodified under v1-v4)."""
    ev = proposer_params["evaluation"]
    mode = ev.get("control_mode")
    if mode == "decorrelated_sym_walk_mean":
        rep_dir = Path(ev.get("control_replicate_cache_dir", "experiments/proposer_decorrelated_controls"))
        mean_path = rep_dir / f"decorr_ctrl_mean_seed_{seed}.json"
        if mean_path.is_file():
            return json.loads(mean_path.read_text(encoding="utf-8"))
        # Generate missing 4x decorrelated replicates on demand (e.g. for sealed seeds 401-408 ONLY when sealed check runs)
        r_lo, r_hi = (int(v) for v in ev.get("control_replicates_range", [1, 4]))
        rep_dir.mkdir(parents=True, exist_ok=True)
        parser = GRLParser()
        rs = []
        for idx in range(r_lo, r_hi + 1):
            rp = rep_dir / f"decorr_ctrl_seed_{seed}_r{idx}.json"
            if rp.is_file():
                r_obj = json.loads(rp.read_text(encoding="utf-8"))
            else:
                rule = parser.parse_rule(make_decorrelated_control_rule(idx))
                r_obj = run_window_from_snapshot(seed, proposer_params, candidate_rule=rule)
                r_obj["replicate_index"] = idx
                r_obj["perturbation_rule_id"] = rule.rule_id
                r_obj["all_starvation_per_100_births_raw"] = (int(r_obj["all_starvation"]) * 100 * 1_000_000) // max(1, int(r_obj["births"]))
                rp.write_text(json.dumps(r_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            rs.append(r_obj)
        mean_obj = _aggregate_control_replicates(seed, rs, mode)
        mean_path.write_text(json.dumps(mean_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return mean_obj

    if mode == "replicated_spatial_noop_mean":
        rep_dir = Path(ev.get("control_replicate_cache_dir", "experiments/proposer_replicated_controls"))
        mean_path = rep_dir / f"rep_ctrl_mean_seed_{seed}.json"
        if mean_path.is_file():
            return json.loads(mean_path.read_text(encoding="utf-8"))
        # Generate missing 4x replicates on demand (e.g. for sealed seeds 401-408 when authorized)
        k_lo, k_hi = (int(v) for v in ev.get("control_replicates_k_range", [1, 4]))
        rep_dir.mkdir(parents=True, exist_ok=True)
        parser = GRLParser()
        rs = []
        for k in range(k_lo, k_hi + 1):
            rp = rep_dir / f"rep_ctrl_seed_{seed}_k{k}.json"
            if rp.is_file():
                r_obj = json.loads(rp.read_text(encoding="utf-8"))
            else:
                # Re-use single-run helper with k spatial no-op rules via local wrapper
                dummy_rule = parser.parse_rule({
                    "rule_id": f"LLM_CTRL_NOOP_SP_{k}", "name": f"Control No-Op {k}",
                    "version": "1.0.0", "priority": 50, "spatial_partitioned": True,
                    "target_selector": {"entity_type": "agent", "limit": 1},
                    "preconditions": [{"op": "LITERAL", "type": "BOOLEAN", "value": False}], "effects": [],
                })
                r_obj = run_window_from_snapshot(seed, proposer_params, candidate_rule=dummy_rule)
                rp.write_text(json.dumps(r_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            rs.append(r_obj)
        mean_obj = _aggregate_control_replicates(seed, rs, mode)
        mean_path.write_text(json.dumps(mean_obj, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return mean_obj

    ctrl_dir = Path(ev["control_cache_dir"])
    ctrl_dir.mkdir(parents=True, exist_ok=True)
    eval_years = int(ev["eval_years"])
    ctrl_path = ctrl_dir / f"ctrl_v4_2_1_seed_{seed}_{eval_years}y.json"
    if ctrl_path.is_file():
        return json.loads(ctrl_path.read_text(encoding="utf-8"))
    res = run_window_from_snapshot(seed, proposer_params, candidate_rule=None, years=eval_years)
    ctrl_path.write_text(json.dumps(res, indent=2, sort_keys=True), encoding="utf-8")
    return res


def _check_single_run_invariants(res: Dict[str, Any], proposer_params: Dict[str, Any]) -> Optional[str]:
    g = proposer_params["evaluation"]["guard_metrics"]
    if res.get("runtime_errors", 0) > 0:
        return "SCREENING_RUNTIME_ERROR"
    if res["quota_failures"] > int(g["quota_failures_max"]):
        return "SCREENING_QUOTA_FAILURE"
    if res["skipped_ticks"] > int(g["skipped_agent_ticks_max"]):
        return "SCREENING_INVARIANT_FAILED"
    if res["oob_ticks"] > int(g["out_of_bounds_agent_ticks_max"]):
        return "SCREENING_INVARIANT_FAILED"
    if res["peak_cell_density"] > int(g["peak_cell_density_max"]):
        return "SCREENING_INVARIANT_FAILED"
    if res["peak_touches"] >= int(g["peak_touches_exclusive_max"]):
        return "SCREENING_INVARIANT_FAILED"
    if FixedPoint.from_decimal_string(res["max_energy"]) > FixedPoint.from_decimal_string(str(g["max_energy_cap"])):
        return "SCREENING_INVARIANT_FAILED"
    aud = res["audit"]
    if aud["unbacked_energy_raw"] > 0:
        return "UNBACKED_ENERGY_INJECTION"
    if aud["unbacked_hunger_raw"] > 0:
        return "UNBACKED_HUNGER_ERASURE"
    if aud["unbacked_thirst_raw"] > 0:
        return "UNBACKED_THIRST_ERASURE"
    if aud["max_displacement"] > int(g["max_displacement_per_tick"]):
        return "CELL_TELEPORT_EXCEEDED"
    if aud["mass_drift_raw"] != 0:
        return "MASS_DRIFT_NONZERO"
    return None


def _check_paired_guards(
    ctrl_runs: List[Dict[str, Any]],
    rule_runs: List[Dict[str, Any]],
    proposer_params: Dict[str, Any],
) -> List[str]:
    g = proposer_params["evaluation"]["guard_metrics"]
    failures: List[str] = []
    for c, r in zip(ctrl_runs, rule_runs):
        inv = _check_single_run_invariants(r, proposer_params)
        if inv is not None:
            failures.append(f"seed_{r['seed']}:{inv}")
        if r["final_population"] < int(g["population_min"]) or r["final_population"] > int(g["population_max"]):
            failures.append(f"seed_{r['seed']}:POP_OUT_OF_RANGE")
        if r["dehydration_deaths"] > int(g["dehydration_deaths_max"]):
            failures.append(f"seed_{r['seed']}:DEHYDRATION_DEATHS")
        if r["other_deaths"] > int(g["other_deaths_max"]):
            failures.append(f"seed_{r['seed']}:OTHER_DEATHS")

    # Aggregate paired guard checks (10% bands)
    ctrl_pop_sum = sum(c["mean_population_raw"] for c in ctrl_runs)
    rule_pop_sum = sum(r["mean_population_raw"] for r in rule_runs)
    if rule_pop_sum * 10 < ctrl_pop_sum * 9:
        failures.append("POP_DROPPED_OVER_10PCT")

    ctrl_b = sum(c["births"] for c in ctrl_runs)
    rule_b = sum(r["births"] for r in rule_runs)
    if rule_b * 10 < ctrl_b * 9:
        failures.append("BIRTHS_DROPPED_OVER_10PCT")

    ctrl_mda = sum(c["mean_age_at_death_ticks_raw"] for c in ctrl_runs)
    rule_mda = sum(r["mean_age_at_death_ticks_raw"] for r in rule_runs)
    if g.get("mean_age_at_death_min_only", False):
        max_drop_raw = FixedPoint.from_decimal_string(str(g.get("mean_age_at_death_max_drop_below_control_pct", "10.000000"))).raw_value
        if rule_mda * 100_000_000 < ctrl_mda * (100_000_000 - max_drop_raw):
            failures.append("MEAN_DEATH_AGE_DROPPED_OVER_10PCT")
    else:
        if rule_mda * 10 < ctrl_mda * 9 or rule_mda * 10 > ctrl_mda * 11:
            failures.append("MEAN_DEATH_AGE_OUT_OF_10PCT_BAND")

    # v3 net all-age starvation/100B guard: <= control * (1 + 2 * null_noise_sd)
    if "all_age_starvation_per_100_births_max_increase_pct" in g:
        inc_raw = FixedPoint.from_decimal_string(str(g["all_age_starvation_per_100_births_max_increase_pct"])).raw_value
        ctrl_aa = sum((c["all_starvation"] * 100 * 1_000_000) // max(1, c["births"]) for c in ctrl_runs)
        rule_aa = sum((r["all_starvation"] * 100 * 1_000_000) // max(1, r["births"]) for r in rule_runs)
        if rule_aa * 100_000_000 > ctrl_aa * (100_000_000 + inc_raw):
            failures.append("ALL_AGE_STARVATION_EXCEEDED_NET_GUARD")

    # v3 senescence deaths guard: >= control * (1 - 2 * null_noise_sd)
    if "senescence_deaths_max_drop_below_control_pct" in g:
        drop_raw = FixedPoint.from_decimal_string(str(g["senescence_deaths_max_drop_below_control_pct"])).raw_value
        ctrl_sen = sum(c["senescence_deaths"] for c in ctrl_runs)
        rule_sen = sum(r["senescence_deaths"] for r in rule_runs)
        if rule_sen * 100_000_000 < ctrl_sen * (100_000_000 - drop_raw):
            failures.append("SENESCENCE_DEATHS_REDUCED_BEYOND_NOISE")

    # v2 adult starvation guard (disabled when adult_starvation_15plus_gating is false in v3)
    if g.get("adult_starvation_15plus_gating", True):
        ctrl_ad = sum(c["adult_starvation_15plus"] for c in ctrl_runs)
        rule_ad = sum(r["adult_starvation_15plus"] for r in rule_runs)
        if rule_ad > ctrl_ad + int(g.get("adult_starvation_15plus_max_increase", 0)):
            failures.append("ADULT_STARVATION_INCREASED")

    return failures


def gate_g9_screening(
    rule: RuleDefinition,
    proposer_params: Dict[str, Any],
    run_fn: Optional[Callable[[int, Dict[str, Any], Optional[RuleDefinition]], Dict[str, Any]]] = None,
    control_fn: Optional[Callable[[int, Dict[str, Any]], Dict[str, Any]]] = None,
) -> GateResult:
    """G9: Paired 30y screening on seeds 111-113."""
    seeds = [int(s) for s in proposer_params["evaluation"]["screening_seeds"]]
    min_imp = int(proposer_params["evaluation"]["screening_requirements"]["min_screening_seeds_improved"])
    c_fn = control_fn or ensure_control_run
    r_fn = run_fn or (lambda s, p, r: run_window_from_snapshot(s, p, candidate_rule=r))

    ctrl_runs, rule_runs = [], []
    improved = 0
    for s in seeds:
        c = c_fn(s, proposer_params)
        r = r_fn(s, proposer_params, rule)
        ctrl_runs.append(c)
        rule_runs.append(r)
        inv = _check_single_run_invariants(r, proposer_params)
        if inv is not None:
            return GateResult("G9_SCREENING_30Y_3SEEDS", False, inv, {"seed": s, "rule_run": r})
        if r["newborn_starvation_per_100_births_raw"] < c["newborn_starvation_per_100_births_raw"]:
            improved += 1

    if improved < min_imp:
        return GateResult(
            "G9_SCREENING_30Y_3SEEDS",
            False,
            "SCREENING_NO_IMPROVEMENT",
            {"improved_seeds": improved, "required": min_imp, "ctrl": ctrl_runs, "rule": rule_runs},
        )
    return GateResult(
        "G9_SCREENING_30Y_3SEEDS",
        True,
        "OK",
        {"improved_seeds": improved, "ctrl": ctrl_runs, "rule": rule_runs},
    )


def gate_g10_confirmation(
    rule: RuleDefinition,
    proposer_params: Dict[str, Any],
    run_fn: Optional[Callable[[int, Dict[str, Any], Optional[RuleDefinition]], Dict[str, Any]]] = None,
    control_fn: Optional[Callable[[int, Dict[str, Any]], Dict[str, Any]]] = None,
) -> GateResult:
    """G10: Paired 30y confirmation on seeds 114-121 (exact permutation p<=0.01, >=40%, guards)."""
    ev = proposer_params["evaluation"]
    seeds = [int(s) for s in ev["confirmation_seeds"]]
    sig_cfg = ev["significance_test"]
    min_red_raw = FixedPoint.from_decimal_string(str(ev["primary_metric_min_relative_reduction_pct"])).raw_value  # e.g. 40_000_000
    c_fn = control_fn or ensure_control_run
    r_fn = run_fn or (lambda s, p, r: run_window_from_snapshot(s, p, candidate_rule=r))

    ctrl_runs, rule_runs = [], []
    for s in seeds:
        ctrl_runs.append(c_fn(s, proposer_params))
        rule_runs.append(r_fn(s, proposer_params, rule))

    ctrl_rates = [c["newborn_starvation_per_100_births_raw"] for c in ctrl_runs]
    rule_rates = [r["newborn_starvation_per_100_births_raw"] for r in rule_runs]
    perm = exact_paired_permutation_p(
        ctrl_rates,
        rule_rates,
        analysis_seed=int(sig_cfg["analysis_seed"]),
        domain_label=sig_cfg["analysis_stream_domain"],
        exact_max_pairs=int(sig_cfg["exact_enumeration_max_pairs"]),
        mc_perms=int(sig_cfg["monte_carlo_permutations_if_larger"]),
    )

    ctrl_sum = sum(ctrl_rates)
    rule_sum = sum(rule_rates)
    rel_red_raw = ((ctrl_sum - rule_sum) * 100 * 1_000_000) // ctrl_sum if ctrl_sum > 0 else 0
    guard_failures = _check_paired_guards(ctrl_runs, rule_runs, proposer_params)

    details = {
        "relative_reduction_pct": FixedPoint.from_raw(rel_red_raw).to_decimal_string(),
        "permutation": perm,
        "guard_failures": guard_failures,
        "ctrl": ctrl_runs,
        "rule": rule_runs,
    }
    if guard_failures:
        return GateResult("G10_PAIRED_CONFIRMATION_30Y_8SEEDS", False, "CONFIRMATION_GUARD_FAILED", details)
    if rel_red_raw < min_red_raw:
        return GateResult("G10_PAIRED_CONFIRMATION_30Y_8SEEDS", False, "CONFIRMATION_EFFECT_TOO_SMALL", details)
    if not perm["pass_alpha_0_01"]:
        return GateResult("G10_PAIRED_CONFIRMATION_30Y_8SEEDS", False, "CONFIRMATION_NOT_SIGNIFICANT", details)
    return GateResult("G10_PAIRED_CONFIRMATION_30Y_8SEEDS", True, "OK", details)


def write_proposal_record(record: Dict[str, Any], out_dir: str = "experiments/proposer_records") -> Path:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{record['proposal_id']}.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
    return path


def export_derived_candidate(proposal_id: str, rule: RuleDefinition, proposer_params: Dict[str, Any]) -> Dict[str, str]:
    """Export an accepted rule into a new derived ruleset dir & params file (never mutates existing files)."""
    pol = proposer_params["derived_artifact_policy"]
    src_rules = AGENTS_DATA_DIR / "rules_v4_2_1"
    dst_rules = AGENTS_DATA_DIR / f"{pol['output_ruleset_prefix']}{proposal_id}"
    if dst_rules.exists():
        raise FileExistsError(f"Derived ruleset dir already exists: {dst_rules}")
    shutil.copytree(src_rules, dst_rules)
    rule_file = dst_rules / f"{rule.rule_id}.json"
    rule_file.write_text(json.dumps(rule_to_canonical_dict(rule), indent=2, sort_keys=True) + "\n", encoding="utf-8")

    base_params = copy.deepcopy(load_agents_params("v4_2_1", verify_hash=True))
    base_params["derived_from"] = "v4_2_1"
    base_params["derived_from_hash"] = proposer_params["base_world"]["baseline_params_sha256"]
    base_params["llm_candidate_rule_id"] = rule.rule_id
    base_params["llm_proposal_id"] = proposal_id
    params_hash = compute_canonical_params_hash(base_params)
    params_path = AGENTS_DATA_DIR / f"{pol['output_params_prefix']}{proposal_id}.json"
    params_path.write_text(json.dumps(base_params, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {
        "rules_dir": str(dst_rules),
        "rule_file": str(rule_file),
        "params_file": str(params_path),
        "params_sha256": params_hash,
    }

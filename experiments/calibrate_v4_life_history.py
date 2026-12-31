"""GENESIS Phase 3g Calibration Simulation Runner.

Executes a 100-year (36,500 ticks) simulation under the human-scale life history architecture (v4).
Computes all pre-registered demographic targets, substrate invariants, cell census,
cell and member Jaccard stability metrics, and the structured score function.
"""

from __future__ import annotations
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

sys.path.insert(0, os.path.abspath("."))

from genesis.core.arithmetic import FixedPoint
from genesis.ecosystem import load_ecosystem_schemas, load_ecosystem_resources
from genesis.agents.loader import load_agents, DATA_DIR
from genesis.grl.parser import GRLParser
from genesis.substrate.world_state import WorldState
from tests.test_agents_phase3 import create_test_plant
from tests.test_life_history_phase3g import create_v4_test_agent


def run_calibration_simulation(
    seed: int,
    candidate_id: str = "C-01",
    min_ibi_ticks: int = 1000,
    fecundability_ppm: int = 1200,
    food_gate_energy: float = 150.0,
    food_gate_biomass: float = 45.0,
    food_gate_hunger_max: float = 20.0,
    maturity_age_ticks: int = 5475,
    fertility_window_end_ticks: int = 16425,
    grid_w: int = 10,
    grid_h: int = 5,
    log_interval_years: int = 10,
    total_years: int = 100,
    nominal_mode: bool = False,
    initial_pop: int = 150,
    cooldown_ticks: int | None = None,
    calibration_mode: bool = False,
    version: str = "v4",
    holdout_mode: bool = False,
    run_emergence_v2: bool = False,
    output_path: str | None = None,
    mate_seek_prob_override: int | None = None,
    pilot_mode: bool = False,
    fecundability_override: int | None = None,
) -> Dict[str, Any]:
    """Execute a simulation under the human-scale life history architecture (v4/v4.5/v4.1/v4.2)."""
    from genesis.agents.params import compute_canonical_params_hash, load_agents_params

    norm_ver = (
        "v4_1" if version in ("v4_1", "v4.1")
        else "v4_2" if version in ("v4_2", "v4.2")
        else "v4_2_1" if version in ("v4_2_1", "v4.2.1")
        else version
    )
    params_data = load_agents_params(norm_ver, verify_hash=True)
    params_hash = compute_canonical_params_hash(params_data)
    try:
        git_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        git_commit = "unknown"
    try:
        git_tag = subprocess.check_output(["git", "describe", "--tags", "--exact-match"], text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        git_tag = None
    provenance = {
        "git_commit": git_commit,
        "git_tag": git_tag,
        "params_hash": params_hash,
        "python_version": sys.version,
        "os_platform": platform.platform(),
        "loader_version": norm_ver,
    }
    repro_cfg = params_data["actions"]["reproduction"]
    paternal_fert_end_ticks = int(repro_cfg.get("paternal_fertility_window_end_ticks", 16425))
    world_cfg = params_data.get("world")
    if world_cfg is not None:
        grid_w = int(world_cfg["grid_width"])
        grid_h = int(world_cfg["grid_height"])
        plant_cap_str = str(world_cfg["plant_biomass_cap"])
        plant_repl_str = str(world_cfg["plant_replenishment_per_tick"])
        founder_placement = str(world_cfg.get("founder_placement", "row_major_pairs"))
    else:
        plant_cap_str = "25.000000"
        plant_repl_str = "1.050000"
        founder_placement = "row_major_pairs"
    plant_repl_float = float(plant_repl_str)
    plant_count = grid_w * grid_h
    mate_seek_prob_active: int | None = None
    if norm_ver in ("v4_1", "v4_2", "v4_2_1"):
        fecundability_ppm = int(
            fecundability_override
            if (norm_ver in ("v4_2", "v4_2_1") and fecundability_override is not None)
            else repro_cfg["fecundability_ppm"]
        )
        food_gate_energy = float(repro_cfg["food_gate_energy_min"])
        food_gate_biomass = float(repro_cfg["food_gate_biomass_min"])
        food_gate_hunger_max = float(repro_cfg["food_gate_hunger_max"])
        maturity_age_ticks = int(repro_cfg["maturity_age_ticks"])
        fertility_window_end_ticks = int(repro_cfg["fertility_window_end_ticks"])
        drive_increment = float(params_data["actions"]["metabolism"]["reproduction_drive_increment"])
        cooldown = int(repro_cfg["interbirth_cooldown_ticks"])
        if norm_ver in ("v4_2", "v4_2_1"):
            mate_seek_prob_active = int(
                mate_seek_prob_override
                if mate_seek_prob_override is not None
                else params_data["actions"]["mate_seek"]["prob_per_10000"]
            )
    else:
        drive_increment = 80.0 / float(min_ibi_ticks)
        cooldown = cooldown_ticks if cooldown_ticks is not None else 730

    print("=" * 80, flush=True)
    mode_label = (
        "PILOT" if pilot_mode
        else "HOLDOUT" if holdout_mode
        else ("CALIBRATION" if (calibration_mode or (not nominal_mode and total_years == 100)) else "DIAGNOSTIC")
    )
    print(f"GENESIS PHASE 3g {mode_label} RUN: {candidate_id} | Seed {seed} | Version {norm_ver}", flush=True)
    print(f"Provenance: commit={git_commit[:12]} tag={git_tag} params_hash={params_hash} loader={norm_ver} os={provenance['os_platform']}", flush=True)
    if norm_ver in ("v4_1", "v4_2", "v4_2_1"):
        ms_note = f", mate_seek={mate_seek_prob_active}/10000 ({mate_seek_prob_active/100:.2f}%)" if mate_seek_prob_active is not None else ""
        print(
            f"Parameters: Loaded from agents_params_{norm_ver}.json (InitPop={initial_pop}, "
            f"fec={fecundability_ppm} ppm, inc={drive_increment:.6f}, cd={cooldown}, "
            f"fert_end_F={fertility_window_end_ticks}, fert_end_M={paternal_fert_end_ticks}{ms_note})",
            flush=True,
        )
    elif nominal_mode:
        print(f"Parameters: Nominal v4.5 rules on disk (InitPop={initial_pop}, fec=1200 ppm, inc=0.080000, cd=730, mate_seek=4%, E_cap=200.0, birth_cost=55.0/parent)", flush=True)
    else:
        print(f"Parameters: InitPop={initial_pop} | Fecundability={fecundability_ppm} ppm | IBI={min_ibi_ticks} ticks ({min_ibi_ticks/365.0:.2f}y) | Increment={drive_increment:.6f} | Cooldown={cooldown}", flush=True)
    print(f"Food Gate: Energy>={food_gate_energy:.1f}, Biomass>={food_gate_biomass:.1f}, Hunger<={food_gate_hunger_max:.1f} | Maturity={maturity_age_ticks} | FertEnd={fertility_window_end_ticks}", flush=True)
    print(
        f"Grid: {grid_w}x{grid_h} ({plant_count} cells, {plant_count} plants, "
        f"repl={plant_repl_str}/tick [Python harness], K={plant_count * plant_repl_float / (10.0/30.0):.1f}) | "
        f"Duration: {total_years}y ({total_years * 365:,} ticks)",
        flush=True,
    )
    print("=" * 80, flush=True)

    out_dir = Path("experiments")
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = (
        "pilot" if pilot_mode
        else "holdout" if holdout_mode
        else ("calibration" if (calibration_mode or (not nominal_mode and total_years == 100)) else "diagnostic")
    )
    out_file = Path(output_path) if output_path else (out_dir / f"{prefix}_{candidate_id}_seed_{seed}.json")
    out_file.parent.mkdir(parents=True, exist_ok=True)

    world = WorldState(seed=seed)
    load_ecosystem_schemas(world.schema_registry)
    load_ecosystem_resources(world.resources)
    load_agents(world, version=norm_ver)

    if norm_ver in ("v4_2", "v4_2_1") and (mate_seek_prob_override is not None or fecundability_override is not None):
        import copy
        from genesis.agents.loader import _apply_params_to_v4_2_rule_dict
        parser = GRLParser()
        p_mod = copy.deepcopy(params_data)
        if mate_seek_prob_override is not None:
            p_mod["actions"]["mate_seek"]["prob_per_10000"] = int(mate_seek_prob_override)
        if fecundability_override is not None:
            p_mod["actions"]["reproduction"]["fecundability_ppm"] = int(fecundability_override)
        target_files = []
        if mate_seek_prob_override is not None:
            target_files.extend(["AR_07B_MATE_SEEK_F.json", "AR_07B_MATE_SEEK_M.json"])
        if fecundability_override is not None:
            target_files.append("AR_05_REPRODUCE.json")
        for rf_name in target_files:
            with open(DATA_DIR / "rules_v4_1" / rf_name, "r", encoding="utf-8") as f:
                r_dict = _apply_params_to_v4_2_rule_dict(json.load(f), p_mod)
            world.rule_registry.register_rule(parser.parse_rule(r_dict), world=world)

    if norm_ver not in ("v4_1", "v4_2", "v4_2_1") and not nominal_mode:
        parser = GRLParser()

        # 1. AR_01E_FERTILITY: update drive increment & fertility window end
        with open(DATA_DIR / "rules_v4" / "AR_01E_FERTILITY.json", "r", encoding="utf-8") as f:
            s_01e = f.read()
        if abs(drive_increment - 0.08) > 1e-9:
            s_01e = s_01e.replace('"value": "0.080000"', f'"value": "{drive_increment:.6f}"')
        if fertility_window_end_ticks != 16425:
            s_01e = s_01e.replace('"value": "16425"', f'"value": "{fertility_window_end_ticks}"')
        world.rule_registry.register_rule(parser.parse_rule(json.loads(s_01e)), world=world)

        # 2. Fertility window end overrides across AR_01H_ON / AR_01H_OFF if Tier 3 changes fert_end (keep AR_01F mortality Band 2 at 16425)
        if fertility_window_end_ticks != 16425:
            for rf_name in ("AR_01H_FERT_WINDOW_ON.json", "AR_01H_FERT_WINDOW_OFF.json"):
                with open(DATA_DIR / "rules_v4" / rf_name, "r", encoding="utf-8") as f:
                    s_rf = f.read().replace('"value": "16425"', f'"value": "{fertility_window_end_ticks}"')
                world.rule_registry.register_rule(parser.parse_rule(json.loads(s_rf)), world=world)

        # 2. AR_05_REPRODUCE: update fecundability_ppm, cooldown, and food/hunger gates
        with open(DATA_DIR / "rules_v4" / "AR_05_REPRODUCE.json", "r", encoding="utf-8") as f:
            d_05 = json.load(f)
        s_05 = json.dumps(d_05)
        if fecundability_ppm != 1200:
            s_05 = s_05.replace('"value": "1200"', f'"value": "{fecundability_ppm}"')
        if cooldown != 730:
            s_05 = s_05.replace('"value": "730"', f'"value": "{cooldown}"')
        if food_gate_energy != 150.0:
            s_05 = s_05.replace('"value": "150.000000"', f'"value": "{food_gate_energy:.6f}"')
        if food_gate_biomass != 45.0:
            s_05 = s_05.replace('"value": "45.000000"', f'"value": "{food_gate_biomass:.6f}"')
        if food_gate_hunger_max != 20.0:
            s_05 = s_05.replace('"value": "20.000000"', f'"value": "{food_gate_hunger_max:.6f}"')
        world.rule_registry.register_rule(parser.parse_rule(json.loads(s_05)), world=world)

    # 3. Autotrophs: exactly 50 autotroph plants, 1 per cell
    auto_eids = []
    for x in range(grid_w):
        for y in range(grid_h):
            eid = create_test_plant(world, cell_x=x, cell_y=y, biomass=25.0, energy=50.0)
            auto_eids.append(eid)

    cap_val = FixedPoint.from_decimal_string(plant_cap_str)
    repl_val = FixedPoint.from_decimal_string(plant_repl_str)
    autos = [world.entities.get_entity(eid) for eid in auto_eids]

    # 4. Founders: co-located male-female pairs from stationary quantile schedule
    if initial_pop % 2 != 0:
        raise ValueError(f"initial_pop must be even for co-located pair seeding, got {initial_pop}")
    base_founders = params_data["founder_schedule"]["founders"]
    base_pairs = len(base_founders) // 2
    target_pairs = initial_pop // 2
    if target_pairs == base_pairs:
        selected_founders = base_founders
    else:
        selected_founders = []
        for k in range(target_pairs):
            p_idx = (k * base_pairs) // target_pairs
            selected_founders.append(base_founders[2 * p_idx])
            selected_founders.append(base_founders[2 * p_idx + 1])

    def _age_band_and_ppm(age_t: int) -> Tuple[str, int]:
        if age_t < 5475:
            return "[0,15)", 5
        if age_t < 16425:
            return "[15,45)", 50
        if age_t < 25550:
            return "[45,70)", 250
        if age_t < 36500:
            return "[70,100)", 1000
        return "[100+)", 1000000

    agent_meta: Dict[int, Dict[str, Any]] = {}
    living_agents: Set[int] = set()
    y1_band_counts: Dict[str, int] = {"[0,15)": 0, "[15,45)": 0, "[45,70)": 0, "[70,100)": 0, "[100+)": 0}
    y1_band_expected: Dict[str, float] = {"[0,15)": 0.0, "[15,45)": 0.0, "[45,70)": 0.0, "[70,100)": 0.0, "[100+)": 0.0}
    y1_band_observed: Dict[str, int] = {"[0,15)": 0, "[15,45)": 0, "[45,70)": 0, "[70,100)": 0, "[100+)": 0}
    founder_tick0_ppm_by_band: Dict[str, Set[int]] = {"[0,15)": set(), "[15,45)": set(), "[45,70)": set(), "[70,100)": set(), "[100+)": set()}
    milestone_examples: List[Dict[str, Any]] = []
    founder_prev_ppm: Dict[int, int] = {}

    for i, founder in enumerate(selected_founders):
        pair_idx = i // 2
        if founder_placement == "full_grid_pair_spread":
            cell_idx = (pair_idx * (grid_w * grid_h)) // target_pairs
            cx = cell_idx % grid_w
            cy = cell_idx // grid_w
        else:
            cx = pair_idx % grid_w
            cy = (pair_idx // grid_w) % grid_h
        slot = i // (grid_w * grid_h)
        age = founder["age_ticks"]
        sex = founder["sex"]
        cd = founder["initial_reproduction_cooldown"]
        init_h = float(founder.get("initial_hunger", (slot * 10 + (i % 7)) % 30))
        init_t = float(founder.get("initial_thirst", (slot * 10 + 15 + (i % 5)) % 30))
        init_drive = float(founder.get("initial_reproduction_drive", 0.0))
        b0, ppm = _age_band_and_ppm(age)
        y1_band_counts[b0] += 1
        founder_tick0_ppm_by_band[b0].add(ppm)
        surv = 1.0
        for dt in range(1, 366):
            _, ppm_dt = _age_band_and_ppm(age + dt)
            surv *= (1.0 - ppm_dt * 1e-6)
        y1_band_expected[b0] += (1.0 - surv)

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
        if sex == 1:
            world.entities.get_entity(eid).set_property("repro_ready_male", 1 if maturity_age_ticks <= age < paternal_fert_end_ticks else 0)
        else:
            world.entities.get_entity(eid).set_property("is_fert_female", 1 if maturity_age_ticks <= age < fertility_window_end_ticks else 0)

        founder_prev_ppm[eid] = ppm
        agent_meta[eid] = {
            "birth_tick": -age,
            "sex": sex,
            "mother_id": None,
            "father_id": None,
            "births": [],
            "founder_band_t0": b0,
        }
        living_agents.add(eid)

    ticks_per_year = 365
    total_ticks = total_years * ticks_per_year
    eval_start_tick = 30 * ticks_per_year if total_years > 30 else 0

    peak_touches = 0
    peak_agents_per_cell = 0
    quota_failures = 0
    total_skipped_agent_ticks = 0
    total_out_of_bounds_agent_ticks = 0
    peak_out_of_bounds_per_tick = 0
    max_energy_observed = 100.0

    deaths_post_burnin: List[Dict[str, Any]] = []
    births_post_burnin: List[Dict[str, Any]] = []
    unmated_ready_females_count = 0

    annual_snapshots: Dict[int, Dict[str, Any]] = {}
    annual_living_sets: Dict[int, Set[int]] = {}
    annual_cell_occupancies: Dict[int, Set[Tuple[int, int]]] = {}
    annual_colocated_pairs: Dict[int, Set[Tuple[int, int]]] = {}
    emergence_samples: List[Dict[str, Any]] = []

    yearly_births = 0
    yearly_deaths = 0
    pop_at_year_start = initial_pop
    yearly_deaths_by_cause = {"starvation": 0, "dehydration": 0, "senescence": 0, "other": 0}
    yearly_death_ages: List[float] = []
    yearly_death_ages_by_cause: Dict[str, List[float]] = {"starvation": [], "dehydration": [], "senescence": [], "other": []}
    total_death_ages_by_cause: Dict[str, List[float]] = {"starvation": [], "dehydration": [], "senescence": [], "other": []}
    _age_band_names = ("<1y", "1-5y", "5-15y", "15-45y", "45-60y", "60+")
    death_age_bands_by_cause: Dict[str, Dict[str, int]] = {
        c: {b: 0 for b in _age_band_names}
        for c in ("starvation", "dehydration", "senescence", "other")
    }
    yearly_peak_cell_density = 0
    total_deaths_by_cause = {"starvation": 0, "dehydration": 0, "senescence": 0, "other": 0}
    yearly_fert_fem_ticks = 0
    yearly_ready_fem_ticks = 0
    yearly_unmated_ready_fem_ticks = 0
    yearly_gate_pass_ticks = 0
    yearly_eb_gate_pass_ticks = 0
    yearly_energy_sum = 0.0
    yearly_hunger_sum = 0.0
    yearly_agent_ticks = 0
    yearly_plant_bm_sum = 0.0
    yearly_plant_ticks = 0
    cumulative_births = 0

    t0 = time.time()
    fp_gate_e = FixedPoint.from_decimal_string(str(food_gate_energy))
    fp_gate_b = FixedPoint.from_decimal_string(str(food_gate_biomass))
    fp_gate_h = FixedPoint.from_decimal_string(str(food_gate_hunger_max))
    fp_drive_80 = FixedPoint.from_int(80)
    prev_raw_stats: Dict[int, Tuple[int, int, int, int]] = {}
    _INV_SCALE = 1e-6

    def _write_incremental(
        status: str,
        last_tick: int = 0,
        last_completed_year: int = 0,
        error_message: str | None = None,
    ) -> None:
        partial_payload = {
            "candidate_id": candidate_id,
            "seed": seed,
            "status": status,
            "provenance": provenance,
            "last_tick": last_tick,
            "last_completed_year": last_completed_year,
            "aborted_tick": last_tick if status == "aborted" else None,
            "error_message": error_message,
            "initial_population": initial_pop,
            "parameters": {
                "fecundability_ppm": fecundability_ppm,
                "min_ibi_ticks": min_ibi_ticks,
                "min_ibi_years": round(min_ibi_ticks / 365.0, 2),
                "drive_increment": round(drive_increment, 6),
                "reproduction_cooldown": cooldown,
                "food_gate_energy": food_gate_energy,
                "food_gate_biomass": food_gate_biomass,
                "food_gate_hunger_max": food_gate_hunger_max,
                "maturity_age_ticks": maturity_age_ticks,
                "fertility_window_end_ticks": fertility_window_end_ticks,
                "grid_width": grid_w,
                "grid_height": grid_h,
                "plant_count": plant_count,
                "plant_replenishment_per_tick": plant_repl_float,
                "plant_replenishment_mechanism": "deterministic_python_harness_step",
                "mate_seek_prob_per_10000": mate_seek_prob_active,
                "mate_seek_prob_override": mate_seek_prob_override,
                "fecundability_override": fecundability_override,
                "founder_placement": founder_placement,
            },
            "year1_mortality_audit": {
                "bands": {
                    b: {
                        "founders_t0": y1_band_counts[b],
                        "tick0_hazard_ppm": sorted(founder_tick0_ppm_by_band[b]),
                        "expected_y1_senescence_deaths": round(y1_band_expected[b], 3),
                        "observed_y1_deaths": y1_band_observed[b],
                    }
                    for b in ["[0,15)", "[15,45)", "[45,70)", "[70,100)", "[100+)"]
                },
                "expected_y1_total": round(sum(y1_band_expected.values()), 3),
                "observed_y1_total": sum(y1_band_observed.values()),
                "first_milestone_transitions": milestone_examples[:10],
            },
            "invariants_and_census_partial": {
                "quota_failures": quota_failures,
                "peak_touches": peak_touches,
                "peak_agents_per_cell": peak_agents_per_cell,
                "total_skipped_agent_ticks": total_skipped_agent_ticks,
                "total_out_of_bounds_agent_ticks": total_out_of_bounds_agent_ticks,
                "peak_out_of_bounds_per_tick": peak_out_of_bounds_per_tick,
                "max_energy_observed": round(max_energy_observed, 6),
                "total_deaths_by_cause": dict(total_deaths_by_cause),
                "cumulative_births": cumulative_births,
            },
            "current_year_partial": {
                "births": yearly_births,
                "deaths": yearly_deaths,
                "deaths_by_cause": dict(yearly_deaths_by_cause),
            },
            "annual_snapshots": annual_snapshots,
        }
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(partial_payload, f, indent=2)

    _write_incremental("in_progress", last_tick=0, last_completed_year=0)

    current_tick_for_abort = 0
    try:
      for tick in range(1, total_ticks + 1):
        current_tick_for_abort = tick
        # A. Autotroph replenishment (deterministic Python harness step, not a GRL rule)
        cap_raw = cap_val.raw_value
        repl_raw = repl_val.raw_value
        for auto in autos:
            if auto and auto.is_active:
                cur_raw = auto.properties["biomass"].raw_value
                if cur_raw < cap_raw:
                    nxt_raw = cur_raw + repl_raw
                    if nxt_raw > cap_raw:
                        nxt_raw = cap_raw
                    auto.set_property("biomass", FixedPoint.from_raw(nxt_raw))

        # Reuse previous tick's raw physiological snapshots (exact pre-tick values, zero string formatting)
        pre_tick_stats = prev_raw_stats
        if tick == 1:
            pre_tick_stats = {}
            entities_map = world.entities._entities
            for eid in living_agents:
                ent = entities_map.get(eid)
                if ent is not None and ent.is_active:
                    props = ent.properties
                    pre_tick_stats[eid] = (
                        props["hunger"].raw_value,
                        props["thirst"].raw_value,
                        props["energy"].raw_value,
                        props["metabolic_rate"].raw_value,
                    )

        # B. Advance tick & fatal journal check for rule_execution_failed
        prev_seg_count = len(world.event_journal._committed_segments)
        prev_rec_count = len(world.event_journal._records)
        try:
            world.advance_tick()
        except Exception as exc:
            quota_failures += 1
            raise RuntimeError(f"Fatal simulation exception at tick {tick}: {exc}") from exc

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
            if ev.event_type in ("rule_execution_failed", "internal_runtime_error"):
                quota_failures += 1
                raise RuntimeError(
                    f"Fatal journal failure at tick {tick}: {ev.event_type} payload={ev.payload}"
                )
            elif ev.event_type == "entity_destroyed" and ev.payload.get("entity_type") == "agent":
                destroy_rule_priority[int(ev.payload["entity_id"])] = ev.priority

        # C. Peak entities touched
        touches = len(world.entities_touched_this_tick)
        if touches > peak_touches:
            peak_touches = touches

        # D. Living census, bounds, energy cap, and density checks
        current_living: Set[int] = set()
        cell_density: Dict[Tuple[int, int], int] = {}
        cell_agent_lists: Dict[Tuple[int, int], List[int]] = {}
        living_females_15_44 = 0
        oob_this_tick = 0

        yearly_energy_raw_sum = 0
        yearly_hunger_raw_sum = 0
        next_raw_stats: Dict[int, Tuple[int, int, int, int]] = {}
        entities_map = world.entities._entities
        agent_ids = world.entities._by_type.get("agent", ())
        for eid in agent_ids:
            ent = entities_map.get(eid)
            if ent is not None and ent.is_active and ent.properties["is_alive"] == 1:
                props = ent.properties
                current_living.add(eid)
                cx = props["cell_x"]
                cy = props["cell_y"]
                if cx < 0 or cx >= grid_w or cy < 0 or cy >= grid_h:
                    oob_this_tick += 1
                pos = (cx, cy)
                cell_density[pos] = cell_density.get(pos, 0) + 1
                c_list = cell_agent_lists.get(pos)
                if c_list is None:
                    cell_agent_lists[pos] = [eid]
                else:
                    c_list.append(eid)

                en_fp = props["energy"]
                h_fp = props["hunger"]
                th_fp = props["thirst"]
                mr_fp = props["metabolic_rate"]
                en_raw = en_fp.raw_value
                h_raw = h_fp.raw_value
                next_raw_stats[eid] = (h_raw, th_fp.raw_value, en_raw, mr_fp.raw_value)
                en_f = en_raw * _INV_SCALE
                if en_f > max_energy_observed:
                    max_energy_observed = en_f
                yearly_energy_raw_sum += en_raw
                yearly_hunger_raw_sum += h_raw
                yearly_agent_ticks += 1

                # Track new births
                if eid not in agent_meta:
                    yearly_births += 1
                    cumulative_births += 1
                    sex = props["sex"]
                    mother_id = None
                    father_id = None
                    for edge in world.relationships.get_incoming(eid):
                        if edge.rel_type == "parent_of":
                            p_ent = entities_map.get(edge.source_id)
                            if p_ent:
                                if p_ent.properties["sex"] == 0:
                                    mother_id = edge.source_id
                                else:
                                    father_id = edge.source_id

                    agent_meta[eid] = {
                        "birth_tick": tick,
                        "sex": sex,
                        "mother_id": mother_id,
                        "father_id": father_id,
                        "births": [],
                    }
                    if mother_id and mother_id in agent_meta:
                        agent_meta[mother_id]["births"].append(tick)

                    if tick > eval_start_tick:
                        m_age = (tick - agent_meta[mother_id]["birth_tick"]) if mother_id and mother_id in agent_meta else None
                        f_age = (tick - agent_meta[father_id]["birth_tick"]) if father_id and father_id in agent_meta else None
                        births_post_burnin.append({
                            "child_id": eid,
                            "tick": tick,
                            "mother_id": mother_id,
                            "father_id": father_id,
                            "mother_age_ticks": m_age,
                            "father_age_ticks": f_age,
                        })

                # Track founder milestone hazard transitions cleanly
                if eid in founder_prev_ppm:
                    cur_ppm = props["hazard_ppm"]
                    if cur_ppm != founder_prev_ppm[eid]:
                        if len(milestone_examples) < 10:
                            milestone_examples.append({
                                "agent_id": eid,
                                "tick": tick,
                                "age_ticks": props["age_ticks"],
                                "prev_hazard_ppm": founder_prev_ppm[eid],
                                "new_hazard_ppm": cur_ppm,
                            })
                        founder_prev_ppm[eid] = cur_ppm

                # Check female fertile age & physiological gates (energy, biomass, hunger)
                age = props["age_ticks"]
                if props["sex"] == 0 and maturity_age_ticks <= age < fertility_window_end_ticks:
                    living_females_15_44 += 1
                    yearly_fert_fem_ticks += 1
                    eb_pass = (en_fp >= fp_gate_e and props["biomass"] >= fp_gate_b)
                    passes_gate = eb_pass and (h_fp <= fp_gate_h)
                    if eb_pass:
                        yearly_eb_gate_pass_ticks += 1
                    if passes_gate:
                        yearly_gate_pass_ticks += 1
                    # Diagnostic: Ready-female without male-in-cell fraction (all drive+cooldown ready)
                    is_ready_fem = (
                        props["reproduction_drive"] >= fp_drive_80
                        and props["reproduction_cooldown"] <= 0
                    )
                    if is_ready_fem:
                        yearly_ready_fem_ticks += 1
                        eligible_males = 0
                        cell_eids = world.spatial_index.get_entities_in_cell(cx, cy)
                        for ceid in cell_eids:
                            cent = entities_map.get(ceid)
                            if (
                                cent
                                and cent.entity_type == "agent"
                                and cent.is_active
                                and cent.properties["is_alive"] == 1
                                and cent.properties["sex"] == 1
                                and cent.properties["repro_ready_male"] == 1
                            ):
                                eligible_males += 1
                        if eligible_males == 0:
                            yearly_unmated_ready_fem_ticks += 1
                            if passes_gate:
                                unmated_ready_females_count += 1

        yearly_energy_sum += yearly_energy_raw_sum * _INV_SCALE
        yearly_hunger_sum += yearly_hunger_raw_sum * _INV_SCALE
        prev_raw_stats = next_raw_stats

        # Post-tick plant biomass sum (exact raw integer accumulation)
        plant_bm_raw_sum = 0
        plant_active_cnt = 0
        for auto in autos:
            if auto and auto.is_active:
                plant_bm_raw_sum += auto.properties["biomass"].raw_value
                plant_active_cnt += 1
        yearly_plant_bm_sum += plant_bm_raw_sum * _INV_SCALE
        yearly_plant_ticks += plant_active_cnt

        total_out_of_bounds_agent_ticks += oob_this_tick
        if oob_this_tick > peak_out_of_bounds_per_tick:
            peak_out_of_bounds_per_tick = oob_this_tick

        # Check for skipped agents above cap 12
        for pos, count in cell_density.items():
            if count > 12:
                total_skipped_agent_ticks += (count - 12)

        # Track peak agents per cell
        max_cell = max(cell_density.values()) if cell_density else 0
        if max_cell > yearly_peak_cell_density:
            yearly_peak_cell_density = max_cell
        if max_cell > peak_agents_per_cell:
            peak_agents_per_cell = max_cell

        # Track deaths and classify cause
        dead_this_tick = living_agents - current_living
        yearly_deaths += len(dead_this_tick)
        for deid in dead_this_tick:
            prio = destroy_rule_priority.get(deid, -1)
            if prio == 86 and deid in pre_tick_stats:
                h_pre_r, th_pre_r, en_pre_r, mr_pre_r = pre_tick_stats[deid]
                h_chk = (h_pre_r + mr_pre_r) * _INV_SCALE
                th_chk = th_pre_r * _INV_SCALE + 1.0
                en_chk = max(0.0, (en_pre_r - mr_pre_r) * _INV_SCALE)
                if th_chk >= 100.0 and not (h_chk >= 100.0 or en_chk <= 0.0):
                    cause = "dehydration"
                elif h_chk >= 100.0 or en_chk <= 0.0:
                    cause = "starvation"
                else:
                    cause = "other"
            elif prio == 85:
                cause = "senescence"
            else:
                cause = "other"
            yearly_deaths_by_cause[cause] += 1
            total_deaths_by_cause[cause] += 1
            meta = agent_meta.get(deid, {})
            birth_t = meta.get("birth_tick", 0)
            age_at_death = tick - birth_t
            age_death_yrs = age_at_death / 365.0
            yearly_death_ages.append(age_death_yrs)
            yearly_death_ages_by_cause[cause].append(age_death_yrs)
            total_death_ages_by_cause[cause].append(age_death_yrs)
            if age_death_yrs < 1.0:
                death_age_bands_by_cause[cause]["<1y"] += 1
            elif age_death_yrs < 5.0:
                death_age_bands_by_cause[cause]["1-5y"] += 1
            elif age_death_yrs < 15.0:
                death_age_bands_by_cause[cause]["5-15y"] += 1
            elif age_death_yrs < 45.0:
                death_age_bands_by_cause[cause]["15-45y"] += 1
            elif age_death_yrs < 60.0:
                death_age_bands_by_cause[cause]["45-60y"] += 1
            else:
                death_age_bands_by_cause[cause]["60+"] += 1
            if tick <= ticks_per_year and deid in agent_meta and "founder_band_t0" in agent_meta[deid]:
                y1_band_observed[agent_meta[deid]["founder_band_t0"]] += 1

            if tick > eval_start_tick:
                deaths_post_burnin.append({
                    "agent_id": deid,
                    "tick": tick,
                    "cause": cause,
                    "age_at_death_ticks": age_at_death,
                    "age_at_death_years": age_death_yrs,
                })

        living_agents = current_living

        # Annual snapshot
        if tick % ticks_per_year == 0:
            year = tick // ticks_per_year
            annual_living_sets[year] = set(living_agents)
            annual_cell_occupancies[year] = set(cell_density.keys())
            if run_emergence_v2 and year >= max(1, total_years - 5):
                snap_agents = []
                for eid in sorted(living_agents):
                    ent = world.entities.get_entity(eid)
                    if ent and ent.is_active and ent.get_property("is_alive") == 1:
                        snap_agents.append({
                            "id": eid,
                            "x": int(ent.get_property("cell_x")),
                            "y": int(ent.get_property("cell_y")),
                        })
                emergence_samples.append({"tick": tick, "year": year, "agents": snap_agents})

            # Track co-located pairs as spatial mixing diagnostic
            colocated_pairs: Set[Tuple[int, int]] = set()
            for pos, e_list in cell_agent_lists.items():
                if len(e_list) >= 2:
                    sorted_e = sorted(e_list)
                    for idx_a in range(len(sorted_e)):
                        for idx_b in range(idx_a + 1, len(sorted_e)):
                            colocated_pairs.add((sorted_e[idx_a], sorted_e[idx_b]))
            annual_colocated_pairs[year] = colocated_pairs

            # Age breakdown
            under_15 = 0
            sixty_plus = 0
            max_age = 0
            for eid in living_agents:
                ent = world.entities.get_entity(eid)
                if ent:
                    age = ent.get_property("age_ticks")
                    if age > max_age:
                        max_age = age
                    if age < 5475:
                        under_15 += 1
                    elif age >= 21900:
                        sixty_plus += 1

            gate_pass_pct = (yearly_gate_pass_ticks / yearly_fert_fem_ticks * 100.0) if yearly_fert_fem_ticks else 0.0
            eb_gate_pass_pct = (yearly_eb_gate_pass_ticks / yearly_fert_fem_ticks * 100.0) if yearly_fert_fem_ticks else 0.0
            unmated_ready_pct = (yearly_unmated_ready_fem_ticks / yearly_ready_fem_ticks * 100.0) if yearly_ready_fem_ticks else 0.0
            woman_years_yr = yearly_fert_fem_ticks / float(ticks_per_year)
            yearly_tfr = (30.0 * yearly_births / woman_years_yr) if woman_years_yr > 0 else 0.0
            mean_e_yr = (yearly_energy_sum / yearly_agent_ticks) if yearly_agent_ticks else 0.0
            mean_h_yr = (yearly_hunger_sum / yearly_agent_ticks) if yearly_agent_ticks else 0.0
            mean_plant_yr = (yearly_plant_bm_sum / yearly_plant_ticks) if yearly_plant_ticks else 0.0

            mean_death_age_yr = (sum(yearly_death_ages) / len(yearly_death_ages)) if yearly_death_ages else None
            mean_death_age_by_cause_yr = {
                c: (round(sum(vals) / len(vals), 2) if vals else None)
                for c, vals in yearly_death_ages_by_cause.items()
            }
            st_pop_pct_yr = (yearly_deaths_by_cause["starvation"] / max(1, pop_at_year_start)) * 100.0

            annual_snapshots[year] = {
                "population": len(living_agents),
                "pop_start": pop_at_year_start,
                "births": yearly_births,
                "yearly_tfr": round(yearly_tfr, 2),
                "woman_years_15_44": round(woman_years_yr, 2),
                "deaths": yearly_deaths,
                "deaths_by_cause": dict(yearly_deaths_by_cause),
                "starvation_pop_pct": round(st_pop_pct_yr, 2),
                "senescence_deaths": yearly_deaths_by_cause["senescence"],
                "mean_death_age_years": round(mean_death_age_yr, 2) if mean_death_age_yr is not None else None,
                "mean_death_age_by_cause": mean_death_age_by_cause_yr,
                "peak_cell_density_year": yearly_peak_cell_density,
                "cumulative_births": cumulative_births,
                "under_15": under_15,
                "sixty_plus": sixty_plus,
                "females_15_44": living_females_15_44,
                "max_age_ticks": max_age,
                "max_age_years": max_age / 365.0,
                "gate_pass_pct": round(gate_pass_pct, 2),
                "eb_gate_pass_pct": round(eb_gate_pass_pct, 2),
                "gate_pass_ticks": yearly_gate_pass_ticks,
                "fert_fem_ticks": yearly_fert_fem_ticks,
                "ready_fem_ticks": yearly_ready_fem_ticks,
                "unmated_ready_fem_ticks": yearly_unmated_ready_fem_ticks,
                "unmated_ready_fem_pct": round(unmated_ready_pct, 2),
                "mean_energy": round(mean_e_yr, 2),
                "mean_hunger": round(mean_h_yr, 2),
                "mean_plant_bm": round(mean_plant_yr, 2),
            }

            if year % log_interval_years == 0 or year == 1 or log_interval_years == 1:
                elapsed = time.time() - t0
                rate = tick / elapsed if elapsed > 0 else 0
                pop = len(living_agents)
                u15_pct = (under_15 / pop * 100) if pop else 0
                s60_pct = (sixty_plus / pop * 100) if pop else 0
                st = yearly_deaths_by_cause["starvation"]
                de = yearly_deaths_by_cause["dehydration"]
                se = yearly_deaths_by_cause["senescence"]
                mda_str = f"{mean_death_age_yr:4.1f}y" if mean_death_age_yr is not None else "  n/a"
                st_age_str = f"{mean_death_age_by_cause_yr['starvation']:4.1f}" if mean_death_age_by_cause_yr["starvation"] is not None else " n/a"
                se_age_str = f"{mean_death_age_by_cause_yr['senescence']:4.1f}" if mean_death_age_by_cause_yr["senescence"] is not None else " n/a"
                print(
                    f"Year {year:3d}: Births={yearly_births:2d} (TFR={yearly_tfr:4.2f}), Deaths={yearly_deaths:2d} (St:{st:2d}, De:{de:1d}, Se:{se:2d}), "
                    f"DeathAge={mda_str} (St:{st_age_str}, Se:{se_age_str}), "
                    f"EndPop={pop:3d}, CumBirths={cumulative_births:3d}, GatePass={gate_pass_pct:5.1f}% (EB:{eb_gate_pass_pct:5.1f}%), "
                    f"UnmatedReady={unmated_ready_pct:5.1f}%, MeanE={mean_e_yr:5.1f}, MeanH={mean_h_yr:4.1f}, PlantBM={mean_plant_yr:4.1f}, "
                    f"<15={u15_pct:4.1f}%, 60+={s60_pct:4.1f}%, Peak/Cell={yearly_peak_cell_density:2d}/{peak_agents_per_cell:2d}, OOB={total_out_of_bounds_agent_ticks}, Rate={rate:5.1f} t/s",
                    flush=True,
                )

            _write_incremental("in_progress", last_tick=tick, last_completed_year=year)

            yearly_births = 0
            yearly_deaths = 0
            pop_at_year_start = len(living_agents)
            yearly_deaths_by_cause = {"starvation": 0, "dehydration": 0, "senescence": 0, "other": 0}
            yearly_death_ages = []
            yearly_death_ages_by_cause = {"starvation": [], "dehydration": [], "senescence": [], "other": []}
            yearly_peak_cell_density = 0
            yearly_fert_fem_ticks = 0
            yearly_ready_fem_ticks = 0
            yearly_unmated_ready_fem_ticks = 0
            yearly_gate_pass_ticks = 0
            yearly_eb_gate_pass_ticks = 0
            yearly_energy_sum = 0.0
            yearly_hunger_sum = 0.0
            yearly_agent_ticks = 0
            yearly_plant_bm_sum = 0.0
            yearly_plant_ticks = 0
    except Exception as abort_exc:
        _write_incremental(
            "aborted",
            last_tick=current_tick_for_abort,
            last_completed_year=len(annual_snapshots),
            error_message=str(abort_exc),
        )
        raise

    # Compute Summary Statistics (Years 31-100 if 100y run, else all years)
    post_years = list(range(31, total_years + 1)) if total_years > 30 else list(range(1, total_years + 1))
    pop_post = [annual_snapshots[y]["population"] for y in post_years]
    u15_shares = [annual_snapshots[y]["under_15"] / annual_snapshots[y]["population"] for y in post_years if annual_snapshots[y]["population"] > 0]
    s60_shares = [annual_snapshots[y]["sixty_plus"] / annual_snapshots[y]["population"] for y in post_years if annual_snapshots[y]["population"] > 0]
    max_ages_post = [annual_snapshots[y]["max_age_years"] for y in post_years]

    mean_pop = sum(pop_post) / len(pop_post)
    min_pop = min(pop_post)
    max_pop = max(pop_post)
    pop_final = annual_snapshots[total_years]["population"]

    pooled_pop_sum = sum(annual_snapshots[y]["population"] for y in post_years)
    mean_u15_share = (sum(annual_snapshots[y]["under_15"] for y in post_years) / pooled_pop_sum) if pooled_pop_sum > 0 else 0.0
    mean_s60_share = (sum(annual_snapshots[y]["sixty_plus"] for y in post_years) / pooled_pop_sum) if pooled_pop_sum > 0 else 0.0
    overall_max_age = max(max_ages_post) if max_ages_post else 0.0

    # Mean age at death (pooled)
    if deaths_post_burnin:
        mean_age_at_death_years = sum(d["age_at_death_years"] for d in deaths_post_burnin) / len(deaths_post_burnin)
        oldest_at_death_years = max(d["age_at_death_years"] for d in deaths_post_burnin)
    else:
        mean_age_at_death_years = 0.0
        oldest_at_death_years = 0.0

    # Period TFR (pooled woman-years over fertile span in evaluation window)
    total_births_post = len(births_post_burnin)
    total_woman_years_15_44 = sum(annual_snapshots[y]["woman_years_15_44"] for y in post_years)
    fert_span_years = max(1.0, (fertility_window_end_ticks - maturity_age_ticks) / 365.0)
    period_tfr = (fert_span_years * total_births_post / total_woman_years_15_44) if total_woman_years_15_44 > 0 else 0.0

    # Generation time
    m_ages = [b["mother_age_ticks"] / 365.0 for b in births_post_burnin if b["mother_age_ticks"] is not None]
    f_ages = [b["father_age_ticks"] / 365.0 for b in births_post_burnin if b["father_age_ticks"] is not None]
    mean_m_age = sum(m_ages) / len(m_ages) if m_ages else 0.0
    mean_f_age = sum(f_ages) / len(f_ages) if f_ages else 0.0
    generation_time = ((mean_m_age + mean_f_age) / 2.0) if (m_ages and f_ages) else 0.0

    # Observed Mean Interbirth Interval (Diagnostic)
    ibis: List[float] = []
    for meta in agent_meta.values():
        bs = meta.get("births", [])
        if len(bs) >= 2:
            for k in range(1, len(bs)):
                if bs[k] > eval_start_tick:
                    ibis.append((bs[k] - bs[k - 1]) / 365.0)
    observed_mean_ibi_years = (sum(ibis) / len(ibis)) if ibis else 0.0

    # Final 5-year Jaccards
    cell_jaccards: List[float] = []
    member_jaccards: List[float] = []
    pair_jaccards: List[float] = []
    jaccard_start = max(2, total_years - 4)
    for y in range(jaccard_start, total_years + 1):
        # Cell-occupancy Jaccard
        c_prev = annual_cell_occupancies.get(y - 1, set())
        c_curr = annual_cell_occupancies.get(y, set())
        c_union = len(c_prev | c_curr)
        cell_jaccards.append((len(c_prev & c_curr) / c_union) if c_union > 0 else 1.0)

        # Member ID Jaccard (consecutive-year overlap of living entity IDs)
        m_prev = annual_living_sets.get(y - 1, set())
        m_curr = annual_living_sets.get(y, set())
        m_union = len(m_prev | m_curr)
        member_jaccards.append((len(m_prev & m_curr) / m_union) if m_union > 0 else 1.0)

        # Co-located pair Jaccard (diagnostic only)
        p_prev = annual_colocated_pairs.get(y - 1, set())
        p_curr = annual_colocated_pairs.get(y, set())
        p_union = len(p_prev | p_curr)
        pair_jaccards.append((len(p_prev & p_curr) / p_union) if p_union > 0 else 1.0)

    mean_cell_jaccard = sum(cell_jaccards) / len(cell_jaccards) if cell_jaccards else 0.0
    mean_member_jaccard = sum(member_jaccards) / len(member_jaccards) if member_jaccards else 0.0
    mean_pair_jaccard = sum(pair_jaccards) / len(pair_jaccards) if pair_jaccards else 0.0

    # Census summary: ready-female without male-in-cell fraction (overall & Years 5-20)
    total_ready_fem_ticks = sum(annual_snapshots[y]["ready_fem_ticks"] for y in range(1, total_years + 1))
    total_unmated_ready_fem_ticks = sum(annual_snapshots[y]["unmated_ready_fem_ticks"] for y in range(1, total_years + 1))
    unmated_ready_frac_pct = (total_unmated_ready_fem_ticks / total_ready_fem_ticks * 100.0) if total_ready_fem_ticks else 0.0

    y5_20_years = [y for y in range(5, min(20, total_years) + 1)]
    y5_20_ready = sum(annual_snapshots[y]["ready_fem_ticks"] for y in y5_20_years)
    y5_20_unmated = sum(annual_snapshots[y]["unmated_ready_fem_ticks"] for y in y5_20_years)
    unmated_ready_y5_20_pct = (y5_20_unmated / y5_20_ready * 100.0) if y5_20_ready else 0.0

    # Structured Penalties and Score Calculation
    def calc_penalty(val: float, low: float, high: float) -> float:
        if low <= val <= high:
            return 0.0
        width = high - low
        if val < low:
            return ((low - val) / width) ** 2
        return ((val - high) / width) ** 2

    s60_low = 1.0 if norm_ver in ("v4_2", "v4_2_1") else 2.0
    p_death_age = calc_penalty(mean_age_at_death_years, 25.0, 50.0)
    p_tfr = calc_penalty(period_tfr, 2.0, 3.5)
    p_gen_time = calc_penalty(generation_time, 20.0, 30.0)
    p_u15 = calc_penalty(mean_u15_share * 100.0, 20.0, 45.0)
    p_s60 = calc_penalty(mean_s60_share * 100.0, s60_low, 12.0)
    base_score = p_death_age + p_tfr + p_gen_time + p_u15 + p_s60

    # Pop range penalty
    if pop_final < 100:
        pop_penalty = (((100 - pop_final) / 10.0) ** 2) * 100.0
    elif pop_final > 300:
        pop_penalty = (((pop_final - 300) / 10.0) ** 2) * 100.0
    else:
        pop_penalty = 0.0

    # Oldest living penalty (hard cap 100y)
    oldest_penalty = 10000.0 if (overall_max_age > 100.0 or oldest_at_death_years > 100.0) else 0.0

    total_score = base_score + pop_penalty + oldest_penalty

    post_y5_years = [y for y in range(6, min(20, total_years) + 1)]
    post_y5_births = [annual_snapshots[y]["births"] for y in post_y5_years]
    post_y5_births_mean = (sum(post_y5_births) / len(post_y5_births)) if post_y5_births else 0.0
    post_y5_births_min = min(post_y5_births) if post_y5_births else 0
    post_y5_births_max = max(post_y5_births) if post_y5_births else 0

    y11_years = [y for y in range(11, total_years + 1)]
    y11_total_deaths = sum(annual_snapshots[y]["deaths"] for y in y11_years)
    y11_starvation_deaths = sum(annual_snapshots[y]["deaths_by_cause"]["starvation"] for y in y11_years)
    y11_starvation_pct = (y11_starvation_deaths / y11_total_deaths * 100.0) if y11_total_deaths > 0 else 0.0
    max_yr_starv_year = max(range(1, total_years + 1), key=lambda yy: annual_snapshots[yy]["starvation_pop_pct"])
    max_yr_starv_pop_pct = annual_snapshots[max_yr_starv_year]["starvation_pop_pct"]

    decade_summary: List[Dict[str, Any]] = []
    fert_span_yr = max(1.0, (fertility_window_end_ticks - maturity_age_ticks) / 365.0)
    for d_idx in range(total_years // 10):
        lo, hi = d_idx * 10 + 1, (d_idx + 1) * 10
        d_births = sum(annual_snapshots[y]["births"] for y in range(lo, hi + 1))
        d_deaths = sum(annual_snapshots[y]["deaths"] for y in range(lo, hi + 1))
        d_wy = sum(annual_snapshots[y]["woman_years_15_44"] for y in range(lo, hi + 1))
        d_tfr = (fert_span_yr * d_births / d_wy) if d_wy > 0 else 0.0
        decade_summary.append({
            "decade": f"Y{lo}-{hi}",
            "population_end": annual_snapshots[hi]["population"],
            "births": d_births,
            "deaths": d_deaths,
            "woman_years": round(d_wy, 2),
            "tfr": round(d_tfr, 2),
        })

    final_state_hash = world.compute_state_hash()
    final_journal_hash = world.event_journal.last_hash

    emergence_v2_result: Dict[str, Any] | None = None
    if run_emergence_v2:
        from genesis.agents.binding import AGENT_NOT_APPLICABLE_EMERGENCE_MEASURES, get_agent_analysis_binding
        from genesis.analysis.metrics import measure_cultural_spread, measure_group, measure_settlement
        from genesis.analysis.params import load_emergence_params

        pre_hash = final_state_hash
        pre_jhash = final_journal_hash
        em_extent = (0, 0, grid_w - 1, grid_h - 1)
        em_cell_size = FixedPoint.from_int(1)
        binding = get_agent_analysis_binding(world_extent=em_extent, cell_size=em_cell_size)
        em_params_v2 = load_emergence_params("v2")
        final_5_samples = emergence_samples[-5:]
        win_start = max(0, total_ticks - 5 * ticks_per_year)
        settlement_v2 = measure_settlement(world, binding=binding, sample_history=final_5_samples, params=em_params_v2)
        group_v1 = measure_group(world, window_start_tick=win_start, window_end_tick=total_ticks, binding=binding)
        culture_v1 = measure_cultural_spread(world, eval_tick=total_ticks, window_start_tick=win_start, binding=binding)
        post_hash = world.compute_state_hash()
        post_jhash = world.event_journal.last_hash
        emergence_v2_result = {
            "binding": {
                "world_extent": list(em_extent),
                "cell_size": str(em_cell_size),
            },
            "sample_years": [s["year"] for s in final_5_samples],
            "state_hash_unchanged": (pre_hash == post_hash and pre_jhash == post_jhash),
            "settlement_v2": settlement_v2,
            "group_status": "NOT_APPLICABLE",
            "group_verdict": group_v1,
            "culture_status": "NOT_APPLICABLE",
            "culture_verdict": culture_v1,
            "not_applicable_reasons": dict(AGENT_NOT_APPLICABLE_EMERGENCE_MEASURES),
        }

    results = {
        "candidate_id": candidate_id,
        "seed": seed,
        "status": "completed",
        "provenance": provenance,
        "final_state_hash": final_state_hash,
        "final_journal_hash": final_journal_hash,
        "initial_population": initial_pop,
        "parameters": {
            "fecundability_ppm": fecundability_ppm,
            "min_ibi_ticks": min_ibi_ticks,
            "min_ibi_years": round(min_ibi_ticks / 365.0, 2),
            "drive_increment": round(drive_increment, 6),
            "reproduction_cooldown": cooldown,
            "food_gate_energy": food_gate_energy,
            "food_gate_biomass": food_gate_biomass,
            "food_gate_hunger_max": food_gate_hunger_max,
            "maturity_age_ticks": maturity_age_ticks,
            "fertility_window_end_ticks": fertility_window_end_ticks,
            "grid_width": grid_w,
            "grid_height": grid_h,
            "plant_count": plant_count,
            "plant_replenishment_per_tick": plant_repl_float,
            "plant_replenishment_mechanism": "deterministic_python_harness_step",
            "mate_seek_prob_per_10000": mate_seek_prob_active,
            "mate_seek_prob_override": mate_seek_prob_override,
            "fecundability_override": fecundability_override,
            "founder_placement": founder_placement,
        },
        "demographics": {
            "mean_age_at_death_years": round(mean_age_at_death_years, 2),
            "mean_age_at_death_pass": 25.0 <= mean_age_at_death_years <= 50.0,
            "generation_time_years": round(generation_time, 2),
            "mean_mother_age_years": round(mean_m_age, 2),
            "mean_father_age_years": round(mean_f_age, 2),
            "generation_time_pass": 20.0 <= generation_time <= 30.0,
            "period_tfr": round(period_tfr, 2),
            "period_tfr_pass": 2.0 <= period_tfr <= 3.5,
            "under_15_share_pct": round(mean_u15_share * 100, 2),
            "under_15_share_pass": 20.0 <= (mean_u15_share * 100) <= 45.0,
            "sixty_plus_share_pct": round(mean_s60_share * 100, 2),
            "sixty_plus_share_pass": s60_low <= (mean_s60_share * 100) <= 12.0,
            "oldest_living_years": round(overall_max_age, 2),
            "oldest_at_death_years": round(oldest_at_death_years, 2),
            "oldest_pass": overall_max_age <= 100.0 and oldest_at_death_years <= 100.0,
            "population_min": min_pop,
            "population_max": max_pop,
            "population_mean": round(mean_pop, 1),
            "population_final": pop_final,
            "population_range_pass": (min_pop >= 100 and max_pop <= 300),
            "post_y5_births_mean_y6_20": round(post_y5_births_mean, 2),
            "post_y5_births_range_y6_20": [post_y5_births_min, post_y5_births_max],
            "post_y5_births_mean_pass": 2.0 <= post_y5_births_mean <= 7.0,
        },
        "year1_mortality_audit": {
            "bands": {
                b: {
                    "founders_t0": y1_band_counts[b],
                    "tick0_hazard_ppm": sorted(founder_tick0_ppm_by_band[b]),
                    "expected_y1_senescence_deaths": round(y1_band_expected[b], 3),
                    "observed_y1_deaths": y1_band_observed[b],
                }
                for b in ["[0,15)", "[15,45)", "[45,70)", "[70,100)", "[100+)"]
            },
            "expected_y1_total": round(sum(y1_band_expected.values()), 3),
            "observed_y1_total": sum(y1_band_observed.values()),
            "first_milestone_transitions": milestone_examples[:10],
        },
        "invariants_and_census": {
            "quota_failures": quota_failures,
            "quota_failures_pass": quota_failures == 0,
            "peak_touches": peak_touches,
            "peak_touches_pass": peak_touches < 1000,
            "peak_agents_per_cell": peak_agents_per_cell,
            "peak_agents_per_cell_pass": peak_agents_per_cell <= 12,
            "total_skipped_agent_ticks": total_skipped_agent_ticks,
            "census_pass": total_skipped_agent_ticks == 0,
            "total_out_of_bounds_agent_ticks": total_out_of_bounds_agent_ticks,
            "peak_out_of_bounds_per_tick": peak_out_of_bounds_per_tick,
            "out_of_bounds_pass": total_out_of_bounds_agent_ticks == 0,
            "max_energy_observed": round(max_energy_observed, 6),
            "energy_cap_pass": max_energy_observed <= 200.0,
            "total_deaths_by_cause": total_deaths_by_cause,
            "starvation_deaths_from_y11": y11_starvation_deaths,
            "total_deaths_from_y11": y11_total_deaths,
            "starvation_pct_from_y11": round(y11_starvation_pct, 2),
            "starvation_pct_from_y11_pass": y11_starvation_pct <= 30.0,
            "starvation_deaths_pass": max_yr_starv_pop_pct <= 10.0,
            "max_yearly_starvation_pop_pct": round(max_yr_starv_pop_pct, 2),
            "max_yearly_starvation_pop_year": max_yr_starv_year,
            "starvation_catastrophe_guard_pass": max_yr_starv_pop_pct <= 10.0,
            "ready_female_ticks_total": total_ready_fem_ticks,
            "unmated_ready_female_ticks_total": total_unmated_ready_fem_ticks,
            "unmated_ready_female_fraction_pct": round(unmated_ready_frac_pct, 2),
            "unmated_ready_female_fraction_y5_20_pct": round(unmated_ready_y5_20_pct, 2),
        },
        "settlement_jaccard_final5y": {
            "cell_jaccard": round(mean_cell_jaccard, 4),
            "cell_jaccard_gating": (norm_ver not in ("v4_2", "v4_2_1")),
            "cell_jaccard_pass": mean_cell_jaccard >= 0.90,
            "member_jaccard": round(mean_member_jaccard, 4),
            "member_jaccard_pass": mean_member_jaccard >= 0.90,
        },
        "score_breakdown": {
            "penalty_death_age": round(p_death_age, 6),
            "penalty_tfr": round(p_tfr, 6),
            "penalty_gen_time": round(p_gen_time, 6),
            "penalty_under_15": round(p_u15, 6),
            "penalty_sixty_plus": round(p_s60, 6),
            "base_score": round(base_score, 6),
            "population_penalty": round(pop_penalty, 6),
            "oldest_penalty": round(oldest_penalty, 6),
            "total_score": round(total_score, 6),
        },
        "diagnostics": {
            "observed_mean_ibi_years": round(observed_mean_ibi_years, 2),
            "colocated_pair_jaccard_diagnostic": round(mean_pair_jaccard, 4),
            "unmated_ready_females_total": unmated_ready_females_count,
            "total_births_post_burnin": total_births_post,
            "total_deaths_post_burnin": len(deaths_post_burnin),
            "mean_death_age_by_cause_all_years": {
                c: (round(sum(vals) / len(vals), 2) if vals else None)
                for c, vals in total_death_ages_by_cause.items()
            },
            "death_age_bands_by_cause": death_age_bands_by_cause,
            "wall_clock_seconds": round(time.time() - t0, 1),
            "decade_summary": decade_summary,
            "annual_snapshots": annual_snapshots,
        },
        "emergence_v2": emergence_v2_result,
    }

    all_targets = [
        results["demographics"]["mean_age_at_death_pass"],
        results["demographics"]["generation_time_pass"],
        results["demographics"]["period_tfr_pass"],
        results["demographics"]["under_15_share_pass"],
        results["demographics"]["sixty_plus_share_pass"],
        results["demographics"]["oldest_pass"],
        results["demographics"]["population_range_pass"],
        results["invariants_and_census"]["quota_failures_pass"],
        results["invariants_and_census"]["peak_touches_pass"],
        results["invariants_and_census"]["peak_agents_per_cell_pass"],
        results["invariants_and_census"]["census_pass"],
        results["invariants_and_census"]["out_of_bounds_pass"],
        results["invariants_and_census"]["energy_cap_pass"],
        results["invariants_and_census"]["starvation_catastrophe_guard_pass"],
        results["settlement_jaccard_final5y"]["member_jaccard_pass"],
    ]
    if norm_ver not in ("v4_2", "v4_2_1"):
        all_targets.append(results["settlement_jaccard_final5y"]["cell_jaccard_pass"])
    results["all_targets_pass"] = all(all_targets)

    print("\n" + "=" * 80, flush=True)
    print(f"RESULTS SUMMARY FOR {candidate_id} (SEED {seed}, {total_years}y):", flush=True)
    print(f"  Mean Death Age:     {results['demographics']['mean_age_at_death_years']}y (Target 25-50y) -> {'PASS' if results['demographics']['mean_age_at_death_pass'] else 'FAIL'}")
    print(f"  Generation Time:    {results['demographics']['generation_time_years']}y [Mother: {results['demographics']['mean_mother_age_years']}y, Father: {results['demographics']['mean_father_age_years']}y] (Target 20-30y) -> {'PASS' if results['demographics']['generation_time_pass'] else 'FAIL'}")
    print(f"  Period TFR:         {results['demographics']['period_tfr']} (Target 2.0-3.5) -> {'PASS' if results['demographics']['period_tfr_pass'] else 'FAIL'}")
    print(f"  Under-15 Share:     {results['demographics']['under_15_share_pct']}% (Target 20-45%) -> {'PASS' if results['demographics']['under_15_share_pass'] else 'FAIL'}")
    print(f"  Share 60+:          {results['demographics']['sixty_plus_share_pct']}% (Target {s60_low:g}-12%) -> {'PASS' if results['demographics']['sixty_plus_share_pass'] else 'FAIL'}")
    print(f"  Oldest Living:      {results['demographics']['oldest_living_years']}y (Target <= 100y) -> {'PASS' if results['demographics']['oldest_pass'] else 'FAIL'}")
    print(f"  Pop Range:          [{results['demographics']['population_min']}, {results['demographics']['population_max']}], Final={results['demographics']['population_final']} (Target 100-300) -> {'PASS' if results['demographics']['population_range_pass'] else 'FAIL'}")
    print(f"  Births Y6-20 Mean:  {results['demographics']['post_y5_births_mean_y6_20']}/yr (Target 2-7/yr; yearly range [{post_y5_births_min}, {post_y5_births_max}]) -> {'PASS' if results['demographics']['post_y5_births_mean_pass'] else 'FAIL'}")
    print(f"  Quota Failures:     {results['invariants_and_census']['quota_failures']} (Target == 0) -> {'PASS' if results['invariants_and_census']['quota_failures_pass'] else 'FAIL'}")
    print(f"  Peak Touches:       {results['invariants_and_census']['peak_touches']} (Target < 1000) -> {'PASS' if results['invariants_and_census']['peak_touches_pass'] else 'FAIL'}")
    print(f"  Peak/Cell:          {results['invariants_and_census']['peak_agents_per_cell']} (Target <= 12) -> {'PASS' if results['invariants_and_census']['peak_agents_per_cell_pass'] else 'FAIL'}")
    print(f"  Census Skips:       {results['invariants_and_census']['total_skipped_agent_ticks']} (Target == 0) -> {'PASS' if results['invariants_and_census']['census_pass'] else 'FAIL'}")
    print(f"  Out-of-Bounds:      {results['invariants_and_census']['total_out_of_bounds_agent_ticks']} (Target == 0) -> {'PASS' if results['invariants_and_census']['out_of_bounds_pass'] else 'FAIL'}")
    print(f"  Starvation Deaths:  {results['invariants_and_census']['total_deaths_by_cause']['starvation']} (De:{results['invariants_and_census']['total_deaths_by_cause']['dehydration']}, Se:{results['invariants_and_census']['total_deaths_by_cause']['senescence']}; Y11+={y11_starvation_deaths}/{y11_total_deaths}={y11_starvation_pct:.2f}% diag; MaxYrPop={max_yr_starv_pop_pct:.2f}%@Y{max_yr_starv_year} <=10%) -> {'PASS' if results['invariants_and_census']['starvation_catastrophe_guard_pass'] else 'FAIL'}")
    print(f"  Unmated Ready Fem:  {results['invariants_and_census']['unmated_ready_female_fraction_pct']}% overall, {results['invariants_and_census']['unmated_ready_female_fraction_y5_20_pct']}% (Y5-20)")
    print(f"  Max Energy:         {results['invariants_and_census']['max_energy_observed']} (Cap <= 200.0) -> {'PASS' if results['invariants_and_census']['energy_cap_pass'] else 'FAIL'}")
    if norm_ver in ("v4_2", "v4_2_1"):
        print(f"  Cell Jaccard:       {results['settlement_jaccard_final5y']['cell_jaccard']} (Diagnostic only; retired as gate on 20x20)")
    else:
        print(f"  Cell Jaccard:       {results['settlement_jaccard_final5y']['cell_jaccard']} (Target >= 0.90) -> {'PASS' if results['settlement_jaccard_final5y']['cell_jaccard_pass'] else 'FAIL'}")
    print(f"  Member Jaccard:     {results['settlement_jaccard_final5y']['member_jaccard']} (Target >= 0.90) -> {'PASS' if results['settlement_jaccard_final5y']['member_jaccard_pass'] else 'FAIL'}")
    print(f"  Final State Hash:   {final_state_hash}")
    print(f"  Final Journal Hash: {final_journal_hash}")
    print(f"  STRUCTURED SCORE:   Total = {results['score_breakdown']['total_score']:.6f} (Base: {results['score_breakdown']['base_score']:.6f}, PopPen: {results['score_breakdown']['population_penalty']:.6f}, OldestPen: {results['score_breakdown']['oldest_penalty']:.6f})")
    print(f"  OVERALL VERDICT:    {'ALL TARGETS PASSED' if results['all_targets_pass'] else 'TARGETS FAILED'}")
    print("=" * 80, flush=True)

    # Save final completed run artifact under experiments/
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Saved run artifact to {out_file}", flush=True)

    return results


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("seed", nargs="?", type=int, default=101)
    ap.add_argument("candidate_id", nargs="?", default="C-01")
    ap.add_argument("min_ibi_ticks", nargs="?", type=int, default=1000)
    ap.add_argument("--fecundability", type=int, default=1200)
    ap.add_argument("--food-energy", type=float, default=150.0)
    ap.add_argument("--fert-end", type=int, default=16425)
    ap.add_argument("--cooldown", type=int, default=None)
    ap.add_argument("--years", type=int, default=100)
    ap.add_argument("--log-every", type=int, default=10)
    ap.add_argument("--nominal", action="store_true")
    ap.add_argument("--calibration", action="store_true")
    ap.add_argument("--holdout", action="store_true")
    ap.add_argument("--emergence-v2", action="store_true")
    ap.add_argument("--version", required=True, help="Explicit ruleset version (e.g. v4, v4_1, v4_2, v4_2_1)")
    ap.add_argument("--initial-pop", type=int, default=150)
    ap.add_argument("--output", default=None)
    ap.add_argument("--mate-seek-prob", type=int, default=None)
    ap.add_argument("--fecundability-override", type=int, default=None)
    ap.add_argument("--pilot", action="store_true")
    args = ap.parse_args()
    run_calibration_simulation(
        seed=args.seed,
        candidate_id=args.candidate_id,
        min_ibi_ticks=args.min_ibi_ticks,
        fecundability_ppm=args.fecundability,
        food_gate_energy=args.food_energy,
        fertility_window_end_ticks=args.fert_end,
        log_interval_years=args.log_every,
        total_years=args.years,
        nominal_mode=args.nominal,
        initial_pop=args.initial_pop,
        cooldown_ticks=args.cooldown,
        calibration_mode=args.calibration,
        version=args.version,
        holdout_mode=args.holdout,
        run_emergence_v2=args.emergence_v2,
        output_path=args.output,
        mate_seek_prob_override=args.mate_seek_prob,
        pilot_mode=args.pilot,
        fecundability_override=args.fecundability_override,
    )

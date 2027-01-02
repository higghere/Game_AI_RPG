"""GENESIS Phase 4 Strict Ordered Gate Pipeline (G1-G10).

Orchestrates deterministic validation of a single GRL rule proposal, halting at the
first failing gate and returning a complete structured record for audit and retry feedback.
Zero external dependencies (stdlib only).
"""

from __future__ import annotations

import platform
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from genesis.grl.ast import RuleDefinition, rule_to_canonical_dict
from genesis.grl.serializer import GRLSerializer
from genesis.persistence.hasher import compute_canonical_hash
from genesis.proposer.evaluator import (
    gate_g5_existing_tests,
    gate_g6_non_vacuity,
    gate_g7_mass_conservation,
    gate_g8_determinism,
    gate_g9_screening,
    gate_g10_confirmation,
)
from genesis.proposer.params import compute_canonical_params_hash
from genesis.proposer.policy import (
    GateResult,
    gate_g1_schema_parse,
    gate_g2_policy,
    gate_g3_ops_n12,
    gate_g4_structural,
    gate_g4b_binding_safety,
)


def _git_head() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except Exception:
        return "unknown"


def evaluate_proposal(
    proposal_id: str,
    raw_input: Any,
    proposer_params: Dict[str, Any],
    *,
    skip_g5_subprocess: bool = True,
    stop_after_gate: Optional[str] = None,
    run_fn: Optional[Callable[[int, Dict[str, Any], Optional[RuleDefinition]], Dict[str, Any]]] = None,
    control_fn: Optional[Callable[[int, Dict[str, Any]], Dict[str, Any]]] = None,
    allow_non_spatial_noop: bool = False,
    enable_binding_safety_gate: bool = False,
) -> Dict[str, Any]:
    """Run G1-G10 in strict order, stopping at the first failure (or stop_after_gate)."""
    gates: List[Dict[str, Any]] = []
    parsed_rule: Optional[RuleDefinition] = None
    verdict = "REJECTED"
    failing_gate: Optional[str] = None
    failing_code: Optional[str] = None

    def _record(res: GateResult) -> bool:
        nonlocal failing_gate, failing_code
        gates.append(res.to_dict())
        if not res.passed:
            failing_gate = res.gate_id
            failing_code = res.reason_code
            return False
        return True

    # G1
    g1, parsed_rule = gate_g1_schema_parse(raw_input)
    if _record(g1) and stop_after_gate != "G1_SCHEMA_PARSE" and parsed_rule is not None:
        # G2
        g2 = gate_g2_policy(parsed_rule, proposer_params, allow_non_spatial_noop=allow_non_spatial_noop)
        if _record(g2) and stop_after_gate != "G2_POLICY":
            # Optional NEW Stage 3b static binding-safety rejection condition (before G3 runtime fixture)
            binding_ok = True
            if enable_binding_safety_gate:
                g4b = gate_g4b_binding_safety(parsed_rule)
                binding_ok = _record(g4b)
                if binding_ok and stop_after_gate == "G4B_STATIC_BINDING_SAFETY":
                    verdict = "PASSED_TO_STOP_GATE"
                    binding_ok = False
            if binding_ok:
                # G3
                g3 = gate_g3_ops_n12(parsed_rule, proposer_params)
                if _record(g3) and stop_after_gate != "G3_STATIC_AND_MEASURED_OPS_N12":
                    # G4
                    g4 = gate_g4_structural(parsed_rule, proposer_params)
                    if _record(g4) and stop_after_gate != "G4_STRUCTURAL_LOOPS_NO_RECURSION":
                        # G5
                        g5 = gate_g5_existing_tests(parsed_rule, proposer_params, skip_subprocess=skip_g5_subprocess)
                        if _record(g5) and stop_after_gate != "G5_EXISTING_TESTS_GREEN":
                            # G6
                            g6 = gate_g6_non_vacuity(parsed_rule, proposer_params)
                            if _record(g6) and stop_after_gate != "G6_NON_VACUITY_FIXTURE":
                                # G7
                                g7 = gate_g7_mass_conservation(parsed_rule, proposer_params)
                                if _record(g7) and stop_after_gate != "G7_MASS_CONSERVATION_EXACT":
                                    # G8
                                    g8 = gate_g8_determinism(parsed_rule, proposer_params)
                                    if _record(g8) and stop_after_gate != "G8_DETERMINISM_AND_SAVE_RELOAD":
                                        # G9
                                        g9 = gate_g9_screening(parsed_rule, proposer_params, run_fn=run_fn, control_fn=control_fn)
                                        if _record(g9) and stop_after_gate != "G9_SCREENING_30Y_3SEEDS":
                                            # G10
                                            g10 = gate_g10_confirmation(parsed_rule, proposer_params, run_fn=run_fn, control_fn=control_fn)
                                            if _record(g10):
                                                verdict = "ACCEPTED_CANDIDATE"
                                        elif stop_after_gate == "G9_SCREENING_30Y_3SEEDS" and g9.passed:
                                            verdict = "PASSED_TO_STOP_GATE"
                                    elif stop_after_gate == "G8_DETERMINISM_AND_SAVE_RELOAD" and g8.passed:
                                        verdict = "PASSED_TO_STOP_GATE"
                                elif stop_after_gate == "G7_MASS_CONSERVATION_EXACT" and g7.passed:
                                    verdict = "PASSED_TO_STOP_GATE"
                            elif stop_after_gate == "G6_NON_VACUITY_FIXTURE" and g6.passed:
                                verdict = "PASSED_TO_STOP_GATE"
                        elif stop_after_gate == "G5_EXISTING_TESTS_GREEN" and g5.passed:
                            verdict = "PASSED_TO_STOP_GATE"
                    elif stop_after_gate == "G4_STRUCTURAL_LOOPS_NO_RECURSION" and g4.passed:
                        verdict = "PASSED_TO_STOP_GATE"
                elif stop_after_gate == "G3_STATIC_AND_MEASURED_OPS_N12" and g3.passed:
                    verdict = "PASSED_TO_STOP_GATE"
        elif stop_after_gate == "G2_POLICY" and g2.passed:
            verdict = "PASSED_TO_STOP_GATE"
    elif stop_after_gate == "G1_SCHEMA_PARSE" and g1.passed:
        verdict = "PASSED_TO_STOP_GATE"

    human_review: Optional[Dict[str, Any]] = None
    if verdict == "ACCEPTED_CANDIDATE":
        g10_gate = next((g for g in gates if g["gate_id"] == "G10_PAIRED_CONFIRMATION_30Y_8SEEDS"), None)
        if g10_gate is not None:
            det = g10_gate.get("details", {})
            ctrl_runs = det.get("ctrl", [])
            rule_runs = det.get("rule", [])
            n_c = max(1, len(ctrl_runs))
            n_r = max(1, len(rule_runs))
            c_ad = sum(c.get("adult_starvation_15plus", 0) for c in ctrl_runs)
            r_ad = sum(r.get("adult_starvation_15plus", 0) for r in rule_runs)
            c_nb = sum(c.get("newborn_starvation", 0) for c in ctrl_runs)
            r_nb = sum(r.get("newborn_starvation", 0) for r in rule_runs)
            c_aa = sum(c.get("all_starvation", 0) for c in ctrl_runs)
            r_aa = sum(r.get("all_starvation", 0) for r in rule_runs)
            c_sen = sum(c.get("senescence_deaths", 0) for c in ctrl_runs)
            r_sen = sum(r.get("senescence_deaths", 0) for r in rule_runs)
            c_b = sum(c.get("births", 0) for c in ctrl_runs)
            r_b = sum(r.get("births", 0) for r in rule_runs)
            c_mp = sum(c.get("mean_population_raw", 0) for c in ctrl_runs) / (n_c * 1_000_000)
            r_mp = sum(r.get("mean_population_raw", 0) for r in rule_runs) / (n_r * 1_000_000)
            c_fp = sum(c.get("final_population", 0) for c in ctrl_runs) / n_c
            r_fp = sum(r.get("final_population", 0) for r in rule_runs) / n_r
            c_mda = sum(c.get("mean_age_at_death_ticks_raw", 0) for c in ctrl_runs) / (n_c * 365 * 1_000_000)
            r_mda = sum(r.get("mean_age_at_death_ticks_raw", 0) for r in rule_runs) / (n_r * 365 * 1_000_000)
            human_review = {
                "status": "PENDING_HUMAN_MERGE_REVIEW",
                "reallocation_warning": (r_ad > c_ad),
                "note": (
                    "Adult starvation (15+) increased relative to control — inspect whether this rule "
                    "reallocates mortality from newborns to adults under fixed K."
                    if r_ad > c_ad
                    else "Adult starvation (15+) did not increase relative to control."
                ),
                "primary_metric": {
                    "relative_reduction_pct": det.get("relative_reduction_pct"),
                    "p_value": det.get("permutation", {}).get("p_value_str"),
                    "p_num": det.get("permutation", {}).get("p_numerator"),
                    "p_den": det.get("permutation", {}).get("p_denominator"),
                },
                "diagnostic_table": {
                    "adult_starvation_15plus": {"control": c_ad, "rule": r_ad, "delta": r_ad - c_ad},
                    "newborn_starvation_lt1y": {"control": c_nb, "rule": r_nb, "delta": r_nb - c_nb},
                    "all_age_starvation": {"control": c_aa, "rule": r_aa, "delta": r_aa - c_aa},
                    "senescence_deaths": {"control": c_sen, "rule": r_sen, "delta": r_sen - c_sen},
                    "births": {"control": c_b, "rule": r_b, "delta": r_b - c_b},
                    "mean_population": {"control": round(c_mp, 2), "rule": round(r_mp, 2), "delta": round(r_mp - c_mp, 2)},
                    "mean_final_population": {"control": round(c_fp, 2), "rule": round(r_fp, 2), "delta": round(r_fp - c_fp, 2)},
                    "mean_age_at_death_years": {"control": round(c_mda, 2), "rule": round(r_mda, 2), "delta": round(r_mda - c_mda, 2)},
                },
                "sealed_check_required": True,
                "sealed_seeds": proposer_params["evaluation"]["final_sealed_seeds"],
            }

    canonical_rule = rule_to_canonical_dict(parsed_rule) if parsed_rule else None
    ast_hash = compute_canonical_hash(canonical_rule) if canonical_rule else None
    return {
        "proposal_id": proposal_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "task_spec_hash": compute_canonical_params_hash(proposer_params["task_spec"]),
        "proposer_params_hash": compute_canonical_params_hash(proposer_params),
        "baseline_params_hash": proposer_params["base_world"]["baseline_params_sha256"],
        "parsed_rule_canonical": canonical_rule,
        "parsed_rule_ast_hash": ast_hash,
        "serialized_rule_text": GRLSerializer().format_rule(parsed_rule) if parsed_rule else None,
        "gates": gates,
        "failing_gate": failing_gate,
        "failing_code": failing_code,
        "verdict": verdict,
        "human_review": human_review,
        "provenance": {
            "git_commit": _git_head(),
            "python_version": sys.version,
            "os_platform": platform.platform(),
        },
    }

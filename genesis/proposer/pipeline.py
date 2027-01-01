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

    return {
        "proposal_id": proposal_id,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "task_spec_hash": compute_canonical_params_hash(proposer_params["task_spec"]),
        "proposer_params_hash": compute_canonical_params_hash(proposer_params),
        "baseline_params_hash": proposer_params["base_world"]["baseline_params_sha256"],
        "parsed_rule_canonical": rule_to_canonical_dict(parsed_rule) if parsed_rule else None,
        "serialized_rule_text": GRLSerializer().format_rule(parsed_rule) if parsed_rule else None,
        "gates": gates,
        "failing_gate": failing_gate,
        "failing_code": failing_code,
        "verdict": verdict,
        "provenance": {
            "git_commit": _git_head(),
            "python_version": sys.version,
            "os_platform": platform.platform(),
        },
    }

# GENESIS Phase 4 — Pre-Registration: Stage 3b (Second Trial — NOT YET RUN)

**Trial number:** **Second trial (Stage 3b).** Stage 3 (`0 / 20` accepted, commit `8da3f11`) remains frozen as the final result of the first trial.  
**Bundled-change disclosure:** **Several changes are bundled together** in Stage 3b (informed by Stage 3's `0/20` result), **so any improvement cannot be attributed to any single change.**  
**Sealed seeds:** **`401–408` remain UNUSED and sealed.**

---

## 1. Authorized Frozen-Code Exception (ONLY Change in Frozen Directories)

- **`genesis/grl/interpreter.py`:** human-authorized exception making `None` operands in ordered comparisons (`LESS_THAN`, `LESS_THAN_OR_EQUAL`, `GREATER_THAN`, `GREATER_THAN_OR_EQUAL`) and `HAS_RELATIONSHIP` (`source`/`target`) raise **`GRLExecutionError`** (logged as `rule_execution_failed`, clean rollback, returns `(False, msg)` instead of re-raising `InternalRuntimeError`). Nothing else in frozen code was modified.
- **Stage 3 `S3_ARMA_05` diagnosis (recorded result untouched):** `S3_ARMA_05` failed at `step=27`, `tick=10977` on `rule_execution_failed` with **`error_type = 'PropertyValueOutOfBoundsError'`** (`Property 'energy' value -1.000000 < min 0.000000`), **not** a real quota breach. In `genesis/proposer/evaluator.py`, quota breaches (`QuotaExceededError` → `SCREENING_QUOTA_FAILURE`) and runtime errors (other `rule_execution_failed` / `internal_runtime_error` / caught `InternalRuntimeError` → **`SCREENING_RUNTIME_ERROR`**) now have separate reason codes.

---

## 2. Bundled Changes (All Explicit & Logged)

1. **New rejection condition (NOT an unchanged gate): `G4B_STATIC_BINDING_SAFETY`** (`genesis/proposer/policy.py`, enabled via `enable_binding_safety_gate=True` in `pipeline.py`):
   - `UNBOUND_VAR_IN_PRECONDITIONS`
   - `UNBOUND_VAR_IN_SELECTOR_FILTER`
   - `UNGUARDED_FIND_RESULT_USE` (requires enclosing `IF` checking `NOT_EQUALS(GET_PROPERTY(<var>, "id"), "0")`, or `EQUALS(..., "0")` else-branch; recognizes eager `AND`/`OR` does NOT short-circuit)
   - `UNBOUND_VAR_REF`
   - Verified to accept **both renamed oracle rules** and correctly guarded `FIND_ENTITY` use.
2. **More specific retry feedback:** `G4B` returns exact AST `path`, offending `variable`, `phase`, and actionable `hint`; `G3`/`G6`/`G7`/`G8` return structured `FIXTURE_EXECUTION_FAILED`.
3. **New prompt file ([`docs/proposer-stage3b-prompt.md`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/docs/proposer-stage3b-prompt.md), keeping v3 frozen):** adds neutral mechanics for binding order (`preconditions` before `target_selector`), empty-`FIND_ENTITY` behavior (`None`, `id → 0`, eager `AND`/`OR`, nested `IF`), and property bounds checks. Arm B stays exact base + the same single pre-registered sentence.
4. **Harness runtime safety (`evaluator.py`):** catches `InternalRuntimeError` around `world.advance_tick()` and splits `SCREENING_RUNTIME_ERROR` from `SCREENING_QUOTA_FAILURE`.
5. **Context size:** **`--ctx-size 8192`** (matching Stage 3).

---

## 3. Protocol, Unchanged Gate Thresholds & Seeds

- **Prompt v4 (`docs/proposer-stage3b-prompt.md`, LF SHA-256):** **`3eb40f0ab1b5e806d006b0f31960c6fb7667f25bf446b6d3d18d2f166ceba499`**
- **Active params (unchanged thresholds):** `proposer_params_v6.json` (`7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125`).
- **Grammar (unchanged):** GBNF v2 (`8f828f0b2efca0548656a96300086eb18e0b65a581660a6df3d1f223d7678858`).
- **Model:** `Qwen2.5-7B-Instruct-Q4_K_M.gguf` (`65b8fcd92af6b4fefa935c625d1ac27ea29dcb6ee14589c55a8f115ceaaa1423`).
- **Sampling:** `temperature = 0.7`, `top_p = 0.9`, `n_predict = 2048`, `--ctx-size 8192`, `cache_prompt = False`, max `3` correction retries (`stride = 100`).
- **New disjoint seeds:** pilot `20272101..20272110` (`10` outputs, `G1`/truncation/ctx check only); future 20-proposal trial `20272001..20272020` (Arm A `1–10`, Arm B `11–20`).
- **Duplicate policy & stop rule:** unchanged from Stage 3 (duplicate counts as `1` of `10`, evaluated once, not resampled; if `0/20` accepted across both arms, report and stop).
- **Controls:** cached `4×` decorrelated `1%` symmetric random-walk controls (`111–121`).

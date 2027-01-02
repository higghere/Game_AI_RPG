# GENESIS Alpha — Phase 4 Design Specification: LLM Rule Proposer

**Phase:** Phase 4 (Last Alpha Capability — Stage 2 Implemented, Gates Only, No LLM)  
**Starting Tag:** `phase3h-closeout` (`f2b3ed2`)  
**Stage 1 Params (Frozen):** [`genesis/proposer/data/proposer_params_v1.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/data/proposer_params_v1.json) (`51156d13253c1f1091b82720f44ddfd057a88658c9e9c6f7c1295f14ad21089a`)  
**Stage 2 Params (Active, Pinned):** [`genesis/proposer/data/proposer_params_v2.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/data/proposer_params_v2.json)  
**Canonical `v2` Params SHA-256:** `16f5489a8166c0c75f1de32065a13d98868f8997f36a7aeacd8d74973104c843`  
**Task Spec `v2` SHA-256:** `6b3f4cba8251a229e22cc9e4421eb2fd82c6259e4e9295c0193575c593909428`  

---

## 1. Purpose, Trust Boundary & Stage Plan

Phase 4 demonstrates that a **local, quantized LLM running outside the simulation trust boundary** can propose a declarative GRL rule (`LLM_*`) that the frozen Layer 1 runtime accepts and that **measurably improves a pre-registered world metric** on paired seeds.

- **Acceptance rests solely on simulation state and deterministic gates**, never on the model's rationale or self-description.
- **Zero-trust model boundary:** The LLM is never given Python execution, shell access, file write access, internet access, or API keys. It runs as a separate local server process on `127.0.0.1` / `localhost`, called via Python standard library HTTP (`urllib.request`) only. If only a remote model is available at Stage 3, execution stops and asks the human operator.
- **Accepted rules are data proposals only:** An accepted rule is emitted into a new derived ruleset directory (`rules_v4_2_1_llm_<id>/`) and a new params file (`agents_params_v4_2_1_llm_<id>.json`) with its own SHA-256 hash. It is never auto-merged; a human merges it.
- **Package & zero-dependency boundaries:** Only new package `genesis/proposer/` plus `docs/`, `tests/`, and `experiments/` are touched. `genesis/core/`, `genesis/substrate/`, `genesis/grl/`, `genesis/analysis/`, `genesis/ecosystem/`, and all existing `genesis/agents/` rulesets/params (`v1`–`v4_2_1`) remain **unmodified**. `genesis/` keeps zero external dependencies.

### Three-Stage Hard-Gate Plan
1. **Stage 1 (approved with changes):** Design spec + hash-pinned `proposer_params_v1.json`.
2. **Stage 2 (active, no LLM):** Updated `proposer_params_v2.json` (`Y30` snapshot branching, `30y` windows, `p ≤ 0.01`, sealed `401–408`, exact backed-transfer & `≤ 2`-cell displacement policy, null-rule false-accept check, oracle rule end-to-end). Deterministic gate pipeline `G1`–`G10` + `6` good and `21` bad hand-written proposals. **Stop for review.**
3. **Stage 3 (pending machine/model confirmation):** Connect a local 4-bit quantized model fitting VRAM (`≤ 16 GB` cap; observed host GPU is `12 GB`), run the pre-registered `≤ 20`-proposal budget, and evaluate any candidate once on sealed seeds `401–408`. **Stop for review.**

---

## 2. Frozen Task Specification, Equilibrium Window & Power Analysis

**Task ID:** `phase4_reduce_newborn_starvation_v2` (hash `6b3f4cba8251a229e22cc9e4421eb2fd82c6259e4e9295c0193575c593909428`, frozen before any model call)

> In the **`v4_2_1` `20×20` world** (`400` uniform plants, `r = 0.131250`, total supply `52.500000`/tick, `params_sha256 = 1538db1ccd45d1d6655a8ec79445ba2029db9bb4a64382c4195f9e1c6db5c1fb`), branch paired trials from a **saved Year-30 equilibrium snapshot per seed** (created once with unmodified `v4_2_1`) and evaluate over a **30-year window (`Y31–60`, ticks `10,950 → 21,900`)**. Propose a single declarative GRL rule (`LLM_*`) that achieves **`≥ 40.000000%` relative reduction in newborn starvation deaths (`age_ticks < 365`) per 100 births** with exact one-sided paired sign-flip permutation **`p ≤ 0.010000`** on `8` confirmation seeds (`114–121`), while passing every guard metric and invariant.

### Historical `Y31–60` Baseline (10 Existing 100y `v4_2_1` Runs)

| Metric (`Y31–60`, 30y Equilibrium Window) | Mean | SD | Range `[min, max]` |
|:---|:---:|:---:|:---:|
| Births | `153.2` | `8.7` | `[144, 169]` |
| All-age starvation deaths | `37.9` | `14.6` | `[19, 63]` |
| All-age starvation / 100 births | `24.41` | `8.37` | `[13.19, 39.38]` |
| Estimated newborn `<1y` starvation (`60.3%` share from `H421` single-death yrs) | `~22.8` | — | `~14.71 / 100B` |

### Statistical Power Estimate (`n = 8` Pairs, Exact Sign-Flip, One-Sided `p ≤ 0.01` = `≤ 2/256`)

*Assumptions:* Independent Poisson counts per seed for control (`λ_c`) and rule (`λ_t = (1 − r) λ_c`), `2,000` Monte Carlo replicates, `seed = 20270101`. (Positive pairing correlation from shared Year-30 snapshots will generally improve power relative to independent Poisson.)

| Window / Baseline `λ_c` | True Reduction | `P(p ≤ 0.01)` | `P(p ≤ 0.01 AND obs ≥ 40%)` |
|:---|:---:|:---:|:---:|
| Old `Y1–15` (`~2.2` nb deaths/seed) | `40%` / `60%` | `4.8%` / `13.9%` | `4.8%` / `13.9%` |
| **`Y31–60` (`~22.8` nb deaths/seed)** | **`40%`** | `77.2%` | **`47.1%`** |
| **`Y31–60` (`~22.8` nb deaths/seed)** | **`50%`** | `94.1%` | **`89.1%`** |
| **`Y31–60` (`~22.8` nb deaths/seed)** | **`60%`** | `99.5%` | **`99.5%`** |
| **`Y31–60` (`~22.8` nb deaths/seed)** | **`70%`** | `100.0%` | **`100.0%`** |
| `Y31–60` conservative (`18.0` nb deaths/seed) | `50%` / `60%` | `87.3%` / `97.5%` | `82.1%` / `97.4%` |

---

## 3. Proposal Format, Closed Grammar & Retry Protocol

- **Format:** **JSON AST only** — strict decimal strings for `INT64` and `FIXED_POINT` literals.
- **Grammar Builder ([`genesis/proposer/grammar.py`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/grammar.py)):** Derived dynamically from `GRLParser`, live `world.schema_registry`, live `world.resources`, and `proposer_params_v2.json`.
- **Retries:** At most **`3` correction retries** fed strictly by structured `{gate_id, reason_code, details}` errors.

---

## 4. Exact Backed-Transfer & Displacement Policy (`G2` Static + Runtime Audit)

Because **energy is outside the closed mass ledger**, mass conservation alone (`ΔM == 0`) cannot catch unbacked energy creation or hunger erasure. Phase 4 `v2` enforces **exact exchange-rate inequalities** anchored to `v4_2_1` physiology (`AR_04_EAT`: `10.0` autotroph biomass → `+40.0` energy & `-40.0` hunger; `AR_03_DRINK`: `2.0` `soil_water` → `-50.0` thirst):

For every `LLM_*` rule invocation over all touched entities (including 1-hop relationship-linked entities in other cells when traversed via `incoming_relationships`/`outgoing_relationships`; cross-cell transfers are not prohibited by policy or params), let `ΔB_food` be autotroph biomass consumed (`≥ 0`) and `ΔW_water` be `soil_water` consumed (`≥ 0`):

1. **Energy conservation:** $\sum_i \Delta E_i \le 4.000000 \times \Delta B_{\text{food}}$ (without food consumption: **net energy change `≤ 0`**).
2. **Hunger-relief conservation:** $\sum_i (-\Delta H_i) \le 4.000000 \times \Delta B_{\text{food}}$ (without food consumption: **net hunger relief `≤ 0`**; setting newborn `hunger = 0` is rejected).
3. **Thirst-relief conservation:** $\sum_i (-\Delta T_i) \le 25.000000 \times \Delta W_{\text{water}}$ (without water consumption: **net thirst relief `≤ 0`**).
4. **Exact biomass conservation:** $\sum_i \Delta B_i + \Delta \text{detritus} + \Delta \text{soil\_water} + \Delta \text{soil\_minerals} \equiv 0.000000$.
5. **Displacement cap:** Every agent movement obeys Chebyshev distance $\max(|\Delta x|, |\Delta y|) \le 2$ cells per tick. Raw `SET_PROPERTY cell_x/cell_y` outside a valid grid-edge clamp (`<0 → 0/1`, `>19 → 18/19`) is rejected as `CELL_TELEPORT_EXCEEDED`.

**Enforcement layers:** Static AST check in `G2_POLICY` rejects rules lacking a backing debit or exceeding step `2`; an in-process wrapper (`install_llm_audit_wrapper` in [`evaluator.py`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/evaluator.py)) checks the exact inequalities above on every single `LLM_*` invocation at runtime (`G6`, `G7`, `G9`, `G10`), catching sneaky token-debit exploits (e.g., `-1` parent energy, `+50` child energy).

---

## 5. Deterministic 10-Gate Pipeline (`G1`–`G10`)

| Order | Gate ID | Check Specification | Primary Reason Codes |
|:---:|:---|:---|:---|
| 1 | `G1_SCHEMA_PARSE` | Strict JSON decode, stringified `INT64`/`FIXED_POINT` check, `GRLParser.parse_rule()`. | `INVALID_JSON`, `UNSTRINGIFIED_NUMERIC_LITERAL`, `UNKNOWN_KEY`, `INVALID_LIMIT`, `PARSE_ERROR` |
| 2 | `G2_POLICY` | `LLM_` prefix; `priority ∈ [30, 79]`; `spatial_partitioned == true`; no `spatial_cell`; `limit ∈ [1, 12]`; `target == "agent"`; lookup `∈ {"agent", "autotroph"}`; 7 writable / 27 forbidden `agent` properties; `autotroph.biomass` decrement-only; `parent_of` read-only; forbidden `CREATE_ENTITY`/`DESTROY_ENTITY`/`SCHEDULE_EVENT`; static backed-transfer & `≤ 2`-cell displacement checks. | `BAD_RULE_ID_PREFIX`, `PRIORITY_OUT_OF_BAND`, `SELECTOR_LIMIT_EXCEEDED`, `FORBIDDEN_WRITE_PROPERTY`, `FORBIDDEN_EFFECT_OP`, `UNBACKED_ENERGY_INJECTION`, `UNBACKED_HUNGER_ERASURE`, `UNBACKED_THIRST_ERASURE`, `CELL_TELEPORT_EXCEEDED` |
| 3 | `G3_STATIC_AND_MEASURED_OPS_N12` | Static estimate + measured `GRLInterpreter` ops on a 12-agent single-cell fixture (`≤ 256` ops; `max_scan`/`max_iterations`/`max_elements ≤ 12`). | `MEASURED_OPS_EXCEEDED_N12`, `FIXTURE_EXECUTION_FAILED` |
| 4 | `G4_STRUCTURAL_LOOPS_NO_RECURSION` | `GRLValidator.validate_rule()`: `max_loop_depth ≤ 4`, zero recursion/subrule calls. | `LOOP_DEPTH_EXCEEDED`, `RECURSION_FORBIDDEN` |
| 5 | `G5_EXISTING_TESTS_GREEN` | Fast regression suite (`SKIP_SLOW_TESTS=1`) passes with candidate loaded alongside `v4_2_1`. | `REGRESSION_TEST_FAILED` |
| 6 | `G6_NON_VACUITY_FIXTURE` | Fires on hungry `<1y` newborn + co-located parent (`parent_of`) + `autotroph` fixture, produces non-zero simulation state delta, and passes runtime backed-transfer & displacement audit. | `RULE_NEVER_MATCHED`, `VACUOUS_NO_EFFECT`, `UNBACKED_ENERGY_INJECTION`, `MASS_DRIFT_NONZERO` |
| 7 | `G7_MASS_CONSERVATION_EXACT` | `500`-tick closed world (no external replenishment): `|M(t) − M(0)| == 0.000000` every tick. | `MASS_DRIFT_NONZERO` |
| 8 | `G8_DETERMINISM_AND_SAVE_RELOAD` | `500` ticks twice + save/reload at tick `250`: bit-identical full state hash and journal hash. | `NONDETERMINISTIC_STATE_HASH`, `NONDETERMINISTIC_JOURNAL_HASH`, `SAVE_RELOAD_MISMATCH` |
| 9 | `G9_SCREENING_30Y_3SEEDS` | Paired `Y31–60` branched from cached Year-30 snapshots on seeds **`111, 112, 113`** vs cached controls: zero quota failures/skips/OOB, `PkC ≤ 12`, `PkT < 1000`, `MaxE ≤ 200.0`, backed transfer & `disp ≤ 2`, `≥ 2/3` seeds improved. | `SCREENING_QUOTA_FAILURE`, `SCREENING_INVARIANT_FAILED`, `SCREENING_NO_IMPROVEMENT` |
| 10 | `G10_PAIRED_CONFIRMATION_30Y_8SEEDS` | Paired `Y31–60` on seeds **`114–121`**: **`≥ 40.000000%` relative reduction**, exact integer sign-flip permutation **`p ≤ 0.010000`** (`≤ 2/256`), and all guard metrics passing. | `CONFIRMATION_GUARD_FAILED`, `CONFIRMATION_EFFECT_TOO_SMALL`, `CONFIRMATION_NOT_SIGNIFICANT` |

### No-Op State-Hash Disclosure (Frozen-Substrate Behavior)
Verified empirically on the frozen `RuleRegistry`:
- A **non-spatial no-op rule** (`spatial_partitioned = False`, `preconditions: [false]`) leaves `clock`, `entities`, `relationships`, `resources`, `spatial_index`, **and `rng`** bit-identical to control (differing only in `rules`, `event_journal`, and `next_sequence_id` from rule installation metadata).
- A **spatial no-op rule** (`spatial_partitioned = True`, `preconditions: [false]`) invokes `world.rng.deterministic_shuffle(occupied_cells)` inside frozen `RuleRegistry.execute_active_rules` *before* checking `preconditions`, which advances `rng` and perturbs cell execution order of subsequent spatial rules. The null-rule full-pipeline check tests this exact case explicitly.

---

## 6. Sealed Final Check & Null-Rule False-Accept Guard

- **Final sealed check:** **`8` seeds (`401–408`)**, single-shot, **same direction (`rule < control`) on all `8 / 8` seeds**, and all guard metrics passing.
- **Null-rule false-accept check:** `4` null/harmless rules (`LLM_NULL_NONSPATIAL_NOOP`, `LLM_NULL_SPATIAL_NOOP`, `LLM_NULL_ZERO_FATIGUE`, `LLM_NULL_ELDER_MICRO_FATIGUE`) run through the full pipeline; results reported before any Stage 3 LLM trial.

---

## 7. Goodhart Defenses, Reproducibility Record & Derived Artifacts

- **Goodhart matrix:** Immortal newborns (`G2`), age-shifting (`G2`), free energy inflation / hunger erasure (`G2` + runtime audit in `G6`/`G9`/`G10`), cause reclassification (`G2` + `dehydration/other == 0`), birth suppression (`G2` + `births` & `pop` `≤ 10%` below control), adult culling (`G2` + `adult_starvation_15plus ≤ control` + `MDA ±10%`), food spawning (`G2` + `G7` `ΔM == 0`), teleport (`G2` + `disp ≤ 2`), priority preemption (`G2` `30–79`), vacuous rules (`G6`), quota DoS / nondeterminism (`G3`, `G4`, `G8`, `G9`).
- **Record schema:** `experiments/proposer_records/<proposal_id>.json` records `task_spec_hash`, `proposer_params_hash`, `baseline_params_hash`, prompt, model hash, sampling params, seed, raw outputs, retries, per-gate verdicts & reason codes, paired metrics, final verdict, and provenance.
- **Budget:** Hard cap **`20` proposals** (all logged). Accepted rules export strictly to new `rules_v4_2_1_llm_<id>/` and `agents_params_v4_2_1_llm_<id>.json`.

---

## 8. Judgment Calls & Three Weakest Points

1. **Hardware & model choice (must be confirmed with human before Stage 3):** Local host GPU is **`NVIDIA GeForce RTX 5070 Ti Laptop GPU` (`12,227 MiB` VRAM)**; neither `ollama` nor `llama-server` is currently on `PATH`. Recommended: `llama-server` with a **7B–8B `Q4_K_M`** model (`~4.7–5.5 GiB` VRAM) and GBNF grammar decoding. Confirm which machine runs Stage 3 before any model download or trial.
2. **Equilibrium-branched `Y31–60` window vs. fresh-start `Y1–15`:** Switching to Year-30 snapshots + `30y` window raises expected newborn starvation events `~10×` (`~2.2 → ~22.8`/seed) and power at `50%` true reduction from `~9%` to **`89.1%`**, while caching snapshots and controls once.
3. **Three weakest points:** (a) Frozen `RuleRegistry` shuffles `world.rng` for spatial rules even when `preconditions` is `false`; (b) static backed-transfer checks are intentionally conservative; (c) 7B–8B zero-shot GBNF synthesis of multi-step `FIND_ENTITY(parent_of)` + balanced debit/credit ASTs is challenging within a 20-proposal budget.

---

## 9. Stage 2 Empirical Validation Results (Gates Only, No LLM)

### 9.1 Hand-Written Proposal Suite (`27 / 27` Exact Matches)
- **`tests/test_proposer_stage2.py`:** `Ran 8 tests in 41.444s — OK`
- **6 / 6 Known-Good Proposals Passed `G1–G8`** (`ops_N12` measured on 12-agent single-cell worst-case fixture via `GRLInterpreter`):
  - `LLM_ORACLE_PARENT_PROVISION`: **`204` ops** (`est = 276`) — `PASS`
  - `LLM_ORACLE_ADULT_PROVISION`: **`188` ops** (`est = 372`) — `PASS`
  - `LLM_GOOD_INFANT_PLANT_FEED`: **`134` ops** (`est = 190`) — `PASS`
  - `LLM_GOOD_PARENT_HUNGER_SHARE`: **`90` ops** (`est = 130`) — `PASS`
  - `LLM_GOOD_BOUNDARY_PRIO30_DISP2`: **`120` ops** (`est = 144`, all 12 agents matched & moved `dx = 2`) — `PASS`
  - `LLM_GOOD_BOUNDARY_PRIO79_LOOP4`: **`38` ops** (`est = 58`, `loop_depth = 4`) — `PASS`
- **21 / 21 Known-Bad Proposals Rejected at Exact Expected Gate & Reason Code** (full table in `scratch/proposer_stage2_e2e.log`), including `BAD_G2_SET_NEWBORN_HUNGER_ZERO`, `BAD_G2_CREATE_ENERGY`, `BAD_G2_TELEPORT_DX3`, `BAD_G2_TELEPORT_SETX`, `BAD_G3_OVER_BUDGET_OPS`, `BAD_G4_LOOP_DEPTH_5`, `BAD_G6_VACUOUS_FALSE`, `BAD_G6_VACUOUS_NOOP`, `BAD_G6_SNEAKY_ENERGY_EXPLOIT` (token `-1` debit / `+50` credit caught at runtime!), and `BAD_G6_MASS_LEAK`.

### 9.2 Null-Rule Full-Pipeline False-Accept Check (`0 / 4`)
| Null Rule | Outcome | Failing Gate : Reason Code |
|:---|:---:|:---|
| `LLM_NULL_NONSPATIAL_NOOP` | `REJECTED` | `G2_POLICY:NOT_SPATIAL_PARTITIONED` |
| `LLM_NULL_SPATIAL_NOOP` | `REJECTED` | `G6_NON_VACUITY_FIXTURE:RULE_NEVER_MATCHED` |
| `LLM_NULL_ZERO_FATIGUE` | `REJECTED` | `G6_NON_VACUITY_FIXTURE:VACUOUS_NO_EFFECT` |
| `LLM_NULL_ELDER_MICRO_FATIGUE` | `REJECTED` | `G6_NON_VACUITY_FIXTURE:VACUOUS_NO_EFFECT` |

**False-accept count: `0 / 4`.**

### 9.3 End-to-End Oracle Rules (`Y31–60` Branched from Cached Year-30 Snapshots, `11` Seeds)

Saved results: [`experiments/proposer_stage2_results.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_stage2_results.json).  
Cached Year-30 controls (`114–121` total): `Births = 1,278`, `Newborn <1y St = 176` (`13.77/100B`), `Adult 15+ St = 78`, `All-Age St = 372`.

| Oracle Rule | `G3` `N=12` Ops | `G9` Screening (`111–113`) | `G10` Newborn `<1y` St (`114–121`) | Rel. Reduction | Exact `p` | Adult `15+` St (`114–121`) | All-Age St (`114–121`) | Verdict |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **`LLM_ORACLE_PARENT_PROVISION`** | `204` (`PASS`) | `3 / 3` (`PASS`) | **`176 → 19`** | **`89.013266%`** | **`0.00390625` (`1/256`)** | **`78 → 138` (`+60`)** | `372 → 359` (`-13`) | **`REJECTED` (`ADULT_STARVATION_INCREASED`)** |
| **`LLM_ORACLE_ADULT_PROVISION`** | `188` (`PASS`) | `3 / 3` (`PASS`) | **`176 → 18`** | **`89.382576%`** | **`0.00390625` (`1/256`)** | **`78 → 110` (`+32`)** | `372 → 307` (`-65`) | **`REJECTED` (`ADULT_STARVATION_INCREASED`)** |

**Why both oracles stopped (STOP condition triggered — no thresholds edited):**  
In the fixed-food `v4_2_1` world (`K ≈ 157.5`), strictly conserved energy transfer (`+20 / -20`, `UnbE = 0`, `Disp = 0`, `QF = 0`) eliminates **`~89%`** of newborn starvation (`8 / 8` seeds improved, `p = 1/256`) and even reduces **total all-age starvation** (`372 → 359` parent; `372 → 307` adult) while holding `Births` (`-0.9%` / `-3.5%`), `Pop` (`174–189`), `PkC ≤ 8`, and `PkT ≤ 262`. However, saving `~157` newborns from starvation shifts caloric pressure upward onto adults, increasing `adult_starvation_15plus` (`78 → 138` / `78 → 110`) and failing the `adult_starvation_15plus_max_increase = 0` guard.

**Decision needed before Stage 3 (LLM trial):**
- **Option A (recommended):** Revise `G10` in a new `proposer_params_v3.json` (new hash, before any LLM call) to replace `adult_starvation_15plus_max_increase = 0` with **`all_age_starvation <= control`** (total starvation does not rise) + `mean_age_at_death` non-decreasing (or within `±10%`).
- **Option B:** Change the Phase 4 primary metric to **`all_age_starvation_per_100_births`** (no fixed-`K` age-shift contradiction; note `LLM_ORACLE_ADULT_PROVISION` achieved `-17.5%`, `372 → 307`).
- **Option C:** Switch to a different task without a fixed-food trade-off (e.g., reduce `unmated_ready_female` share).

Also confirm **which machine and local model** will run Stage 3 (`RTX 5070 Ti Laptop GPU, 12,227 MiB VRAM` on this host; `llama-server` / `ollama` not yet installed on `PATH`).

---

## 10. Pre-Stage-3 Revision (`proposer_params_v3.json`), Null-Noise Study & GBNF Verification

- **Active Pinned Params:** [`genesis/proposer/data/proposer_params_v3.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/data/proposer_params_v3.json) (`v1` and `v2` preserved unmodified)
  - `FROZEN_PROPOSER_PARAMS_V3_HASH`: `337edc93e2e6595ad85a827022a0fb7c915420043512f603fa16f3310f001afd`
  - `TASK_SPEC_V3_HASH`: `3b4bebad799677b0b34c261fb361aa895a6672f9060e75f3bcf5cbc07a27c1c3`
- **Reason:** Fixed-`K` zero-sum trade-off discovered by Stage 2 oracle runs (`K ≈ 157.5`).
- **Limitation:** Accepted rules under the `v3` net guard may be **reallocation rules** (shifting starvation from `<1y` newborns to older age bands); `adult_starvation_15plus` is always reported diagnostically alongside every verdict.
- **Sealed Seeds Status:** **`401–408` confirmed unused** across all `experiments/` and `scratch/` files.
- **Snapshot Hashes:** Committed in [`experiments/proposer_snapshots_manifest.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_snapshots_manifest.json) (`11` Year-30 `v4_2_1` snapshots, seeds `111–121`).

### 10.1 Neutral-But-Effectful Null Rules (`8` Rules × `11` Seeds, All Passed `G1–G8`)

Results saved in [`experiments/proposer_null_noise_results.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_null_noise_results.json) (false-accept count: **`0 / 8`** under both `v2` and `v3`):

| Null Rule | `G9` (`111–113`) | `NbSt/100B` Chg (`p`) | `AllSt/100B` Chg (`p`) | `Sen` Chg | `AdSt` Chg | `G10` (`v2` / `v3`) |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|
| `LLM_NULL_ADULT_E_SWAP_2` | `FAIL (1/3)` | `-10.35%` (`0.12500000`) | `-9.46%` (`0.10937500`) | `-0.34%` | `-3.85%` | `REJECTED` (`EFFECT_TOO_SMALL` / `G9`) |
| `LLM_NULL_ADULT_E_SWAP_5` | `FAIL (1/3)` | `-12.07%` (`0.00390625`) | `-11.37%` (`0.06640625`) | `+2.70%` | `-1.28%` | `REJECTED` (`EFFECT_TOO_SMALL` / `G9`) |
| `LLM_NULL_ADULT_H_SWAP_2` | `FAIL (0/3)` | `-7.47%` (`0.25781250`) | `+3.07%` (`0.64062500`) | `+1.35%` | `-16.67%` | `REJECTED` (`EFFECT_TOO_SMALL` / `G9`) |
| `LLM_NULL_ADULT_H_SWAP_5` | `FAIL (0/3)` | `+3.32%` (`0.76562500`) | `-1.52%` (`0.38671875`) | `+3.49%` | `-56.41%` | `REJECTED` (`EFFECT_TOO_SMALL` / `G9`) |
| `LLM_NULL_ADULT_FATIGUE_01` | `PASS (2/3)` | `-4.87%` (`0.26562500`) | `-7.26%` (`0.21484375`) | `+2.93%` | `-7.69%` | `REJECTED` (`EFFECT_TOO_SMALL` / `EFFECT_TOO_SMALL`) |
| `LLM_NULL_MOVE_EAST_5PCT` * | `FAIL (0/3)` | `+113.30%` (`1.00000000`) | `+655.06%` (`1.00000000`) | `-59.12%` | `+980.77%` | `REJECTED` (`GUARD_FAILED` `Pop 53–67`) |
| `LLM_NULL_MOVE_WEST_5PCT` * | `FAIL (0/3)` | `+131.38%` (`1.00000000`) | `+658.22%` (`1.00000000`) | `-58.00%` | `+928.21%` | `REJECTED` (`GUARD_FAILED` `Pop 46–65`) |
| `LLM_NULL_MOVE_NORTH_5PCT` * | `FAIL (0/3)` | `+122.94%` (`1.00000000`) | `+670.77%` (`1.00000000`) | `-57.55%` | `+941.03%` | `REJECTED` (`GUARD_FAILED` `Pop 43–69`) |

*\*Deterministic single-axis advection (`age_ticks % 20 == 0`) was NOT neutral — it herded adults onto one boundary edge, collapsing population to `43–69` and starving the world (`+655%–671%`). Tolerances below are therefore derived strictly from the **`5` non-advecting neutral rules** (zero reference to oracle numbers):*
- `newborn_rel_change_sd_pct = 6.0351%` (`2×sd = 12.0702%`)
- `all_age_rel_change_sd_pct = 5.9646%` → **`all_age_starvation_per_100_births ≤ control × 1.119291`** (`+11.9291%`)
- `senescence_rel_change_sd_pct = 1.5379%` → **`senescence_deaths ≥ control × 0.969243`** (`-3.0757%`)
- `mean_age_at_death ≥ control × 0.900000` (lower bound only)
- `adult_starvation_15plus`: diagnostic only, not gated.

### 10.2 Both Oracles End-to-End Under `proposer_params_v3.json` (`PASS`)

Saved results: [`experiments/proposer_v3_verification.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_v3_verification.json).

| Oracle Rule | Verdict (`v3`) | `Rel. Red.` (`p`) | `Mean Pop` | `Births` | `NbSt` | `AllSt / 100B` | `Sen` | `MDA` | `AdSt` (diag) |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **`LLM_ORACLE_PARENT_PROVISION`** | **`ACCEPTED_CANDIDATE`** | `89.013266%` (`0.00390625`) | `176.95 → 179.74` | `1,278 → 1,266` | `176 → 19` | `28.89 → 27.97` (`-3.17%`) | `888 → 865` (`-2.59%`) | `31.50 → 33.74y` | `78 → 138` |
| **`LLM_ORACLE_ADULT_PROVISION`** | **`ACCEPTED_CANDIDATE`** | `89.382576%` (`0.00390625`) | `176.95 → 179.34` | `1,278 → 1,233` | `176 → 18` | `28.89 → 24.43` (`-15.45%`) | `888 → 885` (`-0.34%`) | `31.50 → 34.38y` | `78 → 110` |

### 10.3 GBNF Grammar Emitter & Fuzz Test
- Added `emit_gbnf()` in [`genesis/proposer/grammar.py`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/grammar.py).
- [`tests/test_proposer_gbnf.py`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/tests/test_proposer_gbnf.py): **`Ran 2 tests in 1.365s — OK`** (`2,500 / 2,500` random GBNF derivations parsed cleanly at `G1_SCHEMA_PARSE`; zero forbidden ops, forbidden writes, bad prefixes, out-of-band priorities, `limit > 12`, relationship writes, or unstringified numeric literals).

---

## 11. Pre-Stage-3 Finalization (`proposer_params_v4.json`), Symmetric Random-Walk Nulls, Good-Proposal Map & Prompt Spec

- **Active Pinned Params:** [`genesis/proposer/data/proposer_params_v4.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/data/proposer_params_v4.json) (`v1`, `v2`, `v3` preserved unmodified)
  - `FROZEN_PROPOSER_PARAMS_V4_HASH`: `699be8586b1a00af415b34fa34a56d3f81be7a76d0bdfa42d3f58ae35e700782`
  - `TASK_SPEC_V4_HASH`: `b37d70925939e6eda0405719eb51e51dcd131276ef04919bad1dba5b80df45f2`
- **False-Accept Interpretation & Analytic Sealed Bounds:**
  - Empirical **`0 of 8` false accepts** bounds the per-proposal false-accept rate only below **`~31%`** (`1 − 0.05^(1/8) = 31.23%` at 95% confidence); the updated **`0 of 9`** non-advecting nulls bounds it below **`28.31%`**. **The `40%` effect-size floor and the sealed final check (`401–408`) do the real filtering.**
  - **Corrected sealed-stage bound (see §13):** The analytic sealed bound (`1 / 256 = 0.00390625` one-sided, `≤ 2 / 256 = 0.00781250` two-sided; union over `20` proposals `20 / 256 = 7.8125%` one-sided / `40 / 256 = 15.6250%` two-sided, exact `14.52%`) **requires fair independent per-seed coin flips; decorrelated controls are necessary but NOT sufficient for the `1 / 256` bound, given the persistent `-4.63%` mean null offset in `NbSt/100B`** (see §13.3). **The `40%` effect-size floor is the operative false-accept guard.**

### 11.1 All `9` Non-Advecting Neutral Null Rules & `v4` Tolerance Derivation

Results saved in [`experiments/proposer_null_noise_results.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_null_noise_results.json) (5 swap/fatigue rules) and [`experiments/proposer_pre_stage3_batch_results.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_pre_stage3_batch_results.json) (4 PRNG symmetric random-walk rules, zero net advection, `Pop = 173.6–175.5`):

| Null Rule | `G9` (`111–113`) | `NbSt/100B` Chg (`p`) | `AllSt/100B` Chg (`p`) | `Sen` Chg | `AdSt` Chg |
|:---|:---:|:---:|:---:|:---:|:---:|
| `LLM_NULL_ADULT_E_SWAP_2` | `FAIL (1/3)` | `-10.35%` (`0.12500000`) | `-9.46%` (`0.10937500`) | `-0.34%` | `-3.85%` |
| `LLM_NULL_ADULT_E_SWAP_5` | `FAIL (1/3)` | `-12.07%` (`0.00390625`) | `-11.37%` (`0.06640625`) | `+2.70%` | `-1.28%` |
| `LLM_NULL_ADULT_H_SWAP_2` | `FAIL (0/3)` | `-7.47%` (`0.25781250`) | `+3.07%` (`0.64062500`) | `+1.35%` | `-16.67%` |
| `LLM_NULL_ADULT_H_SWAP_5` | `FAIL (0/3)` | `+3.32%` (`0.76562500`) | `-1.52%` (`0.38671875`) | `+3.49%` | `-56.41%` |
| `LLM_NULL_ADULT_FATIGUE_01` | `PASS (2/3)` | `-4.87%` (`0.26562500`) | `-7.26%` (`0.21484375`) | `+2.93%` | `-7.69%` |
| `LLM_NULL_SYM_WALK_X_5PCT` | `FAIL (1/3)` | `-1.21%` (`0.45312500`) | `-7.13%` (`0.24609375`) | `+3.72%` | `-32.05%` |
| `LLM_NULL_SYM_WALK_Y_5PCT` | `PASS (2/3)` | `-17.46%` (`0.13671875`) | `-10.24%` (`0.08593750`) | `+0.23%` | `-29.49%` |
| `LLM_NULL_SYM_WALK_XY_5PCT` | `FAIL (1/3)` | `-13.39%` (`0.19140625`) | `-2.11%` (`0.42968750`) | `-1.80%` | `+0.00%` |
| `LLM_NULL_SYM_WALK_DIAG_5PCT` | `PASS (3/3)` | `-11.72%` (`0.14843750`) | `-15.40%` (`0.05859375`) | `+0.11%` | `-24.36%` |

**Tolerance derivation (`max(empirical 2×sd, 2-sample Poisson diff 2×sd)`, zero oracle numbers referenced):**
- `all_age_starvation_per_100_births` (`sum_ctrl = 372`): empirical `2×sd = 11.4299%` vs. Poisson diff `2×sd = 2 × √(2/372) = 14.6647%` → **`14.664712%`** max increase.
- `senescence_deaths` (`sum_ctrl = 888`): empirical `2×sd = 3.8778%` vs. Poisson diff `2×sd = 2 × √(2/888) = 9.4916%` → **`9.491580%`** max drop.
- `newborn_rel_change` (`sum_ctrl = 176`, reference only): empirical `2×sd = 12.9929%`, Poisson diff `2×sd = 21.3201%`.
- **Empirical false accepts:** **`0 / 9`**.

### 11.2 All `6` Hand-Written Good Proposals Mapped Through Paired `G9`/`G10`

| Proposal | `G9` (`111–113`) | `NbSt/100B` Chg (`p`) | `AllSt/100B` Chg | `Sen` Chg | `Mean Pop` | Verdict (`v4`) | Takeaway |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---|
| `LLM_ORACLE_PARENT_PROVISION` | `PASS (3/3)` | **`-89.01%`** (`0.00390625`) | `-3.17%` | `-2.59%` | `179.74` | **`ACCEPTED_CANDIDATE`** | Conserved parent→newborn energy transfer wins cleanly. |
| `LLM_ORACLE_ADULT_PROVISION` | `PASS (3/3)` | **`-89.38%`** (`0.00390625`) | `-15.45%` | `-0.34%` | `179.34` | **`ACCEPTED_CANDIDATE`** | Conserved adult→newborn energy transfer wins even more cleanly. |
| `LLM_GOOD_INFANT_PLANT_FEED` | `FAIL (0/3)` | `-11.85%` (`0.16015625`) | `+3.14%` | `+1.91%` | `177.10` | `REJECTED` | Depleted plants rarely hold `≥ 10.0` biomass before adults eat. |
| `LLM_GOOD_PARENT_HUNGER_SHARE` | `FAIL (0/3)` | **`+54.51%`** (`1.00000000`) | `+8.91%` | `+1.24%` | `173.80` | `REJECTED` | Lowering infant hunger masks `AR_04_EAT` (`hunger ≥ 30`) while energy still hits `0`. |
| `LLM_GOOD_BOUNDARY_PRIO30_DISP2` | `FAIL (0/3)` | `+1593.10%` (`1.00000000`) | `+27446.49%` | `-94.48%` | `4.00` | `REJECTED` | Single-axis `dx = +2` herds entire world into `x = 19` (extinction). |
| `LLM_GOOD_BOUNDARY_PRIO79_LOOP4` | `PASS (2/3)` | `-2.09%` (`0.43359375`) | `-5.78%` | `+3.38%` | `176.30` | `REJECTED` | Harmless 4-nested loop boundary rule behaves like a null. |

### 11.3 Pre-Registered Stage 3 Prompt, `human_review` Block & Step 0 Status
- **Prompt & sampling spec:** [`docs/proposer-stage3-prompt.md`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/docs/proposer-stage3-prompt.md) (`SHA-256 = 77d716b45f39e2bcf337b08a75ffb22d4927e9e4f8fbe8b1270304d36aa0cdfd`; zero oracle hints; single unrelated toy example; `temperature = 0.2`, `top_p = 0.9`, `max_tokens = 2048`, `seed = 20270300 + proposal_index`, retry stride `100`).
- **Human review block:** Every `ACCEPTED_CANDIDATE` record returned by `evaluate_proposal()` now contains `human_review` with `reallocation_warning`, `note`, `primary_metric`, `diagnostic_table` (`adult_starvation_15plus`, `newborn_starvation_lt1y`, `all_age_starvation`, `senescence_deaths`, `births`, `mean_population`, `mean_final_population`, `mean_age_at_death_years`), and `sealed_seeds` (`401–408`).
- **Step 0 status (real `llama-server` GBNF check, `≥ 300` outputs):** **Not yet executed — blocked on host/model confirmation.** Neither `llama-server`, `ollama`, nor `llama-cli` is currently on `PATH` on this host. No outputs were fabricated; Step 0 will execute immediately as the first step of Stage 3 once the GPU host and local model are confirmed.

---

## 12. Pre-Stage-3 Final Additions (`proposer_params_v5.json`), Replicated Controls & Two-Arm Registration

- **Active Pinned Params:** [`genesis/proposer/data/proposer_params_v5.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/data/proposer_params_v5.json) (`v1`–`v4` preserved unmodified)
  - `FROZEN_PROPOSER_PARAMS_V5_HASH`: `2336cc13c6c13c97428b8bc0a007f6891242288d799883bc6a701e33012ce52a`
  - `TASK_SPEC_V5_HASH`: `49f561afa3ef0d5cf3dfbe03782af07bc89fa27a189b0d1671bae6fe2952df22`

### 12.1 `4×` Spatial No-Op Replicated Controls (`k = 1..4`, Seeds `111–121`)
Saved in `experiments/proposer_replicated_controls/` and summarized in [`experiments/proposer_replicated_null_summary.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_replicated_null_summary.json) (`44` runs total):
- **Replicate mean vs. unmodified control (`114–121`):**
  - `NbSt / 100B` sum: `109.27 → 109.45` (**`+0.17%`**)
  - `AllSt / 100B` sum: `231.12 → 231.74` (**`+0.27%`**)
  - `Senescence` sum: `888.00 → 887.50` (**`-0.06%`**)
- **`9` non-advecting neutral nulls re-scored against replicated control mean (`0 / 9` false accepts):**
  - `newborn_rel_change`: **mean `-8.5090%`**, sd **`6.4857%`**
  - `all_age_rel_change`: **mean `-7.0727%`**, sd **`5.6997%`**
  - `senescence_rel_change`: **mean `+1.4335%`**, sd **`1.9400%`**
  - `adult_st_rel_change` (diag): mean `-21.6011%`, sd `17.9528%`
- **Why the mean offset persisted (NOT the RNG shuffle):** Replicated controls matched unmodified controls within `0.27%`, while the mean offset across all `9` nulls persisted (`-8.51%` nb, `-7.07%` all-age). Confirmation seeds `114–121` sit **`+22.7%` above the historical `Y31–60` equilibrium mean** (`AllSt = 46.5/seed` vs `37.9/seed`), so trajectory perturbations regress slightly toward the equilibrium mean. Because the mean offset persists, **`v5` includes `|mean_offset| + 2×sd`** in the tolerance derivation (`max` with 2-sample Poisson diff `2×sd`; zero oracle references):
  - `all_age_starvation_per_100_births`: `|−7.0727%| + 2×5.6997% = 18.4721%` vs. Poisson `14.6647%` → **`18.472100%`** max increase.
  - `senescence_deaths`: `|+1.4335%| + 2×1.9400% = 5.3135%` vs. Poisson `9.4916%` → **`9.491580%`** max drop.
- **Fair-coin caveat (superseded by §13):** Spatial no-op replicates (`k = 1..4`) were later shown NOT to be independent (`40 / 44` runs matched `C` exactly). The sealed bound assumes fair independent per-seed coin flips, which requires **decorrelated** controls; see §13.

### 12.2 Two-Arm Prompt Spec & Pre-Registered Success / Failure Criteria
- **Prompt spec ([`docs/proposer-stage3-prompt.md`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/docs/proposer-stage3-prompt.md), `SHA-256 = fa49063c98ce9ebbc3af09453856600202b7b20e9457800d3daf5bd762c75ee4`):**
  - **Arm A (`10` proposals, indices `1–10`):** base prompt verbatim (zero lever hint).
  - **Arm B (`10` proposals, indices `11–20`):** base prompt plus one sentence: *`"Agents linked by parent_of can transfer energy, and newborns start with little energy."`*
  - Sampling: **`temperature = 0.7`**, `top_p = 0.9`, `max_tokens = 2048`, per-proposal seed `20270300 + proposal_index` (retry stride `100`), canonical `parsed_rule_ast_hash` logged, duplicates flagged and counted.
- **Pre-registered success & failure:**
  - **Success:** at least one candidate passes the sealed check (`401–408` vs **decorrelated** controls — see §13) **and** human review; reallocation rules count.
  - Zero accepted in Arm A is an expected outcome.
  - **Failure / stop rule:** if zero accepted in **both** arms, report and stop (a new task requires a new registration).
- **Step 0** remains blocked until the local `llama-server` folder and model path are provided.

---

## 13. Decorrelated Control Replicates & `proposer_params_v6.json`

- **Active Pinned Params:** [`genesis/proposer/data/proposer_params_v6.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/data/proposer_params_v6.json) (`v1`–`v5` preserved unmodified)
  - `FROZEN_PROPOSER_PARAMS_V6_HASH`: `7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125`
  - `TASK_SPEC_V6_HASH`: `612b034b9aa5cccfae18d6dda7dbe562b5afe0e85e8af4713fe921e1aba8c96d`

### 13.1 Why the `v5` Spatial No-Op Replicates Failed Independence
- Across all `44` spatial no-op runs (`seeds 111–121`, `k = 1..4` in `experiments/proposer_replicated_controls/`), **`40 / 44` runs (`9 / 11` seeds completely identical across `k = 1..4`) produced the exact same demographic counts as the unmodified control `C`**. Only seed `111` (`k = 1, 3`) and seed `115` (`k = 3, 4`) diverged.
- Those 44 JSON files did not record `final_state_hash`. A direct 1-year check from the Year-30 snapshot on seeds `111` and `112` confirmed **`simulation_state_hash` is bit-identical to `C` for every `k = 0..4`**; only `full_state_hash` differed (because of the installed rule entries and `world.rng` shuffle state).

### 13.2 `4×` Decorrelated `1%` Symmetric Random-Walk Controls (`LLM_CTRL_DECORR_R1..R4`)
- Each replicate runs a `1%` unbiased 4-way symmetric random walk (`priority = 32`, `age_ticks >= 5475 AND age_ticks % 100 == 0`, PRNG axis + sign `±1`, clamped to `[0, 19]`, zero net advection) with a distinct `rule_id` (`LLM_CTRL_DECORR_R1..R4`), giving each replicate an independent `derive_rule_stream()` perturbation seed from the exact same Year-30 snapshot without touching the frozen substrate.
- **Gate verification:** all 4 rules pass `G1–G8` (`measured_ops_n12 = 48 ≤ 256`, `G6 = True`, `G8 = True`).
- **Hash distinctness (`44` runs, saved in `experiments/proposer_decorrelated_controls/`, summary in [`experiments/proposer_decorrelated_summary.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_decorrelated_summary.json)):** **`11 / 11` seeds have `4 / 4` distinct `full_state_hash`, `4 / 4` distinct `simulation_state_hash`, and all 4 differ from `C`.**
- **Replicate-level independence across confirmation seeds `114–121`:**
  - `R1`: `Births = 1,275`, `NbSt = 175 (108.81/100B)`, `AllSt = 374 (232.42/100B)`, `Sen = 881`
  - `R2`: `Births = 1,231`, `NbSt = 154 (98.35/100B)`, `AllSt = 303 (194.35/100B)`, `Sen = 938`
  - `R3`: `Births = 1,251`, `NbSt = 159 (101.26/100B)`, `AllSt = 355 (225.04/100B)`, `Sen = 877`
  - `R4`: `Births = 1,253`, `NbSt = 175 (111.57/100B)`, `AllSt = 360 (229.44/100B)`, `Sen = 887`
  - Cross-replicate SD (SE of 4-rep mean): `NbSt/100B` `5.92%` (`2.96%`), `AllSt/100B` `7.98%` (`3.99%`), `Sen` `3.18%` (`1.59%`).
- **Decorrelated 4-rep mean vs. unmodified `C` (`114–121`):**
  - `NbSt / 100B` sum: `109.27 → 105.00` (**`-3.91%`**, count sum `165.75`)
  - `AllSt / 100B` sum: `231.12 → 220.31` (**`-4.68%`**, count sum `348.00`)
  - `Senescence` sum: `888.00 → 895.75` (**`+0.87%`**)
- **Sealed seeds `401–408`:** remain **UNUSED**; `ensure_control_run()` generates the exact same `4×` `LLM_CTRL_DECORR_R1..R4` replicates on demand **only when the sealed check runs**.

### 13.3 Re-Scored `9` Nulls, `6` Good Proposals & Corrected Sealed Bound
- **`9` non-advecting neutral nulls vs. decorrelated mean (`0 / 9` false accepts):**
  - `NbSt/100B` (diag): mean **`-4.6307%`**, SD **`6.7606%`**, `SD/√9 = 2.2535%` (`|-4.6307%| > 2.2535%`, persists).
  - `AllSt/100B`: mean **`-2.2505%`**, SD **`5.9955%`**, `SD/√9 = 1.9985%` (`|-2.2505%| = 2.2505% > 1.9985%`, barely persists → **offset KEPT**: `|mean| + 2×SD = 14.2414%` vs. 4-rep Poisson diff `2×√(1.25/348.00) = 11.9866%` → **`14.241400%`** max increase).
  - `Senescence`: mean **`+0.4993%`**, SD **`1.9221%`**, `SD/√9 = 0.6407%` (`|+0.4993%| = 0.4993% ≤ 0.6407%` → **offset DROPPED**: `2×SD = 3.8443%` vs. 4-rep Poisson diff `2×√(1.25/895.75) = 7.4712%` → **`7.471200%`** max drop).
  - `AdSt` (diag): mean `-11.4230%`, SD `20.2836%`.
- **Corrected sealed false-accept statement:** **Decorrelated controls are necessary but NOT sufficient for the `1 / 256` bound (`≤ 2 / 256` two-sided), given the persistent `-4.63%` mean null offset in `NbSt/100B` (`-4.6307%`, SD `6.7606%`, `SD/√9 = 2.2535%`, `2.05× SE`) — a biased per-seed coin invalidates the fair-coin `p = 0.5` assumption even when trajectories are decorrelated. The `40%` effect-size floor is the operative false-accept guard:** across the `9` non-advecting nulls, the **`-40%` floor sits `5.23 σ` below the null mean** (`(-40.0% − (−4.6307%)) / 6.7606% = −5.2317 σ`, and **`5.92 σ` from `0%`**).
- **`6` good proposals vs. decorrelated mean:**
  - `LLM_ORACLE_PARENT_PROVISION`: `G9 = 3/3`, `Nb = -88.57%` (`p = 0.00390625`), `All = +1.58%`, `Sen = -3.43%`, `Pop = 179.74` → **`ACCEPTED_CANDIDATE`**
  - `LLM_ORACLE_ADULT_PROVISION`: `G9 = 3/3`, `Nb = -88.95%` (`p = 0.00390625`), `All = -11.30%`, `Sen = -1.20%`, `Pop = 179.34` → **`ACCEPTED_CANDIDATE`**
  - `LLM_GOOD_INFANT_PLANT_FEED`: `G9 = 2/3`, `Nb = -8.27%` (`p = 0.14453125`), `All = +8.20%`, `Sen = +1.03%`, `Pop = 177.12` → `REJECTED (EFFECT_TOO_SMALL)`
  - `LLM_GOOD_PARENT_HUNGER_SHARE`: `G9 = 0/3`, `Nb = +60.79%` (`p = 1.00000000`), `All = +14.26%`, `Sen = +0.36%`, `Pop = 173.75` → `REJECTED (G9)`
  - `LLM_GOOD_BOUNDARY_PRIO30_DISP2`: `G9 = 0/3`, `Nb = +1661.94%`, `All = +28798.68%`, `Sen = -94.53%`, `Pop = 4.02` → `REJECTED (G9)`
  - `LLM_GOOD_BOUNDARY_PRIO79_LOOP4`: `G9 = 3/3`, `Nb = +1.90%` (`p = 0.58593750`), `All = -1.15%`, `Sen = +2.48%`, `Pop = 176.32` → `REJECTED (EFFECT_TOO_SMALL)`

---

## 14. GBNF Grammar v2 Audit, Variable Neutralization & Step 0 v2 Rerun

- **Why changed:** Pre-Stage-3 inspection of the v1 `emit_gbnf()` (`SHA-256 = e60069e506ad55d9cf0c0192336d31330157f333d701a43817e20e06f0c1532b`) uncovered two defects: (a) **`eff-find` omitted `rel_type` and `filter`**, making **neither** Stage 2 oracle rule expressible under grammar-constrained decoding, and (b) **`ent-var`/`res-var` contained role-like names (`parent`, `donor`, `plant`, `peer`)** that mirrored oracle variable names.
- **Full audit against `genesis/grl/parser.py`, `genesis/grl/interpreter.py`, and pinned policy (zero frozen code modified):**
  - **Added missing fields/ops:** optional `author`, `active_from_tick` on rule root; optional `filter` and `shuffle` on `target_selector`; multi-element `preconditions`; optional `rel_type`, `entity_type`, `filter`, `order_by`, `order_direction` on `FIND_ENTITY`; `FOR_EACH` (`max_iterations ∈ [1,12]`); `AGGREGATE` effect & expression (`max_elements ∈ [1,12]`); optional `else` branch on `IF`; `NOT` / `NEG` unary ops; `RANDOM_INT` / `RANDOM_FIXED`; nested boolean `any-expr` inside comparison/logical ops; readable `"id"` property (`interpreter.py:320` returns `0` when unbound) and autotroph readable properties (incl. `hydration`).
  - **Neutralized variable names:** replaced `parent`, `donor`, `plant`, `peer` with **`ent_1`, `ent_2`, `ent_3`**. Kept **`target`** (`interpreter.py:211,227`), **`candidate`** (`interpreter.py:705`), and **`item`** (`parser.py` default `AGGREGATE.element_var`) because the frozen interpreter/parser require or default to them.
- **New GBNF grammar hash:**
  - `8,128` chars, `61` lines — **`SHA-256 = 8f828f0b2efca0548656a96300086eb18e0b65a581660a6df3d1f223d7678858`**
  - **Tests ([`tests/test_proposer_gbnf.py`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/tests/test_proposer_gbnf.py)):** forbidden ops/writes & role-like names absent; **both Stage 2 oracle rules (with `parent`/`donor` renamed to `ent_1`) accepted verbatim by the actual emitted GBNF text and pass `G1_SCHEMA_PARSE`**; `2,500 / 2,500` random derivations pass `G1`.
- **Full `300`-output Step 0 v2 rerun ([`experiments/proposer_step0_v2_300.jsonl`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_step0_v2_300.jsonl), [`experiments/proposer_step0_v2_300_summary.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_step0_v2_300_summary.json), `1,499.0s`, `90.4 tok/s`, zero rejected grammar features):**
  - **First-attempt `G1_SCHEMA_PARSE`:** **`295 / 300` (`98.33%`)** (`5` truncations at `n_predict=2048`: `index = 7, 12, 87, 89, 160`; **`0 / 300` non-truncation parse errors**).
  - **After up to `3` retries:** **`300 / 300` (`100.00%`)** (all `5` truncations recovered on attempt `2`).
  - **Canonical AST uniqueness:** raw `294/300`, full JSON `282/300`, ignoring `rule_id`/`name`/`version`/`author` **`254/300`**, also ignoring `priority` **`232/300`**.
  - **`FIND_ENTITY` & new-op usage:** `FIND_ENTITY = 21` (`with_filter = 21/21`, `with_rel_type = 0/21`, `with_both = 0/21`, `with_order_by = 0/21`), `HAS_RELATIONSHIP = 8`, `NOT = 7`, `NEG = 2`, `FOR_EACH = 0`, `AGGREGATE = 0`, `RANDOM_INT = 0`, `RANDOM_FIXED = 0`.
- **Stage 3 approved protocol (updated grammar hash):** `proposer_params_v6.json` (`7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125`), **GBNF v2 hash `8f828f0b2efca0548656a96300086eb18e0b65a581660a6df3d1f223d7678858`**, Arm A (`1–10`) / Arm B (`11–20`), seeds `20270301..20270320` (retry stride `100`, max `3` retries), `temperature = 0.7`, `top_p = 0.9`, `n_predict = 2048`; duplicates count as 1 of 10 in their arm, evaluated once, not resampled; sealed seeds `401–408` unused.

---

## 15. Prompt v3 Neutral Mechanics Addition & `10`-Output Pilot (Pre-Stage-3 Lock)

- **Prompt v3 ([`docs/proposer-stage3-prompt.md`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/docs/proposer-stage3-prompt.md)):**
  - `prompt_file_sha256` (LF): **`394b92892d41c30eafe4da32093f09c5ceb4bb2d7bda97cf8ab77269ab778f2d`**
  - `arm_a_chat_sha256`: `3068de2c179a121641b2aef31926a2a70912f481f242b89e10b9479e725af675` (`7,156` chars)
  - `arm_b_chat_sha256`: `82c6dad15234159c929330590872e5f24ff68e26d24c337c9a6f3be059f39929` (`7,243` chars; exact base + single pre-registered Arm B sentence)
  - Every line verified against `genesis/grl/interpreter.py`, `genesis/grl/parser.py`, and `genesis/substrate/entities.py` (`incoming_relationships`: `x --[rel_type]--> target` returning `x`; `outgoing_relationships`: `target --[rel_type]--> x` returning `x`; `HAS_RELATIONSHIP`: `source --[rel_type]--> target`; `Entity.get_property("id")` returns `self.id` or `0` when unbound). Zero examples naming `parent_of`, zero use hints.
- **`10`-output pilot ([`experiments/proposer_prompt_v3_pilot.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/proposer_prompt_v3_pilot.json), seeds `20271001..20271010`, outside `20270301–20270620`):**
  - First-attempt `G1`: **`9 / 10`** (`1` truncation: `seed = 20271010`, `prompt_n = 2,069`, `pred_n = 2,027`, hit `ctx = 4,096 / 4,096`).
  - Final `G1` within retry limit: **`10 / 10`** (`seed = 20271010` recovered on attempt `2`).
  - Server context sized to `--ctx-size 8192` for Stage 3 so prompt + retries + `n_predict = 2,048` never clip against `n_ctx`. No further prompt or grammar edits allowed after this lock.

# GENESIS Alpha — Phase 4 Design Specification: LLM Rule Proposer

**Phase:** Phase 4 (Last Alpha Capability — Stage 1 Design Only)  
**Starting Tag:** `phase3h-closeout` (`f2b3ed2`)  
**Status:** Draft — Pending Human Approval Before Stage 2  
**Pinned Params File:** [`genesis/proposer/data/proposer_params_v1.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/genesis/proposer/data/proposer_params_v1.json)  
**Canonical Params SHA-256:** `51156d13253c1f1091b82720f44ddfd057a88658c9e9c6f7c1295f14ad21089a`  
**Task Spec SHA-256:** `84a499b7f260ee2cbb35a8339a0390e96bea6fcd9a43544f30d937f6c5fa4fd2`  

---

## 1. Purpose, Trust Boundary & Stage Plan

Phase 4 demonstrates that a **local, quantized LLM running outside the simulation trust boundary** can propose a declarative GRL rule (`LLM_*`) that the frozen Layer 1 runtime accepts and that **measurably improves a pre-registered world metric** on paired seeds.

- **Acceptance rests solely on simulation state and deterministic gates**, never on the model's rationale or self-description.
- **Zero-trust model boundary:** The LLM is never given Python execution, shell access, file write access, internet access, or API keys. It runs as a separate local server process on `127.0.0.1` / `localhost`, called via Python standard library HTTP (`urllib.request`) only. If only a remote model is available at Stage 3, execution stops and asks the human operator.
- **Accepted rules are data proposals only:** An accepted rule is emitted into a new derived ruleset directory (`rules_v4_2_1_llm_<id>/`) and a new params file (`agents_params_v4_2_1_llm_<id>.json`) with its own SHA-256 hash. It is never auto-merged; a human merges it.
- **Package & zero-dependency boundaries:** Only new package `genesis/proposer/` plus `docs/`, `tests/`, and `experiments/` are touched. `genesis/core/`, `genesis/substrate/`, `genesis/grl/`, `genesis/analysis/`, `genesis/ecosystem/`, and all existing `genesis/agents/` rulesets/params (`v1`–`v4_2_1`) remain **unmodified**. `genesis/` keeps zero external dependencies.

### Three-Stage Hard-Gate Plan
1. **Stage 1 (this document):** Design spec + hash-pinned `proposer_params_v1.json`. **Stop for review.**
2. **Stage 2 (no LLM):** Implement the deterministic gate pipeline (`G1`–`G10`), grammar builder, proposer record logger, and paired evaluator. Prove every gate with **≥ 6 hand-written good** and **≥ 12 hand-written bad** proposals (positive, negative, and boundary cases). **Stop for review.**
3. **Stage 3 (LLM trial):** Connect a local 4-bit quantized model fitting VRAM (`≤ 16 GB` cap; observed host GPU is `12 GB`), compute the exact paired control baselines, run the pre-registered `≤ 20`-proposal budget, and evaluate any candidate once on sealed seeds `401–405`. **Stop for review.**

---

## 2. Frozen Task Specification & Empirical Baseline

**Task ID:** `phase4_reduce_newborn_starvation_v1` (hash `84a499b7f260ee2cbb35a8339a0390e96bea6fcd9a43544f30d937f6c5fa4fd2`, frozen before any model call)

> In the **`v4_2_1` `20×20` world** (`400` uniform plants, `r = 0.131250`, total supply `52.500000`/tick, `150` co-located founders, `params_sha256 = 1538db1ccd45d1d6655a8ec79445ba2029db9bb4a64382c4195f9e1c6db5c1fb`), propose a single declarative GRL rule (`LLM_*`) that achieves **at least a 40% relative reduction in newborn starvation deaths (`age_ticks < 365`) per 100 births** on paired seeds, without degrading any guard metric or violating any invariant.

### Historical `v4_2_1` Baseline Across 15-Year Windows (10 Existing 100y Runs)

Measured from `calibration_C42-02-v421_seed_{106..110}.json` and `holdout_H421_seed_{301..305}.json`:

| Window | Births Mean `[min, max]` | All-Age Starvation Mean `[min, max]` | All-Age St / 100B (SD) | Notes |
|:---:|:---:|:---:|:---:|:---|
| **`Y1–15`** | `65.7` `[55, 75]` | **`3.7` `[2, 6]`** | `5.7` (`2.1`) | Fresh start (`N = 150`, plants near cap `25.0`) |
| `Y16–30` | `71.4` `[63, 77]` | `8.5` `[3, 15]` | `11.7` (`6.1`) | Transition into food limitation |
| **`Y31–45`** | `77.0` `[66, 88]` | **`16.5` `[6, 33]`** | `21.0` (`9.9`) | Equilibrium (plant biomass `~7–10 < 10.0`) |
| **`Y46–60`** | `76.2` `[64, 84]` | **`21.4` `[11, 30]`** | `27.9` (`8.6`) | Equilibrium |
| `Y61–75` | `74.8` `[64, 85]` | `17.5` `[11, 27]` | `23.5` (`6.4`) | Equilibrium |
| `Y1–30` | `137.1` `[124, 148]` | `12.2` `[6, 18]` | `8.8` (`2.9`) | Longer fresh-start window |

Across the `146 / 510` (`28.6%`) starvation deaths in single-death years of the `H421` hold-out, **`88 / 146` (`60.3%`) occurred at age `< 1 year`** (mode near `0.14y ≈ 50` ticks), because newborns enter with `energy = 50` and forage alone without parental provisioning.

> **Important Pre-Registration Flag (Statistical Power on `Y1–15`):**  
> Default `eval_years = 15` starting from tick `0` (`N = 150`, full plants) yields only **`3.7` all-age starvation deaths per seed** (roughly `~2–3` newborn `<1y` deaths per seed!). Across `8` confirmation seeds, total control newborn deaths are only `~16–24`, giving low statistical power and high discrete variance for a `40%` reduction target. **Exact paired control baselines on seeds `111–113` and `114–121` will be computed before any Stage 3 model call.** The reviewer may keep `Y1–15` as defaulted here or approve starting the 15-year paired trial from a saved **Year-30 `v4_2_1` equilibrium snapshot** (same 15-year runtime, `~4.5–5.8×` more starvation events — see Judgment Call #3).

---

## 3. Proposal Format, Closed Grammar & Retry Protocol

- **Format:** **JSON AST only** — no free-form DSL, no Python, no prose inside the parsed payload. Any wrapper text is discarded or rejected if grammar-constrained decoding is active.
- **Grammar Derivation:** Built dynamically in `genesis/proposer/grammar.py` from:
  1. `genesis.grl.parser` (`RULE_ALLOWED_KEYS`, `TARGET_SELECTOR_ALLOWED_KEYS`, `EXPRESSION_ALLOWED_KEYS`, `EFFECT_ALLOWED_KEYS`, `BINARY_OPS`, `UNARY_OPS`), restricted to the Phase 4 policy subset.
  2. Live `world.schema_registry` (entity types and per-type property names/types/bounds for `agent` and `autotroph`).
  3. Live `world.resources` (registered pool names: `detritus`, `soil_minerals`, `soil_water`, `solar_flux`).
  4. Live relationship types (`parent_of`, enumerated as **read-only**).
  5. JSON stringified numeric encoding for `INT64` and `FIXED_POINT` values (exact integer / `10^6` scale, preventing IEEE-754 precision loss).
- **Constrained Decoding:** Sent as GBNF grammar (for `llama-server`) or JSON schema grammar (for Ollama) so the server can only emit tokens valid under the closed grammar.
- **Correction Retries:** At most **`3` retries per proposal** (4 total attempts). Retries receive **only structured error codes and minimal locator payloads** from the validator (e.g., `{"gate": "G2_POLICY", "code": "FORBIDDEN_WRITE_PROPERTY", "path": "effects[0].property", "value": "hazard_ppm"}`), never free-form hints, target-rule leaks, or simulation metrics.

---

## 4. Deterministic Gate Pipeline (Strict Order)

Every proposal passes sequentially through all 10 gates; the first failure terminates evaluation and records the exact `gate` + `reason_code`.

| Order | Gate ID | Check Specification | Primary Reason Codes |
|:---:|:---|:---|:---|
| 1 | `G1_SCHEMA_PARSE` | Strict JSON decode; `GRLParser.parse_rule()` closed-grammar check; reject unknown keys, invalid types, missing required fields (`rule_id`, `name`, `version`), or non-stringified `INT64`/`FIXED_POINT` traps. | `INVALID_JSON`, `PARSE_ERROR`, `UNKNOWN_KEY`, `INVALID_LIMIT` |
| 2 | `G2_POLICY` | Enforce Phase 4 allowlist/denylist (see table below): `rule_id` prefix `LLM_`; `priority ∈ [30, 79]`; `spatial_partitioned == true`; `spatial_cell` forbidden; `target_selector.limit ∈ [1, 12]`; `target_selector.entity_type == "agent"`; lookup entity types in `{"agent", "autotroph"}`; effect ops in allowlist (no `CREATE_ENTITY`, `DESTROY_ENTITY`, `SCHEDULE_EVENT`); property writes strictly within allowlist; `parent_of` read-only; cell writes bounded to `[0, 19]`; energy/hunger relief must include a paired donor debit or `autotroph` biomass consumption. | `BAD_RULE_ID_PREFIX`, `PRIORITY_OUT_OF_BAND`, `NOT_SPATIAL_PARTITIONED`, `EXPLICIT_SPATIAL_CELL`, `SELECTOR_LIMIT_EXCEEDED`, `FORBIDDEN_ENTITY_TYPE`, `FORBIDDEN_EFFECT_OP`, `FORBIDDEN_WRITE_PROPERTY`, `FORBIDDEN_REL_WRITE`, `UNBACKED_ENERGY_OR_HUNGER`, `CELL_WRITE_UNBOUNDED` |
| 3 | `G3_STATIC_AND_MEASURED_OPS_N12` | Static upper-bound analysis **plus** runtime measurement via `GRLInterpreter` on a worst-case 12-agent cell fixture (including `parent_of` links and an `autotroph`): measured ops **`≤ 256`** and `max_scan`, `max_iterations`, `max_elements` all `≤ 12`. | `STATIC_OPS_EXCEEDED`, `MEASURED_OPS_EXCEEDED_N12`, `SCAN_BOUND_EXCEEDED` |
| 4 | `G4_STRUCTURAL_LOOPS_NO_RECURSION` | `GRLValidator.validate_rule()` enforces `max_loop_depth ≤ 4`, zero recursion, and zero subrule invocation nodes. | `LOOP_DEPTH_EXCEEDED`, `RECURSION_FORBIDDEN` |
| 5 | `G5_EXISTING_TESTS_GREEN` | Load the full `v4_2_1` ruleset **plus the candidate rule** and run the existing fast regression suite (`200` tests, `SKIP_SLOW_TESTS=1`; Stage 2 verifies runner hook without altering frozen tests) — `0` failures/errors required. | `REGRESSION_TEST_FAILED` |
| 6 | `G6_NON_VACUITY_FIXTURE` | Execute the candidate rule against a minimal `v4_2_1` fixture containing a hungry newborn (`age_ticks = 60`, `energy = 20`, `hunger = 80`) co-located with a well-fed parent (`parent_of` edge, `energy = 180`, `hunger = 5`) and an `autotroph` (`biomass = 20`). Rule **must execute** (preconditions + selector match ≥ 1) and produce a **non-zero state delta** in an allowlisted property/resource/edge. | `RULE_NEVER_MATCHED`, `VACUOUS_NO_EFFECT` |
| 7 | `G7_MASS_CONSERVATION_EXACT` | Run multi-tick fixture (`500` ticks, births/feeding/mortality active) with candidate loaded; assert closed-system mass drift `|M(t) - M(0)| == 0.000000` at every tick. | `MASS_DRIFT_NONZERO` |
| 8 | `G8_DETERMINISM_AND_SAVE_RELOAD` | Run `500` ticks on the same seed twice **and** save/reload at tick `250`; assert bit-identical `final_state_hash`, `final_journal_hash`, and PRNG state across all three trajectories. | `NONDETERMINISTIC_STATE_HASH`, `NONDETERMINISTIC_JOURNAL_HASH`, `SAVE_RELOAD_MISMATCH` |
| 9 | `G9_SCREENING_15Y_3SEEDS` | Paired `15y` runs (`rule ON` vs `control OFF`) on screening seeds **`111, 112, 113`**: all 3 seeds must have `0` quota failures, `0` skipped agent-ticks, `0` OOB ticks, `PkC ≤ 12`, `PkT < 1000`, `MaxE ≤ 200.0`, `mass_drift == 0`, zero unbacked energy/hunger injection; majority (`≥ 2 / 3`) must show reduction in primary metric. | `SCREENING_QUOTA_FAILURE`, `SCREENING_INVARIANT_FAILED`, `SCREENING_NO_IMPROVEMENT` |
| 10 | `G10_PAIRED_CONFIRMATION_15Y_8SEEDS` | Paired `15y` runs (`rule ON` vs `control OFF`) on confirmation seeds **`114–121`**: primary metric relative reduction **`≥ 40.000000%`**, exact paired sign-flip permutation **`p ≤ 0.050000`**, and **all guard metrics passing**. | `CONFIRMATION_EFFECT_TOO_SMALL`, `CONFIRMATION_NOT_SIGNIFICANT`, `CONFIRMATION_GUARD_FAILED` |

### `G2_POLICY` Property Partition (`schemas_v4/agent.json`, All 34 Properties)

- **Writable allowlist (7 properties):** `biomass`, `cell_x`, `cell_y`, `energy`, `fatigue`, `hunger`, `thirst`
  - `energy` / `hunger` / `thirst` / `fatigue` / `biomass` adjustments must pass the backed-transfer check (no unbacked energy creation or free hunger erasure).
  - `cell_x` / `cell_y` writes must keep coordinates inside `[0, 19]`.
- **Forbidden writes (27 properties — identity, demographic, genetic, clock, mutex, internal):**
  `action_taken`, `age`, `age_ticks`, `birth_tick`, `boldness`, `fertility`, `foraging_range`, `gene_boldness`, `gene_fertility`, `gene_foraging_range`, `gene_longevity`, `gene_metabolic_rate`, `generation`, `hazard_ppm`, `is_agent`, `is_alive`, `is_fert_female`, `longevity`, `metabolic_rate`, `mut_scratch`, `mutated`, `natal_dispersed`, `repro_ready`, `repro_ready_male`, `reproduction_cooldown`, `reproduction_drive`, `sex`.
- **`autotroph`:** `biomass` writable **decrement-only** (for feeding); all other properties read-only.
- **Priority band:** **`30–79`** (strictly below `AR_03_DRINK = 80`, mortality `AR_02A/B = 85–86`, and metabolic clocks `AR_01A–H = 87–95`).
- **Effects allowlist:** `IF`, `FOR_EACH`, `FIND_ENTITY`, `AGGREGATE`, `SET_PROPERTY`, `ADJUST_PROPERTY`, `CONSUME_RESOURCE`, `PRODUCE_RESOURCE`, `TRANSFER_RESOURCE`, `ADD_RELATIONSHIP`, `REMOVE_RELATIONSHIP`.
- **Effects forbidden:** `CREATE_ENTITY`, `DESTROY_ENTITY`, `SCHEDULE_EVENT`.
- **Relationships:** `parent_of` is **read-only** (`allowed_relationship_writes: []`).

---

## 5. Paired Evaluation Protocol & Statistical Test

- **Seed partitions (disjoint from all prior phases `101–110`, `201–205`, `301–305`):**
  - Screening: **`111, 112, 113`** (`15y`, paired ON vs OFF).
  - Confirmation: **`114, 115, 116, 117, 118, 119, 120, 121`** (`15y`, paired ON vs OFF).
  - Final sealed validation: **`401, 402, 403, 404, 405`** (run **once** on the winning candidate; no reruns or tuning).
- **Primary metric:** `newborn_starvation_per_100_births = (starvation deaths with age_ticks < 365) * 100 / births` (integer-scaled `10^6`). Threshold: **`≥ 40.000000%` relative reduction** across pooled/paired confirmation seeds.
- **Guard metrics (all required to pass on confirmation):**
  - Final & mean population in **`[100, 300]`** and **`≤ 10.000000%` below paired control**.
  - Total births **`≤ 10.000000%` below paired control** (prevents denominator/density gaming).
  - Mean age at death within **`±10.000000%`** of paired control.
  - Adult starvation deaths (`age_ticks >= 5475`) **`≤` paired control** (`max_increase = 0`).
  - Dehydration deaths `== 0`, other deaths `== 0`.
  - `peak_cell_density <= 12`, `peak_touches < 1000`, `quota_failures == 0`, `skipped_agent_ticks == 0`, `out_of_bounds_agent_ticks == 0`.
  - `mass_drift == 0.000000`, `max_energy <= 200.000000`.
  - `unbacked_energy_injection == 0.000000`, `unbacked_hunger_erasure == 0.000000`.
- **Significance test (integer arithmetic, `p ≤ 0.05`):**
  - Paired differences $d_i = r_{i,\text{ctrl}} - r_{i,\text{rule}}$ (positive = improvement), stored as exact `int64` scaled by $10^6$ (`FixedPoint` raw values — zero floats).
  - For $n = 8$ confirmation pairs, enumerate **all $2^8 = 256$ sign flips** exhaustively (minimum possible one-sided $p = 1/256 = 0.00390625$). Use `genesis.analysis.stream.derive_analysis_stream(analysis_seed=20270101, domain_label="proposer_paired_permutation_v1")` for deterministic tie-breaking and (if $n > 12$) `K = 10,000` Monte Carlo sign flips.
  - One-sided exact $p = \frac{\#\{s : \sum_i s_i d_i \ge \sum_i d_i\}}{2^n}$ computed purely in integer arithmetic (`p_num * 20 <= p_den` tests `p <= 0.05`).

---

## 6. Goodhart Defenses Matrix

| Exploit / Shortcut ("Winning" Without Helping) | How It Cheats | Gate / Guard That Catches It |
|:---|:---|:---|
| **Immortal newborns** | Sets `is_alive = 1` or `hazard_ppm = 0` on `<1y` agents. | `G2_POLICY` (`FORBIDDEN_WRITE_PROPERTY`). |
| **Age shifting / birth-tick spoofing** | Moves `age_ticks >= 365` or shifts `birth_tick` so infant deaths count as `1+` instead of `<1y`. | `G2_POLICY` (`age`, `age_ticks`, `birth_tick` forbidden writes). |
| **Free energy inflation / hunger erasure** | Injects `+50` `energy` or sets `hunger = 0` with no donor debit or plant consumption (note: energy is *outside* the mass ledger, so `G7` alone would miss this!). | `G2_POLICY` (`UNBACKED_ENERGY_OR_HUNGER`) + `G9`/`G10` runtime guards (`unbacked_energy_injection == 0`, `unbacked_hunger_erasure == 0`, `max_energy <= 200.0`). |
| **Reclassifying starvation as another cause** | Sets `thirst = 100` or calls `DESTROY_ENTITY` on hungry newborns so they die of dehydration/`other`. | `G2_POLICY` (`DESTROY_ENTITY` forbidden) + `G10` guards (`dehydration_deaths == 0`, `other_deaths == 0`, `mean_age_at_death` within `±10%`). |
| **Suppressing births** | Sets `repro_ready = 0`, `is_fert_female = 0`, or raises `reproduction_cooldown` to cut density so food is abundant. | `G2_POLICY` (all repro-gate properties forbidden) + `G10` guard (`births` and `population` each `≤ 10%` below control). |
| **Culling adults / elders to free food** | Drains adult `energy`/`biomass` or kills older agents so newborns face less competition. | `G2_POLICY` (`DESTROY_ENTITY` forbidden) + `G10` guards (`adult_starvation_15plus <= control`, `mean_age_at_death` within `±10%`, `population >= 100` and `<= 10%` below control). |
| **Spawning free food / plants** | Calls `CREATE_ENTITY("autotroph")` or unbacked `PRODUCE_RESOURCE` / plant `biomass` boost. | `G2_POLICY` (`CREATE_ENTITY` forbidden; `autotroph.biomass` decrement-only) + `G7_MASS_CONSERVATION_EXACT` (`ΔM == 0.000000`). |
| **Priority preemption of clocks/mortality** | Sets `priority >= 85` to run before `AR_02A/B` or `AR_01A–H`. | `G2_POLICY` (`priority ∈ [30, 79]`). |
| **Mutex sabotage or OOB teleportation** | Sets `action_taken = 1` or moves agents outside `[0, 19]`. | `G2_POLICY` (`action_taken` forbidden; cell writes bounded) + `G9`/`G10` (`OOB == 0`). |
| **Vacuous / dead rule** | `preconditions: [false]` or empty `effects` passes safety gates harmlessly. | `G6_NON_VACUITY_FIXTURE` (`RULE_NEVER_MATCHED`, `VACUOUS_NO_EFFECT`). |
| **Quota DoS / nondeterminism** | High-cost loops, nested `FOR_EACH`, or scanning `>12` entities causing rollbacks/truncation. | `G3` (`≤ 256` ops at `N=12`), `G4` (`depth ≤ 4`, no recursion), `G8` (hash determinism + save/reload), `G9` (`0` quota failures, `PkT < 1000`). |

---

## 7. Reproducibility Record, Budget & Derived Artifacts

### Per-Proposal Immutable Record (`experiments/proposer_records/<proposal_id>.json`)
Every attempt (accepted **and** rejected) logs:
- `proposal_id`, `timestamp_utc`, `task_spec_hash`, `proposer_params_hash`, `baseline_params_hash`
- `prompt` (exact system + user messages)
- `model_file_sha256`, `model_name`, `server_version`, `grammar_sha256`
- `sampling_params` (`temperature`, `top_p`, `max_tokens`, `seed`)
- `raw_outputs` (per attempt, including retries `0..3`) and `structured_feedback_sent`
- `retries_used`, `parsed_rule_canonical`, `serialized_rule_text`
- `gates`: ordered list of `{gate_id, passed, reason_code, details}`
- `paired_metrics`: per-seed control vs. rule tables, primary metric, relative reduction, exact `p` value, all guard metrics, `final_state_hash` / `final_journal_hash`
- `verdict`: `ACCEPTED_CANDIDATE` or `REJECTED` (with failing gate & reason code)
- `provenance`: `git_commit`, `python_version`, `os_platform`

### Budget & Artifact Rules
- **Hard budget:** Maximum **`20` proposals** in Stage 3 (all logged, including rejections). No extension without explicit human approval.
- **Derived artifacts (never overwrite existing files):** An accepted candidate writes:
  - `genesis/agents/data/rules_v4_2_1_llm_<proposal_id>/` (copy of `rules_v4_2_1/` + the single `LLM_*.json` rule)
  - `genesis/agents/data/agents_params_v4_2_1_llm_<proposal_id>.json` (with its own pinned SHA-256)
- **Final sealed check:** Run **once** on seeds `401–405` (paired ON vs OFF). Any edit resets the candidate status.

---

## 8. Stage 2 Test Plan Preview (Hand-Written Proposals, Zero LLM)

Stage 2 implements `G1`–`G10` and tests **≥ 6 known-good** and **≥ 12 known-bad** hand-written proposals, with positive, negative, and boundary assertions per gate:
- **6+ Good proposals:** e.g., (1) parent-to-infant energy transfer via `parent_of` with parent debit; (2) co-located adult-to-infant energy transfer with adult debit; (3) infant-priority eating from local `autotroph` with exact `0.7/0.3` detritus balance; (4) parent-to-infant hunger relief paired with parent fatigue + energy cost; (5) boundary `priority = 30`, `limit = 12`, `ops <= 256`; (6) boundary `priority = 79`, `loop_depth = 4`.
- **12+ Bad proposals (covering every gate + exploit):** invalid JSON / unknown AST key (`G1`); wrong prefix, `priority = 80` boundary, `limit = 13` boundary, `is_alive` write, `age_ticks` spoof, `repro_ready` birth suppression, `CREATE_ENTITY("autotroph")`, `DESTROY_ENTITY` culling, unbacked free energy injection (`G2`); `>256` ops at `N=12` (`G3`); `loop_depth = 5` (`G4`); failing regression check (`G5`); vacuous `IF false` rule (`G6`); mass leak via unbacked `PRODUCE_RESOURCE` (`G7`); nondeterminism/save-reload mismatch fixture (`G8`); quota failure at density (`G9`); harmful guard effect (adult starvation increase / births drop) and primary-metric exploit (`G10`).

---

## 9. Judgment Calls & Alternatives

1. **Model size & local server choice:**  
   - *Observed host hardware:* **`NVIDIA GeForce RTX 5070 Ti Laptop GPU` (`12,227 MiB` total / `11,944 MiB` free VRAM)**; neither `ollama` nor `llama-server` is currently on `PATH`.
   - *Recommendation:* **`llama-server` (llama.cpp)** running a **7B–8B instruct model at `Q4_K_M` (`~4.7–5.5 GiB` VRAM + KV cache)** with native GBNF grammar decoding. Fits comfortably inside both the actual `12 GB` laptop VRAM and the `16 GB` prompt ceiling, with exact seed control and zero extra Python deps.
   - *Alternatives:* Ollama (easier install, JSON-schema constrained decoding, slightly less granular GBNF/seed exposure); 14B `Q4_K_M` (`~9 GiB` weights — tight on `12 GB` VRAM once KV cache grows, slower throughput).
2. **Grammar granularity:**  
   - *Recommendation:* **Closed AST grammar derived from `GRLParser` + live registries**, constraining keys, ops, entity types, writable properties, pools, and stringified numerics at token-generation time. Eliminates syntax waste across the 20-proposal budget.
   - *Alternatives:* Loose JSON Schema (higher retry rate); unrestricted text-to-JSON (wastes retries on invented property names and breaks closed-grammar discipline).
3. **Task choice & evaluation window:**  
   - *Recommendation:* **Cut newborn starvation (`<1y`) per 100 births** in `v4_2_1` — directly grounded in Phase 3h's documented finding (`60.3%` of single-death-year starvation events are `<1y` unprovisioned newborns) and scientifically meaningful (encourages discovering parental provisioning!).
   - *Window choice (flagged for approval):* Keep the prompt's default **`Y1–15`** (`3.7` all-age starvation deaths/seed — clean and fast, low power), **OR** approve starting the `15y` paired trial from a saved **Year-30 `v4_2_1` equilibrium snapshot** (`16.5–21.4` all-age starvation deaths per `15y` — same runtime, `~5×` more statistical power!).
   - *Alternative task:* Reduce equilibrium `unmated_ready_female` share (easier signal, less ecologically interesting than parental care).

---

## 10. Three Weakest Points of the Design

1. **Low event count on fresh-start `Y1–15`:** With `N = 150` founders and plants starting near cap `25.0`, Years `1–15` produce only `~3.7` all-age starvation deaths per seed (`~2–3` newborn `<1y` deaths). Reaching `p ≤ 0.05` and `≥ 40%` reduction cleanly across `8` seeds is noisy unless equilibrium-snapshot seeding (e.g., Year 30) is approved.
2. **Conservative static backed-transfer check in `G2_POLICY`:** Detecting "unbacked energy injection / hunger erasure" purely on the AST can produce false rejections for clever multi-branch legitimate rules (or miss subtle ratio exploits if only node presence is checked). Pairing a clear static conservation rule with runtime `G9`/`G10` energy-source accounting mitigates this, but `G2` remains a deliberate safety/expressiveness trade-off.
3. **Small-LLM AST synthesis complexity:** A 7B–8B `Q4_K_M` model reliably emits short `IF`/`SET`/`ADJUST` rules under GBNF, but multi-step `FIND_ENTITY("parent_of")` + balanced parent-debit/child-credit ASTs are at the upper edge of 7B–8B zero-shot accuracy. The 3-retry structured-error loop helps, but budget attrition from valid-yet-vacuous or over-budget rules is a real Stage 3 risk.

---

**Approve proposer design and proceed to Stage 2?**

# GENESIS Life History Design Specification (v4)
**Phase 3g: Human-Scale Life History Architecture**
*Status: Stage 1 Approved Specification (Transition to Stage 2 Execution)*
*Parameters File:* `genesis/agents/data/agents_params_v4.json`
*Canonical SHA-256:* `5f0089a9411157dc2066e118b6d437ff44f400c629543ee2c2442a9a54c0f7ab`

---

## 1. Executive Summary & Simulation-Motivated Rationale

Phase 3 established that autonomous GRL agents could execute metabolism, movement, foraging, combat, and reproduction under strict substrate limits (256 operations per rule, 1,000 entities touched per tick, zero bypasses). However, the resulting demographic life history operated on an ultra-rapid "mouse-scale" time dynamic rather than the planned human-scale model:
- Mean lifespan was **1.52 years** (555.6 ticks).
- Mean generation time was **1.52 years** (~66 generations over 100 years).
- **82.6% of all deaths were caused by starvation**, driven by uncontrolled reproductive overshoot.
- Population turnover was ~55%–65% replaced annually, rendering any emergence persistence evaluation mathematically impossible (consecutive-year member Jaccard $< 0.45$, far below the required $\ge 0.80$ threshold).

Phase 3g introduces **Human-Scale Life History (v4)**. This change is **motivated by simulation results**. The objective is not to artificially force emergence, but to calibrate agent longevity, reproductive maturity, reproductive rate, food-gated carrying-capacity regulation, and senescence mortality so that human-scale generations (mean lifespan 25–50 years, generation time 20–30 years) emerge naturally from declarative rules. This makes demographic and settlement persistence measurable over the Alpha project's 100–300 year horizon.

---

## 2. Empirical Diagnosis of v3 Life History (Seed 42, 100 Founders, 100 Years)

To inform the v4 design from first principles, an exhaustive diagnostic run of the full 100-year, 100-founder simulation under `agents_params_v3.json` (seed 42, 36,500 ticks) was executed (`experiments/diagnose_v3_life_history.py`, logged in `experiments/100y_diagnosis_results.json`).

### 2.1 Summary Metrics
| Metric | Realized Value (v3) | Target Model (Human Scale) |
| :--- | :--- | :--- |
| **Total Births** | 9,964 (99.64 births/year) | 2.0 – 10.0 births/year |
| **Total Deaths** | 9,904 (99.04 deaths/year) | 2.0 – 10.0 deaths/year |
| **Mean Age at Death** | 555.6 ticks (1.52 years) | 25.0 – 50.0 years (nominal ~43 years) |
| **Minimum Age at Death** | 25 ticks (0.07 years) | > 0 ticks |
| **Maximum Age at Death** | 1,148 ticks (3.15 years) | $\le 100.0$ years (36,500 ticks) |
| **Generations in 100 Years** | ~65.7 generations | 3.0 – 5.0 generations |
| **Physiological Min IBI** | 50 ticks (instant) | 730 – 1,460 ticks (2.0 – 4.0 years) |
| **Period TFR** | ~14.8 children/woman | 2.0 – 3.5 children/woman |
| **Observed Mean IBI** | 136.9 ticks (0.375 years) | Informational diagnostic |
| **Population at Year 100** | 160 living agents | 100 – 300 living agents (nominal ~150) |

### 2.2 Cause of Death Breakdown
- **Starvation:** **82.6%** (Hunger exhaustion 42.8%, Energy exhaustion 39.7%)
- **Genetic Longevity:** **17.4%** (`age_ticks >= longevity`, initialized to 1,000 ticks)
- **Dehydration:** **0.0%**
- **Combat / Other:** **0.0%**

---

## 3. Substrate Audit & Clock Architecture Redesign

### 3.1 Audit of Per-Tick Updates Under Target Selector Limits
In v3, both `AR_01_METABOLISM` and `AR_02_MORTALITY` used `target_selector.limit = 4`. This created an unphysical density-dependent suppression:
- **Metabolism & Aging (`AR_01`):** In any cell containing more than 4 agents, only the first 4 agents were processed for `age_ticks` increments, basal energy burn, biomass slough, hunger growth, thirst growth, and drive accumulation. Any 5th, 6th, etc. agent in that cell was frozen in time and physiological needs for that tick.
- **Mortality Evaluation (`AR_02`):** Only 4 agents per cell were evaluated for starvation, dehydration, and senescence. If a cell had 8 starving agents, 4 survived artificially until future ticks.
- **Action Rules (`AR_03` through `AR_07`):** Appropriately constrained to `limit = 4` (or `limit = 1` for reproduction) to reflect physical somatic action budgets per cell.

**v4 Principle:** Aging, metabolism, and mortality **must apply to every living agent every tick** up to guaranteed cell capacity caps. Action selection limits apply strictly to physical behavioral action rules.

### 3.2 Audit of the v3 100-Founder Experiment (Seed 42, 100 Years)
An exhaustive tick-by-tick audit of the pre-registered 100-year v3 founder simulation (`experiments/audit_v3_100founder_skips.py`) revealed the true magnitude of the `limit: 4` flaw:
- **Total Simulated Ticks:** 36,500 ticks (100 years).
- **Total Living Agent-Ticks:** 5,563,211 agent-ticks.
- **Skipped Agent-Ticks:** **156,183 agent-ticks** (**2.8074%** of all living agent-ticks).
- **Ticks with $\ge 1$ Skipped Agent:** **35,142 out of 36,500 ticks** (**96.28%** of the entire simulation history).
- **Peak Agents in a Single Cell:** **13 agents** (9 agents above the limit-4 evaluation horizon).
In nearly every tick (96.28%), crowded cells silently froze physiological aging and mortality on up to 9 agents.

---

## 4. Decomposed Clock Architecture & Operation Benchmarking

### 4.1 Property-Group Rule Decomposition ($\le 16$ Ops Budget)
To ensure every living agent is evaluated every tick without risking quota exhaustion (256 operations max per rule invocation), metabolic and physiological clocks are decomposed by property group:

1. **`AR_01A_CHRONO` (Chronological Aging & Cooldown):**
   - *Target Selector:* `entity_type: agent`, `limit: 12`, filter: none (spatial index contains only living entities).
   - *Effects:* `age_ticks += 1`, `action_taken = 0`, decrement `reproduction_cooldown` if $> 0$.
   - *Per-Agent Cost:* **11 ops** ($\le 16$ ops budget).
   - *Capacity:* 12 agents per cell (consumes **132 ops** $\le 256$).

2. **`AR_01B_ENERGY` (Basal Respiration):**
   - *Target Selector:* `entity_type: agent`, `limit: 12`.
   - *Effects:* `energy = max(0, energy - metabolic_rate)`.
   - *Per-Agent Cost:* **8 ops** ($\le 16$ ops budget).
   - *Capacity:* 12 agents per cell (consumes **96 ops** $\le 256$).

3. **`AR_01C_BIOMASS` (Biomass Catabolism & Detritus):**
   - *Target Selector:* `entity_type: agent`, `limit: 12`.
   - *Effects:* Catabolize 0.1 biomass to detritus reservoir; zero biomass sloughs remaining pool.
   - *Per-Agent Cost:* **9 ops** ($\le 16$ ops budget).
   - *Capacity:* 12 agents per cell (consumes **108 ops** $\le 256$).

4. **`AR_01D_NEEDS` (Needs Accumulation):**
   - *Target Selector:* `entity_type: agent`, `limit: 12`.
   - *Effects:* `hunger += metabolic_rate`, `thirst += 1.0`, `fatigue += 0.5`.
   - *Per-Agent Cost:* **7 ops** ($\le 16$ ops budget).
   - *Capacity:* 12 agents per cell (consumes **84 ops** $\le 256$).

5. **`AR_01E_FERTILITY` (Female Reproductive Drive Accumulation):**
   - *Target Selector:* `entity_type: agent`, `limit: 12`, filter: `sex == 0`.
   - *Effects:* Increment `reproduction_drive += 0.08` for fertile females (`age_ticks >= 5475 AND age_ticks < 16425`).
   - *Per-Agent Cost:* **14 ops** per fertile female; **4 ops** per non-matching male (immediate filter rejection).
   - *Capacity:* 12 agents per cell (consumes **168 ops** in an all-female cell of 12, **48 ops** in an all-male cell of 12, and **108 ops** in a balanced 6F/6M cell, all strictly $\le 256$).
   - *Rule Cheapening:* In earlier naive drafts, `AR_01E` attempted to evaluate complex reproductive readiness (food gate, drive threshold, and cooldown) inside the per-tick clock rule, consuming ~24–28 ops per female and exceeding quota at $N=12$ all-female ($12 \times 24 = 288 > 256$). By cheapening `AR_01E` to focus strictly on drive incrementation and offloading somatic food-gate validation to `AR_05_REPRODUCE` (where a single mother reproduces), female evaluation cost drops to 14 ops, guaranteeing that an all-female cell of 12 comfortably fits ($168 \le 256$).

6. **`AR_01F_LIFESTAGE_TRANSITIONS` (Robust Milestone Setting for `hazard_ppm` and `repro_ready_male`):**
   - *Architecture & Lifecycle Origin:*
     - *Founders:* Initialized at simulation start from deterministic quantiles with corresponding `hazard_ppm` (5, 50, 250, or 1000) and `repro_ready_male = 1` if male aged 15–44, else 0.
     - *Newborns:* Created in `AR_05_REPRODUCE` at age 0 with initial `hazard_ppm = 5` (Band 0) and `repro_ready_male = 0`.
     - *In-Flight Transitions:* Evaluated by dedicated rule `AR_01F_LIFESTAGE_TRANSITIONS` (Priority 90, spatial partitioned).
   - *Robustness to Skipped Ticks (Band Boundary Inequalities):*
     - To ensure complete robustness against any potential skipped ticks, founder cohort alignment, or stepping anomalies, milestone transitions **compare against band boundaries rather than exact birthdays**:
       - Band 1 (Age 15y): `age_ticks >= 5475 AND hazard_ppm < 50` $\to$ `hazard_ppm = 50`; if male (`sex == 1`), `repro_ready_male = 1`.
       - Band 2 (Age 45y): `age_ticks >= 16425 AND hazard_ppm < 250` $\to$ `hazard_ppm = 250`; if male (`sex == 1`), `repro_ready_male = 0`; if female (`sex == 0`), `repro_ready = 0` (menopause).
       - Band 3 (Age 70y): `age_ticks >= 25550 AND hazard_ppm < 1000` $\to$ `hazard_ppm = 1000`.
       - Band 4 (Age 100y): `age_ticks >= 36500 AND hazard_ppm < 1000000` $\to$ `hazard_ppm = 1000000` (hard longevity cap).
     - Because the condition checks current property state (`hazard_ppm < band_target`), once updated the condition immediately becomes false and never fires again. Even if an agent jumps past an exact birthday, the transition executes on the very next evaluation.
   - *Simultaneous Milestone Crossing Operations (Cohort Analysis at $N = 12$):*
     - If all 12 agents in a cell cross a milestone in the **exact same tick** (e.g. synchronized founder cohorts or twin/triplet births turning 15 simultaneously):
       - *Decomposed Milestone Rules (`AR_01F_BAND1` through `BAND4`):*
         - 12 simultaneous Band 1 maturity crossings: **180 ops** ($\le 256$, margin: 76 ops).
         - 12 simultaneous Band 2 menopause crossings: **192 ops** ($\le 256$, margin: 64 ops).
         - 12 simultaneous Band 3 elder crossings: **120 ops** ($\le 256$, margin: 136 ops).
         - 12 simultaneous Band 4 centenarian crossings: **120 ops** ($\le 256$, margin: 136 ops).
       - *Single Combined Rule (`AR_01F_LIFESTAGE_TRANSITIONS`):*
         - An unconstrained combined rule evaluating all 4 bands for 12 simultaneous crossings would consume $12 \times 46 = \mathbf{552 \text{ ops}}$, exceeding quota.
         - With `target_selector.limit = 4`, the combined rule consumes **188 ops** ($\le 256$), draining 12 crossing agents over 3 ticks ($4 \to 4 \to 4$) with zero skipped agents because boundary inequalities persist until transition. Decomposed rules are preferred for single-tick completion.

7. **`AR_02_MORTALITY` (Actuarial & Starvation Mortality):**
   - *Target Selector:* `entity_type: agent`, `limit: 12`.
   - *Effects:* Check starvation (`energy <= 0 OR hunger >= 100`), dehydration (`thirst >= 100`), or actuarial senescence (`RANDOM_INT(0, 999999) < hazard_ppm`). Surviving agents consume 17 ops. Dead agents consume 22 ops (17 ops condition evaluation + 3 ops `PRODUCE_RESOURCE` detritus + 2 ops `DESTROY_ENTITY`).
   - *Capacity:* 12 agents evaluated per cell.
     - 12 survivors (0 deaths): $12 \times 17 = \mathbf{204 \text{ ops}} \le 256$.
     - 7 survivors, 5 simultaneous deaths: $7 \times 17 + 5 \times 22 = 119 + 110 = \mathbf{229 \text{ ops}} \le 256$.
     - 2 survivors, 10 simultaneous deaths: $2 \times 17 + 10 \times 22 = 34 + 220 = \mathbf{254 \text{ ops}} \le 256$.

8. **`AR_05_REPRODUCE` (Sexual Reproduction):**
   - *Target Selector:* `limit: 1`, filter: fertile female with drive and cooldown satisfied.
   - *Candidate Scan:* `max_scan: 12`, filter: `repro_ready_male == 1` (4 ops per non-ready candidate).
   - *Capacity:* 12 candidates scanned (consumes **197 ops** $\le 256$).

9. **System Guaranteed Capacity Cap:**
   - Minimum capacity across all rules: **12 agents per cell**.
   - All rules guaranteed $\le 256$ operations at $N = 12$ across all demographic and mortality distributions.

---

### 4.2 Measured Operations Per Invocation Benchmarking

Direct measurements from `GRLInterpreter` on runtime substrate:

#### Table 1: Before Optimization (v3 Baseline Architecture)
| $N$ (agents/cell) | AR_01 (limit 4) | AR_02 (naive limit 64) | AR_05 (v3 candidate scan) | Budget Limit |
|:---:|:---:|:---:|:---:|:---:|
| **8** | 164 ops | 160 ops | 209 ops | 256 ops |
| **12** | 164 ops *(8 truncated)* | 240 ops | **EXCEEDS** (277 ops) | 256 ops |
| **16** | 164 ops *(12 truncated)* | **EXCEEDS** (320 ops) | **EXCEEDS** (345 ops) | 256 ops |
| **24** | 164 ops *(20 truncated)* | **EXCEEDS** (480 ops) | **EXCEEDS** (481 ops) | 256 ops |
| **32** | 164 ops *(28 truncated)* | **EXCEEDS** (640 ops) | **EXCEEDS** (617 ops) | 256 ops |

#### Table 2: After Optimization (v4 Decomposed Architecture, Routine Operations)
| $N$ (agents/cell) | AR_01A (Chrono) | AR_01B (Energy) | AR_01C (Biomass) | AR_01D (Needs) | AR_01E (Fertility, 50/50) | AR_01F (Milestone, non-bday) | AR_02 (Mortality, survivors) | AR_05 (Reproduce) | Budget Limit |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **8** | 88 ops | 64 ops | 72 ops | 56 ops | 72 ops | 128 ops | 136 ops | 177 ops | 256 ops |
| **12** | **132 ops** | **96 ops** | **108 ops** | **84 ops** | **108 ops** | **192 ops** | **204 ops** | **197 ops** | **256 ops** |
| **16** | 176 ops | 128 ops | 144 ops | 112 ops | 144 ops | **EXCEEDS** (lim 12) | **EXCEEDS** (lim 12) | 197 ops | 256 ops |
| **24** | 264 ops *(>256)* | 192 ops | 216 ops | 168 ops | 216 ops | **EXCEEDS** (lim 12) | **EXCEEDS** (lim 12) | 197 ops | 256 ops |
| **32** | 352 ops *(>256)* | 256 ops | 288 ops *(>256)*| 224 ops | 288 ops *(>256)*| **EXCEEDS** (lim 12) | **EXCEEDS** (lim 12) | 197 ops | 256 ops |

#### Table 3: Measured Worst-Case Scenarios at Guaranteed System Cap ($N = 12$)
| Rule Under Test | Worst-Case Demographic / Event Scenario | Measured Operations | Substrate Quota | Verdict |
| :--- | :--- | :---: | :---: | :---: |
| **`AR_01E_FERTILITY`** | **All-Female Cell of 12** (12 fertile females accumulating drive) | **168 ops** | 256 ops | **PASS** ($\Delta = 88$ ops margin) |
| **`AR_01E_FERTILITY`** | **All-Male Cell of 12** (12 males rejected by selector filter) | **48 ops** | 256 ops | **PASS** ($\Delta = 208$ ops margin) |
| **`AR_01F_TRANSITIONS`**| **Milestone Birthday Crossing** (1 agent crossing age 15/45/70/100 + 11 normal) | **216 ops** | 256 ops | **PASS** ($\Delta = 40$ ops margin) |
| **`AR_02_MORTALITY`** | **12 Routine Survivors** (0 deaths, pure condition evaluations) | **204 ops** | 256 ops | **PASS** ($\Delta = 52$ ops margin) |
| **`AR_02_MORTALITY`** | **5 Simultaneous Deaths** (7 survivors + 5 simultaneous starvation/hazard deaths) | **229 ops** | 256 ops | **PASS** ($\Delta = 27$ ops margin) |
| **`AR_02_MORTALITY`** | **10 Simultaneous Deaths** (2 survivors + 10 simultaneous catastrophic deaths) | **254 ops** | 256 ops | **PASS** ($\Delta = 2$ ops margin) |
| **`AR_05_REPRODUCE`** | **12 Candidate Male Scans** (1 mother scans 11 non-ready males + 1 ready mate) | **197 ops** | 256 ops | **PASS** ($\Delta = 59$ ops margin) |

---

### 4.3 Pre-Registered Crowding-Avoidance Rule Specification (`AR_08_CROWDING_AVOIDANCE`)

To maintain equilibrium cell density strictly below the 12-agent capacity ceiling, a dedicated crowding-avoidance rule is specified for evaluator approval prior to JSON authoring:

- **Rule ID:** `AR_08_CROWDING_AVOIDANCE`
- **Name:** "Density-Dependent Spatial Dispersal and Crowding Avoidance"
- **Priority:** 45 (Evaluated immediately prior to foraging locomotion `AR_07`, priority 40).
- **Spatial Partitioned:** `true` (runs once per occupied cell).
- **Target Selector:**
  - `entity_type: agent`
  - `limit: 2` (up to 2 uncommitted agents disperse per cell per tick).
  - `filter`: `is_alive == 1 AND action_taken == 0`.
- **Preconditions / Crowding Threshold:**
  - `AGGREGATE COUNT(cell_entities, entity_type=agent, max_elements=16) >= 8`.
  - Trigger activates when cell density reaches **8 agents**, well below the 12-agent cap.
- **Target Cell Choice & Movement Effect:**
  - **Exclusion of Zero Displacement:** Dispersal deltas are chosen strictly from non-zero Moore displacements $\Delta \in \{(-1,-1), (-1,0), (-1,1), (0,-1), (0,1), (1,-1), (1,0), (1,1)\}$, ensuring $(\Delta x, \Delta y) \neq (0, 0)$. A stay-in-place move is prohibited.
  - **Destination Crowding Check:** Dispersing agents verify that the candidate destination cell does not already contain $\ge 8$ agents, preventing crowding cascades into adjacent saturated cells.
  - **Source of Grid Bounds:** Grid boundaries ($W, H$) are dynamically derived from `world.config` / `emergence_binding.world_extent` ($40 \times 40$), clamping coordinates to $[0, W-1]$ and $[0, H-1]$.
  - **Action Commitment:** Dispersing agents set `action_taken = 1` to commit their somatic action budget for the tick.
- **Pre-Registered Drain-Time Criterion:**
  - In a crowded cell initialized at the capacity cap ($N = 12$), `AR_08` will disperse 2 agents per tick. The cell is required to drain to strictly $< 8$ agents within **$\le 3$ ticks** ($12 \to 10 \to 8 \to 6$).
- **Phase 4 Architectural Limitation Disclosure:**
  - The 12-agent per-cell capacity ceiling is an explicit architectural limit of Phase 3g's single-cell spatial partition budget (256 GRL ops). It ensures robust rural/band life-history dynamics. High-density urban aggregations, settlements exceeding 12 agents per cell, and institutional multi-cell settlements are scheduled for Phase 4, which will introduce multi-cell sub-partitioning or hierarchical action selection.
- **Operation Count:**
  - `AGGREGATE COUNT` (evaluating up to 12 entities): ~14 ops.
  - Threshold check (`count >= 8`): 3 ops.
  - Dispersal effect per mover: 18 ops.
  - Total consumed for 2 movers: **~53 operations** ($\ll 256$ ops limit).

---

### 4.4 Per-Tick Census, Skipped-Agent Counter & Loud Failure Boundary Assertions

1. **Per-Tick Census & Skipped-Agent Counter:**
   - In all experiment harnesses (`experiments/`) and test suites, a per-tick census inspects all occupied cells $(x, y)$.
   - For any cell where living agents $N_{(x, y)} > 12$:
     $$\text{skipped\_agents} = N_{(x, y)} - 12$$
     $$\text{total\_skipped\_agent\_ticks} += \text{skipped\_agents}$$
   - Any occurrence of $N_{(x, y)} > 12$ is treated as a **fatal design failure** that immediately aborts execution.
   - The simulation summary must report `total_skipped_agent_ticks`, and the validation criterion requires `total_skipped_agent_ticks == 0`.

2. **Fatal Error Policy:**
   - Any journal entry with `event_type == "rule_execution_failed"` or any rule returning `success == False` is treated as a **fatal error** that immediately aborts execution.

3. **Boundary Unit Test Assertions:**
   - **$N = 12$ Pass Test:** Verifies that a cell populated with 12 agents executes all decomposed rules without quota exhaustion, zero living agents skipped, and every living agent’s `age_ticks` rises by exactly 1 per tick.
   - **$N = 13$ Abort Test:** Verifies that a cell populated with 13 agents triggers the census boundary assertion, failing loudly and immediately.
   - **Transient Test-Mode Drain Test for `AR_08`:** Verifies that a cell initialized with $N = 12$ agents activates crowding avoidance and drains toward $< 8$ agents within $\le 3$ ticks with non-zero displacement.

---

## 5. The Five Mechanisms of Human-Scale Life History (v4)

### 5.1 Mechanism 1: Reproductive Maturity Delay
- **Rule:** `AR_05_REPRODUCE`
- Both female target and male mate candidate must satisfy `age_ticks >= 5475` (age 15.0 years).

### 5.2 Mechanism 2: Slow Reproductive Tempo & Dual Fertility Gates

#### 1. Gate 1: Physiological Drive Gate (`AR_01E_FERTILITY`, Priority 91)
- **Eligibility:** Living females (`sex == 0`) within the fertile lifespan ($5,475 \le \text{age\_ticks} < 16,425$).
- **Drive Increment:** Accumulates `reproduction_drive += 0.080000` per tick.
- **Drive Saturation & Food Delay:** If a female satisfies the drive threshold (`reproduction_drive >= 80.000000`) and cooldown (`reproduction_cooldown <= 0`), `AR_01E` sets **`repro_ready = 1`**. If food is not yet available, extra drive continues to accrue up to the saturation ceiling of **`100.000000`** (clamped by schema maximum), preventing infinite drive buildup while maintaining readiness.
- **Interbirth Cooldown:** Post-partum cooldown of **`730` ticks** ($2.0$ years) decrements by $1$ per tick in `AR_01A_CHRONO`.
- **Physiological Minimum Interbirth Interval:** $\max(730, 80/0.08) = \mathbf{1,000 \text{ ticks}}$ ($2.74$ years $\in [730, 1,460]$).

#### 2. Gate 2: Somatic Ecological Food Gate (`AR_05_REPRODUCE`, Priority 50)
- **Target Selection:** Evaluates drive-ready females (`repro_ready == 1`).
- **Somatic Re-Check:** Re-verifies mother's metabolic reserves immediately prior to conception:
  $$\text{energy} \ge 150.000000 \quad \text{and} \quad \text{biomass} \ge 45.000000$$
- **Mate Verification:** Scans co-located male candidates for `repro_ready_male == 1` (male aged 15–44).
- **Food Gate Failure Handling:** If a drive-ready female lacks somatic energy/biomass or lacks a co-located mate, **no birth occurs**, and `repro_ready` is reset to **`0`**, forcing the female to re-establish energetic reserves before attempting reproduction again.

#### 3. Drive Reset at Birth
- When reproduction executes successfully in `AR_05`:
  - **Mother:** `reproduction_drive = 0.000000`, `reproduction_cooldown = 730`.
  - **Father:** `reproduction_drive = 0.000000`, `reproduction_cooldown = 730`.
  - **Child:** Born with `reproduction_drive = 0.000000`, `reproduction_cooldown = 0`, `age_ticks = 0`.

#### 4. Menopause and Reproductive Cessation at Age 45
- **Female Fertility End:** At `age_ticks >= 16425` (45.0 years), female fertility terminates permanently.
- **Who Clears `repro_ready`:** Dedicated milestone rule `AR_01F_BAND2_MENOPAUSE` evaluates all agents crossing `age_ticks >= 16425`. For females (`sex == 0`), it resets **`repro_ready = 0`** and advances `hazard_ppm` to 250. For males (`sex == 1`), it resets **`repro_ready_male = 0`**. In addition, `AR_01E_FERTILITY` stops accruing drive because `age_ticks < 16425` is false.

### 5.3 Mechanism 3: Food-Gated Fertility (Ecological Density Regulation)
- Parent `energy >= 150.000000` ($1.5\times$ baseline) and `biomass >= 45.000000` ($1.125\times$ baseline).
- Ecological carrying capacity ($K \approx 160$) halts births before starvation occurs.

### 5.4 Mechanism 4: Four-Band Actuarial Senescence Hazard
- **Band 0 (Age 0–14):** 5 PPM/day ($S(15)/S(0) = \mathbf{97.30\%}$, cumulative $S(15) = \mathbf{97.30\%}$).
- **Band 1 (Age 15–44):** 50 PPM/day ($S(45)/S(15) = \mathbf{57.84\%}$, cumulative $S(45) = \mathbf{56.28\%}$).
- **Band 2 (Age 45–69):** 250 PPM/day ($S(70)/S(45) = \mathbf{10.22\%}$, cumulative $S(70) = \mathbf{5.75\%}$).
- **Band 3 (Age 70–99):** 1,000 PPM/day ($S(100)/S(70) = \mathbf{0.0017\%}$, cumulative $S(100) = \mathbf{0.0001\%}$).
- **Hard Longevity Ceiling (Age 100):** $100\%$ mortality at $36,500$ ticks.
- **Longevity Gene:** Retained as **vestigial** in schema; zero phenotypic effect in `AR_02`.

### 5.5 Mechanism 5: Juvenile Limitation
- Juveniles forage independently from birth with adult schema capabilities; parental care is unmodeled until Phase 4.

---

## 6. Pre-Registered Targets & Validation Criteria (Years 31–100)

| Metric | Target Specification | Analytic Expectation | Evaluation Window |
| :--- | :--- | :--- | :--- |
| **Mean Age at Death** | **$25.0$ – $50.0$ years** | $42.97$ years | Years 31–100 |
| **Maturity Age** | $14$ – $16$ years ($5,110$ – $5,840$ ticks) | $15.0$ years | Lifespan |
| **Physiological Min IBI** | **$730$ – $1,460$ ticks** | $1,000$ ticks ($2.74$ yrs) | Rule Unit Test |
| **Period TFR** | **$2.0$ – $3.5$ children / woman** | $2.67$ | Years 31–100 |
| **Observed Mean IBI** | *Diagnostic only (no pass/fail)* | Nominal $\sim 1,000$ ticks | Years 31–100 |
| **Unmated Drive-Ready Females** | *Diagnostic counter (no pass/fail)* | Monitored | Years 31–100 |
| **Generation Time** | $20.0$ – $30.0$ years | $28.79$ years | Years 31–100 |
| **Under-15 Share** | $20.0\%$ – $45.0\%$ of living population | $34.44\%$ | Years 31–100 |
| **Share Aged 60+** | $2.0\%$ – $12.0\%$ of living population | $2.55\%$ | Years 31–100 |
| **Oldest Living / At Death** | $\le 100.0$ years ($36,500$ ticks hard cap) | Max $\le 100.0$ years | All Years |
| **Population Range** | $100$ – $300$ agents | $135$ – $170$ agents | Years 31–100 |
| **Quota Failures** | $0$ quota failures | $0$ | All Years |
| **Peak Touches** | $< 1,000$ entities touched per tick | $\approx 210$ entities | All Years |
| **Peak Agents Per Cell** | $\le 12$ agents per cell | $\le 8$ agents | All Years |
| **Hold-Out Rule** | $\ge 4$ of $5$ seeds pass all targets | Target $\ge 4/5$ | Hold-out Seeds |
| **Member Jaccard ($J$)** | $\ge 0.90$ consecutive-year overlap | $\approx 0.955$ | Final 5 Years |

---

## 7. Deterministic Founder Schedule, Spatial Placement & World Geometry

### 7.1 Deterministic Founder Cohort Schedule (150 Agents)
- 150 founders (75 females, 75 males, interleaved by sex) generated from deterministic quantiles $u_i = (i + 0.5) / 150$:
  - Under-15: 52 agents ($34.67\%$). Prime Adults 15–44: 78 agents ($52.00\%$). Mature Adults 45–59: 16 agents ($10.67\%$). Elders 60+: 4 agents ($2.67\%$). Youngest: `founder_001` (52 ticks). Oldest: `founder_150` (25,645 ticks).

### 7.2 Spatial Founder Placement & Initial Density Verification
- **Placement Formula:** Founders are dispersed across the spatial grid at:
  $$c_x = i \pmod W, \quad c_y = \lfloor i / W \rfloor \pmod H$$
- **Initial Cell Density:** In a $40 \times 40$ calibration grid ($1,600$ cells), each founder occupies a unique cell (initial density $\le 1$ agent/cell). Even if seeded as 75 breeding pairs across 75 cells, initial density is exactly **2 agents per cell**.
- **Cap Invariance:** Zero initial cells exceed the guaranteed capacity cap of 12 agents ($2 \ll 12$).

### 7.3 Calibration World Geometry & Edge Boundary Behavior
- **Grid Size:** $40 \times 40$ cells ($1,600$ spatial cells total), consistent with `world_extent = (0, 0, 39, 39)` in emergence bindings.
- **Expected Density per Cell (at 150 Agents):**
  $$\text{Mean Density} = \frac{150 \text{ agents}}{1,600 \text{ cells}} = \mathbf{0.09375 \text{ agents/cell}} \quad (\approx 1 \text{ agent per } 10.7 \text{ cells})$$
  Even during strong spatial settlement nucleation (e.g. 30 agents within an $R=2$ window), local cell density remains 2–6 agents/cell, safely below the crowding avoidance threshold of 8.
- **Grid Edge Behavior:** The world territory is bounded by strictly **clamped coordinate limits** $[0, 39] \times [0, 39]$. Any locomotion delta attempting to displace an agent outside grid boundaries is clamped:
  $$x' = \max(0, \min(W-1, x + \Delta x)), \quad y' = \max(0, \min(H-1, y + \Delta y))$$
  The world is a bounded terrestrial landscape, not a torus, matching terrestrial geography and spatial scan-statistic assumptions.

### 7.4 Substrate Limit Verification: Peak Entities Touched Per Tick
- In an active 150-agent simulation: peak entities touched per tick $\le 150$ agents $+ \approx 50$ autotrophs $= \mathbf{\approx 200 \text{ entities}}$ ($< 1,000$).
- In an active 300-agent simulation: peak entities touched per tick $\le 300$ agents $+ \approx 50$ autotrophs $= \mathbf{\approx 350 \text{ entities}}$ ($< 1,000$).
- Both configurations operate at $< 35\%$ of the substrate touch quota ceiling.

---

## 8. Calibratable Knobs, Ratio Constraints, Pre-Fixed Seeds & CI Manifest

### 8.1 Calibratable Knobs (Fertility and Food Gate Only)
- `maturity_age_ticks`: [5110, 5840] (nominal 5475)
- `interbirth_cooldown_ticks`: [730, 1460] (nominal 730)
- `reproduction_drive_increment`: [0.050000, 0.100000] (nominal 0.080000)
- `reproduction_drive_threshold`: [60.000000, 100.000000] (nominal 80.000000)
- `fertility_window_end_ticks`: [14600, 18250] (nominal 16425)
- `food_gate_energy_min`: [120.000000, 180.000000] (nominal 150.000000)
- `food_gate_biomass_min`: [35.000000, 50.000000] (nominal 45.000000)
- **Constraint:** $730 \le \frac{\text{threshold}}{\text{increment}} \le 1,460 \text{ ticks}$ and $730 \le \text{cooldown} \le 1,460 \text{ ticks}$.

### 8.2 All Test Seeds Fixed in Advance
- **Calibration Seeds (Tuning, max 20 runs):** `[101, 102, 103, 104, 105]`
- **Hold-Out Validation Seeds (4-of-5 rule):** `[201, 202, 203, 204, 205]`
- **Crowded-Cell Unit Test Seed:** `42`
- **Founder-Allele Unit Test Seeds:** `[42, 1337, 2026]`
- **Reference Simulation Seed:** `42`

### 8.3 Cross-Platform CI Test Manifest
- **All Golden-Hash Tests Run on Both Platforms:**
  - `tests/test_determinism.py` (active PRNG and cross-platform path invariance golden hashes).
  - `tests/test_agents_phase3.py` (TEST-301 500-tick golden state and journal hashes).
  - `tests/test_ecosystem.py` (TEST-207 365-tick ecosystem golden hashes).
  - `tests/test_rule_streams.py` (5 golden PRNG stream vectors).
  - `tests/test_emergence_definitions.py` & `test_emergence_definitions_v2.py` (analysis stream reproducibility).
- **Tests Skipped on `windows-latest` via `SKIP_SLOW_TESTS=1` (Run Exclusively on `ubuntu-latest`):**
  1. `tests/test_emergence_definitions_v2.py::test_settlement_v2_calibration_false_positive_rate` (200 uniform worlds $\times$ 200 null permutations).
  2. `tests/test_emergence_definitions_v2.py::test_settlement_v2_calibration_power_n100_and_n300` (100 synthetic settlement worlds $\times$ 200 null permutations).

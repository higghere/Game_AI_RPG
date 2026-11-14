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

### 3.2 Redesigned Clock Architecture ($\le 10$ Ops per Agent)
To allow every agent in a cell to be evaluated without exceeding the 256 GRL op limit:
1. **Cached `hazard_ppm` in Agent Schema:**
   - Instead of evaluating nested 4-band IF conditions every tick for every agent (~25 ops), each agent carries a cached integer property `hazard_ppm` (Band 0: 5, Band 1: 50, Band 2: 250, Band 3: 1000, Age 100: 1,000,000).
   - In `AR_02_MORTALITY`, the daily hazard comparison is simply `RANDOM_INT(0, 999999) < target.hazard_ppm` (3 ops).
   - Total condition evaluation per agent is streamlined to 13 ops, consuming only **17 ops total** per surviving agent (including target selector inspection).
2. **Cached `repro_ready` Flag in `AR_05`:**
   - In `AR_05_REPRODUCE`, evaluating a non-matching candidate previously consumed 16–25 ops.
   - An agent property `repro_ready` (1 if female aged 15–44 with energy $\ge 150$, biomass $\ge 45$, drive $\ge 80$, cooldown $\le 0$; otherwise 0) is maintained during state transitions.
   - The target selector filter evaluates simply `target.repro_ready == 1`, reducing candidate rejection cost to **exactly 4 operations**.

---

## 4. Operation Benchmarking & Maximum Guaranteed Agents per Cell

Direct empirical instrumentation in `GRLInterpreter` measuring operations consumed per spatial cell invocation:

### 4.1 Before vs After Optimization Tables

#### Table 1: Before Optimization (v3 Baseline Rules)
| Cell Density ($N$) | AR_01_METABOLISM | AR_02_MORTALITY (all) | AR_05_REPRODUCE (worst-case scan) | Budget Limit |
| :--- | :--- | :--- | :--- | :--- |
| **$N = 8$ agents** | 164 ops | 160 ops | 209 ops | 256 ops |
| **$N = 16$ agents** | 164 ops | **EXCEEDS (>256)** | **EXCEEDS (>256)** | 256 ops |
| **$N = 24$ agents** | 164 ops | **EXCEEDS (>256)** | **EXCEEDS (>256)** | 256 ops |
| **$N = 32$ agents** | 164 ops | **EXCEEDS (>256)** | **EXCEEDS (>256)** | 256 ops |

#### Table 2: After Optimization (v4 Redesigned Architecture)
| Cell Density ($N$) | AR_01_METABOLISM | AR_02_MORTALITY (min(N,12)) | AR_05_REPRODUCE (worst-case scan) | Budget Limit |
| :--- | :--- | :--- | :--- | :--- |
| **$N = 8$ agents** | 164 ops | 136 ops | 171 ops | 256 ops |
| **$N = 16$ agents** | 164 ops | 204 ops | 203 ops | 256 ops |
| **$N = 24$ agents** | 164 ops | 204 ops | 235 ops | 256 ops |
| **$N = 28$ agents** | 164 ops | 204 ops | 251 ops | 256 ops |
| **$N = 32$ agents** | 164 ops | 204 ops | **EXCEEDS at $N \ge 30$** | 256 ops |

### 4.2 Maximum Guaranteed Agents per Cell ($N_{\text{cap}}$)
Computed directly from measured execution costs:
- **`AR_01_METABOLISM`:** $N_{\max} = \mathbf{27 \text{ agents}}$ (4 matching candidates + 23 non-matching scans at 4 ops each $= 164 + 92 = 256$ ops).
- **`AR_02_MORTALITY`:** $N_{\max} = \mathbf{12 \text{ agents}}$ evaluated per cell invocation ($12 \times 17 = 204$ ops nominal, $\le 252$ ops worst-case dying $\le 256$).
- **`AR_05_REPRODUCE`:** $N_{\max} = \mathbf{29 \text{ agents}}$ (139 ops reproduction block $+ 29 \times 4 \text{ ops non-matching candidate scans} = 255 \text{ ops} \le 256$).
- **Design Cap & Density Failure Policy:**
  In 100-year runs over 50 cells ($10 \times 5$), average population density is $3.0$ agents/cell. The design ceiling is set to **12 agents per cell**. Any simulation run that develops an equilibrium cell density $> 12$ agents is treated as a **design failure to report, not to tune**.
- **Loud Failure Boundary Test:**
  Unit tests verify that `AR_05` executes cleanly at $N = 28$ ($251$ ops) and fails loudly with `QuotaExceededError` at $N = 32$; and that unconstrained `AR_02` fails loudly with `QuotaExceededError` at $N = 16$.

---

## 5. The Five Mechanisms of Human-Scale Life History (v4)

### 5.1 Mechanism 1: Reproductive Maturity Delay
- **Rule:** `AR_05_REPRODUCE`
- Both female target and male mate candidate must satisfy `age_ticks >= 5475` (age 15.0 years).

### 5.2 Mechanism 2: Slow Reproductive Tempo & Symmetric Fertile Window
- **Rule:** `AR_01_METABOLISM` and `AR_05_REPRODUCE`
- `reproduction_drive` resets to **`0.000000`** for both parents upon birth.
- `reproduction_drive_increment` = **`0.080000`** per tick; `reproduction_drive_threshold` = **`80.000000`**.
- Interbirth cooldown = **`730` ticks** ($2.0$ years).
- Physiological minimum interbirth interval: $\max(730, 80/0.08) = \mathbf{1,000 \text{ ticks}}$ ($2.74$ years $\in [730, 1,460]$).
- Male and female fertility cap: `age_ticks < 16425` (age 45.0 years).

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

## 7. Deterministic Founder Schedule (150 Agents from Stationary Quantiles)

- 150 founders (75 females, 75 males, interleaved by sex) generated from deterministic quantiles $u_i = (i + 0.5) / 150$:
  - Under-15: 52 agents ($34.67\%$). Prime Adults 15–44: 78 agents ($52.00\%$). Mature Adults 45–59: 16 agents ($10.67\%$). Elders 60+: 4 agents ($2.67\%$). Youngest: `founder_001` (52 ticks). Oldest: `founder_150` (25,645 ticks).

---

## 8. Calibratable Knobs, Ratio Constraints & Pre-Fixed Seeds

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

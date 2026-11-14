# GENESIS Life History Design Specification (v4)
**Phase 3g: Human-Scale Life History Architecture**
*Status: Stage 1 Approved Specification (Stopped for Quota Review before Stage 2)*
*Parameters File:* `genesis/agents/data/agents_params_v4.json`
*Canonical SHA-256:* `ea7aa052cab18d0efe0b12ea46cbc42806e4d514a86747d12bb21f5cda96d027`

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
Tracking exact mortality conditions (energy depletion $\le 0$, hunger accumulation $\ge 100$, thirst accumulation $\ge 100$, and genetic longevity ceiling `age_ticks >= longevity`):
- **Starvation:** **82.6%**
  - Hunger exhaustion (`hunger >= 100`): **42.8%**
  - Energy exhaustion (`energy <= 0`): **39.7%**
- **Genetic Longevity:** **17.4%** (`age_ticks >= longevity`, where v3 initialized `longevity = 1000` ticks $\approx 2.74$ years).
- **Dehydration:** **0.0%** (water access in the 10×5 substrate was consistently adequate).
- **Combat / Other:** **0.0%**.

---

## 3. The Five Mechanisms of Human-Scale Life History (v4)

### 3.1 Mechanism 1: Reproductive Maturity Delay
- **Rule:** `AR_05_REPRODUCE`
- **Specification:** Agents cannot reproduce until reaching physiological maturity at age **14–16 years** (5,110–5,840 ticks), nominal **15 years** ($5,475$ ticks).
- **Implementation:** Both maternal target and paternal candidate must satisfy `age_ticks >= 5475`.

### 3.2 Mechanism 2: Slow Reproductive Tempo & Symmetric Fertile Window
- **Rule:** `AR_01_METABOLISM` and `AR_05_REPRODUCE`
- **Drive Reset at Birth:** **Yes**, upon a successful birth in `AR_05_REPRODUCE`, `reproduction_drive` explicitly resets to **`0.000000`** for both the mother and the father.
- **Drive Accumulation Rate & Minimum Interbirth Interval:**
  - `reproduction_drive_increment` in `AR_01_METABOLISM` is nominally set to **`0.080000`** per tick when energy is adequate.
  - At `reproduction_drive_threshold = 80.000000`, accumulating threshold drive requires $80.0 / 0.08 = 1,000$ ticks ($2.74$ years).
  - The interbirth cooldown is set to **`730` ticks** ($2.0$ years).
  - The effective physiological minimum interbirth interval is:
    $$\text{IBI}_{\min} = \max(730, 1000) = 1,000 \text{ ticks} = \mathbf{2.74 \text{ years}} \quad (1,000 \in [730, 1,460] \text{ ticks})$$
- **Target Replacement (Made Before Any Simulation Run):**
  - The mean interbirth target is **replaced** with two gating criteria:
    1. **Physiological Minimum Interval:** Must lie in **[730, 1,460] ticks** (verified by rule-level unit test).
    2. **Period Total Fertility Rate (Period TFR):** Must lie in **[2.0, 3.5]** children per woman over Years 31–100.
  - The observed mean interval between births is reported as an **informational diagnostic** with no pass or fail verdict.
- **Symmetric Fertile Window End (Male & Female):**
  - In `AR_05_REPRODUCE`, both the female target and the male candidate must satisfy `age_ticks < 16425` (age 45.0 years).
  - Adding paternal checks brings `AR_05_REPRODUCE` nominal execution to **186 operations**.

### 3.3 Mechanism 3: Food-Gated Fertility (Ecological Density Regulation)
- **Rule:** `AR_05_REPRODUCE`
- **Reconciliation with Schema Maxima:**
  - `agent.json`: `energy.default = 100.0`, `energy.max = 1000.0`; `biomass.default = 40.0`, `biomass.max = 500.0`.
  - Gate: `energy >= 150.000000` ($1.5\times$ baseline), `biomass >= 45.000000` ($1.125\times$ baseline).
- **How the Gate Binds at Equilibrium:**
  - Ecological supply: 50 autotrophs $\times 0.80 \times 4.0 = 160.0 \text{ energy/tick}$. Basal drain: $1.0 \text{ energy/tick/agent}$.
  - At $N \to 150\text{--}160$, total consumption equals 100% of production. Per-capita intake drops to maintenance ($1.0/\text{tick}$). Energy oscillates in $[60.0, 110.0]$ and cannot reach $150.0$.
  - The food gate **binds**: births drop cleanly to zero before hunger accumulation or starvation begins.

### 3.4 Mechanism 4: Four-Band Actuarial Senescence Hazard
- **Rule:** `AR_02_MORTALITY`
- **Fixed First-Principles Hazard Constants:**
  - **Band 0 (Age 0–14):** 5 PPM/day ($\approx 0.18\%$/year, conditional interval survival $S(15)/S(0) = \mathbf{97.30\%}$, cumulative $S(15) = \mathbf{97.30\%}$).
  - **Band 1 (Age 15–44):** 50 PPM/day ($\approx 1.81\%$/year, conditional interval survival $S(45)/S(15) = \mathbf{57.84\%}$, cumulative $S(45) = \mathbf{56.28\%}$).
  - **Band 2 (Age 45–69):** 250 PPM/day ($\approx 8.73\%$/year, conditional interval survival $S(70)/S(45) = \mathbf{10.22\%}$, cumulative $S(70) = \mathbf{5.75\%}$).
  - **Band 3 (Age 70–99):** 1,000 PPM/day ($\approx 30.59\%$/year, conditional interval survival $S(100)/S(70) = \mathbf{0.0017\%}$, cumulative $S(100) = \mathbf{0.0001\%}$).
  - **Hard Longevity Ceiling (Age 100):** $100\%$ mortality at $36,500$ ticks ($S(100^+) = 0.0000\%$).
- **Vestigial Status of the Longevity Gene:**
  - `gene_longevity` and `longevity` are **vestigial** in v4. Retained in `agent.json` purely for 5-locus Mendelian genetic index conservation, with zero phenotypic effect in `AR_02_MORTALITY`.

### 3.5 Mechanism 5: Juvenile Limitation & Explicit Boundary
- Juveniles forage independently from birth with adult schema capabilities; parental care and lactation are unmodeled until Phase 4.

---

## 4. Generation Time Formula, Actual Cadence & Analytic Derivation

### 4.1 Generation Time Formulation ($T_g$)
$$T_g = \frac{\bar{A}_{\text{mother}} + \bar{A}_{\text{father}}}{2}$$
- **Maternal Age ($\bar{A}_{\text{mother}}$):**
  Discrete birth parities $A_i \in \{17.74, 20.48, \dots, 42.40\}$ weighted by $S(A_i)$ yields:
  $$\bar{A}_{\text{mother}} = \mathbf{28.94 \text{ years}}$$
- **Paternal Age ($\bar{A}_{\text{father}}$):**
  - Uncapped fathers ($15$ to $100$): $\bar{A}_{\text{father}} = 33.70 \text{ years} \implies T_g = \mathbf{31.32 \text{ years}}$ (fails $[20, 30]$).
  - Symmetric paternal gating ($15$ to $45$): $\bar{A}_{\text{father}} = 28.64 \text{ years} \implies T_g = \mathbf{28.79 \text{ years}}$ (passes $[20, 30]$).
  Nominal generation time is explicitly derived as **28.8 years** (not claiming a centre of 25).

### 4.2 Stationary Life Table & Period TFR
- Total person-days $T = 15,683.8 \text{ days} \implies \text{Mean age at death } e_0 = \mathbf{42.97 \text{ years}}$ (falls in $[25.0, 50.0]$).
- Age shares: Under-15 = $\mathbf{34.44\%}$ (in $[20\%, 45\%]$), Prime 15–44 = $\mathbf{52.31\%}$, Mature 45–59 = $\mathbf{10.70\%}$, Elders 60+ = $\mathbf{2.55\%}$ (in $[2\%, 12\%]$).
- Annual births at $N^* = 150$: $B = 3.49$ births/year.
- Period TFR: $30 \times (3.49 / 39.23) = \mathbf{2.67}$ children/woman (in $[2.0, 3.5]$).

---

## 5. Cohort Projection: A Model of the Design Assumptions

Tested 100 single-year age cohorts projected over 100 years across initial populations $N_0 \in [80, 220]$. Under the design assumptions, the system asymptotically damps to $N^* \approx 150.3$ agents without limit cycles.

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
| **Hold-Out Rule** | $\ge 4$ of $5$ seeds pass all targets | Target $\ge 4/5$ | Hold-out Seeds |
| **Member Jaccard ($J$)** | $\ge 0.90$ consecutive-year overlap | $\approx 0.955$ | Final 5 Years |

---

## 7. Deterministic Founder Schedule (150 Agents from Stationary Quantiles)

- 150 founders (75 females, 75 males, interleaved by sex) generated from deterministic quantiles $u_i = (i + 0.5) / 150$:
  - Under-15: 52 agents ($34.67\%$). Prime Adults 15–44: 78 agents ($52.00\%$). Mature Adults 45–59: 16 agents ($10.67\%$). Elders 60+: 4 agents ($2.67\%$). Youngest: `founder_001` (52 ticks). Oldest: `founder_150` (25,645 ticks).

---

## 8. Calibratable Knobs, Ratio Constraints & Pre-Fixed Seeds

### 8.1 Calibratable Knobs (Fertility and Food Gate Only)
The four senescence hazard bands are **fixed first-principles constants**. Only fertility and food-gate parameters may be tuned:
- `maturity_age_ticks`: [5110, 5840] (nominal 5475)
- `interbirth_cooldown_ticks`: [730, 1460] (nominal 730)
- `reproduction_drive_increment`: [0.050000, 0.100000] (nominal 0.080000)
- `reproduction_drive_threshold`: [60.000000, 100.000000] (nominal 80.000000)
- `fertility_window_end_ticks`: [14600, 18250] (nominal 16425)
- `food_gate_energy_min`: [120.000000, 180.000000] (nominal 150.000000)
- `food_gate_biomass_min`: [35.000000, 50.000000] (nominal 45.000000)

### 8.2 Biological Knob Ratio Constraint
$$730 \le \frac{\text{reproduction\_drive\_threshold}}{\text{reproduction\_drive\_increment}} \le 1,460 \text{ ticks} \quad \text{and} \quad 730 \le \text{interbirth\_cooldown\_ticks} \le 1,460 \text{ ticks}$$

### 8.3 All Test Seeds Fixed in Advance
- **Calibration Seeds (Tuning, max 20 runs):** `[101, 102, 103, 104, 105]`
- **Hold-Out Validation Seeds (4-of-5 rule):** `[201, 202, 203, 204, 205]`
- **Crowded-Cell Unit Test Seed:** `42`
- **Founder-Allele Unit Test Seeds:** `[42, 1337, 2026]`
- **Reference Simulation Seed:** `42`

---

## 9. Substrate Quota Analysis: Measured Operations in Crowded Cells

### 9.1 Measured Operations per Cell Invocation ($N = 8, 16, 24, 32$ Agents)
Direct empirical instrumentation in `GRLInterpreter` measuring operations consumed per spatial cell invocation:

| Rule | $N = 8$ Agents | $N = 16$ Agents | $N = 24$ Agents | $N = 32$ Agents | Budget Limit | Status / Violation |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **AR_01_METABOLISM** (Nominal, limit 4) | 164 ops | 164 ops | 164 ops | 164 ops | 256 ops | PASS |
| **AR_01_METABOLISM** (Worst-case scan) | 180 ops | 212 ops | 244 ops | **276 ops** | 256 ops | **EXCEEDS 256 at $N=32$** |
| **AR_02_MORTALITY** (with limit 4) | 80–100 ops | 80–100 ops | 80–100 ops | 80–100 ops | 256 ops | PASS |
| **AR_02_MORTALITY** (Evaluating all agents) | 160–200 ops | **320–400 ops** | **480–600 ops** | **640–800 ops** | 256 ops | **EXCEEDS 256 at $N \ge 16$** |
| **AR_05_REPRODUCE** (Nominal, limit 1) | 175–186 ops | 175–186 ops | 175–186 ops | 175–186 ops | 256 ops | PASS |
| **AR_05_REPRODUCE** (Worst-case scan) | 209 ops | **289 ops** | **369 ops** | **449 ops** | 256 ops | **EXCEEDS 256 at $N \ge 16$** |

### 9.2 Reconciliation with Stage 1 Estimates
1. **AR_01 (Stage 1 estimate: ~22 ops):**
   - The Stage 1 estimate of ~22 was the static AST node count in the effects block. Executing effects on 1 agent consumes ~37–41 ops. Because `AR_01` has `target_selector.limit = 4`, a single cell invocation executes effects on **4 agents**, yielding $4 \times 41 = 164$ ops nominal. In the worst case where $(N - 4)$ non-matching entities are evaluated in the target selector before finding 4 matching agents, each candidate inspection adds 4 ops. At $N=32$, $164 + (28 \times 4) = 276 \text{ ops} > 256$.
2. **AR_02 (Stage 1 estimate: ~48 ops):**
   - The Stage 1 estimate of ~48 ops was the cost to evaluate the 4-band age hazard branch and execute detritus production/entity destruction for **one single dying agent** (15 ops condition + 10 ops effects + 4 ops selector $\approx 29\text{--}48$ ops). If `AR_02` evaluates **every agent in the cell** without a limit of 4, the per-cell invocation cost scales as $N \times 20$ ops (nominal) or $N \times 25$ ops (worst-case dying). While $N=8$ consumes 160–200 ops ($\le 256$), $N=16$ consumes 320–400 ops, directly triggering `QuotaExceededError`.
3. **AR_05 (Stage 1 estimate: ~56 ops):**
   - The Stage 1 estimate of ~56 ops reflected the newly added fertility checks. However, the Mendelian inheritance block (child entity creation, 5 loci inheritance, mutation PRNGs, trait calculation, 2 parent edges) consumes **150 ops** on its own. Total nominal execution is 175–186 ops ($\le 256$). But in the worst-case where non-matching agents must be scanned in the target selector before finding a matching female, each candidate costs 16 ops. If more than 4 non-matching candidates are scanned before the female, total operations exceed 256 ($N=16$: 289 ops; $N=24$: 369 ops; $N=32$: 449 ops).

---

## 10. Hard Gate Stop: Quota Exceeded Under Crowded Cell Scans

In accordance with the instruction (*"if any rule exceeds 256, stop and report"*), execution has stopped before running Stage 2 simulations because:
1. `AR_02_MORTALITY` evaluating all agents in cells with $N \ge 16$ agents consumes **320 to 800 operations**, exceeding the 256 limit.
2. `AR_05_REPRODUCE` under worst-case pre-filter scans in cells with $N \ge 16$ agents consumes **289 to 449 operations**, exceeding the 256 limit.
3. `AR_01_METABOLISM` under worst-case pre-filter scans in cells with $N = 32$ agents consumes **276 operations**, exceeding the 256 limit.

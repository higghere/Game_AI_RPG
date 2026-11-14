# GENESIS Life History Design Specification (v4)
**Phase 3g: Human-Scale Life History Architecture**
*Status: Stage 1 Approved Specification (Transition to Stage 2)*
*Parameters File:* `genesis/agents/data/agents_params_v4.json`
*Canonical SHA-256:* `88b023d46259c453106dd350e4a75d0dee2a5da8bd96f6fe46988385e7841688`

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
| **Mean Interbirth Interval** | 136.9 ticks (0.375 years = 4.5 months) | Diagnostic only (nominal ~1,000 ticks) |
| **Period TFR** | ~14.8 children/woman | 2.0 – 3.5 children/woman |
| **Population at Year 100** | 160 living agents | 100 – 300 living agents (nominal ~150) |

### 2.2 Cause of Death Breakdown
Tracking exact mortality conditions (energy depletion $\le 0$, hunger accumulation $\ge 100$, thirst accumulation $\ge 100$, and genetic longevity ceiling `age_ticks >= longevity`):
- **Starvation:** **82.6%**
  - Hunger exhaustion (`hunger >= 100`): **42.8%**
  - Energy exhaustion (`energy <= 0`): **39.7%**
- **Genetic Longevity:** **17.4%** (`age_ticks >= longevity`, where v3 initialized `longevity = 1000` ticks $\approx 2.74$ years).
- **Dehydration:** **0.0%** (water access in the 10×5 substrate was consistently adequate).
- **Combat / Other:** **0.0%**.

### 2.3 Age-at-Death Distribution
- **0 – 1 Years (0 – 364 ticks):** 4,142 deaths (**41.8%**) — massive infant starvation.
- **1 – 2 Years (365 – 729 ticks):** 3,982 deaths (**40.2%**) — juvenile/early adult starvation.
- **2 – 3 Years (730 – 1,094 ticks):** 1,778 deaths (**18.0%**) — starvation and genetic longevity ceiling.
- **3+ Years (1,095+ ticks):** 2 deaths (**0.02%**) — absolute maximum lived was 1,148 ticks (3.15 years).

### 2.4 Population Age Structure at Year 100
- **Under 15 Years (0 – 5,474 ticks):** **100.0%** of living agents.
- **Adults (15 – 59 Years):** **0.0%** of living agents.
- **Elders (60+ Years):** **0.0%** of living agents.
- **Mean Living Agent Age:** **1.09 years** (399.1 ticks).

### 2.5 Root Cause Diagnosis
The demographic collapse into high-turnover boom-and-bust cycles is driven by a single structural feedback loop:
1. **Hyper-fecundity:** In v3, `reproduction_drive` incremented by `+0.50` every tick when energy was positive. Agents reached the reproduction threshold (`60.0`) in just 120 ticks.
2. **Instant Maturity:** Agents matured at age 50 ticks (~0.14 years) and reproduced immediately upon meeting another agent.
3. **Zero Cooldown:** After giving birth, the parent immediately accumulated drive and reproduced again within ~130 ticks.
4. **Carrying Capacity Overshoot:** When the population surged past ecological capacity ($\sim 160$ agents), plant biomass was stripped to zero.
5. **Universal Starvation:** Newly born infants and depleted parents starved within 20–50 ticks, truncating average life expectancy to 1.5 years and preventing any agent from reaching adulthood.

---

## 3. The Five Mechanisms of Human-Scale Life History (v4)

```mermaid
flowchart TD
    subgraph Reproduction ["Reproduction Gating (AR_05)"]
        Mat["Maturity Gate\n(Female & Male Age >= 15 Years)"] --> FertCap["Fertility Window\n(Female & Male Age < 45 Years)"]
        FertCap --> Cool["Interbirth Cooldown\n(Cooldown <= 0, 730-1460 Ticks)"]
        Cool --> Food["Food / Surplus Gate\n(Energy >= 150 & Biomass >= 45)"]
        Food --> ReproAction["Birth Event\n(Drive Resets to 0, Cooldown = 730)"]
    end

    subgraph Mortality ["Mortality & Senescence (AR_02)"]
        AgeCheck["Age & Hazard Check\n(Evaluates All Living Agents, Limit 64)"]
        AgeCheck --> B0["Band 0 (0-14y): 5 PPM/day\n(Cond Surv 97.30%, Cumul Surv 97.30%)"]
        AgeCheck --> B1["Band 1 (15-44y): 50 PPM/day\n(Cond Surv 57.84%, Cumul Surv 56.28%)"]
        AgeCheck --> B2["Band 2 (45-69y): 250 PPM/day\n(Cond Surv 10.22%, Cumul Surv 5.75%)"]
        AgeCheck --> B3["Band 3 (70-99y): 1000 PPM/day\n(Cond Surv 0.0017%, Cumul Surv 0.0001%)"]
        AgeCheck --> Cap["Age >= 100 Years (36,500 ticks)\n(Hard Ceiling 100% Mortality)"]
    end
```

### 3.1 Mechanism 1: Reproductive Maturity Delay
- **Rule:** `AR_05_REPRODUCE`
- **Specification:** Agents cannot reproduce until reaching physiological maturity at age **14–16 years** (5,110–5,840 ticks), nominal **15 years** ($5,475$ ticks).
- **Implementation:** Both maternal target and paternal candidate must satisfy `age_ticks >= 5475`.
- **Impact:** Completely eliminates infant/child reproduction, preventing rapid generation compounding.

### 3.2 Mechanism 2: Slow Reproductive Tempo & Symmetric Fertile Window
- **Rule:** `AR_01_METABOLISM` and `AR_05_REPRODUCE`
- **Drive Reset at Birth:** **Yes**, upon a successful birth in `AR_05_REPRODUCE`, `reproduction_drive` explicitly resets to **`0.000000`** for both the mother and the father.
- **Drive Accumulation Rate & Minimum Interbirth Interval:**
  - `reproduction_drive_increment` in `AR_01_METABOLISM` is nominally set to **`0.080000`** per tick when energy is adequate.
  - At `reproduction_drive_threshold = 80.000000`, accumulating threshold drive requires:
    $$\frac{80.000000}{0.080000} = 1,000 \text{ ticks} = \mathbf{2.74 \text{ years}}$$
  - The interbirth cooldown is set to **`730` ticks** ($2.0$ years).
  - The effective physiological minimum interbirth interval is governed by drive re-accumulation:
    $$\text{IBI}_{\min} = \max(730, 1000) = 1,000 \text{ ticks} = \mathbf{2.74 \text{ years}} \quad (1,000 \in [730, 1,460] \text{ ticks})$$
- **Target Replacement (Made Before Any Simulation Run):**
  - The mean interbirth target is **replaced** with two gating criteria:
    1. **Physiological Minimum Interval:** Must lie in **[730, 1,460] ticks** (verified by rule-level unit test).
    2. **Period Total Fertility Rate (Period TFR):** Must lie in **[2.0, 3.5]** children per woman over Years 31–100.
  - The observed mean interval between births is reported as an **informational diagnostic** with no pass or fail verdict.
- **Symmetric Fertile Window End (Male & Female):**
  - Human females and males experience natural reproductive cessation.
  - In `AR_05_REPRODUCE`, both the female target and the male mate candidate must satisfy `age_ticks < 16425` (age 45.0 years).
  - Paternal maturity and upper fertility cap are explicitly enforced in `AR_05_REPRODUCE`:
    `candidate.age_ticks >= 5475` AND `candidate.age_ticks < 16425`.
  - **New Operation Count:** Adding paternal maturity, paternal age cap, and father cooldown reset to `AR_05_REPRODUCE` adds 11 operations, bringing total rule operations to **186 operations** (well below the 256 GRL op limit, leaving 70 operations of headroom).

### 3.3 Mechanism 3: Food-Gated Fertility (Ecological Density Regulation)
- **Rule:** `AR_05_REPRODUCE`
- **Reconciliation with Schema Maxima:**
  - In `agent.json`, property bounds and defaults are:
    - `energy`: min $0.0$, default $100.0$, max $1000.0$.
    - `biomass`: min $0.0$, default $40.0$, max $500.0$.
    - `reproduction_drive`: min $0.0$, default $0.0$, max $200.0$.
  - The food-gate thresholds:
    - Parent `energy >= 150.000000` ($1.5\times$ default starting energy, 15% of schema max 1000.0).
    - Parent `biomass >= 45.000000` ($1.125\times$ default starting biomass, 9% of schema max 500.0).
- **How the Gate Binds at Equilibrium:**
  - Net primary production across the 10×5 substrate (50 autotrophs, growth 0.80 mass/tick, 4.0 energy yield) is $50 \times 0.80 \times 4.0 = 160.0$ energy/tick.
  - Basal metabolic drain is $1.0$ energy/tick per agent.
  - When population approaches carrying capacity ($N \to 150\text{--}160$), total metabolic demand ($150\text{--}160$ energy/tick) consumes 100% of plant production. Plants are harvested as soon as they reach the minimum feeding threshold of 10.0 biomass.
  - Per-capita energy intake falls to maintenance ($1.0$ energy/tick). Agents oscillate around their baseline energy ($60.0$–$110.0$) and cannot accumulate the $150.0$ surplus.
  - The food gate **binds**: births drop cleanly to zero *before* food deprivation crosses into hunger accumulation ($> 50.0$) or starvation ($hunger \ge 100$ or $energy \le 0$).

### 3.4 Mechanism 4: Four-Band Actuarial Senescence Hazard
- **Rule:** `AR_02_MORTALITY`
- **Fixed First-Principles Hazard Constants:**
  - **Band 0 (Age 0 – 14 years / 0 – 5,474 ticks):**
    - Daily hazard: **5 PPM/tick** ($0.0005\%$/day).
    - Annual mortality: $1 - (1 - 5 \times 10^{-6})^{365} \approx 0.18\%$/year.
    - Conditional 15-year interval survival: $S(15)/S(0) = \mathbf{97.30\%}$.
    - Cumulative survival from birth to age 15: $S(15) = \mathbf{97.30\%}$.
  - **Band 1 (Age 15 – 44 years / 5,475 – 16,424 ticks):**
    - Daily hazard: **50 PPM/tick** ($0.005\%$/day).
    - Annual mortality: $1 - (1 - 5 \times 10^{-5})^{365} \approx 1.81\%$/year.
    - Conditional 30-year interval survival: $S(45)/S(15) = \mathbf{57.84\%}$.
    - Cumulative survival from birth to age 45: $S(45) = \mathbf{56.28\%}$.
  - **Band 2 (Age 45 – 69 years / 16,425 – 25,549 ticks):**
    - Daily hazard: **250 PPM/tick** ($0.025\%$/day).
    - Annual mortality: $1 - (1 - 2.5 \times 10^{-4})^{365} \approx 8.73\%$/year.
    - Conditional 25-year interval survival: $S(70)/S(45) = \mathbf{10.22\%}$.
    - Cumulative survival from birth to age 70: $S(70) = \mathbf{5.75\%}$.
  - **Band 3 (Age 70 – 99 years / 25,550 – 36,499 ticks):**
    - Daily hazard: **1,000 PPM/tick** ($0.100\%$/day).
    - Annual mortality: $1 - (1 - 1 \times 10^{-3})^{365} \approx 30.59\%$/year.
    - Conditional 30-year interval survival: $S(100)/S(70) = \mathbf{0.0017\%}$.
    - Cumulative survival from birth to age 100: $S(100) = \mathbf{0.0001\%}$.
  - **Hard Longevity Ceiling (Age 100 years / 36,500 ticks):**
    - If `age_ticks >= 36500`, mortality is $100\%$ ($1,000,000$ PPM).
- **Vestigial Status of the Longevity Gene:**
  - The `gene_longevity` locus (and corresponding `longevity` trait) is **vestigial** in v4.
  - It is retained in `agent.json` purely for 5-locus Mendelian genetic architecture index conservation and backward compatibility with Layer 1/2 tests.
  - It has zero phenotypic effect in `AR_02_MORTALITY`, where mortality is governed solely by the 4-band actuarial hazard schedule and the 36,500-tick hard cap.

### 3.5 Mechanism 5: Juvenile Limitation & Explicit Boundary
- **Limitation:** In Phase 3g, juvenile agents forage and move independently using the standard adult schema from birth. There is currently no parental nursing, milk transfer, or direct food sharing.
- **Ecological Context:** Because food-gated fertility ensures offspring are only conceived and born when food is plentiful, juveniles forage successfully on the autotroph substrate without experiencing the infant starvation waves observed in v3.

---

## 4. Generation Time Formula, Actual Cadence & Analytic Derivation

### 4.1 Generation Time Formulation ($T_g$)
Generation time $T_g$ is defined as the mean age of parents at the birth of their offspring, computed across both mothers and fathers:
$$T_g = \frac{\bar{A}_{\text{mother}} + \bar{A}_{\text{father}}}{2}$$

#### Maternal Age ($\bar{A}_{\text{mother}}$)
Females mature at age 15.0 years ($5,475$ ticks). Accumulating reproductive drive from 0 to 80 at rate 0.08/tick requires 1,000 ticks ($2.74$ years). The earliest possible first birth occurs at age:
$$A_{\text{first}} = 15.0 + 2.74 = 17.74 \text{ years}$$
Subsequent births occur at discrete parities spaced by the minimum interval $\Delta t = 2.74$ years up to the fertility window end at age 45:
$$\text{Parities: } \{17.74, 20.48, 23.22, 25.96, 28.70, 31.44, 34.18, 36.92, 39.66, 42.40\}$$
Weighting each parity $A_i$ by the survival probability $S(A_i)$ yields:
$$\bar{A}_{\text{mother}} = \frac{\sum_i A_i S(A_i)}{\sum_i S(A_i)} = \mathbf{28.94 \text{ years}}$$

#### Paternal Age ($\bar{A}_{\text{father}}$) and Impact of Paternal Fertility Capping
The male mating pool depends directly on whether fathers are subject to the fertile window cap ($15$ to $45$ years) or are uncapped ($15$ to $100$ years):
1. **Case A: Uncapped Fathers ($15$ to $100$ years):**
   $$\bar{A}_{\text{father}} = \frac{\int_{15}^{100} t S(t) dt}{\int_{15}^{100} S(t) dt} = \mathbf{33.70 \text{ years}} \implies T_g = \frac{28.94 + 33.70}{2} = \mathbf{31.32 \text{ years}}$$
   *Outcome:* $31.32 > 30.0$. An uncapped paternal pool **fails** the pre-registered $[20.0, 30.0]$ target.
2. **Case B (Nominal Specification): Symmetric Paternal Fertility Gating ($15$ to $45$ years):**
   `AR_05_REPRODUCE` checks `mate.age_ticks >= 5475` and `mate.age_ticks < 16425`:
   $$\bar{A}_{\text{father}} = \frac{\int_{15}^{45} t S(t) dt}{\int_{15}^{45} S(t) dt} = \mathbf{28.64 \text{ years}} \implies T_g = \frac{28.94 + 28.64}{2} = \mathbf{28.79 \text{ years}}$$
   *Outcome:* $28.79 \in [20.0, 30.0]$.

**Conclusion on Pre-Registered Target:** The nominal setting is **expected to pass** the $[20.0, 30.0]$ range under symmetric paternal fertility gating ($T_g = 28.79$ years). We do not claim a centre of 25; nominal generation time is explicitly derived as **28.8 years**.

---

### 4.2 Exact Analytic Derivation of Life Table & Demographic Shares

Integrating the continuous piecewise hazard function:
$$h(t) = \begin{cases}
h_0 = 5 \times 10^{-6} \text{ day}^{-1} & 0 \le t < 5,475 \text{ (Ages 0--14, } d_0 = 5,475\text{)} \\
h_1 = 50 \times 10^{-6} \text{ day}^{-1} & 5,475 \le t < 16,425 \text{ (Ages 15--44, } d_1 = 10,950\text{)} \\
h_2 = 250 \times 10^{-6} \text{ day}^{-1} & 16,425 \le t < 25,550 \text{ (Ages 45--69, } d_2 = 9,125\text{)} \\
h_3 = 1,000 \times 10^{-6} \text{ day}^{-1} & 25,550 \le t < 36,500 \text{ (Ages 70--99, } d_3 = 10,950\text{)} \\
\infty & t \ge 36,500 \text{ (Age 100)}
\end{cases}$$

- **Survival at boundaries:**
  - Cumulative: $S(0) = 1.000000$, $S(15) = \mathbf{0.972996}$, $S(45) = \mathbf{0.562775}$, $S(70) = \mathbf{0.057491}$, $S(100) = \mathbf{0.000001}$, $S(100^+) = 0.000000$.
- **Person-Days Lived ($I_k = [S(t_a) - S(t_b)] / h_k$):**
  - $I_0 = 5,400.8 \text{ person-days}$
  - $I_1 = 8,204.4 \text{ person-days}$
  - $I_2 = 2,021.1 \text{ person-days}$
  - $I_3 = 57.5 \text{ person-days}$
  - Total person-days $T = 5,400.8 + 8,204.4 + 2,021.1 + 57.5 = \mathbf{15,683.8 \text{ days}}$
- **Mean Age at Death ($e_0$):**
  $$e_0 = \frac{15,683.8}{365} = \mathbf{42.97 \text{ years}} \quad (\text{falls in } [25.0, 50.0])$$
- **Stationary Age Shares:**
  - **Under-15 Share:** $I_0 / T = 5,400.8 / 15,683.8 = \mathbf{34.44\%}$ (falls in $[20\%, 45\%]$).
  - **Ages 15–44 Share:** $I_1 / T = 8,204.4 / 15,683.8 = \mathbf{52.31\%}$.
  - **Ages 45–59 Share:** $1,678.5 / 15,683.8 = \mathbf{10.70\%}$.
  - **Share Aged 60+:** $(342.6 + 57.5) / 15,683.8 = \mathbf{2.55\%}$ (falls in $[2\%, 12\%]$).
- **Annual Births & Deaths:**
  $$B = D = \frac{N^*}{e_0} = \frac{150}{42.97} = \mathbf{3.49 \text{ births/year}}$$
  Across $N \in [100, 300]$, annual births/deaths range from **$2.33$ to $6.98$ per year**.
- **Period Total Fertility Rate (Period TFR):**
  At equilibrium $N^* = 150$, living females aged 15–44 is $F_{15-44} = 0.5 \times 150 \times 0.5231 \approx 39.23$.
  $$\text{Period TFR} = 30 \times \frac{B}{F_{15-44}} = 30 \times \frac{3.49}{39.23} = \mathbf{2.67} \quad (\text{falls in } [2.0, 3.5])$$

---

## 5. Cohort Projection: A Model of the Design Assumptions

To verify whether the food-gated density feedback causes boom-and-bust limit cycles or smoothly damps to equilibrium under the stated design assumptions, we simulated a 100-cohort demographic projection over 100 years.

### 5.1 Model Assumptions
- 100 single-year age cohorts ($a \in [0, 99]$) updated annually with survival probabilities $p_a = \exp(-h(a) \times 365)$ and $p_{99} = 0.0$.
- Fertile female pool $F(t) = 0.5 \times \sum_{a=15}^{44} N_a(t)$.
- Density-dependent fertility: $f = 0.18$ when $N \le 135$; $f = 0.0$ when $N \ge 165$; linear interpolation in $(135, 165)$.

### 5.2 Simulation Results Across Perturbations
| Initial Population ($N_0$) | Min Pop (Y20–100) | Max Pop (Y20–100) | Final Pop (Y100) | Dynamic Behavior |
| :--- | :--- | :--- | :--- | :--- |
| **80 agents** (depleted) | 119.0 | 154.7 | 150.3 | Damps smoothly to 150 |
| **100 agents** (low) | 144.7 | 154.0 | 151.0 | Damps smoothly to 150 |
| **120 agents** (sub-K) | 148.7 | 152.7 | 150.9 | Damps smoothly to 150 |
| **150 agents** (stationary) | 150.0 | 150.3 | 150.3 | Perfectly stationary |
| **180 agents** (overshoot) | 147.2 | 152.1 | 149.6 | Damps smoothly to 150 |
| **220 agents** (severe surge) | 141.8 | 153.8 | 148.9 | Damps smoothly to 150 |

**Conclusion:** Under the design assumptions, the food gate **strongly damps** rather than cycles. Steady actuarial mortality combined with immediate per-capita intake feedback and multi-year maturation prevents oscillations.

---

## 6. Pre-Registered Targets & Validation Criteria (Years 31–100)

All pre-registered targets are evaluated across **Years 31 to 100 (ticks 10,951 to 36,500)**, excluding the first 30 years as non-scored burn-in:

| Metric | Target Specification | Analytic Expectation | Evaluation Window |
| :--- | :--- | :--- | :--- |
| **Mean Age at Death** | **$25.0$ – $50.0$ years** | $42.97$ years ($15,684$ ticks) | Years 31–100 |
| **Maturity Age** | $14$ – $16$ years ($5,110$ – $5,840$ ticks) | $15.0$ years ($5,475$ ticks) | Lifespan |
| **Physiological Min IBI** | **$730$ – $1,460$ ticks** | $1,000$ ticks ($2.74$ years) | Rule Unit Test |
| **Period TFR** | **$2.0$ – $3.5$ children / woman** | $2.67$ | Years 31–100 |
| **Observed Mean IBI** | *Diagnostic only (no pass/fail)* | Nominal $\sim 1,000$ ticks | Years 31–100 |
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

- 150 founders (75 females, 75 males, interleaved by sex) generated from deterministic quantiles $u_i = (i + 0.5) / 150$ inverted through the cumulative person-days distribution $C(t)$:
  - **Under-15:** 52 agents (**34.67%**, matching stationary share $34.44\%$).
  - **Prime Adults (15–44y):** 78 agents (**52.00%**, matching stationary share $52.31\%$).
  - **Mature Adults (45–59y):** 16 agents (**10.67%**, matching stationary share $10.70\%$).
  - **Elders (60+y):** 4 agents (**2.67%**, matching stationary share $2.55\%$).
  - **Youngest Founder:** `founder_001` (age 52 ticks, $0.14$ years).
  - **Oldest Founder:** `founder_150` (age 25,645 ticks, $70.26$ years).
- Adult initial cooldowns are staggered over $[0, 730]$ ticks to prevent reproductive synchronization.

---

## 8. Calibratable Knobs, Ratio Constraints & Protocol for v4.1

### 8.1 Calibratable Knobs (Fertility and Food Gate Only)
The four senescence hazard bands are **fixed first-principles constants**, not calibration knobs. Only fertility and food-gate parameters may be tuned:

| Parameter | Default Nominal | Allowable Tuning Range | Unit |
| :--- | :--- | :--- | :--- |
| `maturity_age_ticks` | 5,475 | [5,110, 5,840] | ticks |
| `interbirth_cooldown_ticks` | 730 | [730, 1,460] | ticks |
| `reproduction_drive_increment` | 0.080000 | [0.050000, 0.100000] | drive/tick |
| `reproduction_drive_threshold` | 80.000000 | [60.000000, 100.000000] | drive |
| `fertility_window_end_ticks` | 16,425 | [14,600, 18,250] | ticks |
| `food_gate_energy_min` | 150.000000 | [120.000000, 180.000000] | energy |
| `food_gate_biomass_min` | 45.000000 | [35.000000, 50.000000] | biomass |

### 8.2 Knobs Ratio Constraint
To ensure the physiological minimum interbirth interval strictly respects human biology, any valid parameter combination in calibration must satisfy:
$$730 \le \frac{\text{reproduction\_drive\_threshold}}{\text{reproduction\_drive\_increment}} \le 1,460 \text{ ticks}$$
$$730 \le \text{interbirth\_cooldown\_ticks} \le 1,460 \text{ ticks}$$
Nominal ratio: $80.000000 / 0.080000 = 1,000 \in [730, 1460]$. Cooldown: $730 \in [730, 1460]$.

### 8.3 Protocol
- **Calibration Budget:** At most 20 runs across calibration seeds `[101, 102, 103, 104, 105]`.
- **Publication Requirement:** Calibrated parameter values will be published as `genesis/agents/data/agents_params_v4_1.json` with its own canonical SHA-256 hash *before* running hold-out seeds `[201, 202, 203, 204, 205]`.

---

## 9. Mortality Evaluation Policy (AR_02) & Pre-Registered Test Tolerance

### 9.1 Exact Evaluation Architecture
In v3, `AR_02_MORTALITY` used `target_selector.limit = 4`. In crowded cells with $\ge 8$ agents, up to 4 agents were skipped each tick, causing density-dependent mortality suppression.

In v4, `AR_02_MORTALITY` is explicitly configured to evaluate **every living agent in the cell** each tick:
- Target selector limit for `AR_02_MORTALITY` is increased to **`64`** with `spatial_partitioned: true`.
- Every living agent (`is_alive == 1`) in the cell is evaluated each tick.
- Action rules (`AR_03`, `AR_04`, `AR_06`, `AR_07`) remain guarded by `target_selector_limit = 4`.
- Because evaluating mortality requires only $\sim 4$ ops per agent, evaluating a cell with 16 agents consumes $\le 64$ operations, well below the 256 GRL op limit.

### 9.2 Pre-Registered Tolerance for Empirical Death-Rate Test
In Stage 2, a dedicated unit test verifies empirical mortality across all 4 age bands in test worlds including cells with **at least 8 agents** (e.g. 8–16 agents per cell):
- For an age band with daily hazard $h_k$ (in PPM/tick) evaluated over $M_k$ agent-ticks, the theoretical expected deaths is $\mu_k = M_k \times (h_k \times 10^{-6})$.
- The standard error is:
  $$\text{SE}_k = \sqrt{M_k \times (h_k \times 10^{-6}) \times (1 - h_k \times 10^{-6})}$$
- **Pre-Registered Tolerance:** The observed deaths $D_k$ must lie within **3 standard errors** of the theoretical expectation:
  $$|D_k - \mu_k| \le 3 \times \text{SE}_k$$

---

## 10. Per-Experiment Binding Architecture

In `genesis/agents/binding.py`:
- `get_agent_analysis_binding(world_extent=None, cell_size=None)` defaults `world_extent` to `None`.
- Callers supply the specific world extent per experiment (e.g., `world_extent=(0, 0, 9, 4)` for the 100-founder 10×5 run).
- Unit cell size defaults to `FixedPoint.from_int(1)`.
- No `numpy` dependency: all arithmetic in `genesis/` relies strictly on Genesis `FixedPoint` arithmetic and Python standard library.

# GENESIS Life History Design Specification (v4)
**Phase 3g: Human-Scale Life History Architecture**
*Status: Stage 1 Approved Specification (Transition to Stage 2)*
*Parameters File:* `genesis/agents/data/agents_params_v4.json`
*Canonical SHA-256:* `62d2d416f5d79d284d3ca6ee91c3a48ae0c52c14f6453476191da1543068e2ed`

---

## 1. Executive Summary & Simulation-Motivated Rationale

Phase 3 established that autonomous GRL agents could execute metabolism, movement, foraging, combat, and reproduction under strict substrate limits (256 operations per rule, 1,000 entities touched per tick, zero bypasses). However, the resulting demographic life history operated on an ultra-rapid "mouse-scale" time dynamic rather than the planned human-scale model:
- Mean lifespan was **1.52 years** (555.6 ticks).
- Mean generation time was **1.52 years** (~66 generations over 100 years).
- **82.6% of all deaths were caused by starvation**, driven by uncontrolled reproductive overshoot.
- Population turnover was ~55%–65% replaced annually, rendering any emergence persistence evaluation mathematically impossible (consecutive-year member Jaccard $< 0.45$, far below the required $\ge 0.80$ threshold).

Phase 3g introduces **Human-Scale Life History (v4)**. This change is **motivated by simulation results**. The objective is not to artificially force emergence, but to calibrate agent longevity, reproductive maturity, reproductive rate, food-gated carrying-capacity regulation, and senescence mortality so that human-scale generations (mean lifespan 25–45 years, generation time 20–30 years) emerge naturally from declarative rules. This makes demographic and settlement persistence measurable over the Alpha project's 100–300 year horizon.

---

## 2. Empirical Diagnosis of v3 Life History (Seed 42, 100 Founders, 100 Years)

To inform the v4 design from first principles, an exhaustive diagnostic run of the full 100-year, 100-founder simulation under `agents_params_v3.json` (seed 42, 36,500 ticks) was executed (`experiments/diagnose_v3_life_history.py`, logged in `experiments/100y_diagnosis_results.json`).

### 2.1 Summary Metrics
| Metric | Realized Value (v3) | Target Model (Human Scale) |
| :--- | :--- | :--- |
| **Total Births** | 9,964 (99.64 births/year) | 2.0 – 10.0 births/year |
| **Total Deaths** | 9,904 (99.04 deaths/year) | 2.0 – 10.0 deaths/year |
| **Mean Lifespan at Death** | 555.6 ticks (1.52 years) | 25.0 – 45.0 years (nominal ~43 years) |
| **Minimum Age at Death** | 25 ticks (0.07 years) | > 0 ticks |
| **Maximum Age at Death** | 1,148 ticks (3.15 years) | $\le 100.0$ years (36,500 ticks) |
| **Generations in 100 Years** | ~65.7 generations | 3.0 – 5.0 generations |
| **Mean Interbirth Interval** | 136.9 ticks (0.375 years = 4.5 months) | 730 – 1,460 ticks (2.0 – 4.0 years) |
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
        Mat["Maturity Gate\n(Age >= 14-16 Years, Nom 15y)"] --> FertCap["Fertility Window\n(Age < 45 Years)"]
        FertCap --> Cool["Interbirth Cooldown\n(Cooldown <= 0, 2-4 Years, Nom 2y)"]
        Cool --> Food["Food / Surplus Gate\n(Energy >= 150 & Biomass >= 45)"]
        Food --> ReproAction["Birth Event\n(Drive Reset, Cooldown = 730)"]
    end

    subgraph Mortality ["Mortality & Senescence (AR_02)"]
        AgeCheck["Age & Hazard Check"]
        AgeCheck --> B0["Band 0 (0-14y): 5 PPM/day\n(Infant Baseline ~0.18%/yr)"]
        AgeCheck --> B1["Band 1 (15-44y): 50 PPM/day\n(Adult Hazard ~1.81%/yr)"]
        AgeCheck --> B2["Band 2 (45-69y): 250 PPM/day\n(Aging Hazard ~8.73%/yr)"]
        AgeCheck --> B3["Band 3 (70-99y): 1000 PPM/day\n(Elderly Hazard ~30.6%/yr)"]
        AgeCheck --> Cap["Age >= 100 Years (36,500 ticks)\n(Hard Ceiling 100% Mortality)"]
    end
```

### 3.1 Mechanism 1: Reproductive Maturity Delay
- **Rule:** `AR_05_REPRODUCE`
- **Specification:** Agents cannot reproduce until reaching physiological maturity at age **14–16 years** (5,110–5,840 ticks), nominal **15 years** ($5,475$ ticks).
- **Implementation:** Added condition `entity.age_ticks >= 5475` to `AR_05_REPRODUCE`.
- **Impact:** Completely eliminates infant/child reproduction, preventing rapid generation compounding.

### 3.2 Mechanism 2: Slow Reproductive Tempo & Finite Fertile Window
- **Rule:** `AR_01_METABOLISM` and `AR_05_REPRODUCE`
- **Interbirth Cooldown:** Following reproduction, a parent enters a mandatory physiological recovery cooldown of **2–4 years** (730–1,460 ticks), nominal **2.0 years** ($730$ ticks). In each tick of `AR_01_METABOLISM`, if `reproduction_cooldown > 0`, it decrements by 1.
- **Drive Accumulation Rate & Threshold:**
  - In v3, drive threshold was `60.0` with `+0.50`/tick accumulation.
  - In v4, drive threshold is raised to **`80.000000`**, and accumulation rate in `AR_01_METABOLISM` is slowed $10\times$ to **`+0.050000`** per tick when energy is adequate.
  - Reaching the threshold requires at least $80.0 / 0.05 = 1,600$ ticks ($4.38$ years) of continuous energy surplus.
- **Fertility Window End:** Human females and males experience natural reproductive cessation. Reproduction in `AR_05_REPRODUCE` is capped at age **45 years** ($16,425$ ticks). Agents aged $\ge 45$ years do not reproduce, eliminating late-life reproductive exhaustion.

### 3.3 Mechanism 3: Food-Gated Fertility (Ecological Density Regulation)
- **Rule:** `AR_05_REPRODUCE`
- **Reconciliation with Schema Maxima:**
  - In `agent.json`, property bounds and defaults are:
    - `energy`: min $0.0$, default $100.0$, max $1000.0$.
    - `biomass`: min $0.0$, default $40.0$, max $500.0$.
    - `reproduction_drive`: min $0.0$, default $0.0$, max $200.0$.
  - The food-gate thresholds are:
    - Parent `energy >= 150.000000` ($1.5\times$ default starting energy, 15% of schema max 1000.0).
    - Parent `biomass >= 45.000000` ($1.125\times$ default starting biomass, 9% of schema max 500.0).
- **How the Gate Binds at Equilibrium:**
  - Net primary production across the 10×5 substrate (50 autotrophs, growth 0.80 mass/tick, 4.0 energy yield) is $50 \times 0.80 \times 4.0 = 160.0$ energy/tick.
  - Basal metabolic drain is $1.0$ energy/tick per agent.
  - When population is small ($N \ll 150$), plant biomass accumulates to the cap (15.0). Agents eat frequently upon reaching hunger 30.0, easily accumulating energy $\ge 150.0$ and biomass $\ge 45.0$.
  - When population approaches carrying capacity ($N \to 150\text{--}160$), total metabolic demand ($150\text{--}160$ energy/tick) consumes 100% of plant production. Plants are harvested as soon as they reach the minimum feeding threshold of 10.0 biomass.
  - Per-capita energy intake falls to maintenance ($1.0$ energy/tick). Agents oscillate around their baseline energy ($60.0$–$110.0$) and cannot accumulate the $150.0$ surplus.
  - The food gate **binds**: births drop cleanly to zero *before* food deprivation crosses into hunger accumulation ($> 50.0$) or starvation ($hunger \ge 100$ or $energy \le 0$).

### 3.4 Mechanism 4: Four-Band Actuarial Senescence Hazard
- **Rule:** `AR_02_MORTALITY`
- **Specification:** Daily mortality hazard is evaluated deterministically using the rule's PRNG stream (`rule_stream_AR_02`) via `sample_int(0, 999999) < daily_hazard_ppm`:
  - **Band 0 (Age 0 – 14 years / 0 – 5,474 ticks):**
    - Hazard: **5 PPM/tick** ($0.0005\%$/day).
    - Annual mortality: $1 - (1 - 5 \times 10^{-6})^{365} \approx 0.18\%$/year.
    - 15-year survival probability: $S(15) \approx 97.30\%$.
  - **Band 1 (Age 15 – 44 years / 5,475 – 16,424 ticks):**
    - Hazard: **50 PPM/tick** ($0.005\%$/day).
    - Annual mortality: $1 - (1 - 5 \times 10^{-5})^{365} \approx 1.81\%$/year.
    - 30-year adult survival: $S(45) \approx 56.28\%$.
  - **Band 2 (Age 45 – 69 years / 16,425 – 25,549 ticks):**
    - Hazard: **250 PPM/tick** ($0.025\%$/day).
    - Annual mortality: $1 - (1 - 2.5 \times 10^{-4})^{365} \approx 8.73\%$/year.
    - 25-year aging survival: $S(70) \approx 5.75\%$.
  - **Band 3 (Age 70 – 99 years / 25,550 – 36,499 ticks):**
    - Hazard: **1,000 PPM/tick** ($0.100\%$/day).
    - Annual mortality: $1 - (1 - 1 \times 10^{-3})^{365} \approx 30.59\%$/year.
    - Survival from 70 to 100: $S(100) \approx 0.0001\%$.
  - **Hard Longevity Ceiling (Age 100 years / 36,500 ticks):**
    - If `age_ticks >= 36500`, mortality is $100\%$ ($1,000,000$ PPM).
- **Status of the Longevity Gene:**
  - In v3, `gene_longevity` (default 1000, range 500–2500 ticks) directly killed agents via `age_ticks >= longevity`.
  - In v4, `gene_longevity` and `longevity` are retained in `agent.json` to preserve backward compatibility with the 5-locus Mendelian genetic architecture and existing tests.
  - In `AR_02_MORTALITY`, the legacy 1,000-tick cliff is replaced by the 4-band actuarial hazard schedule and the 36,500-tick hard cap.

### 3.5 Mechanism 5: Juvenile Limitation & Explicit Boundary
- **Limitation:** In Phase 3g, juvenile agents forage and move independently using the standard adult schema from birth. There is currently no parental nursing, milk transfer, or direct food sharing.
- **Ecological Context:** Because food-gated fertility ensures offspring are only conceived and born when food is plentiful, juveniles forage successfully on the autotroph substrate without experiencing the infant starvation waves observed in v3.

---

## 4. Exact Analytic Derivation from Actual Hazard Bands

We derive the stationary demographic properties by integrating the continuous piecewise hazard rate $h(t)$:
$$h(t) = \begin{cases}
h_0 = 5 \times 10^{-6} \text{ day}^{-1} & 0 \le t < 5,475 \text{ (Ages 0--14, } d_0 = 5,475\text{)} \\
h_1 = 50 \times 10^{-6} \text{ day}^{-1} & 5,475 \le t < 16,425 \text{ (Ages 15--44, } d_1 = 10,950\text{)} \\
h_2 = 250 \times 10^{-6} \text{ day}^{-1} & 16,425 \le t < 25,550 \text{ (Ages 45--69, } d_2 = 9,125\text{)} \\
h_3 = 1,000 \times 10^{-6} \text{ day}^{-1} & 25,550 \le t < 36,500 \text{ (Ages 70--99, } d_3 = 10,950\text{)} \\
\infty & t \ge 36,500 \text{ (Age 100)}
\end{cases}$$

### 4.1 Survival Function $S(t)$ at Band Boundaries
- $S(0) = 1.000000$
- $S(15) = S(0) e^{-h_0 d_0} = e^{-5 \times 10^{-6} \times 5475} = e^{-0.027375} = \mathbf{0.972996}$
- $S(45) = S(15) e^{-h_1 d_1} = 0.972996 \times e^{-50 \times 10^{-6} \times 10950} = 0.972996 \times e^{-0.5475} = \mathbf{0.562775}$
- $S(70) = S(45) e^{-h_2 d_2} = 0.562775 \times e^{-250 \times 10^{-6} \times 9125} = 0.562775 \times e^{-2.28125} = \mathbf{0.057491}$
- $S(100) = S(70) e^{-h_3 d_3} = 0.057491 \times e^{-10^{-3} \times 10950} = 0.057491 \times e^{-10.950} = \mathbf{0.000001}$
- $S(100^+) = 0.000000$ (hard ceiling at 36,500 ticks).

### 4.2 Person-Days Lived in Each Band ($I_k$) and Life Expectancy ($e_0$)
For each constant-hazard band $[t_a, t_b]$ with hazard $h_k$, the integral of $S(t)$ is:
$$I_k = \int_{t_a}^{t_b} S(t) dt = \frac{S(t_a) - S(t_b)}{h_k}$$

- **Band 0 (Ages 0–14):**
  $$I_0 = \frac{1.000000 - 0.972996}{5 \times 10^{-6}} = \frac{0.027004}{5 \times 10^{-6}} = \mathbf{5,400.8 \text{ person-days}} \quad (14.80 \text{ person-years})$$
- **Band 1 (Ages 15–44):**
  $$I_1 = \frac{0.972996 - 0.562775}{50 \times 10^{-6}} = \frac{0.410221}{50 \times 10^{-6}} = \mathbf{8,204.4 \text{ person-days}} \quad (22.48 \text{ person-years})$$
- **Band 2 (Ages 45–69):**
  $$I_2 = \frac{0.562775 - 0.057491}{250 \times 10^{-6}} = \frac{0.505284}{250 \times 10^{-6}} = \mathbf{2,021.1 \text{ person-days}} \quad (5.54 \text{ person-years})$$
- **Band 3 (Ages 70–99):**
  $$I_3 = \frac{0.057491 - 0.000001}{10^{-3}} = \frac{0.057490}{10^{-3}} = \mathbf{57.5 \text{ person-days}} \quad (0.16 \text{ person-years})$$

Total person-days lived per newborn:
$$T = I_0 + I_1 + I_2 + I_3 = 5,400.8 + 8,204.4 + 2,021.1 + 57.5 = \mathbf{15,683.8 \text{ days}}$$

**Mean Age at Death (Life Expectancy $e_0$):**
$$e_0 = \frac{T}{365} = \frac{15,683.8}{365} = \mathbf{42.97 \text{ years}} \quad (15,684 \text{ ticks})$$

### 4.3 Stationary Age Distribution Shares
The stationary age distribution density is proportional to $S(t)$. The fraction of the population in any age range is the integral of $S(t)$ over that range divided by total person-days $T$:
- **Under-15 Share (Ages 0–14):**
  $$\text{Share}_{<15} = \frac{I_0}{T} = \frac{5,400.8}{15,683.8} = \mathbf{34.44\%} \quad (\text{Target: } 20\% \text{ to } 45\%)$$
- **Prime Adult Share (Ages 15–44):**
  $$\text{Share}_{15-44} = \frac{I_1}{T} = \frac{8,204.4}{15,683.8} = \mathbf{52.31\%}$$
- **Mature Adult Share (Ages 45–59):**
  Duration is 15 years ($5,475$ days) within Band 2. Survival at age 60:
  $$S(60) = S(45) e^{-250 \times 10^{-6} \times 5475} = 0.562775 \times e^{-1.36875} \approx 0.143160$$
  $$I_{45-59} = \frac{S(45) - S(60)}{h_2} = \frac{0.562775 - 0.143160}{250 \times 10^{-6}} = 1,678.5 \text{ days}$$
  $$\text{Share}_{45-59} = \frac{1,678.5}{15,683.8} = \mathbf{10.70\%}$$
- **Elder Share (Ages 60+):**
  $$I_{60-69} = \frac{S(60) - S(70)}{h_2} = \frac{0.143160 - 0.057491}{250 \times 10^{-6}} = 342.6 \text{ days}$$
  $$I_{\ge 60} = I_{60-69} + I_3 = 342.6 + 57.5 = 400.1 \text{ days}$$
  $$\text{Share}_{\ge 60} = \frac{400.1}{15,683.8} = \mathbf{2.55\%} \quad (\text{Target: } 2\% \text{ to } 12\%)$$

### 4.4 Annual Births and Deaths at Equilibrium
In a stationary population of size $N$, the crude death rate is $1 / e_0$:
$$D_{\text{annual}} = \frac{N}{e_0} = \frac{N}{42.97}$$
At demographic equilibrium, births must equal deaths ($B_{\text{annual}} = D_{\text{annual}}$):
- At nominal carrying capacity $N^* = 150$:
  $$B = D = \frac{150}{42.97} = \mathbf{3.49 \text{ per year}} \quad (\approx 1 \text{ event every } 104.6 \text{ ticks})$$
- Across the permissible target population range $N \in [100, 300]$:
  - At $N = 100$: $B = D = 100 / 42.97 = \mathbf{2.33 \text{ per year}}$
  - At $N = 300$: $B = D = 300 / 42.97 = \mathbf{6.98 \text{ per year}}$
All demographic figures derived from first principles fall strictly within the pre-registered ranges.

---

## 5. Cohort Projection & Dynamic Stability Analysis

To verify whether the food-gated density feedback causes boom-and-bust limit cycles or smoothly damps to equilibrium, we executed a discrete-cohort demographic projection over 100 years.

### 5.1 Projection Model
- 100 single-year age cohorts ($a \in [0, 99]$) updated annually with exact survival probabilities $p_a = \exp(-h(a) \times 365)$ and $p_{99} = 0.0$.
- Fertile female pool $F(t) = 0.5 \times \sum_{a=15}^{44} N_a(t)$.
- Density-dependent fertility rate: when $N \le 135$, food is in surplus ($f = 0.18$ births/female/year); when $N \ge 165$, the food gate binds completely ($f = 0.0$); for $N \in (135, 165)$, $f = 0.18 \times (165 - N) / 30$.

### 5.2 Simulation Results Across Perturbations
| Initial Population ($N_0$) | Min Pop (Y20–100) | Max Pop (Y20–100) | Final Pop (Y100) | Dynamic Behavior |
| :--- | :--- | :--- | :--- | :--- |
| **80 agents** (depleted) | 119.0 | 154.7 | 150.3 | Damps smoothly to 150 |
| **100 agents** (low) | 144.7 | 154.0 | 151.0 | Damps smoothly to 150 |
| **120 agents** (sub-K) | 148.7 | 152.7 | 150.9 | Damps smoothly to 150 |
| **150 agents** (stationary) | 150.0 | 150.3 | 150.3 | Perfectly stationary |
| **180 agents** (overshoot) | 147.2 | 152.1 | 149.6 | Damps smoothly to 150 |
| **220 agents** (severe surge) | 141.8 | 153.8 | 148.9 | Damps smoothly to 150 |

**Conclusion:** The food gate **strongly damps** rather than cycles. Three factors prevent limit cycles:
1. Continuous, steady actuarial attrition across the wide adult age span.
2. Immediate per-capita intake feedback on energy reserves without multi-generation reproductive lag.
3. Multi-year maturation (15 years) and interbirth cooldown (2 years) distribute births smoothly across calendar years.

---

## 6. Pre-Registered Targets & Justifications

All pre-registered targets are evaluated across **Years 31 to 100 (ticks 10,951 to 36,500)**, excluding the first 30 years as non-scored burn-in:

| Metric | Target Specification | Analytic Expectation | Evaluation Window |
| :--- | :--- | :--- | :--- |
| **Maturity Age** | $14$ – $16$ years ($5,110$ – $5,840$ ticks) | $15.0$ years ($5,475$ ticks) | Lifespan |
| **Interbirth Interval** | $2$ – $4$ years ($730$ – $1,460$ ticks) | $2.0$ – $4.38$ years | Years 31–100 |
| **Generation Time** | $20.0$ – $30.0$ years | $\approx 25.0$ years | Years 31–100 |
| **Under-15 Share** | $20.0\%$ – $45.0\%$ of living population | $34.44\%$ | Years 31–100 |
| **Share Aged 60+** | $2.0\%$ – $12.0\%$ of living population | $2.55\%$ | Years 31–100 |
| **Oldest Living / At Death** | $\le 100.0$ years ($36,500$ ticks hard cap) | Max $\le 100.0$ years | All Years |
| **Population Range** | $100$ – $300$ agents | $135$ – $170$ agents | Years 31–100 |
| **Quota Failures** | $0$ quota failures | $0$ | All Years |
| **Peak Touches** | $< 1,000$ entities touched per tick | $\approx 210$ entities | All Years |
| **Hold-Out Rule** | $\ge 4$ of $5$ seeds pass all targets | Target $\ge 4/5$ | Hold-out Seeds |
| **Member Jaccard ($J$)** | $\ge 0.90$ consecutive-year overlap | $\approx 0.955$ | Final 5 Years |

### 6.1 Justification of Changes from Early Stage 1 Draft
1. **Generation Time Range ($20$–$30$ Years vs $20$–$35$):** Restored the user's narrower $20$–$30$ year target. At mean maturity age 15 and fertility window end at 45, mean maternal age at childbirth is analytically centered at $\approx 25.0$ years.
2. **Under-15 and 60+ Shares ($20$–$45\%$ and $2$–$12\%$):** Replaced general adult/elder percentages with explicit demographic shares matching the analytic stationary life table ($34.44\%$ and $2.55\%$).
3. **Population Range ($100$–$300$ Agents):** Formally codified the $[100, 300]$ bounds across all post-burn-in years.
4. **4-of-5 Hold-Out Rule:** Formally specified that at least 4 of the 5 hold-out seeds (`[201, 202, 203, 204, 205]`) must satisfy every pre-registered target simultaneously.

---

## 7. Deterministic Founder Schedule (150 Agents from Stationary Quantiles)

To ensure the simulation starts without demographic shocks or age-structure waves, **150 founders** are initialized directly from deterministic quantiles of the analytic stationary age distribution:

- For each index $i \in [0, 149]$, evaluate quantile $u_i = (i + 0.5) / 150$.
- Invert the cumulative person-days distribution $C(t) = \int_0^t S(\tau) d\tau / T$ to find exact age in ticks:
  $$\text{age}(i) = C^{-1}(u_i)$$
- Founders are alternately assigned sex: female (`sex = 0`) for even indices, male (`sex = 1`) for odd indices.
- **Composition of the 150 Founders:**
  - **Under-15 Founders:** 52 agents (**34.67%**, matching stationary share $34.44\%$).
  - **Prime Adults (15–44 Years):** 78 agents (**52.00%**, matching stationary share $52.31\%$).
  - **Mature Adults (45–59 Years):** 16 agents (**10.67%**, matching stationary share $10.70\%$).
  - **Elders (60+ Years):** 4 agents (**2.67%**, matching stationary share $2.55\%$).
  - **Youngest Founder:** `founder_001`, age $52$ ticks ($0.14$ years).
  - **Oldest Founder:** `founder_150`, age $25,645$ ticks ($70.26$ years).
- Adult founders are initialized with staggered `reproduction_cooldown = (i * 730) // 150` to eliminate artificial birth synchronization.

---

## 8. Calibratable Knobs, Ranges & Protocol for v4.1

### 8.1 Calibratable Knobs Table
| Knob Name | Default Nominal | Allowable Tuning Range | Unit | Impact |
| :--- | :--- | :--- | :--- | :--- |
| `maturity_age_ticks` | 5,475 | [5,110, 5,840] | ticks | Shifts age of first reproduction (14–16 yrs) |
| `interbirth_cooldown_ticks` | 730 | [730, 1,460] | ticks | Minimum spacing between consecutive births (2–4 yrs) |
| `reproduction_drive_increment` | 0.050000 | [0.030000, 0.080000] | drive/tick | Tempo of drive accumulation |
| `reproduction_drive_threshold` | 80.000000 | [60.000000, 100.000000] | drive | Drive required to execute reproduction |
| `fertility_window_end_ticks` | 16,425 | [14,600, 18,250] | ticks | Cessation of fertility (40–50 yrs) |
| `food_gate_energy_min` | 150.000000 | [120.000000, 180.000000] | energy | Energy surplus required to conceive |
| `food_gate_biomass_min` | 45.000000 | [35.000000, 50.000000] | biomass | Biomass surplus required to conceive |
| `senescence_band_0_ppm` | 5 | [2, 10] | PPM/day | Infant / child daily mortality hazard |
| `senescence_band_1_ppm` | 50 | [30, 80] | PPM/day | Prime adult daily mortality hazard |
| `senescence_band_2_ppm` | 250 | [150, 350] | PPM/day | Mature adult daily mortality hazard |
| `senescence_band_3_ppm` | 1,000 | [800, 1,500] | PPM/day | Elder daily mortality hazard |

### 8.2 Two-Stage Calibration Protocol
1. **Calibration Budget:** At most **20 simulation runs** across calibration seeds `[101, 102, 103, 104, 105]`.
2. **Publication of v4.1:** Once tuned values are chosen, they are frozen and published as `genesis/agents/data/agents_params_v4_1.json` with its own canonical SHA-256 hash.
3. **Hold-Out Evaluation:** Only after `agents_params_v4_1.json` is published and hash-pinned are the hold-out seeds `[201, 202, 203, 204, 205]` executed. No further tuning is permitted.

---

## 9. Per-Experiment Binding Architecture

In `genesis/agents/binding.py`:
- `get_agent_analysis_binding(world_extent=None, cell_size=None)` declares `world_extent` as a per-experiment parameter rather than a global constant.
- For 100-founder experiments on the standard 10×5 grid, callers specify `world_extent = (0, 0, 9, 4)`.
- For other experiments (e.g. 15×10 or 3×3 grids), callers specify their respective bounding limits.
- Default `cell_size` is unit fixed-point (`FixedPoint.from_int(1)`).

---

## 10. GRL Operation Budget & Limit Verification

| Rule ID | Current Ops (v3) | Estimated Ops (v4) | Budget Limit | Primary Added Operations |
| :--- | :--- | :--- | :--- | :--- |
| **AR_01_METABOLISM** | 16 | 22 | 256 | Decrement `reproduction_cooldown`, slowed drive increment |
| **AR_02_MORTALITY** | 20 | 48 | 256 | 4-band age hazard branch + PRNG stream evaluation |
| **AR_03_FORAGE** | 42 | 42 | 256 | Unchanged |
| **AR_04_EAT** | 35 | 35 | 256 | Unchanged |
| **AR_05_REPRODUCE** | 38 | 56 | 256 | Age maturity $\ge 5475$, age cap $< 16425$, energy $\ge 150$, biomass $\ge 45$, reset cooldown |
| **AR_06_FLEE** | 24 | 24 | 256 | Unchanged |
| **AR_07_REST** | 18 | 18 | 256 | Unchanged |

Total entities touched per tick for 150 agents: $\approx 150 \text{ agents} + 50 \text{ plants} = 200 \le 1,000$.

# GENESIS Phase 3g Calibration Log (Human-Scale Life History)

> **Notice on Calibration Budget Status:**
> Per Stage 2 redesign directives, all runs executed prior to the architectural redesign of metabolic clocks are categorized as **Pre-Redesign Diagnostics**.
> The official **20-run calibration budget has NOT yet commenced** (0 / 20 runs consumed) and will be formally initiated only after evaluator review and sign-off on the clock decomposition and crowding-avoidance specifications.
> Following sign-off and implementation from a clean commit, the structural freeze will be re-tagged.

---

## 1. Pre-Redesign Diagnostic Run Ledger (Seed 101 Exploratory Sweep)

| Run ID | Seed | Version / Config | Duration | Parameters & Setup | Empirical Results | Architectural Diagnostic Finding |
|:---:|:---:|:---:|:---:|:---|:---|:---|
| **D-01** | 101 | `v4-base` (`b5838be`) | 100 Years (36,500 ticks) | • Drive threshold: 80.0<br>• Drive increment: 0.08<br>• Cooldown: 730 ticks (2.0y)<br>• Food gate: Energy 150, Biomass 45<br>• AR_01 limit: 4<br>• AR_05 max_scan: 3 | • Mean Death Age: 39.32y<br>• Gen Time: 0.0y (FAIL)<br>• Period TFR: 4.00 (FAIL)<br>• <15 Share: 89.87% (FAIL)<br>• 60+ Share: 2.36% (PASS)<br>• Pop: 0–49 agents | **Clock Freeze & Mate Truncation:** In AR_01 (`limit: 4`), newly born agents with higher IDs sorted behind founders in cell lookup and were never selected. Clocks froze at age 0, inflating <15 share. In AR_05, `max_scan: 3` prevented females from finding eligible mates. |
| **D-02** | 101 | `v4-diag-t90` | 10 Years (3,650 ticks) | • Drive threshold: 90.0<br>• Drive increment: 0.08<br>• Cooldown: 730 ticks<br>• AR_01 limit: 4 | • Pop: 142<br>• <15 Share: 62.4%<br>• Quota Failures: 0 | Evaluated drive threshold sensitivity. Population reproduction remained elevated because cooldown (730 ticks = 2.0y) was too rapid. |
| **D-03** | 101 | `v4-diag-cd1095` | 10 Years (3,650 ticks) | • Drive threshold: 95.0<br>• Drive increment: 0.07<br>• Cooldown: 1095 ticks (3.0y)<br>• Food gate: Energy 150, Biomass 45 | • Pop: 135<br>• <15 Share: 44.1%<br>• Quota Failures: 0 | Increasing cooldown to 1095 ticks brought young-age share down toward target window (20–45%), but newborn clock freeze persisted in multi-agent cells. |
| **D-04** | 101 | `v4-diag-unmated` | 5 Years (1,825 ticks) | • Diagnostic counter added for drive-ready females with zero co-located eligible males | • Unmated ready females: 25,440 entity-ticks | Diagnostic revealed that mature females were frequently drive-ready but unable to mate due to local male scarcity and `max_scan: 3` candidate truncation. |
| **D-05** | 101 | `v4-diag-scan12` | 10 Years (3,650 ticks) | • AR_05 `max_scan` raised to 12<br>• Male candidate filter: `repro_ready_male == 1` | • Successful matings in crowded cells increased by 4.2x | Confirmed candidate filter cheapening (4 ops per non-ready male) enables scanning up to 12 agents without exceeding 256 ops. |
| **D-06** | 101 | `v4-diag-split-ab` | 20 Years (7,300 ticks) | • AR_01 split by sex: AR_01A (F, lim 8) & AR_01B (M, lim 8) | • Pop at Y20: 121<br>• MaxAge: 61.1y<br>• Peak/Cell: 31 | Discovered that while splitting by sex doubled candidate capacity, per-agent execution cost (~65 ops) caused QuotaExceededError whenever $\ge 4$ agents of one sex occupied a cell. |
| **D-07** | 101 | `v4-diag-long-stop` | 50 Years (18,250 ticks) | • Seed 101 extended run with AR_01A/B and AR_05 max_scan 12 | • Pop at Y50: 76<br>• <15 Share: 52.6%<br>• 60+ Share: 1.3%<br>• MaxAge: 61.1y (frozen)<br>• Peak/Cell: 32 | **Design Failure Trigger:** Equilibrium cell density reached 32 agents in cell (0,0), far exceeding the 12-agent design ceiling and causing silent rule rollbacks on metabolic clocks. Stopped for redesign. |

---

## 2. Post-Redesign Diagnostic Run Ledger (v4 Exploratory Runs; Calibration Halted)

> **Status:** Calibration was **STOPPED** after two initial candidate sweeps (`C-01`, `C-02`) revealed structural ecological and behavioral defects causing **24% first-year mortality** (`150 -> 114` at Year 1) and eventual extinction. Both runs are logged here as **diagnostics** (`D-08`, `D-09`), alongside the 5-year nominal diagnostic trace (`D-10`). Official calibration runs (`0 / 20` consumed under restarted budget) remain **halted** awaiting evaluator approval of the proposed fixes.

| Run ID (Legacy Label) | Seed | Parameters ($I$, inc, cd, food gate) | Duration & Outcome | Demographics & Census | Root-Cause Diagnostic Finding |
|:---:|:---:|:---|:---|:---|:---|
| **D-08** (`C-01`) | 101 | $I = 1200\text{ ticks}$ ($3.29\text{y}$)<br>$\text{inc} = 0.066667$<br>$\text{cd} = 1200$<br>$E_{\min}=150, B_{\min}=45$ | 100y (Extinct by Y35; Pop Y1=114, Y10=89, Y20=24)<br>Artifact: [`experiments/calibration_C-01_seed_101.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/calibration_C-01_seed_101.json) | • Births Y1–20: `45` (`0,0,0,16,3,3,3,4,2,7,2,0,2,2,0,0,1,0,0,0`)<br>• Mean Death Age (post-Y30, $n=1$): 30.59y (artifact of newborn `birth_tick=0`)<br>• Quota Failures: 0; Skips: 0; Peak/Cell: 7; Touches: 200<br>• Total Score: `10006.4578` | **Out-of-Bounds Starvation & Mate/Energy Defects:** Year-1 mortality was 24% (`36/150` deaths), NOT senescence-driven. `AR_07_FORAGE_MOVE` lacks grid bounds clamping, causing hungry agents to walk off `[0..9]x[0..4]` into empty space and starve. Stationary agents + `max_scan: 3` left `22,519` unmated ready-female-ticks. |
| **D-09** (`C-02`) | 101 | $I = 1000\text{ ticks}$ ($2.74\text{y}$)<br>$\text{inc} = 0.080000$<br>$\text{cd} = 1000$<br>$E_{\min}=150, B_{\min}=45$ | 100y (Extinct by Y30; Pop Y1=114, Y10=90, Y20=27)<br>Artifact: [`experiments/calibration_C-02_seed_101.json`](file:///c:/Users/VANSH/Documents/gameworld_ai_model/experiments/calibration_C-02_seed_101.json) | • Births Y1–20: `63` (`0,0,14,8,1,4,7,3,4,11,2,2,6,0,0,1,0,0,0,0`)<br>• Quota Failures: 0; Skips: 0; Peak/Cell: 7; Touches: 200<br>• Total Score: `10007.4578` | **Same Structural Failure Mode:** Despite faster IBI ($2.74\text{y}$), identical Year-1 crash (`150 -> 114`) and cumulative out-of-bounds starvation depleted both founders and juveniles before second-generation replacement could stabilize. |
| **D-10** (5y Nominal v4) | 101 | Nominal v4 rules on disk (`inc=0.08`, `cd=730`, $E_{\min}=150, B_{\min}=45$) | 5y Diagnostic (`1,825` ticks; EndPop=104) | • Births Y1–5: `0, 0, 14, 8, 1` (`23` total)<br>• Deaths Y1–5: `36` (`32` starv, `4` sen), `8` (`5` starv, `3` sen), `5` (`2` starv, `3` sen), `12` (`7` starv, `5` sen), `8` (`6` starv, `2` sen); `0` dehydration<br>• 5y Starvation Breakdown: `49/52` (94.2%) **out-of-bounds** | **Confirmed Root Causes:** (1) Founders start at `hunger=0, thirst=0`; at Tick 30 all drink (`AR_03` prio 80 > `AR_04` prio 70), then at Tick 31 only 2 of 3 agents per cell can eat `25.0`-biomass plant; ~50 unfed agents run `AR_07_FORAGE_MOVE` with no bounds clamping, starving from Tick 100 onward. (2) `AR_04_EAT` adds `+40` energy vs `30` burn/cycle, driving mean energy linearly to `601.9` (`max 741`) by Y5—food gate passes `100%` after Y1. (3) Agents rarely move when plants `>=10`, stalling mate search. |

---

## 3. Official Stage 2 Calibration Protocol (Halted Pending Fixes)

- **Total Calibration Budget:** 20 runs (0 / 20 consumed under restarted post-fix budget; prior C-01 and C-02 runs logged above as diagnostics).
- **Seeds for Calibration Sweep:** `[101, 102, 103, 104, 105]`.
- **Pre-Registered Hold-Out Seeds:** `[201, 202, 203, 204, 205]` (Untouched; strictly frozen until post-calibration evaluator sign-off on `agents_params_v4_1.json`).




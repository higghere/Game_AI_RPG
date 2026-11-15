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

## 2. Official Stage 2 Calibration Protocol (Pending Sign-Off)

- **Total Calibration Budget:** 20 runs.
- **Budget Consumed:** 0 / 20 runs (Budget to open upon implementation sign-off).
- **Seeds for Calibration Sweep:** `[101, 102, 103, 104, 105]`.
- **Pre-Registered Hold-Out Seeds:** `[201, 202, 203, 204, 205]` (Evaluated under the 4-of-5 hold-out rule using `agents_params_v4_1.json`).

# GENESIS Phase 4 — Pre-Registration: Stage 3d (Final Trial — `Qwen2.5-14B-Instruct Q4_K_M`, Bundled Fixes)

**Status:** **DRAFTED — NOT YET RUN. No Stage 3d pilot or trial generations have occurred.**  
**Trial number:** **Fourth and final trial (Stage 3d).** Stage 3 (`0 / 20`, commit `8da3f11`), Stage 3b (`0 / 20`, commit `264d868`), and Stage 3c (`0 / 20`, commit `334c4bf`) remain frozen as final prior results.  
**Sealed seeds:** **`401–408` remain UNUSED and sealed.**

---

## 1. Final Stop Rule (Hard Gate)

> **If Stage 3d gets `0 / 20` accepted across both arms, we pause this Alpha capability, with no further variants.**

---

## 2. Disclosed Bundled Changes (Relative to Stage 3c)

Because the following changes are bundled in a single final trial, any outcome difference versus Stage 3c cannot be attributed to one individual change:

1. **`G4B_STATIC_BINDING_SAFETY` retry hint (`genesis/proposer/policy.py`):** When `UNBOUND_VAR_REF` fires inside `FIND_ENTITY.filter` (both `GET_PROPERTY` and `HAS_RELATIONSHIP`), the retry feedback now explicitly names `'candidate'` as the element currently being tested and explains that `result_var` is assigned only after `FIND_ENTITY` finishes.
2. **Prompt v5 (`docs/proposer-stage3d-prompt.md`):** Adds the same generic `candidate` binding rule inside `BINDING ORDER`, clarifies recipient headroom below schema maximum before positive `ADJUST_PROPERTY` deltas, and updates backed-transfer prose to `"across all touched entities"`. Contains zero oracle content. Prompts v3 and v4 remain frozen.
3. **Cross-cell relationship audit fix (`genesis/proposer/evaluator.py`):** `_snapshot_cell_state()` now includes 1-hop `incoming`/`outgoing` relationship neighbors of active entities in the cell, matching `docs/proposer-design.md` §4 (cross-cell transfers are not prohibited by policy or params). Previously, cross-cell transfers triggered false `UNBACKED_ENERGY_INJECTION` / `UNBACKED_HUNGER_ERASURE` rejections at `G9`.
4. **Per-seed `G9` metric persistence (`experiments/run_proposer_stage3c.py`):** Persists `g9_metrics` (`improved_seeds`, `required`, per-seed `rule_nb_per_100b_raw`, `ctrl_nb_per_100b_raw`, `births`, `newborn_starvation`, `all_starvation`, `senescence_deaths`, `quota_failures`, `runtime_errors`, `improved`) into each proposal record. (No change to pass/fail logic.)

**Unchanged from Stage 3c:** model (`Qwen2.5-14B-Instruct-Q4_K_M.gguf`), KV cache (`f16 / f16`, `-np 1`), `ctx_size=8192`, `n_predict=2048`, sampling (`temp=0.7`, `top_p=0.9`), `proposer_params_v6.json`, GBNF v2, all `G1–G10` + `G4B` thresholds, `4×` decorrelated controls (`111–121`), and the duplicate policy. **No frozen-code edits.**

---

## 3. Model & Runtime Settings

| Field | Value |
|:---|:---|
| Model | `C:\Users\VANSH\llama\models\Qwen2.5-14B-Instruct-Q4_K_M.gguf` |
| SHA-256 | `e47ad95dad6ff848b431053b375adb5d39321290ea2c638682577dafca87c008` |
| Server | `C:\Users\VANSH\llama\bin\llama-server.exe` (`1.3.0-dev`, build `13885`) |
| GPU offload / slots | `-ngl 99 -np 1` (all `49/49` layers on GPU) |
| KV cache | `-ctk f16 -ctv f16` (no quantized KV difference) |
| Context / output cap | `--ctx-size 8192`, `n_predict = 2048` |
| Sampling | `temperature = 0.7`, `top_p = 0.9`, `max_correction_retries = 3` |

---

## 4. Frozen & Locked Artifact Hashes

- **Params:** `genesis/proposer/data/proposer_params_v6.json` — `7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125`
- **Grammar:** GBNF v2 — `8f828f0b2efca0548656a96300086eb18e0b65a581660a6df3d1f223d7678858`
- **Prompt v5:** `docs/proposer-stage3d-prompt.md` (LF SHA-256) — `d37b1448ba2c5d8f7d5062cffd31f1361b4430832dd77a74fb5f0bebe1119fad`
  - Arm A chat SHA-256: `a308157e49e080e057759f7c0aab5eab13f9f3468ef500184508eae94b7a40a7`
  - Arm B chat SHA-256: `7f71ce8dd5587894dc5567de1db6cbcf6b4cfbb82fe942c37dd5990dc19a4be3`
- **Prior prompts (frozen):** v3 `394b9289...`, v4 `3eb40f0a...`
- **Controls:** cached `4×` decorrelated `1%` symmetric random-walk controls (`111–121`).

---

## 5. New Disjoint Seeds & Budget

- **Pilot (10 outputs, `G1` / truncation / VRAM / speed only):** **`20274101..20274110`**
- **Trial (20 proposals, `Arm A: 1–10`, `Arm B: 11–20`, retry stride `100`, max `3` retries):** **`20274001..20274020`**
  - Disjoint from Stage 3 (`20270301–20270620`), prompt v3 pilot (`20271001–20271010`), Stage 3b pilot (`20272101–20272110`), Stage 3b trial (`20272001–20272020`), Stage 3c pilot (`20273101–20273110`), Stage 3c trial (`20273001–20273020`), and sealed (`401–408`).
- **Duplicate policy:** unchanged (duplicate counts as `1` of `10` in its arm, evaluated once, not resampled).
- **Reporting & crash policy:** stop on any harness crash; no code, prompt, grammar, or params changes during a run; report every attempt's first failing gate and reason code; persist per-seed `g9_metrics` and `g9_errors`.
- **Sealed check:** `401–408` stay sealed until a candidate passes `G1–G10` and a human explicitly approves running them.

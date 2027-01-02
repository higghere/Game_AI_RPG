# GENESIS Phase 4 — Pre-Registration: Stage 3c (Third Trial — Larger Model `Qwen2.5-14B-Instruct Q4_K_M`)

**Written BEFORE downloading the model or generating any Stage 3c output.**  
**Trial number:** **Third trial (Stage 3c).** Stage 3 (`0 / 20`, commit `8da3f11`) and Stage 3b (`0 / 20`, commit `264d868`) remain frozen as final prior results.  
**Single planned change:** Upgrade local model from `Qwen2.5-7B-Instruct-Q4_K_M.gguf` (`4.36 GiB`) to **`Qwen2.5-14B-Instruct-Q4_K_M.gguf`** (`bartowski/Qwen2.5-14B-Instruct-GGUF`, un-gated, `8,988,110,976` bytes / **`8.37 GiB`**).  
**Everything else UNCHANGED:** no new fixture added; `proposer_params_v6.json`, GBNF v2, prompt v4 (`docs/proposer-stage3b-prompt.md`), `G1–G10` + `G4B_STATIC_BINDING_SAFETY`, retry feedback, sampling (`temp=0.7`, `top_p=0.9`, `n_predict=2048`), **`ctx_size=8192`**, duplicate policy, and stop rule are all **unchanged**.  
**Sealed seeds:** **`401–408` remain UNUSED and sealed.**

---

## 1. Model & Runtime Settings

| Field | Value |
|:---|:---|
| Model | `C:\Users\VANSH\llama\models\Qwen2.5-14B-Instruct-Q4_K_M.gguf` |
| Hugging Face source | `bartowski/Qwen2.5-14B-Instruct-GGUF` (un-gated) |
| Expected LFS SHA-256 | `e47ad95dad6ff848b431053b375adb5d39321290ea2c638682577dafca87c008` |
| Expected size | `8,988,110,976` bytes (`8.37 GiB`) |
| Server | `C:\Users\VANSH\llama\bin\llama-server.exe` (`1.3.0-dev`, build `13885`) |
| GPU offload | `-ngl 99 -np 1` (single slot; **all layers must fit on GPU at `ctx=8192`**) |
| Context / output cap | `--ctx-size 8192`, `n_predict = 2048` |
| KV cache policy | Try **`f16` KV cache** first (`-ctk f16 -ctv f16`). If all layers do not fit on GPU with `f16` at `ctx=8192`, try **`q8_0` KV cache** (`-ctk q8_0 -ctv q8_0`) — **disclosure: quantized KV cache (`q8_0`), if used, is a second runtime difference relative to Stage 3b**. If `Q4_K_M` still does not fit all layers on GPU at `ctx=8192`, **stop and report** (do not switch to Q3 or reduce `ctx_size`). |
| Recorded KV setting | **`-ctk f16 -ctv f16 -np 1`** (`offloaded 49/49 layers to GPU`; model `8,148.38 MiB`, KV `1,536.00 MiB`, compute `92.01 MiB`; `nvidia-smi` `9,956 / 12,227 MiB` — **no quantized KV difference needed**) |

---

## 2. Frozen / Unchanged Artifacts & Hashes

- **Params:** `genesis/proposer/data/proposer_params_v6.json` — `7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125`
- **Grammar:** GBNF v2 — `8f828f0b2efca0548656a96300086eb18e0b65a581660a6df3d1f223d7678858`
- **Prompt v4:** `docs/proposer-stage3b-prompt.md` (LF SHA-256) — `3eb40f0ab1b5e806d006b0f31960c6fb7667f25bf446b6d3d18d2f166ceba499`
  - Arm A chat SHA-256: `3afbe9ac8c7d15644866d56fc59a931396a6bcf20303e013a4d898b1a1590374`
  - Arm B chat SHA-256: `7bc3cd27ebbc92780248863b37fa87ee18fa20ac97e0a2231fda6a20d9d448e7`
- **Gates & feedback:** `G1–G10` + `G4B_STATIC_BINDING_SAFETY` (new Stage 3b check, unchanged from Stage 3b); separate `SCREENING_QUOTA_FAILURE` / `SCREENING_RUNTIME_ERROR`; no new boundary fixture added.
- **Controls:** cached `4×` decorrelated `1%` symmetric random-walk controls (`111–121`).

---

## 3. New Disjoint Seeds, Budget & Stop Rule

- **Pilot (10 outputs, `G1` / truncation / VRAM / speed only):** **`20273101..20273110`**
- **Trial (20 proposals, `Arm A: 1–10`, `Arm B: 11–20`, retry stride `100`, max `3` retries):** **`20273001..20273020`**
  - Disjoint from Stage 3 (`20270301–20270620`), prompt v3 pilot (`20271001–20271010`), Stage 3b pilot (`20272101–20272110`), Stage 3b trial (`20272001–20272020`), and sealed (`401–408`).
- **Duplicate policy:** unchanged (duplicate counts as `1` of `10` in its arm, evaluated once, not resampled).
- **Stop rule on `0 / 20`:** **If Stage 3c also gets `0 / 20` accepted across both arms, we stop LLM trials and review the approach before any Stage 3d.**
- **Sealed check:** `401–408` stay sealed until a candidate passes `G1–G10` and a human explicitly approves running them.

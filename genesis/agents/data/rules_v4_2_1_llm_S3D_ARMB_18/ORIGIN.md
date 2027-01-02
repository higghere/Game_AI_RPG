# Experimental Opt-In Derived Ruleset: `v4_2_1_llm_S3D_ARMB_18`

**Status:** Experimental, **opt-in only** (`load_agents(world, version="v4_2_1_llm_S3D_ARMB_18")`). Default ruleset (`v4_1`) and baseline (`v4_2_1`) are untouched.

## Origin
- **Proposal / Rule:** `S3D_ARMB_18` / `LLM_NEWBORN_NUTRITION_TRANSFER` (attempt `2`)
- **Rule AST SHA-256:** `3b91582c21233274b6245f49ba2152032c9c6250146359d44b01beed57a2c4b0` (label-free: `ea048598f5507f0584d9a487550d31fe49986f1a66322123602bb959f929db03`)
- **Model:** `Qwen2.5-14B-Instruct-Q4_K_M.gguf` (`e47ad95dad6ff848b431053b375adb5d39321290ea2c638682577dafca87c008`, `f16/f16` KV, `ctx=8192`)
- **Trial / Arm:** Stage 3d (`1/20` accepted; `1/80` total across Stages 3, 3b, 3c, 3d), **Arm B** (with `parent_of` energy-transfer hint)
- **Seeds:** generation `20274018` (att 2: `20274218`), screening `111–113`, confirmation `114–121`, sealed check `401–408`
- **Code commits:** trial `92e5e8251deac8d4be92a2489b57f5d404c0747c`, sealed check `812c7950d9c0275d9f389ddecd277b84cea2bb0a`
- **Params hashes:** baseline `agents_params_v4_2_1.json` `1538db1ccd45d1d6655a8ec79445ba2029db9bb4a64382c4195f9e1c6db5c1fb`; proposer `proposer_params_v6.json` `7046cd3ed91bfaf3585604f28e30e693beeb1f7cc8ace7c5dfbddc3feb261125`
- **Alpha result note:** [docs/proposer-alpha-result-note.md](../../../../docs/proposer-alpha-result-note.md)
- **Sealed result:** [experiments/proposer_sealed_401_408_S3D_ARMB_18.json](../../../../experiments/proposer_sealed_401_408_S3D_ARMB_18.json) (`PASS`, `8/8` same direction, `-87.534199%`, `p=0.00390625`)

## Known Limitations
- **Age-band starvation trade-off (descriptive, pooled over `401–408` under fixed `K`):** `< 1y` starvation fell `149.75 -> 18` (`-87.98%`), while `1–14y` rose `99.75 -> 119` (`+19.30%`) and `15+y` rose `53.75 -> 127` (`+136.28%`). Total starvation fell `303.25 -> 264` (`-12.94%`) and mean age at death rose `33.06y -> 36.10y` (`+9.20%`).
- `rel_type` is omitted in `FIND_ENTITY` (only `parent_of` exists in `v4_2_1`).
- No `age_ticks < 365` filter: transfers `+50.0` energy from an incoming-linked parent (`energy > 100.0`) to any offspring with `energy < 50.0`.
- `max_scan=1` inspects only the first incoming edge per invocation.
- See [docs/proposer-alpha-result-note.md](../../../../docs/proposer-alpha-result-note.md) for bundled-change disclosure and sealed-driver launch-failure record.

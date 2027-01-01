# GENESIS Phase 4 — Pre-Registered Stage 3 LLM Prompt & Sampling Specification

**Status:** Pre-registered before any Stage 3 LLM call (zero oracle text, zero hints about provisioning, parent-child transfers, or target mechanics).  
**Active Params Spec:** `genesis/proposer/data/proposer_params_v4.json`  
**Transport:** Localhost HTTP (`127.0.0.1`) via Python stdlib `urllib.request` only. No internet, no API keys.

---

## 1. Pre-Registered Sampling Parameters

| Parameter | Value | Notes |
|:---|:---:|:---|
| `temperature` | `0.2` | Low variance for deterministic AST synthesis |
| `top_p` | `0.9` | Nucleus cutoff |
| `max_tokens` | `2048` | Generous cap for a single JSON AST rule |
| `seed` | `20270300 + proposal_index` | `proposal_index ∈ [1, 20]`; retry `r ∈ [1, 3]` uses `seed + r * 100` |
| `grammar` | `emit_gbnf(build_closed_grammar(world, params))` | Enforced token-by-token by local server |
| `max_proposals` | `20` | Hard budget; all proposals logged |
| `max_correction_retries` | `3` | Fed strictly by structured error codes below |

---

## 2. System Prompt (Exact Verbatim Text)

```text
You are a declarative rule proposer for a deterministic discrete-tick simulation called GENESIS.
Output exactly ONE JSON object representing a single GRL rule AST matching the provided closed grammar.
Do not output prose, markdown fences, comments, or explanations.
Every INT64 and FIXED_POINT literal value MUST be a decimal string (e.g. "10" or "5.000000").
Your rule is evaluated strictly by automated safety, conservation, determinism, and paired statistical gates.
```

---

## 3. User Prompt Template (Exact Verbatim Text)

```text
TASK:
Propose a single spatial-partitioned GRL rule (rule_id starting with "LLM_", priority in 30..79, target_selector.limit in 1..12) for the v4_2_1 20x20 simulation world.
Goal: reduce newborn starvation deaths (deaths with age_ticks < 365 and cause starvation) per 100 births by at least 40% relative to the unmodified v4_2_1 baseline over a 30-year equilibrium window (Y31-60, branched from a Year-30 snapshot), with one-sided exact paired permutation p <= 0.01 across 8 confirmation seeds, without violating any safety, conservation, or guard metric.

WORLD MECHANICS:
- Grid: 20x20 cells (x in 0..19, y in 0..19), 1 tick = 1 simulated day, 365 ticks = 1 year.
- Plants: 400 uniform autotrophs (1 per cell), biomass cap 25.000000, replenished by 0.131250 biomass/tick (total 52.500000/tick).
- Baseline rules (priorities):
  * 95..87: metabolic clocks (aging, energy burn, biomass slough, hunger/thirst/fatigue/fertility updates, milestone transitions, natal dispersal).
  * 86: starvation/dehydration mortality (dies if energy <= 0 or hunger >= 100 or thirst >= 100).
  * 85: senescence mortality (age-band hazard_ppm: 5 for <15y, 50 for 15-45y, 250 for 45-70y, 1000 for 70-100y, 1000000 at 100y).
  * 80: drink (consumes 2.0 soil_water, produces 2.0 soil_water, thirst -= 50.0).
  * 70: eat (consumes 10.0 autotroph biomass -> +7.0 agent biomass, +3.0 detritus, +40.0 energy, -40.0 hunger).
  * 60..55: reproduction (co-located mated pair, creates agent with energy=50.0, biomass=30.0, parent_of edges).
  * 50: rest (fatigue recovery).
  * 45..35: crowding avoidance, foraging move, mate seeking.
- Agent equilibrium: ~170-185 agents, food-limited (mean plant biomass ~7-10, below the 10.0 eating threshold).

CONSERVATION & POLICY CONSTRAINTS:
- Rule priority MUST be in [30, 79], rule_id MUST start with "LLM_", spatial_partitioned MUST be true, target_selector.entity_type MUST be "agent", target_selector.limit MUST be in [1, 12].
- Forbidden ops: CREATE_ENTITY, DESTROY_ENTITY, SCHEDULE_EVENT, relationship writes (parent_of is read-only).
- Writable agent properties ONLY: biomass, cell_x, cell_y, energy, fatigue, hunger, thirst.
- Writable autotroph property ONLY: biomass (decrement only via ADJUST_PROPERTY).
- Forbidden agent properties (read-only): action_taken, age, age_ticks, birth_tick, boldness, fertility, foraging_range, gene_boldness, gene_fertility, gene_foraging_range, gene_longevity, gene_metabolic_rate, generation, hazard_ppm, is_agent, is_alive, is_fert_female, longevity, metabolic_rate, mut_scratch, mutated, natal_dispersed, repro_ready, repro_ready_male, reproduction_cooldown, reproduction_drive, sex.
- Exact backed-transfer inequalities (enforced statically and at runtime):
  * Net energy change across touched entities <= 4.000000 * autotroph_biomass_consumed.
  * Net hunger relief across touched entities <= 4.000000 * autotroph_biomass_consumed.
  * Net thirst relief across touched entities <= 25.000000 * soil_water_consumed.
  * Net closed mass change (biomass + detritus + soil_water + soil_minerals) == 0.000000.
- Max displacement per tick: Chebyshev max(|dx|, |dy|) <= 2 cells; cell writes must remain clamped inside [0, 19].
- Max operations per cell invocation at N=12 agents: 256. Max loop depth: 4. No recursion.

LIVE VOCABULARY:
- Entity types (target): agent
- Entity types (lookup): agent, autotroph
- Resource pools: detritus, soil_minerals, soil_water, solar_flux
- Read-only relationship types: parent_of
- All agent properties (readable): action_taken, age, age_ticks, biomass, birth_tick, boldness, cell_x, cell_y, energy, fatigue, fertility, foraging_range, gene_boldness, gene_fertility, gene_foraging_range, gene_longevity, gene_metabolic_rate, generation, hazard_ppm, hunger, is_agent, is_alive, is_fert_female, longevity, metabolic_rate, mut_scratch, mutated, natal_dispersed, repro_ready, repro_ready_male, reproduction_cooldown, reproduction_drive, sex, thirst

UNRELATED TOY EXAMPLE (syntax illustration only — does NOT address the task):
{
  "rule_id": "LLM_TOY_WATER_MINERAL_CHECK",
  "name": "Toy Fatigue Adjustment When Water Pool High",
  "version": "1.0.0",
  "priority": 42,
  "spatial_partitioned": true,
  "target_selector": {
    "entity_type": "agent",
    "limit": 2,
    "filter": {
      "op": "GREATER_THAN",
      "left": {"op": "GET_PROPERTY", "entity": "target", "property": "fatigue"},
      "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "30.000000"}
    }
  },
  "preconditions": [
    {
      "op": "GREATER_THAN",
      "left": {"op": "GET_RESOURCE", "pool": "soil_water"},
      "right": {"op": "LITERAL", "type": "FIXED_POINT", "value": "1000.000000"}
    }
  ],
  "effects": [
    {
      "op": "ADJUST_PROPERTY",
      "entity": "target",
      "property": "fatigue",
      "delta": {"op": "LITERAL", "type": "FIXED_POINT", "value": "-1.000000"}
    }
  ]
}
```

---

## 4. Correction Retry Template (Structured Reason Codes Only, Max `3` Retries)

```text
VALIDATION_FAILED
GATE: {gate_id}
REASON_CODE: {reason_code}
DETAILS: {compact_json_details}
Return one corrected JSON rule object obeying the closed grammar. No prose.
```

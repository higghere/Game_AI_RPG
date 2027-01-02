# GENESIS Phase 4 — Pre-Registered Stage 3 LLM Prompt Arms & Sampling Spec (v3)

**Status:** Pre-registered before any Stage 3 LLM call.  
**Active Params Spec:** `genesis/proposer/data/proposer_params_v6.json`  
**GBNF Grammar:** `8f828f0b2efca0548656a96300086eb18e0b65a581660a6df3d1f223d7678858` (v2, audited against `parser.py` & `interpreter.py`)  
**Transport:** Localhost HTTP (`127.0.0.1`) via Python stdlib `urllib.request` only. No internet, no API keys.

---

## 1. Pre-Registered Sampling & Deduplication Parameters

| Parameter | Value | Notes |
|:---|:---:|:---|
| `temperature` | **`0.7`** | Promotes structural diversity across proposals |
| `top_p` | `0.9` | Nucleus cutoff |
| `max_tokens` | `2048` | Generous cap for a single JSON AST rule |
| `seed` | `20270300 + proposal_index` | `proposal_index ∈ [1, 20]`; retry `r ∈ [1, 3]` uses `seed + r * 100` |
| `grammar` | `emit_gbnf(build_closed_grammar(world, params))` | Enforced token-by-token by local server |
| `total_budget` | `20` proposals | **Arm A: `10` (`1–10`)**, **Arm B: `10` (`11–20`)** |
| `max_correction_retries` | `3` | Fed strictly by structured error codes below |
| `ast_hash_logging` | **Mandatory** | Canonical SHA-256 of `rule_to_canonical_dict(rule)` logged per attempt; **duplicates flagged and counted** |

---

## 2. Two Experimental Arms

- **Arm A (`10` proposals, indices `1–10`):** Exact System Prompt + User Prompt Template below (zero lever hint, zero oracle text).
- **Arm B (`10` proposals, indices `11–20`):** Exact System Prompt + User Prompt Template below, **plus one sentence** appended to the `TASK:` block describing the lever without prescribing the solution:
  > `Agents linked by parent_of can transfer energy, and newborns start with little energy.`

Zero accepted in Arm A is an expected outcome. If zero are accepted in **both** arms, report and stop (a new task needs a new registration).

---

## 3. System Prompt (Exact Verbatim Text — Shared by Arms A & B)

```text
You are a declarative rule proposer for a deterministic discrete-tick simulation called GENESIS.
Output exactly ONE JSON object representing a single GRL rule AST matching the provided closed grammar.
Do not output prose, markdown fences, comments, or explanations.
Every INT64 and FIXED_POINT literal value MUST be a decimal string (e.g. "10" or "5.000000").
Your rule is evaluated strictly by automated safety, conservation, determinism, and paired statistical gates.
```

---

## 4. User Prompt Template (Arm A Base — Exact Verbatim Text)

```text
TASK:
Propose a single spatial-partitioned GRL rule (rule_id starting with "LLM_", priority in 30..79, target_selector.limit in 1..12) for the v4_2_1 20x20 simulation world.
Goal: reduce newborn starvation deaths (deaths with age_ticks < 365 and cause starvation) per 100 births by at least 40% relative to the replicated v4_2_1 baseline over a 30-year equilibrium window (Y31-60, branched from a Year-30 snapshot), with one-sided exact paired permutation p <= 0.01 across 8 confirmation seeds, without violating any safety, conservation, or guard metric.
{ARM_B_SENTENCE_SLOT}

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
- Variables: target (selected entity), candidate (FIND_ENTITY filter element), item (AGGREGATE default element_var), ent_1, ent_2, ent_3 (result/iterator vars).
- Readable entity properties include autotroph properties and "id" (returns entity id when bound, or 0 if variable is unbound/None).
- Supported rule/selector fields: optional author, active_from_tick, preconditions (0+); target_selector optional filter and shuffle (bool).
- Supported effect ops: SET_PROPERTY, ADJUST_PROPERTY, IF (optional then/else), FIND_ENTITY (optional rel_type, entity_type, filter, order_by, order_direction; max_scan/limit 1..12), FOR_EACH (optional rel_type; max_iterations 1..12), AGGREGATE (COUNT/SUM/MIN/MAX; optional rel_type, entity_type, element_var, expr, filter, result_var; max_elements 1..12), CONSUME_RESOURCE, PRODUCE_RESOURCE, TRANSFER_RESOURCE.
- Supported expression ops: binary arithmetic/comparison/AND/OR, unary NOT/NEG, HAS_RELATIONSHIP, GET_PROPERTY, GET_RESOURCE, LITERAL, RANDOM_INT, RANDOM_FIXED, AGGREGATE.
- Relationship direction mechanics (relative to target): in FIND_ENTITY, FOR_EACH, and AGGREGATE, collection_source "incoming_relationships" follows directed edges x --[rel_type]--> target and returns each edge's source entity x; "outgoing_relationships" follows directed edges target --[rel_type]--> x and returns each edge's target entity x; "cell_entities" returns active entities in target's cell and ignores rel_type. If rel_type is omitted, all edge types in that direction match.
- HAS_RELATIONSHIP argument order: {"op": "HAS_RELATIONSHIP", "source": <var>, "target": <var>, "rel_type": <type>} returns true iff a directed edge exists from source to target with type rel_type (source --[rel_type]--> target).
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

*(For Arm A, `{ARM_B_SENTENCE_SLOT}` is empty. For Arm B, it is replaced with: `Agents linked by parent_of can transfer energy, and newborns start with little energy.`)*

---

## 5. Correction Retry Template (Structured Reason Codes Only, Max `3` Retries)

```text
VALIDATION_FAILED
GATE: {gate_id}
REASON_CODE: {reason_code}
DETAILS: {compact_json_details}
Return one corrected JSON rule object obeying the closed grammar. No prose.
```

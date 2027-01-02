"""Tests and 2,500-derivation fuzz suite for the Phase 4 GBNF grammar emitter (v2).

Parses the actual emitted GBNF text, verifies:
  1. Forbidden constructs and role-like variable names (parent, donor, plant, peer)
     are absent from the emitted grammar (target/candidate/item kept where required
     or defaulted by GRLInterpreter).
  2. Both Stage 2 oracle rules (with role-like vars renamed to neutral ent_1) are
     accepted character-for-character by the actual emitted GBNF grammar AND pass G1.
  3. 2,500 random derivations parse cleanly at G1_SCHEMA_PARSE and respect all policy invariants.
"""

from __future__ import annotations

import copy
import json
import random
import re
import unittest
from typing import Dict, Iterator, List, Tuple

from experiments.proposer_stage2_proposals import (
    oracle_alloparent_provision_rule,
    oracle_parent_provision_rule,
)
from genesis.agents.loader import load_agents
from genesis.ecosystem import load_ecosystem_resources, load_ecosystem_schemas
from genesis.proposer.grammar import build_closed_grammar, emit_gbnf
from genesis.proposer.params import load_proposer_params
from genesis.proposer.policy import gate_g1_schema_parse
from genesis.substrate.world_state import WorldState


def _tokenize_alt(alt: str) -> List[Tuple[str, str]]:
    """Tokenize one GBNF alternative into (kind, value) tokens."""
    tokens: List[Tuple[str, str]] = []
    i = 0
    n = len(alt)
    while i < n:
        ch = alt[i]
        if ch.isspace():
            i += 1
            continue
        if ch == '"':
            j = i + 1
            buf = []
            while j < n:
                if alt[j] == "\\" and j + 1 < n:
                    buf.append(alt[j + 1])
                    j += 2
                elif alt[j] == '"':
                    j += 1
                    break
                else:
                    buf.append(alt[j])
                    j += 1
            tok = "".join(buf)
            if j < n and alt[j] in ("?", "*", "+"):
                tokens.append(("lit_q", tok + "\x00" + alt[j]))
                j += 1
            else:
                tokens.append(("lit", tok))
            i = j
        elif ch == "[":
            j = alt.index("]", i)
            cc = alt[i + 1 : j]
            j += 1
            if j < n and alt[j] in ("?", "*", "+"):
                tokens.append(("cc_q", f"{cc}\x00{alt[j]}"))
                j += 1
            else:
                tokens.append(("cc", cc))
            i = j
        elif ch == "(":
            depth = 1
            j = i + 1
            in_str = False
            esc = False
            while j < n and depth > 0:
                c = alt[j]
                if esc:
                    esc = False
                elif in_str:
                    if c == "\\":
                        esc = True
                    elif c == '"':
                        in_str = False
                elif c == '"':
                    in_str = True
                elif c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                j += 1
            inner = alt[i + 1 : j - 1]
            q = ""
            if j < n and alt[j] in ("?", "*", "+"):
                q = alt[j]
                j += 1
            tokens.append(("grp", f"{inner}\x00{q}"))
            i = j
        else:
            m = re.match(r"[A-Za-z_][A-Za-z0-9_-]*[?*+]?", alt[i:])
            if not m:
                raise ValueError(f"Unexpected GBNF token at {i}: {alt[i:i+20]!r}")
            raw = m.group(0)
            i += len(raw)
            if raw[-1] in ("?", "*", "+"):
                tokens.append(("ref_q", f"{raw[:-1]}\x00{raw[-1]}"))
            else:
                tokens.append(("ref", raw))
    return tokens


def _split_top_level_alts(rhs: str) -> List[str]:
    alts, cur, depth, in_str, esc = [], [], 0, False, False
    for ch in rhs:
        if esc:
            cur.append(ch)
            esc = False
            continue
        if in_str:
            cur.append(ch)
            if ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            cur.append(ch)
        elif ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch == "|" and depth == 0:
            alts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        alts.append("".join(cur).strip())
    return alts


def _parse_gbnf(text: str) -> Dict[str, List[str]]:
    rules: Dict[str, List[str]] = {}
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        name, rhs = s.split("::=", 1)
        rules[name.strip()] = _split_top_level_alts(rhs.strip())
    return rules


def _expand_char_class(cc: str) -> List[str]:
    chars: List[str] = []
    i = 0
    while i < len(cc):
        if i + 2 < len(cc) and cc[i + 1] == "-":
            for code in range(ord(cc[i]), ord(cc[i + 2]) + 1):
                chars.append(chr(code))
            i += 3
        else:
            chars.append(cc[i])
            i += 1
    return chars


# --- Exact GBNF Matcher (validates concrete JSON strings against emitted GBNF) ---

def _match_seq(rules: Dict[str, List[str]], tokens: List[Tuple[str, str]], s: str, pos: int) -> Iterator[int]:
    if not tokens:
        yield pos
        return
    kind, val = tokens[0]
    rest = tokens[1:]

    if kind == "lit":
        if s.startswith(val, pos):
            yield from _match_seq(rules, rest, s, pos + len(val))
    elif kind == "lit_q":
        lit, q = val.split("\x00")
        if q == "?":
            if s.startswith(lit, pos):
                yield from _match_seq(rules, rest, s, pos + len(lit))
            yield from _match_seq(rules, rest, s, pos)
        elif q in ("*", "+"):
            positions = []
            cur = pos
            if q == "+":
                if not s.startswith(lit, cur):
                    return
                cur += len(lit)
            positions.append(cur)
            while s.startswith(lit, cur):
                cur += len(lit)
                positions.append(cur)
            for p in reversed(positions):
                yield from _match_seq(rules, rest, s, p)
    elif kind == "cc":
        pool = set(_expand_char_class(val))
        if pos < len(s) and s[pos] in pool:
            yield from _match_seq(rules, rest, s, pos + 1)
    elif kind == "cc_q":
        cc, q = val.split("\x00")
        pool = set(_expand_char_class(cc))
        if q == "?":
            if pos < len(s) and s[pos] in pool:
                yield from _match_seq(rules, rest, s, pos + 1)
            yield from _match_seq(rules, rest, s, pos)
        else:
            cur = pos
            if q == "+":
                if cur >= len(s) or s[cur] not in pool:
                    return
                cur += 1
            positions = [cur]
            while cur < len(s) and s[cur] in pool:
                cur += 1
                positions.append(cur)
            for p in reversed(positions):
                yield from _match_seq(rules, rest, s, p)
    elif kind == "ref":
        for p in _match_sym(rules, val, s, pos):
            yield from _match_seq(rules, rest, s, p)
    elif kind == "ref_q":
        ref, q = val.split("\x00")
        if q == "?":
            for p in _match_sym(rules, ref, s, pos):
                yield from _match_seq(rules, rest, s, p)
            yield from _match_seq(rules, rest, s, pos)
        else:
            def _rep_ref(cur: int, count: int) -> Iterator[int]:
                if (q == "*") or (count >= 1):
                    yield from _match_seq(rules, rest, s, cur)
                for p in _match_sym(rules, ref, s, cur):
                    if p > cur:
                        yield from _rep_ref(p, count + 1)
            yield from _rep_ref(pos, 0)
    elif kind == "grp":
        inner, q = val.split("\x00")
        sub_alts = [_tokenize_alt(a) for a in _split_top_level_alts(inner)]
        if not q:
            for sa in sub_alts:
                for p in _match_seq(rules, sa, s, pos):
                    yield from _match_seq(rules, rest, s, p)
        elif q == "?":
            for sa in sub_alts:
                for p in _match_seq(rules, sa, s, pos):
                    yield from _match_seq(rules, rest, s, p)
            yield from _match_seq(rules, rest, s, pos)
        else:
            def _rep(cur: int, count: int) -> Iterator[int]:
                if (q == "*") or (count >= 1):
                    yield from _match_seq(rules, rest, s, cur)
                for sa in sub_alts:
                    for p in _match_seq(rules, sa, s, cur):
                        if p > cur:
                            yield from _rep(p, count + 1)
            yield from _rep(pos, 0)
    else:
        raise ValueError(f"Unsupported matcher token kind: {kind}")


def _match_sym(rules: Dict[str, List[str]], sym: str, s: str, pos: int) -> Iterator[int]:
    for alt in rules[sym]:
        yield from _match_seq(rules, _tokenize_alt(alt), s, pos)


def gbnf_accepts(rules: Dict[str, List[str]], text: str) -> bool:
    return any(p == len(text) for p in _match_sym(rules, "root", text, 0))


# --- Random GBNF Derivation Generator ---

def _derive(rules: Dict[str, List[str]], symbol: str, rng: random.Random, depth: int = 0) -> str:
    if symbol == "expr-rand-int":
        lo = rng.randint(0, 50)
        hi = rng.randint(lo, lo + 50)
        return f'{{"op": "RANDOM_INT", "min": "{lo}", "max": "{hi}"}}'
    if symbol == "expr-rand-fixed":
        lo = rng.randint(0, 50)
        hi = rng.randint(lo, lo + 50)
        return f'{{"op": "RANDOM_FIXED", "min": "{lo}.000000", "max": "{hi}.000000"}}'

    alts = rules[symbol]
    if depth >= 4:
        if symbol == "effect":
            alts = [a for a in alts if "eff-if" not in a and "eff-for-each" not in a and "eff-agg" not in a]
        elif symbol == "expr-val":
            alts = [a for a in alts if "expr-arith" not in a and "expr-neg" not in a and "expr-agg" not in a]
        elif symbol == "bool-expr":
            alts = [a for a in alts if "expr-get-cmp" not in a and "expr-not" not in a]
    choice = rng.choice(alts)
    return _eval_seq(rules, choice, rng, depth + 1)


def _eval_seq(rules: Dict[str, List[str]], seq: str, rng: random.Random, depth: int) -> str:
    out: List[str] = []
    for kind, val in _tokenize_alt(seq):
        if kind == "lit":
            out.append(val)
        elif kind == "lit_q":
            lit, q = val.split("\x00")
            reps = rng.randint(0, 1) if q == "?" else (rng.randint(0, 2) if q == "*" else rng.randint(1, 3))
            out.append(lit * reps)
        elif kind == "cc":
            out.append(rng.choice(_expand_char_class(val)))
        elif kind == "cc_q":
            cc, q = val.split("\x00")
            pool = _expand_char_class(cc)
            reps = rng.randint(0, 1) if q == "?" else (rng.randint(0, 3) if q == "*" else rng.randint(1, 4))
            out.append("".join(rng.choice(pool) for _ in range(reps)))
        elif kind == "ref":
            out.append(_derive(rules, val, rng, depth))
        elif kind == "ref_q":
            ref, q = val.split("\x00")
            reps = rng.randint(0, 1) if q == "?" else (rng.randint(0, 2) if q == "*" else rng.randint(1, 3))
            for _ in range(reps):
                out.append(_derive(rules, ref, rng, depth))
        elif kind == "grp":
            inner, q = val.split("\x00")
            sub_alts = _split_top_level_alts(inner)
            reps = 1 if not q else (rng.randint(0, 1) if q == "?" else (rng.randint(0, 2) if q == "*" else rng.randint(1, 2)))
            for _ in range(reps):
                out.append(_eval_seq(rules, rng.choice(sub_alts), rng, depth + 1))
    return "".join(out)


def _rename_vars(obj, mapping: Dict[str, str]):
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in ("entity", "result_var", "source", "target", "iterator_var", "element_var") and isinstance(v, str):
                out[k] = mapping.get(v, v)
            else:
                out[k] = _rename_vars(v, mapping)
        return out
    if isinstance(obj, list):
        return [_rename_vars(x, mapping) for x in obj]
    return obj


class TestProposerGBNF(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.params = load_proposer_params("v6", verify_hash=True)
        w = WorldState(seed=1)
        load_ecosystem_schemas(w.schema_registry)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4_2_1")
        cls.grammar = build_closed_grammar(w, cls.params)
        cls.gbnf_text = emit_gbnf(cls.grammar)
        cls.rules = _parse_gbnf(cls.gbnf_text)

    def test_01_forbidden_constructs_and_role_vars_absent_from_gbnf(self) -> None:
        for forbidden_op in self.grammar["forbidden_effect_ops"]:
            self.assertNotIn(forbidden_op, self.gbnf_text)
        for rel_write in ("ADD_RELATIONSHIP", "REMOVE_RELATIONSHIP"):
            self.assertNotIn(rel_write, self.gbnf_text)
        # Forbidden agent write properties must NOT appear inside agent-write-prop
        write_rule = " ".join(self.rules["agent-write-prop"])
        for fp in self.grammar["forbidden_agent_write_properties"]:
            self.assertNotIn(f'\\"{fp}\\"', write_rule)
        # Priority strictly 30..79, limit strictly 1..12
        self.assertNotIn('"80"', " ".join(self.rules["priority"]))
        self.assertNotIn('"29"', " ".join(self.rules["priority"]))
        self.assertNotIn('"13"', " ".join(self.rules["sel-limit"]))
        # Role-like variable names must NOT appear in ent-var, res-var, or elem-var
        for sym in ("ent-var", "res-var", "elem-var"):
            rhs = " ".join(self.rules[sym])
            for role in ("parent", "donor", "plant", "peer"):
                self.assertNotIn(f'\\"{role}\\"', rhs, msg=f"Role name {role!r} leaked in {sym}")
        # Required interpreter names remain present
        self.assertIn('\\"target\\"', " ".join(self.rules["ent-var"]))
        self.assertIn('\\"candidate\\"', " ".join(self.rules["ent-var"]))
        # Missing fields now present in FIND_ENTITY / target_selector / IF
        find_rhs = " ".join(self.rules["eff-find"])
        for k in ("rel_type", "filter", "order_by", "order_direction", "entity_type"):
            self.assertIn(k, find_rhs)
        self.assertIn("shuffle", " ".join(self.rules["target-selector"]))
        self.assertIn("effect-list-opt", " ".join(self.rules["eff-if"]))
        self.assertIn("eff-for-each", " ".join(self.rules["effect"]))
        self.assertIn("eff-agg", " ".join(self.rules["effect"]))
        self.assertIn("expr-not", " ".join(self.rules["bool-expr"]))
        self.assertIn("expr-neg", " ".join(self.rules["expr-val"]))
        self.assertIn("expr-rand-int", " ".join(self.rules["expr-val"]))
        self.assertIn("expr-rand-fixed", " ".join(self.rules["expr-val"]))

    def test_02_both_renamed_oracle_rules_accepted_by_actual_gbnf_and_g1(self) -> None:
        for fn in (oracle_parent_provision_rule, oracle_alloparent_provision_rule):
            renamed = _rename_vars(copy.deepcopy(fn()), {"parent": "ent_1", "donor": "ent_1"})
            # Serialize in standard JSON formatting matching rule-fields key order
            raw = json.dumps(renamed)
            self.assertTrue(
                gbnf_accepts(self.rules, raw),
                msg=f"Renamed oracle {renamed['rule_id']} REJECTED by actual emitted GBNF:\n{raw}",
            )
            g1, rule = gate_g1_schema_parse(raw)
            self.assertTrue(g1.passed, msg=f"{renamed['rule_id']} failed G1: {g1.reason_code} {g1.details}")
            self.assertIsNotNone(rule)

    def test_03_fuzz_2500_derivations_all_parse_at_g1_and_respect_invariants(self) -> None:
        rng = random.Random(20270104)
        forbidden_writes = set(self.grammar["forbidden_agent_write_properties"])
        forbidden_ops = set(self.grammar["forbidden_effect_ops"])
        n_samples = 2500
        for i in range(n_samples):
            raw = _derive(self.rules, "root", rng)
            g1, rule = gate_g1_schema_parse(raw)
            self.assertTrue(g1.passed, msg=f"Sample {i} failed G1 ({g1.reason_code}): {raw[:240]}")
            self.assertIsNotNone(rule)
            parsed = json.loads(raw)
            self.assertTrue(parsed["rule_id"].startswith("LLM_"))
            self.assertGreaterEqual(parsed["priority"], 30)
            self.assertLessEqual(parsed["priority"], 79)
            self.assertGreaterEqual(parsed["target_selector"]["limit"], 1)
            self.assertLessEqual(parsed["target_selector"]["limit"], 12)

            def _walk(effs):
                for e in effs:
                    self.assertNotIn(e["op"], forbidden_ops)
                    if e["op"] in ("SET_PROPERTY", "ADJUST_PROPERTY"):
                        self.assertNotIn(e["property"], forbidden_writes)
                    elif e["op"] == "IF":
                        _walk(e["then"])
                        _walk(e.get("else", []))
                    elif e["op"] == "FOR_EACH":
                        self.assertLessEqual(e["max_iterations"], 12)
                        _walk(e["body"])
                    elif e["op"] == "FIND_ENTITY":
                        self.assertLessEqual(e["max_scan"], 12)
                        self.assertLessEqual(e["limit"], 12)
                    elif e["op"] == "AGGREGATE":
                        self.assertLessEqual(e["max_elements"], 12)

            _walk(parsed["effects"])


if __name__ == "__main__":
    unittest.main()

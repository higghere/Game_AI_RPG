"""Tests and 2,500-derivation fuzz suite for the Phase 4 GBNF grammar emitter.

Parses the actual emitted GBNF text, randomly generates 2,500 derivations, and proves:
  1. Every derivation parses cleanly at G1_SCHEMA_PARSE (2,500 / 2,500).
  2. Forbidden constructs (CREATE_ENTITY, DESTROY_ENTITY, SCHEDULE_EVENT, forbidden
     agent write properties, non-LLM_ prefixes, out-of-band priorities, limit > 12,
     relationship writes, unstringified numeric literals) are unreachable.
"""

from __future__ import annotations

import json
import random
import re
import unittest
from typing import Dict, List, Tuple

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
                tokens.append(("lit_q", tok + alt[j]))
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
            while j < n and depth > 0:
                if alt[j] == "(":
                    depth += 1
                elif alt[j] == ")":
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


def _derive(rules: Dict[str, List[str]], symbol: str, rng: random.Random, depth: int = 0) -> str:
    alts = rules[symbol]
    # Bias toward terminal alternatives when deep to keep derivations finite
    if depth >= 5:
        if symbol == "effect":
            alts = [a for a in alts if "eff-if" not in a]
        elif symbol == "expr-val":
            alts = [a for a in alts if "expr-arith" not in a]
    choice = rng.choice(alts)
    return _eval_seq(rules, choice, rng, depth + 1)


def _eval_seq(rules: Dict[str, List[str]], seq: str, rng: random.Random, depth: int) -> str:
    out: List[str] = []
    for kind, val in _tokenize_alt(seq):
        if kind == "lit":
            out.append(val)
        elif kind == "lit_q":
            lit, q = val[:-1], val[-1]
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


class TestProposerGBNF(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.params = load_proposer_params("v2", verify_hash=True)
        w = WorldState(seed=1)
        load_ecosystem_schemas(w.schema_registry)
        load_ecosystem_resources(w.resources)
        load_agents(w, version="v4_2_1")
        cls.grammar = build_closed_grammar(w, cls.params)
        cls.gbnf_text = emit_gbnf(cls.grammar)
        cls.rules = _parse_gbnf(cls.gbnf_text)

    def test_01_forbidden_constructs_absent_from_gbnf(self) -> None:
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

    def test_02_fuzz_2500_derivations_all_parse_at_g1_and_respect_invariants(self) -> None:
        rng = random.Random(20270103)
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
            # Walk effects to verify zero forbidden ops and zero forbidden property writes
            def _walk(effs):
                for e in effs:
                    self.assertNotIn(e["op"], forbidden_ops)
                    if e["op"] in ("SET_PROPERTY", "ADJUST_PROPERTY"):
                        self.assertNotIn(e["property"], forbidden_writes)
                    elif e["op"] == "IF":
                        _walk(e["then"])
                        _walk(e["else"])
            _walk(parsed["effects"])


if __name__ == "__main__":
    unittest.main()

"""Rule-driven deterministic output gate. Rules are data (JSON file or a 'gate_rules' anchor)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from .kernel import EnvironmentalKernel

RULES_ANCHOR = "gate_rules"


def normalize(text: str) -> str:
    """Lowercase, unify unicode, collapse whitespace, and canonicalize money ($5.0 million -> $5.0m)."""
    t = text.replace("\u00a7", "§").replace("\u2014", "-").replace("\u2013", "-").lower()
    t = re.sub(r"\$\s*([\d,]+(?:\.\d+)?)\s*(million|mil|mm|m)\b", lambda m: f"${m.group(1).replace(',', '')}m", t)
    t = re.sub(r"\$\s*([\d,]+(?:\.\d+)?)\s*(billion|bn|b)\b", lambda m: f"${m.group(1).replace(',', '')}b", t)
    return re.sub(r"\s+", " ", t).strip()


def _match(pattern: str, text: str) -> bool:
    """Patterns starting with 're:' are regex (case-insensitive) on normalized text; others are normalized substrings."""
    norm = normalize(text)
    if pattern.startswith("re:"):
        return re.search(pattern[3:], norm, re.IGNORECASE) is not None
    return normalize(pattern) in norm


def _any(patterns: list[str], text: str) -> bool:
    return any(_match(p, text) for p in patterns)


@dataclass
class Flag:
    rule_id: str
    severity: str
    message: str


@dataclass
class GateResult:
    passed: bool
    flags: list[Flag] = field(default_factory=list)
    rules_applied: list[str] = field(default_factory=list)
    rules_loaded: int = 0

    @property
    def blocking(self) -> list[Flag]:
        return [f for f in self.flags if f.severity == "block"]

    def feedback(self) -> str:
        return "\n".join(f"- [{f.severity}] {f.rule_id}: {f.message}" for f in self.flags)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "rules_loaded": self.rules_loaded,
            "rules_applied": self.rules_applied,
            "flags": [f.__dict__ for f in self.flags],
        }


def validate_rule(r: dict[str, Any]) -> dict[str, Any]:
    if "id" not in r:
        raise ValueError(f"rule missing id: {r}")
    sev = r.get("severity", "block")
    if sev not in ("block", "warn"):
        raise ValueError(f"rule {r['id']}: severity must be block|warn")
    return {
        "id": r["id"],
        "description": r.get("description", ""),
        "applies_when": list(r.get("applies_when", [])),
        "require": list(r.get("require", [])),
        "forbid_without": list(r.get("forbid_without", [])),
        "forbid": list(r.get("forbid", [])),
        "severity": sev,
    }


def load_rules_file(path: str) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    rules = data["rules"] if isinstance(data, dict) else data
    return [validate_rule(r) for r in rules]


class RuleVerifier:
    """
    Rule schema:
      id, severity ('block'|'warn'),
      applies_when: [patterns] -> rule applies only if ANY matches (empty = always applies)
      require: [pattern | [alternatives...]] -> each item must match (a list = any one alternative)
      forbid_without: [{"if": pattern, "then_require": pattern|[alts]}] -> if 'if' appears, 'then_require' must too
      forbid: [patterns] -> none may appear
    """

    def __init__(self, kernel: Optional[EnvironmentalKernel] = None, rules: Optional[list[dict[str, Any]]] = None):
        self.kernel = kernel
        self._rules = [validate_rule(r) for r in rules] if rules is not None else None

    @property
    def rules(self) -> list[dict[str, Any]]:
        if self._rules is not None:
            return self._rules
        if self.kernel:
            return [validate_rule(r) for r in (self.kernel.get_anchor(RULES_ANCHOR) or [])]
        return []

    def install_rules(self, rules: list[dict[str, Any]], *, source: str) -> None:
        if not self.kernel:
            raise RuntimeError("no kernel to store rules in")
        self.kernel.set_anchor(RULES_ANCHOR, "Gate", [validate_rule(r) for r in rules], source=source, tier=2)
        self._rules = None

    def evaluate(self, candidate: str, log: bool = True) -> GateResult:
        rules = self.rules
        res = GateResult(passed=True, rules_loaded=len(rules))
        for r in rules:
            if r["applies_when"] and not _any(r["applies_when"], candidate):
                continue
            res.rules_applied.append(r["id"])
            for req in r["require"]:
                alts = req if isinstance(req, list) else [req]
                if not _any(alts, candidate):
                    res.flags.append(Flag(r["id"], r["severity"], f"missing required reference: {' | '.join(alts)}"))
            for pair in r["forbid_without"]:
                need = pair["then_require"]
                alts = need if isinstance(need, list) else [need]
                if _match(pair["if"], candidate) and not _any(alts, candidate):
                    res.flags.append(
                        Flag(r["id"], r["severity"], f"'{pair['if']}' used without required support: {' | '.join(alts)}")
                    )
            for pat in r["forbid"]:
                if _match(pat, candidate):
                    res.flags.append(Flag(r["id"], r["severity"], f"forbidden pattern present: {pat}"))
        res.passed = not res.blocking
        if log and self.kernel:
            self.kernel.log_event("verifier_gate", {**res.to_dict(), "candidate_length": len(candidate)})
        return res

"""Session loop: boot -> step (generate, gate, retry/release) -> quiesce. Plus explicit fast/grounded mode router."""
from __future__ import annotations

import hashlib
from typing import Any, Callable, Optional

from .kernel import EnvironmentalKernel, _canon
from .verifier import GateResult, RuleVerifier

MODE_FAST = "fast"          # fast execution
MODE_GROUNDED = "grounded"  # grounding / calibration
GenerateFn = Callable[[str, str], str]  # (context, prompt) -> candidate


def dummy_generate(context: str, prompt: str) -> str:
    """Deterministic stand-in model: echoes the prompt; if gate feedback is present, appends the missing items."""
    out = f"Draft response to: {prompt.splitlines()[0]}"
    if "GATE FEEDBACK" in prompt:
        out += (
            " Under policy POL-2026-04, see Section 14.2; the $5.0 million limit "
            "is subject to Risk Committee review."
        )
    return out


class Session:
    def __init__(self, kernel: EnvironmentalKernel, verifier: Optional[RuleVerifier] = None):
        self.kernel = kernel
        self.verifier = verifier or RuleVerifier(kernel)
        self.context = ""
        self.mode = MODE_FAST
        self.turns: list[dict[str, Any]] = []

    # ---- mode router ----
    def set_mode(self, mode: str, reason: str) -> None:
        if mode not in (MODE_FAST, MODE_GROUNDED):
            raise ValueError("mode must be 'fast' or 'grounded'")
        prev, self.mode = self.mode, mode
        self.kernel.log_event("mode_change", {"from": prev, "to": mode, "reason": reason})

    # ---- lifecycle ----
    def boot(
        self,
        budget_chars: int = 4000,
        tiers: Optional[list[int]] = None,
        categories: Optional[list[str]] = None,
    ) -> str:
        self.context = self.kernel.export_context_snapshot(tiers=tiers, categories=categories, budget_chars=budget_chars)
        ok, problems = self.kernel.verify_chain()
        self.kernel.log_event(
            "boot",
            {
                "budget_chars": budget_chars,
                "tiers": tiers,
                "categories": categories,
                "context_chars": len(self.context),
                "chain_ok": ok,
                "chain_problems": problems[:5],
            },
        )
        if not ok:
            self.set_mode(MODE_GROUNDED, "event chain integrity failure at boot")
        return self.context

    def step(self, generate_fn: GenerateFn, prompt: str, max_retries: int = 2) -> dict[str, Any]:
        attempt_prompt = prompt
        result: Optional[GateResult] = None
        candidate = ""
        for attempt in range(max_retries + 1):
            candidate = generate_fn(self.context, attempt_prompt)
            result = self.verifier.evaluate(candidate)
            self.kernel.log_event(
                "step_attempt",
                {"attempt": attempt, "mode": self.mode, "passed": result.passed, "flags": len(result.flags)},
            )
            if result.passed:
                break
            if attempt == 0 and self.mode == MODE_FAST:
                self.set_mode(MODE_GROUNDED, "gate blocked output; grounding retry")
            attempt_prompt = f"{prompt}\n\nGATE FEEDBACK (fix these and answer again):\n{result.feedback()}"
        assert result is not None
        released = result.passed
        if released and self.mode == MODE_GROUNDED:
            self.set_mode(MODE_FAST, "grounded output released")
        outcome = {
            "released": released,
            "output": candidate if released else None,
            "attempts": attempt + 1,
            "gate": result.to_dict(),
            "mode": self.mode,
        }
        self.turns.append({"prompt": prompt, "released": released})
        self.kernel.log_event(
            "step_release" if released else "step_halt",
            {"attempts": attempt + 1, "flags": [f.message for f in result.flags]},
        )
        return outcome

    def quiesce(self) -> dict[str, Any]:
        """Snapshot -> compress (hash summary) -> archive (checkpoint event) -> reset Tier 1 -> ready to reload."""
        snapshot = self.kernel.export_context_snapshot()
        summary = {
            "turns": len(self.turns),
            "released": sum(t["released"] for t in self.turns),
            "mode": self.mode,
            "snapshot_chars": len(snapshot),
        }
        digest = hashlib.sha256((_canon(summary) + snapshot).encode()).hexdigest()
        cleared = self.kernel.clear_tier(1, source="quiesce")
        seq = self.kernel.log_event("checkpoint", {**summary, "summary_hash": digest, "tier1_cleared": cleared})
        self.turns, self.context, self.mode = [], "", MODE_FAST
        return {"summary_hash": digest, "event_seq": seq, "tier1_cleared": cleared, **summary}

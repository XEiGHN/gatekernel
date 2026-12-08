"""gatekernel — stdlib-only SQLite kernel for tamper-evident agent memory and deterministic LLM output gating."""
from .kernel import EnvironmentalKernel, resolve_db_path
from .verifier import RuleVerifier, GateResult, load_rules_file
from .session import Session, dummy_generate, MODE_FAST, MODE_GROUNDED

__version__ = "0.2.0"
__all__ = [
    "EnvironmentalKernel",
    "resolve_db_path",
    "RuleVerifier",
    "GateResult",
    "load_rules_file",
    "Session",
    "dummy_generate",
    "MODE_FAST",
    "MODE_GROUNDED",
]

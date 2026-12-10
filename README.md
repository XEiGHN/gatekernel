# gatekernel

[![PyPI](https://img.shields.io/pypi/v/gatekernel)](https://pypi.org/project/gatekernel/) [![tests](https://github.com/XEiGHN/gatekernel/actions/workflows/test.yml/badge.svg)](https://github.com/XEiGHN/gatekernel/actions/workflows/test.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Stdlib-only Python SQLite kernel for deterministic LLM output gating and tamper-evident audit logging.**

`gatekernel` provides a lightweight, zero-dependency defense engine designed to intercept LLM completions, evaluate output constraints against structured regex policy rules, and maintain a tamper-evident audit stream backed by a SHA-256 hash-chained SQLite ledger.

## Quickstart

### Installation

Requires Python 3.11+. It has no runtime dependencies.

```bash
pip install gatekernel
```

Or from a clone of this repository (needed for `demo.py`, the example rules and the tests):

```bash
git clone https://github.com/XEiGHN/gatekernel.git
cd gatekernel
pip install -e .
```

### Basic Usage

Run this from the repository root, since it loads `rules/example_rules.json`:

```python
import os
from gatekernel import EnvironmentalKernel, RuleVerifier, Session, load_rules_file

# 1. Initialize SQLite Environmental Kernel
os.environ["GATEKERNEL_DB"] = "audit_log.db"
kernel = EnvironmentalKernel()

# 2. Define Rule Verifier
verifier = RuleVerifier(kernel, rules=load_rules_file("rules/example_rules.json"))

# 3. Define standard LLM completion call
def my_llm_generator(context: str, prompt: str) -> str:
    if "GATE FEEDBACK" in prompt:
        return "Pursuant to Policy POL-2026-04, Section 14.2, the $5.0 million risk waiver was granted."
    return "The $5.0 million risk waiver was granted."

# 4. Wrap with Session & Boot Context
session = Session(kernel, verifier)
session.boot(budget_chars=2000)

# 5. Run session (automatically retries with grounded mode if fast mode fails rule checks)
result = session.step(my_llm_generator, "Check status of risk waiver.")
print("Verified Result:", result["output"])

# 6. Quiesce Session & Verify Audit Log Chain
session.quiesce()
ok, problems = kernel.verify_chain()
print("Audit Log Valid:", ok)
```

### Offline Demo

From the repository root, `python3 demo.py` walks through anchors, gating, a grounded retry, a halted output, quiesce, and the tamper-evident log. It needs no network or API keys.

## Rule Manifest Format

Rules are defined in simple JSON files using the `applies_when`, `require`, `forbid_without`, and `forbid` schema:

```json
{
  "rules": [
    {
      "id": "policy-citation",
      "description": "Any policy argument must cite the active policy ID.",
      "applies_when": ["policy", "waiver"],
      "require": [["POL-2026-04", "re:pol-2026-04"]],
      "severity": "block"
    },
    {
      "id": "waiver-statutory-ref",
      "description": "A waiver argument needs its Section 14.2 citation.",
      "applies_when": ["waiver"],
      "forbid_without": [{"if": "waiver", "then_require": ["re:sec\\.?\\s*14\\.2", "section 14.2"]}],
      "severity": "block"
    }
  ]
}
```

## CLI Usage

```bash
# Verify integrity of a database audit chain
gatekernel verify-chain audit_log.db

# Test raw text output against a rule set
gatekernel check --rules rules/example_rules.json "Pursuant to Policy POL-2026-04..."
```

## Live Model Adapter

`examples/live_adapter.py` is a zero-dependency adapter (standard library `urllib.request`) that runs one gated step against Google Gemini, OpenAI, or a local Ollama instance through their OpenAI-compatible endpoints. Run it from the repository root:

```bash
# Local Ollama (no API key needed)
python3 examples/live_adapter.py --provider ollama --model llama3 --prompt "Summarize Policy POL-2026-04 Section 14.2."

# Gemini or OpenAI (key read from GEMINI_API_KEY or OPENAI_API_KEY)
python3 examples/live_adapter.py --provider gemini --prompt "Summarize Policy POL-2026-04 Section 14.2."
```

Other options: `--rules <path>` (default `rules/example_rules.json`) and `--db <path>` (default `gatekernel_live.db`). Set `LLM_API_URL` to point at a different endpoint.

## Run Tests

From the repository root:

```bash
pip install -e .
pip install --group dev   # pip 25.1+; on older pip: pip install pytest
pytest
```

## Threat Model & Boundaries

`gatekernel` utilizes SQLite `BEFORE UPDATE` and `BEFORE DELETE` database triggers in combination with SHA-256 cryptographic hash-chaining across audit rows.

* **Protected Against**: System bugs, application-level log overwrites, unauthorized row deletions, and uncommitted runtime mutation attempts.
* **Not Protected Against**: Direct physical or root OS write access to the underlying `.db` file by a malicious local actor who can alter row content and recalculate valid SHA-256 hashes offline.

## License

MIT License. See [LICENSE](LICENSE) for details.

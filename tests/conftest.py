import os
import pytest
from gatekernel import EnvironmentalKernel, RuleVerifier, load_rules_file

@pytest.fixture
def kernel(tmp_path):
    db = tmp_path / "test.db"
    os.environ["GATEKERNEL_DB"] = str(db)
    return EnvironmentalKernel(str(db))

@pytest.fixture
def sample_verifier(kernel):
    rules = load_rules_file("rules/example_rules.json")
    return RuleVerifier(kernel, rules=rules)

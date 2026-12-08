from gatekernel import RuleVerifier

def test_untriggered_rules_do_not_apply(sample_verifier):
    res = sample_verifier.evaluate("Hello world")
    assert res.passed and len(res.rules_applied) == 0

def test_empty_db_no_silent_halt(kernel):
    v = RuleVerifier(kernel)
    res = v.evaluate("Waiver of $5.0M under POL-2026-04 Section 14.2")
    assert res.passed

def test_every_failure_emits_flag(sample_verifier):
    res = sample_verifier.evaluate("We granted a waiver for the project.")
    assert not res.passed
    assert len(res.flags) >= 2

def test_waiver_without_section_ref(sample_verifier):
    res = sample_verifier.evaluate("We approved a waiver under POL-2026-04.")
    assert not res.passed
    assert any("waiver-statutory-ref" in f.rule_id for f in res.flags)

def test_good_draft_passes(sample_verifier):
    res = sample_verifier.evaluate("Pursuant to POL-2026-04 Section 14.2, the waiver of $5.0M was approved by Risk Committee under Risk Policy Framework.")
    assert res.passed

def test_money_normalization(sample_verifier):
    res = sample_verifier.evaluate("POL-2026-04 Section 14.2 waiver for a $5.0 million cap approved by Risk Committee.")
    assert any(r == "cap-approval-authority" for r in res.rules_applied)

def test_warn_does_not_block(sample_verifier):
    res = sample_verifier.evaluate("POL-2026-04 Section 14.2 waiver of $5.0M approved by Risk Committee.")
    assert res.passed
    assert any(f.severity == "warn" for f in res.flags)

def test_rules_from_anchor_and_logged(kernel):
    v = RuleVerifier(kernel)
    v.install_rules([{"id": "r1", "require": ["MUST"], "severity": "block"}], source="test")
    res = v.evaluate("candidate text")
    assert not res.passed
    assert len(kernel.events("verifier_gate")) > 0

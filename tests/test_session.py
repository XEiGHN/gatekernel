def test_boot_budget(kernel):
    from gatekernel import Session
    kernel.set_anchor("k", "cat", "x" * 500, source="s", tier=1)
    s = Session(kernel)
    ctx = s.boot(budget_chars=100)
    assert "omitted for budget" in ctx

def test_step_retry_then_release(kernel, sample_verifier):
    from gatekernel import Session, dummy_generate
    s = Session(kernel, sample_verifier)
    s.boot()
    out = s.step(dummy_generate, "Requesting waiver under policy.")
    assert out["released"] is True
    assert out["attempts"] == 2

def test_step_halts_after_retries(kernel):
    from gatekernel import Session, RuleVerifier
    v = RuleVerifier(kernel, rules=[{"id": "r", "require": ["IMPOSSIBLE"], "severity": "block"}])
    s = Session(kernel, v)
    s.boot()
    out = s.step(lambda c, p: "never pass", "test", max_retries=1)
    assert out["released"] is False
    assert out["attempts"] == 2

def test_step_feeds_flags_back(kernel, sample_verifier):
    from gatekernel import Session
    received = []
    def custom_gen(ctx, prompt):
        received.append(prompt)
        return "POL-2026-04 Section 14.2 waiver $5.0M Risk Committee Risk Policy Framework"
    s = Session(kernel, sample_verifier)
    s.boot()
    s.step(custom_gen, "waiver request")
    assert len(received) == 1

def test_quiesce(kernel):
    from gatekernel import Session
    kernel.set_anchor("t1", "cat", "v", source="s", tier=1)
    s = Session(kernel)
    s.boot()
    res = s.quiesce()
    assert res["tier1_cleared"] == 1
    assert len(kernel.events("checkpoint")) == 1

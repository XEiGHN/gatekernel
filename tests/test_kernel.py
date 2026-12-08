import pytest
from gatekernel import EnvironmentalKernel

def test_requires_db_path(monkeypatch):
    monkeypatch.delenv("GATEKERNEL_DB", raising=False)
    with pytest.raises(ValueError, match="No database path"):
        EnvironmentalKernel()

def test_env_db_path(tmp_path, monkeypatch):
    db = tmp_path / "env.db"
    monkeypatch.setenv("GATEKERNEL_DB", str(db))
    k = EnvironmentalKernel()
    assert k.db_path == str(db)

def test_wal_and_utc(kernel):
    kernel.log_event("test", {"a": 1})
    evs = kernel.events("test")
    assert len(evs) == 1
    assert "T" in evs[0]["ts"]

def test_append_only_triggers(kernel):
    kernel.log_event("t", {"x": 1})
    with kernel._conn() as conn:
        with pytest.raises(Exception, match="append-only"):
            conn.execute("DELETE FROM event_stream WHERE seq=1")
        with pytest.raises(Exception, match="append-only"):
            conn.execute("UPDATE event_stream SET source='bad' WHERE seq=1")

def test_hash_chain_and_tamper(kernel):
    kernel.log_event("t1", {"v": 1})
    kernel.log_event("t2", {"v": 2})
    ok, probs = kernel.verify_chain()
    assert ok and not probs
    with kernel._conn() as conn:
        conn.execute("DROP TRIGGER event_stream_no_update")
        conn.execute("UPDATE event_stream SET payload='{\"v\":99}' WHERE seq=1")
    ok, probs = kernel.verify_chain()
    assert not ok and len(probs) > 0

def test_anchor_requires_source_and_valid_tier(kernel):
    with pytest.raises(ValueError, match="provenance"):
        kernel.set_anchor("k", "cat", "v", source="")
    with pytest.raises(ValueError, match="tier"):
        kernel.set_anchor("k", "cat", "v", source="src", tier=99)

def test_anchor_history(kernel):
    kernel.set_anchor("a1", "cat", "v1", source="s1", tier=2)
    kernel.set_anchor("a1", "cat", "v2", source="s2", tier=2)
    hist = kernel.anchor_history("a1")
    assert len(hist) == 2
    assert hist[0]["new"] == "v1"
    assert hist[1]["old"] == "v1" and hist[1]["new"] == "v2"

def test_snapshot_filters(kernel):
    kernel.set_anchor("k1", "c1", "val1", source="s", tier=1)
    kernel.set_anchor("k2", "c2", "val2", source="s", tier=3)
    snap = kernel.export_context_snapshot(tiers=[1])
    assert "k1" in snap and "k2" not in snap

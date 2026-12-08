"""demo.py — Offline walkthrough of gatekernel. No network, no API keys.

Run from the repository root after `pip install -e .`:
    python3 demo.py
    python3 demo.py --db my_audit.db   # keep the audit database afterwards
"""
import argparse
import os
import sqlite3
import tempfile

from gatekernel import EnvironmentalKernel, RuleVerifier, Session, dummy_generate, load_rules_file

HERE = os.path.dirname(os.path.abspath(__file__))
RULES = os.path.join(HERE, "rules", "example_rules.json")


def show(title: str) -> None:
    print(f"\n=== {title} ===")


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline gatekernel demo.")
    parser.add_argument("--db", help="SQLite audit DB path (default: a temporary file that is deleted afterwards).")
    args = parser.parse_args()

    tmpdir = None
    db_path = args.db
    if not db_path:
        tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(tmpdir.name, "demo.db")

    kernel = EnvironmentalKernel(db_path)
    verifier = RuleVerifier(kernel, rules=load_rules_file(RULES))

    show("1. Provenance-tracked anchors")
    kernel.set_anchor("active_policy", "policy", "POL-2026-04", source="demo", tier=3)
    kernel.set_anchor("current_task", "task", "Answer waiver questions", source="demo", tier=1)
    print(kernel.export_context_snapshot())

    show("2. Gate a single candidate text")
    bad = "We granted a waiver for the project."
    res = verifier.evaluate(bad)
    print(f"Candidate: {bad}")
    print(f"Passed: {res.passed}")
    print(res.feedback())

    show("3. Session: blocked first draft, grounded retry, release")
    session = Session(kernel, verifier)
    session.boot(budget_chars=2000)
    out = session.step(dummy_generate, "Requesting waiver under policy.")
    print(f"Released: {out['released']} after {out['attempts']} attempt(s), mode now '{out['mode']}'")
    print(f"Output: {out['output']}")
    warnings = [f for f in out["gate"]["flags"] if f["severity"] == "warn"]
    for w in warnings:
        print(f"Warning (non-blocking): {w['rule_id']}: {w['message']}")

    show("4. Session: output that can never pass is halted, not released")
    out = session.step(lambda ctx, prompt: "A waiver was granted.", "Any update?", max_retries=1)
    print(f"Released: {out['released']} after {out['attempts']} attempt(s); output withheld: {out['output'] is None}")

    show("5. Quiesce: checkpoint and clear Tier 1 working memory")
    q = session.quiesce()
    print(f"Tier 1 anchors cleared: {q['tier1_cleared']}, checkpoint event #{q['event_seq']}")

    show("6. Tamper evidence")
    ok, problems = kernel.verify_chain()
    print(f"Audit chain valid: {ok} ({len(kernel.events())} events)")
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("UPDATE event_stream SET payload='{}' WHERE seq=1")
    except sqlite3.DatabaseError as e:
        print(f"Direct UPDATE refused by the database: {e}")
    finally:
        conn.close()

    if tmpdir:
        tmpdir.cleanup()
    else:
        print(f"\nAudit database kept at {db_path}. Check it with: gatekernel verify-chain {db_path}")


if __name__ == "__main__":
    main()

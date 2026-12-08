import json
import sys

from gatekernel import EnvironmentalKernel
from gatekernel.__main__ import main


def run_cli(monkeypatch, capsys, *args):
    monkeypatch.setattr(sys, "argv", ["gatekernel", *args])
    code = main()
    return code, json.loads(capsys.readouterr().out)


def test_verify_chain_missing_db_fails_without_creating_it(tmp_path, monkeypatch, capsys):
    db = tmp_path / "missing.db"
    code, out = run_cli(monkeypatch, capsys, "verify-chain", str(db))
    assert code == 1
    assert out["ok"] is False
    assert "not found" in out["problems"][0]
    assert not db.exists()


def test_verify_chain_existing_db_passes(tmp_path, monkeypatch, capsys):
    db = tmp_path / "audit.db"
    EnvironmentalKernel(str(db))
    code, out = run_cli(monkeypatch, capsys, "verify-chain", str(db))
    assert code == 0
    assert out["ok"] is True

"""Stdlib CLI for gatekernel: verify SQLite hash chains or check text against JSON rules."""
import argparse
import json
import os
import sys
from .kernel import EnvironmentalKernel
from .verifier import RuleVerifier, load_rules_file


def main() -> int:
    parser = argparse.ArgumentParser(prog="gatekernel", description="Local-first deterministic LLM gate & audit kernel.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_verify = sub.add_parser("verify-chain", help="Audit the SHA-256 hash chain in a gatekernel SQLite DB.")
    p_verify.add_argument("db_path", help="Path to the SQLite database file.")

    p_check = sub.add_parser("check", help="Evaluate a candidate text string against a JSON rules file.")
    p_check.add_argument("--rules", required=True, help="Path to JSON rules file.")
    p_check.add_argument("text", help="Candidate text to evaluate.")

    args = parser.parse_args()

    if args.cmd == "verify-chain":
        # Refuse a missing path instead of letting sqlite create an empty DB that "verifies".
        if not os.path.isfile(args.db_path):
            print(json.dumps({"ok": False, "problems": [f"database file not found: {args.db_path}"]}, indent=2))
            return 1
        kernel = EnvironmentalKernel(args.db_path)
        ok, problems = kernel.verify_chain()
        print(json.dumps({"ok": ok, "problems": problems}, indent=2))
        return 0 if ok else 1

    if args.cmd == "check":
        verifier = RuleVerifier(rules=load_rules_file(args.rules))
        result = verifier.evaluate(args.text, log=False)
        print(json.dumps(result.to_dict(), indent=2))
        return 0 if result.passed else 1

    return 2


if __name__ == "__main__":
    sys.exit(main())

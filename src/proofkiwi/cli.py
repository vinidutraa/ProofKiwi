import argparse
import json
import sys
from pathlib import Path

import z3

from .checker import check
from .contracts import parse_contract

EXIT = {"VERIFIED": 0, "REFUTED": 1, "INVALID": 2, "INCONSISTENT": 2, "UNKNOWN": 3}


def render(report):
    print(f"{report['contract']}  {report['status']}")
    if "reason" in report:
        print(" ", report["reason"])
    for name, result in report["results"].items():
        print(f"  {result['status']:10} {name}")
        if "counterexample" in result:
            print("    counterexample", json.dumps(result["counterexample"], sort_keys=True))
        if "reason" in result:
            print("   ", result["reason"])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="proofkiwi")
    cmd = parser.add_subparsers(required=True).add_parser(
        "check", help="verify a JSON contract"
    )
    cmd.add_argument("path", type=Path)
    cmd.add_argument("--json", action="store_true", help="emit a JSON report")
    cmd.add_argument("--timeout-ms", type=int, default=5000, help="per Z3 query (default 5000)")
    args = parser.parse_args(argv)
    try:
        if not 1 <= args.timeout_ms <= 2147483647:
            raise ValueError("timeout must be between 1 and 2147483647 ms")
        report = check(parse_contract(args.path.read_text(encoding="utf-8")), args.timeout_ms)
    except (OSError, ValueError, RecursionError, z3.Z3Exception) as exc:
        report = {
            "contract": str(args.path),
            "status": "INVALID",
            "results": {},
            "reason": str(exc),
        }
    if args.json:
        print(json.dumps(report, sort_keys=True))
    elif report["status"] == "INVALID":
        print(report["reason"], file=sys.stderr)
    else:
        render(report)
    return EXIT[report["status"]]

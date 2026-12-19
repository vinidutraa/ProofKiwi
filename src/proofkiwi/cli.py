"""Command line interface. Keep solver logic and file formats in the library."""

from __future__ import annotations

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path

import z3

from .analysis import explain, impact, verify_project
from .checker import check
from .contracts import parse_contract
from .evidence import history
from .project import load_project

EXIT = {"VERIFIED": 0, "REFUTED": 1, "INVALID": 2, "INCONSISTENT": 2, "UNKNOWN": 3}


def render(report: dict) -> None:
    if "history" in report:
        print(report["goal"], "(oldest first)")
        for entry in report["history"]:
            print(" ", entry["fingerprint"][:12], entry["status"])
        return
    if "node" in report:
        print(report["node"], json.dumps(report["source"], sort_keys=True))
        for path in report["paths"]:
            print("  " + " -> ".join(path))
        return
    print(f"{report['contract']}  {report['status']}")
    if "reason" in report:
        print(" ", report["reason"])
    for name, result in report["results"].items():
        flags = [result[k] for k in ("previous_evidence", "evidence") if k in result]
        print(f"  {result['status']:12} {name}", *flags)
        if "counterexample" in result:
            print("    counterexample", json.dumps(result["counterexample"], sort_keys=True))
        if "reason" in result:
            print("   ", result["reason"])
    for name in report.get("removed", []):
        print("  REMOVED", name)
    for name, source in report.get("sources", {}).items():
        print("  " + " <- ".join(report["paths"][name]), json.dumps(source, sort_keys=True))
    if "support" in report:
        print("  support", json.dumps(report["support"], sort_keys=True))


def arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="proofkiwi")
    parser.add_argument("--version", action="version", version=version("proofkiwi"))
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in [
        ("history", "show recent local verdicts for a goal"),
        ("check", "verify a single JSON contract"),
        ("verify", "verify all project goals and write local evidence"),
        ("impact", "show downstream paths from a premise or goal"),
        ("explain", "verify one goal and minimize its premise set"),
    ]:
        cmd = commands.add_parser(name, help=help_text)
        cmd.add_argument("path", type=Path)
        if name in {"impact", "explain", "history"}:
            cmd.add_argument("node", help="module.identifier")
        if name == "verify":
            cmd.add_argument(
                "--incremental",
                action="store_true",
                help="reuse verified results from a trusted local lock",
            )
        if name not in {"impact", "history"}:
            cmd.add_argument(
                "--timeout-ms", type=int, default=5000, help="per query (default 5000)"
            )
        cmd.add_argument("--json", action="store_true", help="emit a JSON report")
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> dict:
    if args.command == "history":
        return history(args.path, args.node)
    if args.command == "impact":
        return impact(load_project(args.path), args.node)
    if not 1 <= args.timeout_ms <= 2147483647:
        raise ValueError("timeout must be between 1 and 2147483647 ms")
    if args.command == "check":
        return check(parse_contract(args.path.read_text(encoding="utf-8")), args.timeout_ms)
    if args.command == "explain":
        return explain(load_project(args.path), args.node, args.timeout_ms)
    return verify_project(args.path, args.timeout_ms, args.incremental)


def main(argv: list[str] | None = None) -> int:
    args = arguments(argv)
    try:
        report = run(args)
    except (OSError, ValueError, RecursionError, z3.Z3Exception) as exc:
        report = {
            "contract": str(args.path),
            "status": "INVALID",
            "results": {},
            "reason": str(exc),
        }
    if args.json:
        print(json.dumps(report, sort_keys=True))
    elif report.get("status") == "INVALID":
        print(report["reason"], file=sys.stderr)
    else:
        render(report)
    return EXIT[report["status"]] if "status" in report else 0

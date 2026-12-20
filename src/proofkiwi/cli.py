"""Command line interface. Keep solver logic and file formats in the library."""

from __future__ import annotations

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path

import z3

from . import python_review
from .analysis import explain, impact, verify_project
from .audit import audit, freeze
from .checker import check
from .comparison import compare
from .contracts import parse_contract
from .evidence import history
from .project import load_project
from .python_check import prove
from .repair import Parameter, repair
from .reporting import markdown, review
from .revisions import revision

EXIT = {
    "NO_CHANGES": 0,
    "UNSUPPORTED": 4,
    "BLOCKED": 1,
    "APPROVED": 0,
    "OPTIMAL": 0,
    "FEASIBLE": 3,
    "INFEASIBLE": 1,
    "VERIFIED": 0,
    "REFUTED": 1,
    "REVIEW": 1,
    "INVALID": 2,
    "INCONSISTENT": 2,
    "UNKNOWN": 3,
}


def render(report: dict) -> None:
    if "blocked" in report:
        print(report["status"], report["base"], "->", report["head"])
        if report["policy_changed"]:
            print("  Protected policy changed")
        for goal in report["blocked"]:
            item = report["results"][goal]
            print(" ", goal, item["status"], item.get("reason", ""))
            for key in ("domain", "claim"):
                if key in item:
                    print("   ", key, item[key]["kind"])
            if item.get("binding_changed"):
                print("    configuration source changed")
        return
    if "initial" in report:
        print(report["goal"], report["status"], report["reason"])
        for name, status in report["initial"].items():
            print(" ", name, status)
            if name in report["counterexamples"]:
                print(
                    "    counterexample",
                    json.dumps(report["counterexamples"][name], sort_keys=True),
                )
        for name, param in report.get("parameters", {}).items():
            print(
                " ",
                name,
                param["previous"],
                "->",
                param["suggested"],
                param["unit"],
                f"({param['file']} / {param['key']})",
            )
        if "cost" in report:
            print("  total cost", report["cost"])
        return
    if "revisions" in report:
        print("Comparing", *report["revisions"], report["status"])
        for goal, change in report["results"].items():
            print(" ", goal, change["status"], change.get("reason", ""))
            for key in ("domain", "claim", "counterexamples", "excluded_by_premises"):
                if key in change:
                    print("   ", key, json.dumps(change[key], sort_keys=True))
        return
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
        if "source" in report and "line" in report:
            print(f"  at {report['source']}:{report['line']}")
    for name, result in report["results"].items():
        flags = [result[k] for k in ("previous_evidence", "evidence") if k in result]
        print(f"  {result['status']:12} {name}", *flags)
        if "counterexample" in result:
            print("    counterexample", json.dumps(result["counterexample"], sort_keys=True))
        if "trace" in result:
            trace = result["trace"]
            print(f"    return {report['source']}:{trace['return_line']}")
            for branch in trace["branches"]:
                print(f"    condition {report['source']}:{branch['line']} -> {branch['taken']}")
        if "reason" in result:
            print("   ", result["reason"])
    for name in report.get("removed", []):
        print("  REMOVED", name)
    for name, source in report.get("sources", {}).items():
        print("  " + " <- ".join(report["paths"][name]), json.dumps(source, sort_keys=True))
    if "support" in report:
        print("  support", json.dumps(report["support"], sort_keys=True))


def review_arguments(pr):
    pr.add_argument("--base", required=True)
    pr.add_argument("--head", default="HEAD")
    pr.add_argument("--mode", choices=("enforce", "advisory"), default="enforce")
    pr.add_argument("--timeout-ms", type=int, default=5000)
    pr.add_argument("--show", action="append", default=[], help="allow a public witness symbol")
    pr.add_argument("--summary", type=Path, help="append Markdown to a job summary")
    pr.add_argument("--json", action="store_true")


def arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="proofkiwi")
    parser.add_argument("--version", action="version", version=version("proofkiwi"))
    commands = parser.add_subparsers(dest="command", required=True)
    proof = commands.add_parser("prove", help="check a pure Python function against a contract")
    proof.add_argument("source", type=Path)
    proof.add_argument("path", type=Path, help="JSON contract including result")
    proof.add_argument("--function", required=True)
    proof.add_argument("--timeout-ms", type=int, default=5000)
    proof.add_argument("--json", action="store_true")
    server = commands.add_parser("mcp", help="serve read-only Git queries over stdio")
    server.add_argument("--root", type=Path, required=True)
    pr = commands.add_parser("review", help="generate a public Git review summary")
    review_arguments(pr)
    pr.add_argument("--project", default="project.json")
    pypr = commands.add_parser("review-python", help="verify changed Python definitions in Git")
    review_arguments(pypr)
    pypr.add_argument("--manifest", default=".proofkiwi/functions.json")
    capture = commands.add_parser("freeze", help="emit a verified Git baseline as JSON")
    capture.add_argument("--base", default="HEAD")
    capture.add_argument("--project", default="project.json")
    capture.add_argument("--timeout-ms", type=int, default=5000)
    capture.set_defaults(json=True)
    gate = commands.add_parser(
        "audit", help="check committed changes against an independent baseline"
    )
    source = gate.add_mutually_exclusive_group(required=True)
    source.add_argument("--base")
    source.add_argument("--frozen", type=Path)
    gate.add_argument("--head", default="HEAD")
    gate.add_argument("--project")
    gate.add_argument("--approval", type=Path)
    gate.add_argument("--timeout-ms", type=int, default=5000)
    gate.add_argument("--json", action="store_true")
    fix = commands.add_parser("repair", help="suggest a bounded configuration repair")
    fix.add_argument("path", type=Path)
    fix.add_argument("goal")
    fix.add_argument("--allow", action="append", required=True, metavar="NAME=MIN:MAX[:WEIGHT]")
    fix.add_argument(
        "--protect", type=Path, help="also preserve goals from a trusted baseline project"
    )
    fix.add_argument("--max-rounds", type=int, default=64)
    fix.add_argument("--timeout-ms", type=int, default=5000)
    fix.add_argument("--json", action="store_true")
    diff = commands.add_parser("diff", help="compare Git commits or project directories")
    diff.add_argument("base")
    diff.add_argument("candidate")
    diff.add_argument("--project", default="project.json", help="relative manifest path")
    diff.add_argument("--rename", action="append", default=[], metavar="OLD=NEW")
    diff.add_argument("--timeout-ms", type=int, default=5000)
    diff.add_argument("--json", action="store_true")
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
    if args.command == "prove":
        return prove(
            args.source.read_text(encoding="utf8"),
            str(args.source),
            args.function,
            args.path.read_text(encoding="utf8"),
            args.timeout_ms,
        )
    if not 1 <= args.timeout_ms <= 2147483647:
        raise ValueError("timeout must be between 1 and 2147483647 ms")
    if args.command == "freeze":
        return freeze(args.base, args.project, args.timeout_ms)
    if args.command == "audit":
        return audit(
            base=args.base,
            head=args.head,
            project=args.project,
            frozen=args.frozen,
            approval_file=args.approval,
            timeout_ms=args.timeout_ms,
        )
    if args.command == "repair":
        return repair(
            load_project(args.path),
            args.goal,
            [Parameter.parse(v) for v in args.allow],
            args.timeout_ms,
            args.max_rounds,
            protect=load_project(args.protect) if args.protect else None,
        )
    if args.command == "diff":
        renames = {}
        for item in args.rename:
            old, _, new = item.partition("=")
            if not old or not new or old in renames:
                raise ValueError("expected a unique OLD=NEW mapping")
            renames[old] = new
        base, before = revision(args.base, args.project)
        candidate, after = revision(args.candidate, args.project)
        report = compare(before, after, renames, args.timeout_ms)
        return dict(report, revisions=[base, candidate])
    if args.command == "check":
        return check(parse_contract(args.path.read_text(encoding="utf-8")), args.timeout_ms)
    if args.command == "explain":
        return explain(load_project(args.path), args.node, args.timeout_ms)
    return verify_project(args.path, args.timeout_ms, args.incremental)


def main(argv: list[str] | None = None) -> int:
    args = arguments(argv)
    if args.command == "mcp":
        try:
            from .mcp_server import serve
        except ImportError:
            print("Install proofkiwi[mcp] on Python 3.10+ to start the server", file=sys.stderr)
            return 2
        return serve(args.root)
    if args.command in ("review", "review-python"):
        if args.command == "review-python":
            report = python_review.review(
                args.base, args.head, args.manifest, args.mode, args.timeout_ms, args.show
            )
            summary = python_review.markdown(report)
        else:
            report = review(
                args.base, args.head, args.project, args.mode, args.timeout_ms, args.show
            )
            summary = markdown(report)
        print(
            json.dumps(report, sort_keys=True) if args.json else summary,
            end="\n" if args.json else "",
        )
        if args.summary:
            try:
                with args.summary.open("a", encoding="utf8") as stream:
                    stream.write(summary)
            except OSError:
                print("Cannot write review summary", file=sys.stderr)
                return 2
        if args.mode == "advisory" and report["status"] in ("BLOCKED", "UNKNOWN"):
            return 0
        return EXIT[report["status"]]
    try:
        report = run(args)
    except (OSError, ValueError, RecursionError, z3.Z3Exception) as exc:
        report = {
            "contract": str(getattr(args, "path", args.command)),
            "status": "INVALID",
            "results": {},
            "reason": str(exc),
        }
    if args.command == "prove":
        report.setdefault("schema", "proofkiwi-python/1")
        report.setdefault("source", str(args.source))
        report.setdefault("function", args.function)
    if args.json:
        print(json.dumps(report, sort_keys=True))
    elif report.get("status") == "INVALID" and "reason" in report:
        print(report["reason"], file=sys.stderr)
    else:
        render(report)
    return EXIT[report["status"]] if "status" in report else 0

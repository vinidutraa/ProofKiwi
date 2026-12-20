"""Read-only agent bridge. ProofKiwi owns every solver query and audit decision."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import PurePosixPath
from subprocess import run

import z3

from proofkiwi.analysis import impact
from proofkiwi.policy import PROTECTED, manifest_path
from proofkiwi.revisions import git, resolve, revision

SCHEMA = "proofkiwi-agent/1"


def pinned(ref: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", ref) or resolve(ref) != ref:
        raise ValueError("Expected an immutable commit ID")
    return ref


def discover(base: str) -> dict:
    """Inspect only small, regular JSON blobs in the selected Git tree."""
    paths = []
    skipped = 0
    tree = git("ls-tree", "-rlz", base)
    for entry in tree.split("\0"):
        metadata, _, path = entry.partition("\t")
        if not path.endswith(".json"):
            continue
        mode, _, oid, size = metadata.split()
        if mode not in ("100644", "100755") or int(size) > 4 * 1024**2:
            skipped += 1
            continue
        try:
            value = json.loads(git("cat-file", "blob", oid))
        except (ValueError, RecursionError):
            skipped += 1
            continue
        if isinstance(value, dict) and value.get("schema") == "proofkiwi/1":
            paths.append(path)
    return {
        "status": "FOUND" if paths else "NO_CONTRACT",
        "projects": paths,
        "skipped": skipped,
    }


def plan(base: str, path: str, node: str) -> dict:
    _, project = revision("git:" + base, path)
    source = json.loads(git("cat-file", "blob", f"{base}:{path}"))
    affected = impact(project, node)
    goals = sorted(project.goals & ({node} | {p[-1] for p in affected["paths"]}))
    premises = {leaf for goal in goals for leaf in project.obligation(goal).assumptions}
    return {
        "status": "PLANNED" if goals else "NO_COVERAGE",
        "impact": affected,
        "goals": {key: source["goals"][key] for key in goals},
        "premises": {key: source["premises"][key] for key in sorted(premises)},
    }


def stale(head: str, path: str, project) -> bool:
    root = PurePosixPath(path).parent
    sources = {str(root / project.origins[k]["file"]) for k in project.values}
    scope = [":(literal)" + p for p in (path, *PROTECTED, *sorted(sources))]
    return resolve("HEAD") != head or bool(
        git(
            "--no-optional-locks",
            "status",
            "--porcelain",
            "--untracked-files=normal",
            "--",
            *scope,
        )
    )


def after(base: str, head: str, path: str) -> dict:
    _, project = revision("git:" + head, path)
    if stale(head, path, project):
        return {"status": "STALE", "head": head}
    result = run(
        [
            sys.executable,
            "-I",
            "-m",
            "proofkiwi",
            "audit",
            "--base",
            base,
            "--head",
            head,
            "--project",
            path,
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    report = json.loads(result.stdout)
    if not isinstance(report, dict) or not isinstance(report.get("status"), str):
        raise ValueError("Missing verdict")
    status = report["status"]
    expected = {"VERIFIED": 0, "BLOCKED": 1, "UNKNOWN": 3}
    if (
        status not in expected
        or result.returncode != expected[status]
        or not isinstance(report.get("results"), dict)
        or not report["results"]
        or not isinstance(report.get("blocked"), list)
        or type(report.get("policy_changed")) is not bool
        or (status == "VERIFIED" and (report["blocked"] or report["policy_changed"]))
        or report.get("schema") != "proofkiwi-audit/1"
        or (report.get("base"), report.get("head"), report.get("project")) != (base, head, path)
    ):
        raise ValueError("Invalid or inconsistent audit result")
    if stale(head, path, project):
        return {"status": "STALE", "head": head}
    return {"status": status, "head": head, "audit": report}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("discover", "plan", "after"):
        sub = commands.add_parser(name)
        sub.add_argument("--base", required=True)
        if name != "discover":
            sub.add_argument("--project", required=True)
        if name == "plan":
            sub.add_argument("--node", required=True)
        if name == "after":
            sub.add_argument("--head", required=True)
    args = parser.parse_args()
    data = {"schema": SCHEMA, "phase": args.command}
    try:
        if git("rev-parse", "--show-prefix").strip():
            raise ValueError("Run from the Git root")
        base = data["base"] = pinned(args.base)
        if args.command == "discover":
            data.update(discover(base))
        else:
            path = data["project"] = manifest_path(args.project)
            if args.command == "plan":
                data.update(plan(base, path, args.node))
            else:
                data.update(after(base, pinned(args.head), path))
    except subprocess.TimeoutExpired:
        data["status"] = "UNKNOWN"
    except (OSError, ValueError, RecursionError, z3.Z3Exception):
        data["status"] = "INVALID"
    print(json.dumps(data, sort_keys=True))
    return {"FOUND": 0, "PLANNED": 0, "VERIFIED": 0, "BLOCKED": 1, "UNKNOWN": 3}.get(
        data["status"], 2
    )


if __name__ == "__main__":
    sys.exit(main())

"""One bounded, read-only query per worker. No MCP dependencies in the engine."""

from __future__ import annotations

import json
import re
import resource
import sys
from pathlib import PurePosixPath

import z3

from .analysis import impact, verify_model
from .checker import check
from .comparison import compare
from .contracts import parse_contract
from .policy import manifest_path
from .python_check import prove
from .repair import Parameter, repair
from .revisions import git, git_reader, resolve, revision

MAX_RESULT = 48 * 1024
SCHEMA = "proofkiwi-mcp/1"


def commit(value: str, tip: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", value) or resolve(value) != value:
        raise ValueError("Invalid revision")
    if value != tip:
        git("merge-base", "--is-ancestor", value, tip)
    return value


def query(tool: str, args: dict, tip: str) -> dict:
    sha = commit(args.get("revision", tip), tip)
    path = manifest_path(args["path"])
    timeout = args.get("timeout_ms", 3000)
    if tool == "prove":
        read = git_reader(sha)
        source = PurePosixPath(args["source"])
        report = prove(
            read(source, suffix=".py"),
            str(source),
            args["function"],
            read(PurePosixPath(path)),
            timeout,
        )
        if report["status"] == "INVALID":
            raise ValueError("Invalid proof input")
        report.pop("reason", None)
        return report
    if tool == "check":
        return check(parse_contract(git_reader(sha)(PurePosixPath(path))), timeout)
    _, project = revision("git:" + sha, path)
    if tool == "verify":
        return verify_model(project, timeout)
    if tool == "impact":
        return impact(project, args["node"])
    if tool == "diff":
        base = commit(args["base"], tip)
        _, original = revision("git:" + base, path)
        return dict(compare(original, project, {}, timeout), revisions=[base, sha])
    if tool == "repair":
        protect = None
        if "protect" in args:
            _, protect = revision("git:" + sha, manifest_path(args["protect"]))
        bounds = [Parameter.parse(item) for item in args["allow"]]
        return repair(project, args["goal"], bounds, timeout, protect=protect)
    raise ValueError("Unknown query")


def main():
    resource.setrlimit(resource.RLIMIT_CPU, (10, 12))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    tool, args, tip = json.load(sys.stdin)
    try:
        report = query(tool, args, tip)
        payload = json.dumps(
            {
                "schema": SCHEMA,
                "revision": args.get("revision", tip),
                "tool": tool,
                "report": report,
            },
            separators=(",", ":"),
        )
    except (KeyError, ValueError, OSError, OverflowError, RecursionError, z3.Z3Exception):
        return 2
    if len(payload) > MAX_RESULT:
        return 3
    sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""SpecVeto audits committed inputs without using mutable lock evidence."""

from __future__ import annotations

from pathlib import Path

from .checker import check
from .comparison import compare
from .policy import approval, baseline, manifest_path, policy_tree, receipt
from .project import Project
from .revisions import resolve, revision


def verdicts(project: Project, timeout_ms: int) -> dict[str, str]:
    return {
        name: check(project.obligation(name), timeout_ms)["status"]
        for name in sorted(project.goals)
    }


def freeze(ref: str, manifest: str, timeout_ms: int) -> dict:
    scope = manifest_path(manifest)
    sha, project = revision("git:" + ref, scope)
    for name, status in verdicts(project, timeout_ms).items():
        if status != "VERIFIED":
            raise ValueError(f"cannot freeze {name}: {status}")
    return receipt(sha, scope, project.goals)


def binding_sources(project: Project, goal: str) -> dict:
    return {
        name: project.origins[name]
        for name in project.graph.paths(goal)
        if name in project.values
    }


def audit(
    *,
    base: str | None = None,
    head: str = "HEAD",
    project: str | None = None,
    frozen: Path | None = None,
    approval_file: Path | None = None,
    timeout_ms: int = 5000,
) -> dict:
    base_sha, scope, record = baseline(base, frozen, project)
    head_sha = resolve(head)
    _, before = revision("git:" + base_sha, scope)
    if record is not None and record != receipt(base_sha, scope, before.goals):
        raise ValueError("invalid baseline record")
    _, after = revision("git:" + head_sha, scope)
    difference = compare(before, after, {}, timeout_ms)
    results = difference["results"]
    original = verdicts(before, timeout_ms)
    current = verdicts(after, timeout_ms)
    for goal, item in results.items():
        item["baseline_check"] = original.get(goal)
        item["candidate_check"] = current.get(goal)
        if (
            goal in original
            and goal in current
            and binding_sources(before, goal) != binding_sources(after, goal)
        ):
            item["binding_changed"] = True
            if item["status"] == "VERIFIED":
                item["status"] = "REVIEW"
    blocked = {
        g
        for g, r in results.items()
        if r["status"] != "VERIFIED"
        or r["candidate_check"] not in ("VERIFIED", None)
        or r["baseline_check"] not in ("VERIFIED", None)
    }
    policy_changed = policy_tree(base_sha) != policy_tree(head_sha)
    report = {
        "schema": "proofkiwi-audit/1",
        "base": base_sha,
        "head": head_sha,
        "project": scope,
        "policy_changed": policy_changed,
        "blocked": sorted(blocked),
        "results": results,
    }
    statuses = set(original.values()) | set(current.values()) | {difference["status"]}
    if "UNKNOWN" in statuses:
        status = "UNKNOWN"
    elif "INCONSISTENT" in statuses or "REFUTED" in original.values():
        status = "INVALID"
    elif policy_changed or "REFUTED" in current.values():
        status = "BLOCKED"
    elif blocked and approval_file:
        report["approval"] = approval(approval_file, base_sha, head_sha, scope, blocked)
        status = "APPROVED"
    else:
        status = "BLOCKED" if blocked else "VERIFIED"
    return dict(report, status=status)

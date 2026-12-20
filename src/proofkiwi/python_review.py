"""Review changed lexical definitions against contracts fixed by a trusted Git base."""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from functools import cache
from importlib.metadata import version
from pathlib import PurePosixPath

import z3

from .contracts import identifier, unique_fields
from .policy import manifest_path, policy_tree, repository_path
from .project import fields
from .python_check import parse_source, prove
from .reporting import public_values, validate_options
from .revisions import git, git_reader, resolve
from .symbolic import select

MAX_TARGETS = 50
INPUT_ERRORS = (ValueError, OSError, SyntaxError, RecursionError, OverflowError, z3.Z3Exception)


@dataclass(frozen=True)
class Target:
    source: str
    function: str
    contract: str


def registry(raw: str) -> list[Target]:
    data = json.loads(raw, object_pairs_hook=unique_fields)
    fields(data, {"schema", "functions"}, "registry")
    entries = data["functions"]
    if data["schema"] != "proofkiwi-functions/1" or not isinstance(entries, list):
        raise ValueError("invalid function registry")
    if not 1 <= len(entries) <= MAX_TARGETS:
        raise ValueError("invalid target count")
    targets = []
    seen = set()
    for entry in entries:
        fields(entry, {"source", "function", "contract"}, "target")
        if any(not isinstance(v, str) or len(v) > 256 for v in entry.values()):
            raise ValueError("invalid target field")
        name = entry["function"]
        if name.count(".") > 1:
            raise ValueError("expected function or Class.method")
        for part in name.split("."):
            identifier(part)
        source = repository_path(entry["source"], ".py")
        contract = repository_path(entry["contract"], ".json")
        key = source, name
        if key in seen:
            raise ValueError("duplicate target")
        seen.add(key)
        targets.append(Target(source, name, contract))
    return targets


def snapshot(commit: str):
    # Each distinct file counts once toward the shared Git input budget.
    read = git_reader(commit)

    @cache
    def load(path: str):
        source = path.endswith(".py")
        text = read(PurePosixPath(path), suffix=".py" if source else ".json")
        return parse_source(text, path) if source else text

    return load


def policy_files(commit: str, paths: set[str]) -> str:
    """Check blob identities and file modes, even for contracts outside .proofkiwi."""
    return git("ls-tree", "-z", commit, "--", *[":(literal)" + p for p in sorted(paths)])


def check_target(target: Target, before, after, timeout_ms: int, show: list[str]) -> dict:
    path, name = target.source, target.function
    source = before(path)
    original = select(source, name)
    contract = before(target.contract)
    baseline = prove(source, path, name, contract, timeout_ms)
    item = {"source": path, "function": name, "baseline": baseline["status"]}
    if baseline["status"] != "VERIFIED":
        return dict(item, status="BASELINE_FAILED")
    try:
        candidate = after(path)
        current = select(candidate, name)
    except INPUT_ERRORS:
        # Includes removed definitions, symlinks, duplicate names and invalid syntax.
        return dict(item, status="UNAVAILABLE")
    unchanged = ast.dump(original) == ast.dump(current)
    helpers = baseline.get("helpers", [])
    if unchanged and (not helpers or ast.dump(source) == ast.dump(candidate)):
        return dict(item, status="UNCHANGED")
    # A keyword-based contract alone cannot detect reordered positional arguments.
    signature_changed = ast.dump(original.args) != ast.dump(current.args) or (
        (ast.dump(original.returns) if original.returns else None)
        != (ast.dump(current.returns) if current.returns else None)
    )
    result = prove(candidate, path, name, contract, timeout_ms)
    if unchanged:
        # Recheck bindings even when helper bodies look identical. A new
        # module-level assignment can invalidate lexical call resolution.
        if result["status"] == "VERIFIED" and all(
            ast.dump(select(source, h)) == ast.dump(select(candidate, h)) for h in helpers
        ):
            return dict(item, status="UNCHANGED")
        item["dependency_changed"] = True
    item.update(
        status=result["status"], line=current.lineno, signature_changed=signature_changed
    )
    for finding in result["results"].values():
        if "counterexample" in finding:
            item["line"] = finding["trace"]["return_line"]
            item["witness"] = public_values(finding["counterexample"], show)
            break
    return item


def verdict(findings: list[dict], policy_changed: bool) -> str:
    if any(item["baseline"] not in ("VERIFIED", "UNKNOWN") for item in findings):
        return "INVALID"
    if any(item["baseline"] == "UNKNOWN" or item["status"] == "UNKNOWN" for item in findings):
        return "UNKNOWN"
    if policy_changed or any(
        item["status"] not in ("UNCHANGED", "VERIFIED") or item.get("signature_changed")
        for item in findings
    ):
        return "BLOCKED"
    return (
        "VERIFIED" if any(item["status"] == "VERIFIED" for item in findings) else "NO_CHANGES"
    )


def review(
    base: str, head: str, manifest: str, mode: str, timeout_ms: int, show: list[str]
) -> dict:
    report = {
        "schema": "proofkiwi-python-review/1",
        "version": version("proofkiwi"),
        "solver": z3.get_version_string(),
        "status": "INVALID",
        "mode": mode,
        "findings": [],
    }
    try:
        validate_options(timeout_ms, show, manifest)
        scope = manifest_path(manifest)
        base, head = resolve(base), resolve(head)
        report.update(manifest=scope, base=base, head=head)
        report["reproduce"] = (
            f"proofkiwi review-python --base {base} --head {head} --manifest {scope} "
            f"--mode {mode} --timeout-ms {timeout_ms}"
            + "".join(f" --show {key}" for key in show)
        )
        before, after = snapshot(base), snapshot(head)
        targets = registry(before(scope))
        files = {scope, *(target.contract for target in targets)}
        changed = policy_tree(base) != policy_tree(head) or policy_files(
            base, files
        ) != policy_files(head, files)
        findings = [check_target(target, before, after, timeout_ms, show) for target in targets]
        return dict(
            report, policy_changed=changed, findings=findings, status=verdict(findings, changed)
        )
    except INPUT_ERRORS:
        # Do not forward parser errors, source text or Git diagnostics to CI.
        return report


def markdown(report: dict) -> str:
    lines = [
        f"## ProofKiwi · Python · {report['status']}",
        "",
        f"Mode **{report['mode']}** · ProofKiwi {report['version']} · Z3 {report['solver']}",
        "",
        "Scope covers registered definitions only.",
    ]
    if report["status"] == "INVALID":
        lines.append("Check the commits, registry and baseline proofs locally.")
    if report.get("policy_changed"):
        lines.append("**Protected workflow, registry or contract changed.**")
    if report["findings"]:
        lines.extend(["", "| Target | Base | Candidate | Witness |", "|---|---|---|---|"])
        for item in report["findings"]:
            path = item["source"] + (f":{item['line']}" if "line" in item else "")
            outcome = item["status"]
            if item.get("dependency_changed"):
                outcome += ", helper changed"
            if item.get("signature_changed"):
                outcome += ", signature changed"
            witness = "—"
            if "witness" in item:
                witness = (
                    json.dumps(item["witness"], sort_keys=True) if item["witness"] else "hidden"
                )
            lines.append(
                f"| `{path}` · `{item['function']}` | {item['baseline']} | {outcome} | `{witness}` |"
            )
    if "reproduce" in report:
        lines.extend(["", "### Reproduce locally", "", "```sh", report["reproduce"], "```"])
    return "\n".join(lines) + "\n"

"""Trusted Git references and explicit, scoped review decisions."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from .contracts import unique_fields
from .project import fields
from .revisions import git, resolve

PROTECTED = (".proofkiwi", ".github/workflows")
POLICY = "specveto/1"


def repository_path(value: str, suffix: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_./-]+", value):
        raise ValueError("expected a repository-relative manifest path")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or ".." in path.parts
        or path.suffix != suffix
        or str(path).startswith("-")
    ):
        raise ValueError(f"expected a repository-relative {suffix} file")
    return str(path)


def manifest_path(value: str) -> str:
    path = repository_path(value, ".json")
    if git("rev-parse", "--show-prefix").strip():
        raise ValueError("run SpecVeto at the repository root")
    return str(path)


def trusted_file(path: Path) -> dict:
    """Authority comes from storage controlled by the reviewer, never a PR path."""
    root = Path(git("rev-parse", "--show-toplevel").strip()).resolve()
    if path.is_symlink() or path.resolve().is_relative_to(root):
        raise ValueError("review records must be kept outside the working tree")
    return json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique_fields)


def policy_tree(commit: str) -> str:
    return git("ls-tree", "-z", commit, "--", *PROTECTED)


def receipt(commit: str, project: str, goals: set[str]) -> dict:
    return {
        "schema": POLICY,
        "base": commit,
        "project": project,
        "goals": sorted(goals),
        "protected": list(PROTECTED),
    }


def baseline(
    base: str | None, frozen: Path | None, project: str | None
) -> tuple[str, str, dict | None]:
    if frozen is None:
        if not base:
            raise ValueError("expected --base or --frozen")
        return resolve(base), manifest_path(project or "project.json"), None
    record = trusted_file(frozen)
    fields(record, {"schema", "base", "project", "goals", "protected"}, "frozen baseline")
    if not isinstance(record["base"], str) or project and project != record["project"]:
        raise ValueError("baseline scope mismatch")
    return resolve(record["base"]), manifest_path(record["project"]), record


def approval(path: Path, base: str, head: str, project: str, blocked: set[str]) -> dict:
    record = trusted_file(path)
    required = {"schema", "base", "head", "project", "goals", "reviewer", "reason", "expires"}
    fields(record, required, "approval")
    for key in required - {"goals"}:
        if not isinstance(record[key], str) or not record[key].strip():
            raise ValueError(f"missing approval {key}")
    if (
        record["schema"],
        record["base"],
        record["head"],
        record["project"],
        record["goals"],
    ) != (POLICY, base, head, project, sorted(blocked)):
        raise ValueError("approval does not match the exact revisions and goals")
    stamp = record["expires"]
    expires = datetime.fromisoformat(stamp[:-1] + "+00:00" if stamp.endswith("Z") else stamp)
    if expires.tzinfo is None or expires <= datetime.now(timezone.utc):
        raise ValueError("approval expired or missing timezone")
    return record

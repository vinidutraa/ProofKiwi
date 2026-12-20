"""Read project inputs from disk or an immutable Git tree, without checking it out."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path, PurePosixPath

from .contracts import unique_fields
from .project import Project, compile_project, load_project


def git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", "--no-replace-objects", *args],
            check=True,
            capture_output=True,
            timeout=30,
            encoding="utf-8",
        ).stdout
    except subprocess.CalledProcessError as exc:
        raise ValueError(exc.stderr.strip() or "Git input unavailable") from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Git read timed out") from exc


def resolve(ref: str) -> str:
    if not ref or "\x00" in ref:
        raise ValueError("expected a Git revision")
    return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip()


def revision(source: str, manifest: str) -> tuple[str, Project]:
    """An existing directory selects local mode. Prefix ambiguous refs with git:."""
    relative = PurePosixPath(manifest)
    if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".json":
        raise ValueError("expected a relative project JSON path")
    if not source.startswith("git:") and Path(source).is_dir():
        root = Path(source).resolve()
        path = (root / manifest).resolve()
        if not path.is_relative_to(root):
            raise ValueError("manifest outside project directory")
        return str(path), load_project(path)

    ref = source.removeprefix("git:")
    commit = resolve(ref)

    read = git_reader(commit)
    data = json.loads(read(relative), object_pairs_hook=unique_fields)
    return commit, compile_project(
        data, relative.name, lambda name: read(relative.parent / name)
    )


def git_reader(commit: str):
    """Share a single byte budget across all input files for one model."""
    budget = 4 * 1024 * 1024

    def read(path: PurePosixPath, *, suffix: str = ".json") -> str:
        if path.is_absolute() or ".." in path.parts or path.suffix != suffix:
            raise ValueError(f"invalid Git input path: {path}")
        entry = git("ls-tree", "-z", commit, "--", ":(literal)" + str(path))
        if not entry.startswith(("100644 blob ", "100755 blob ")):
            raise ValueError(f"expected a regular file at {commit}:{path}")
        nonlocal budget
        oid = entry.partition("\t")[0].split()[-1]
        budget -= int(git("cat-file", "-s", oid))
        if budget < 0:
            raise ValueError("Git project exceeds 4 MiB input budget")
        return git("cat-file", "blob", oid)

    return read

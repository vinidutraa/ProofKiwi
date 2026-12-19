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
    commit = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip()

    def read(path: PurePosixPath) -> str:
        if path.is_absolute() or ".." in path.parts or path.suffix != ".json":
            raise ValueError(f"invalid Git input path: {path}")
        entry = git("ls-tree", "-z", commit, "--", ":(literal)" + str(path))
        if not entry.startswith(("100644 blob ", "100755 blob ")):
            raise ValueError(f"expected a regular file at {commit}:{path}")
        return git("cat-file", "blob", entry.partition("\t")[0].split()[-1])

    data = json.loads(read(relative), object_pairs_hook=unique_fields)
    return commit, compile_project(
        data, relative.name, lambda name: read(relative.parent / name)
    )

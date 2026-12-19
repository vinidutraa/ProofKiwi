"""Versioned local evidence. A lock is a cache, never an approval record."""

from __future__ import annotations

import hashlib
import json
from importlib.metadata import version
from pathlib import Path
from tempfile import NamedTemporaryFile

import z3
from z3.z3util import get_vars

from .contracts import unique_fields
from .project import Project

FORMAT = 1


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def snapshot(project: Project) -> dict:
    engine = {"proofkiwi": version("proofkiwi"), "z3": z3.get_full_version()}
    records = {}
    for name in project.graph.order:
        formula = project.formulas[name]
        record = {
            "source": project.origins[name],
            "formula": formula.sexpr(),
            "symbols": {str(v): str(v.sort()) for v in get_vars(formula)},
            "requires": {
                dep: records[dep]["fingerprint"] for dep in project.graph.dependencies[name]
            },
        }
        record["fingerprint"] = digest([engine, name, record])
        records[name] = record
    return {"format": FORMAT, "engine": engine, "project": project.name, "nodes": records}


def read_lock(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique_fields)
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            return {}
        if data.pop("checksum", None) != digest(data):
            return {}
        records = data.get("nodes")
        if not isinstance(records, dict) or any(
            not isinstance(v, dict) for v in records.values()
        ):
            return {}
        for node in records.values():
            history = node.get("history", [])
            if not isinstance(history, list) or any(
                not isinstance(entry, dict)
                or set(entry) != {"fingerprint", "status"}
                or not all(isinstance(value, str) for value in entry.values())
                for entry in history
            ):
                return {}
        return records
    except (ValueError, RecursionError):
        return {}


def save_lock(path: Path, data: dict) -> None:
    """Replace a complete snapshot atomically, including on interrupted writes."""
    if path.is_symlink():
        raise ValueError("refusing to replace a symlink with a lock")
    payload = dict(data, checksum=digest(data))
    out = NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf8")
    temporary = Path(out.name)
    try:
        with out:
            json.dump(payload, out, sort_keys=True, indent=2)
            out.write("\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def record_verdict(node: dict, old: dict, status: str) -> None:
    """Retain the last 20 distinct input/verdict pairs without storing witnesses."""
    prior = old.get("history", [])
    entry = {"fingerprint": node["fingerprint"], "status": status}
    if not prior or entry != prior[-1]:
        prior = [*prior, entry]
    node.update(status=status, history=prior[-20:])


def history(path: Path, goal: str) -> dict:
    nodes = read_lock(path.with_suffix(".proofkiwi.lock"))
    if not nodes.get(goal, {}).get("history"):
        raise ValueError(f"no saved evidence for {goal}")
    return {"goal": goal, "history": nodes[goal]["history"]}

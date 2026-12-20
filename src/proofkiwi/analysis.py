"""Run project checks, inspect impact and explain sufficient premise sets."""

from __future__ import annotations

from pathlib import Path

import z3

from .checker import check
from .contracts import Contract
from .evidence import read_lock, record_verdict, save_lock, snapshot
from .project import Project, load_project


def impact(project: Project, node: str) -> dict:
    paths = project.graph.paths(node, reverse=True)
    return {
        "node": node,
        "source": project.origins[node],
        "paths": [path for path in paths.values() if len(path) > 1],
    }


def minimal_support(contract: Contract, timeout_ms: int) -> dict:
    """Reduce a sufficient core by deletion. Called only after successful verification."""
    solver = z3.Solver()
    solver.set(timeout=timeout_ms)
    solver.add(z3.Not(next(iter(contract.guarantees.values()))))
    switches = {}
    for name, formula in contract.assumptions.items():
        # Qualified premise names contain a dot, excluded from user variable names.
        switches[name] = z3.Bool(name)
        solver.add(z3.Implies(switches[name], formula))
    if solver.check(*switches.values()) != z3.unsat:
        return {"status": "UNKNOWN", "reason": solver.reason_unknown()}
    core = {str(symbol) for symbol in solver.unsat_core()}
    for name in sorted(core):
        trial = core - {name}
        outcome = solver.check(*(switches[n] for n in sorted(trial)))
        if outcome == z3.unsat:
            core = trial
        elif outcome == z3.unknown:
            return {"status": "UNKNOWN", "reason": solver.reason_unknown()}
    return {"status": "MINIMAL", "premises": sorted(core)}


def explain(project: Project, goal: str, timeout_ms: int) -> dict:
    if project.origins.get(goal, {}).get("kind") != "goal":
        raise ValueError(f"expected a goal: {goal}")
    obligation = project.obligation(goal)
    report = check(obligation, timeout_ms)
    report["paths"] = project.graph.paths(goal)
    report["sources"] = {key: project.origins[key] for key in report["paths"]}
    if report["status"] == "VERIFIED":
        report["support"] = minimal_support(obligation, timeout_ms)
    return report


def verify_project(path: Path, timeout_ms: int, incremental: bool = False) -> dict:
    project = load_project(path)
    state = snapshot(project)
    lock = path.with_suffix(".proofkiwi.lock")
    if lock == path:
        raise ValueError("project and lock paths must differ")
    previous = read_lock(lock)
    report = verify_model(
        project, timeout_ms, previous=previous, state=state, incremental=incremental
    )
    save_lock(lock, state)
    return report


def verify_model(
    project: Project, timeout_ms: int, *, previous=None, state=None, incremental=False
) -> dict:
    """Verify a parsed model, with no filesystem access or implicit cache reuse."""
    previous = previous or {}
    state = snapshot(project) if state is None else state
    nodes = state["nodes"]
    results = {}
    for name in project.graph.order:
        if project.origins[name]["kind"] != "goal":
            continue
        old = previous.get(name)
        changed = old is not None and old.get("fingerprint") != nodes[name]["fingerprint"]
        if incremental and old and not changed and old.get("status") == "VERIFIED":
            result = {"status": "VERIFIED", "evidence": "REUSED"}
        else:
            report = check(project.obligation(name), timeout_ms)
            result = report["results"].get(name, {"status": report["status"]})
            if "reason" in report:
                result["reason"] = report["reason"]
            result["evidence"] = "RECHECKED" if old else "NEW"
            if changed:
                result["previous_evidence"] = "STALE"
        results[name] = result
        record_verdict(nodes[name], old or {}, result["status"])
    statuses = {item["status"] for item in results.values()}
    status = next(
        s for s in ("INCONSISTENT", "UNKNOWN", "REFUTED", "VERIFIED") if s in statuses
    )
    return {
        "contract": project.name,
        "status": status,
        "results": results,
        "removed": sorted(previous.keys() - nodes.keys()),
    }

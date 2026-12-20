"""Compare input coverage and guarantees separately from concrete parameter changes."""

from __future__ import annotations

from dataclasses import dataclass

import z3
from z3.z3util import get_vars

from .checker import witness
from .project import Project


class Inconclusive(Exception):
    """A solver query could not establish either outcome."""


def example(condition: z3.BoolRef, timeout_ms: int) -> dict | None:
    solver = z3.Solver()
    solver.set(timeout=timeout_ms)
    solver.add(condition)
    outcome = solver.check()
    if outcome == z3.unknown:
        raise Inconclusive(solver.reason_unknown())
    if outcome == z3.unsat:
        return None
    return witness(solver.model(), {str(v): v for v in get_vars(condition)})


@dataclass(frozen=True)
class Specification:
    domain: z3.BoolRef
    claim: z3.BoolRef
    config: z3.BoolRef
    coverage: z3.BoolRef
    units: dict[str, str]
    sources: dict

    @classmethod
    def for_goal(cls, project: Project, goal: str, rename: dict[str, str]) -> Specification:
        obligation = project.obligation(goal)
        substitutions = [
            (project.variables[old], z3.Const(new, project.variables[old].sort()))
            for old, new in rename.items()
        ]

        def aligned(expr):
            return z3.substitute(expr, *substitutions) if substitutions else expr

        domain, config, units, sources = [], [], {}, {}
        bindings = {}
        for key, formula in obligation.assumptions.items():
            source = project.origins[key]
            sources[key] = source
            if source["kind"] == "extracted":
                symbol = source["variable"]
                parameter = rename.get(symbol, symbol)
                if parameter in units:
                    raise ValueError(f"ambiguous configuration for {parameter}")
                units[parameter] = source["unit"]
                bindings[parameter] = aligned(project.variables[symbol])
                config.append(aligned(formula))
            else:
                domain.append(aligned(formula))
        # Project fixed parameters out of the domain before comparing input coverage.
        coverage = z3.And(*domain)
        if bindings:
            coverage = z3.Exists(list(bindings.values()), z3.And(coverage, *config))
        return cls(
            z3.And(*domain),
            aligned(project.formulas[goal]),
            z3.And(*config),
            coverage,
            units,
            sources,
        )


def relation(first: z3.BoolRef, second: z3.BoolRef, timeout_ms: int) -> dict:
    """Classify sets by looking for witnesses in both set differences."""
    old_only = example(z3.And(first, z3.Not(second)), timeout_ms)
    new_only = example(z3.And(second, z3.Not(first)), timeout_ms)
    kind = {
        (False, False): "EQUIVALENT",
        (True, False): "SUBSET",
        (False, True): "SUPERSET",
        (True, True): "INCOMPARABLE",
    }[old_only is not None, new_only is not None]
    return {"kind": kind, "old_only": old_only, "new_only": new_only}


def compare_goal(old: Specification, new: Specification, timeout_ms: int) -> dict:
    if old.units != new.units:
        return {"status": "REVIEW", "reason": "configuration symbols or units changed"}
    shared = z3.And(old.domain, new.domain)
    if example(old.coverage, timeout_ms) is None or example(new.coverage, timeout_ms) is None:
        return {"status": "INCONSISTENT", "reason": "empty input domain"}
    domain = relation(old.coverage, new.coverage, timeout_ms)
    domain["kind"] = {"SUBSET": "NARROWED", "SUPERSET": "EXPANDED"}.get(
        domain["kind"], domain["kind"]
    )
    if (
        example(z3.And(old.coverage, new.coverage), timeout_ms) is None
        or example(shared, timeout_ms) is None
    ):
        return {"status": "REVIEW", "domain": domain, "reason": "empty shared domain"}
    # Keep configuration symbolic for comparing promises. Otherwise two successful
    # checks could hide a weakened promise. Bind values only for concrete replay.
    claims = relation(z3.And(shared, old.claim), z3.And(shared, new.claim), timeout_ms)
    claims["kind"] = {"SUBSET": "STRENGTHENED", "SUPERSET": "WEAKENED"}.get(
        claims["kind"], claims["kind"]
    )
    # Projecting away configuration can hide a new premise such as ttl > 720.
    # Check the unbound domain too, before accepting an apparently equal promise.
    excluded = example(z3.And(old.domain, z3.Not(new.domain)), timeout_ms)
    results = {}
    for key, spec, config in [
        ("baseline", old, old.config),
        ("candidate", new, new.config),
        ("replay", old, new.config),
    ]:
        context = z3.And(spec.domain, config)
        if example(context, timeout_ms) is None:
            return {"status": "INCONSISTENT", "reason": f"empty {key} context"}
        results[key] = example(z3.And(context, z3.Not(spec.claim)), timeout_ms)
    lost = domain["old_only"] is not None or claims["new_only"] is not None
    if (
        lost
        or excluded is not None
        or results["candidate"] is not None
        or results["replay"] is not None
    ):
        status = "REFUTED"
    elif results["baseline"] is not None:
        status = "REVIEW"
    else:
        status = "VERIFIED"
    return {
        "status": status,
        "domain": domain,
        "claim": claims,
        "counterexamples": results,
        "excluded_by_premises": excluded,
    }


def compare(old: Project, new: Project, rename: dict[str, str], timeout_ms: int) -> dict:
    if rename.keys() - old.variables.keys() or set(rename.values()) - new.variables.keys():
        raise ValueError("unknown symbol in rename")
    symbols = {rename.get(k, k): v.sort() for k, v in old.variables.items()}
    if len(symbols) != len(old.variables):
        raise ValueError("rename must be one-to-one")
    missing = symbols.keys() - new.variables.keys()
    retyped = {
        k
        for k in symbols.keys() & new.variables.keys()
        if symbols[k] != new.variables[k].sort()
    }

    def incompatible_symbols(goal):
        # A type change conflicts with the shared schema. A deleted name
        # matters only to claims or transitive premises that mention it.
        if not missing:
            return sorted(retyped)
        used = {rename.get(k, k) for k in old.obligation(goal).variables}
        return sorted(retyped | (missing & used))

    results = {}
    for goal in sorted(old.goals | new.goals):
        if goal not in new.goals:
            result = {"status": "REMOVED"}
        elif goal not in old.goals:
            result = {"status": "ADDED"}
        elif incompatible := incompatible_symbols(goal):
            result = {
                "status": "REVIEW",
                "reason": f"missing or retyped symbols: {incompatible}",
            }
        else:
            before = Specification.for_goal(old, goal, rename)
            after = Specification.for_goal(new, goal, {})
            try:
                result = compare_goal(before, after, timeout_ms)
            except Inconclusive as exc:
                result = {"status": "UNKNOWN", "reason": str(exc)}
            result["sources"] = {"base": before.sources, "candidate": after.sources}
        results[goal] = result
    statuses = {r["status"] for r in results.values()}
    if "REMOVED" in statuses:
        statuses.add("REFUTED")
    if "ADDED" in statuses:
        statuses.add("REVIEW")
    status = next(
        s for s in ("INCONSISTENT", "UNKNOWN", "REFUTED", "REVIEW", "VERIFIED") if s in statuses
    )
    return {"status": status, "results": results}

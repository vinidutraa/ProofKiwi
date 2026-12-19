"""Bounded, read-only synthesis of integer configuration fixes."""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

import z3
from z3.z3util import get_vars

from .checker import check
from .comparison import Inconclusive
from .contracts import Contract, identifier
from .project import Project


@dataclass(frozen=True)
class Parameter:
    variable: str
    minimum: int
    maximum: int
    weight: int = 1

    def __post_init__(self) -> None:
        identifier(self.variable)
        if self.minimum > self.maximum or self.weight < 1:
            raise ValueError("expected ordered inclusive bounds and a positive weight")

    @classmethod
    def parse(cls, text: str) -> Parameter:
        name, _, limits = text.partition("=")
        parts = limits.split(":")
        if len(parts) not in (2, 3):
            raise ValueError("expected NAME=MIN:MAX[:WEIGHT]")
        return cls(name, *map(int, parts))


@dataclass(frozen=True)
class Binding:
    parameter: Parameter
    symbol: z3.ArithRef
    original: int
    source: dict

    def bounds(self) -> z3.BoolRef:
        return z3.And(
            self.symbol >= self.parameter.minimum, self.symbol <= self.parameter.maximum
        )

    def cost(self) -> z3.ArithRef:
        return self.parameter.weight * z3.Abs(self.symbol - self.original)


def bindings_for(project: Project, goal: str, allowed: list[Parameter]) -> dict[str, Binding]:
    if goal not in project.goals:
        raise ValueError(f"unknown goal: {goal}")
    if not allowed or len({p.variable for p in allowed}) != len(allowed):
        raise ValueError("specify each editable parameter exactly once")
    sources = {n: s for n, s in project.origins.items() if s["kind"] == "extracted"}
    reachable = project.graph.paths(goal)
    bindings = {}
    for option in allowed:
        var = option.variable
        matches = [name for name, src in sources.items() if src["variable"] == var]
        if len(matches) != 1 or matches[0] not in reachable:
            raise ValueError(f"{var}: expected a unique configuration premise of {goal}")
        name = matches[0]
        src = sources[name]
        aliases = [
            s
            for s in sources.values()
            if (Path(s["file"]), s["key"]) == (Path(src["file"]), src["key"])
        ]
        if len(aliases) != 1:
            raise ValueError(f"{var}: configuration key has multiple bindings")
        symbol = project.variables[var]
        if not z3.is_int(symbol):
            raise ValueError(f"{var}: only integer configuration is editable")
        bindings[name] = Binding(option, symbol, project.values[name], src)
    return bindings


@dataclass(frozen=True)
class Obligation:
    """A fixed input domain and a goal with explicitly editable bindings."""

    contract: Contract
    editable: dict[str, Binding]
    prefix: str = ""

    @property
    def label(self) -> str:
        return self.prefix + self.contract.name

    def condition(self) -> z3.BoolRef:
        # The input domain cannot depend on a repair decision. Therefore checking
        # its consistency once is sufficient and narrowing coverage is impossible.
        fixed = [
            expr for key, expr in self.contract.assumptions.items() if key not in self.editable
        ]
        domain = z3.And(*fixed)
        names = {b.parameter.variable for b in self.editable.values()}
        if any(str(v) in names for v in get_vars(domain)):
            raise ValueError(
                f"{self.contract.name}: editable configuration occurs in a protected premise"
            )
        inputs = [var for name, var in self.contract.variables.items() if name not in names]
        claim = self.contract.guarantees[self.contract.name]
        rule = z3.Implies(domain, claim)
        return z3.ForAll(inputs, rule) if inputs else rule

    def replay(self, values: dict[str, int], timeout_ms: int) -> dict:
        assumptions = dict(self.contract.assumptions)
        for key, binding in self.editable.items():
            assumptions[key] = binding.symbol == values[key]
        candidate = Contract(
            self.contract.name, self.contract.variables, assumptions, self.contract.guarantees
        )
        return check(candidate, timeout_ms)


def obligations_for(project: Project, bindings: dict[str, Binding]) -> list[Obligation]:
    obligations = []
    for name in sorted(project.goals):
        contract = project.obligation(name)
        active = {key: b for key, b in bindings.items() if key in contract.assumptions}
        for key, b in bindings.items():
            if b.parameter.variable in contract.variables and key not in active:
                raise ValueError(f"{name}: missing explicit dependency on {key}")
        if active:
            obligations.append(Obligation(contract, active))
    return obligations


def protected_obligations(
    project: Project, baseline: Project, bindings: dict[str, Binding], goal: str
) -> list[Obligation]:
    """Replay the old requirements with today's fixed configuration values."""
    old_sources = {k: baseline.origins[k] for k in baseline.values}
    new_sources = {k: project.origins[k] for k in project.values}
    if old_sources != new_sources or any(
        type(v) is not type(project.values[k]) for k, v in baseline.values.items()
    ):
        raise ValueError("protected configuration bindings must match the current project")
    if (
        goal not in baseline.goals
        or not bindings.keys() <= baseline.obligation(goal).assumptions.keys()
    ):
        raise ValueError("protected goal must reference every editable parameter")
    formulas = {**baseline.formulas, **{k: project.formulas[k] for k in baseline.values}}
    replay = replace(baseline, formulas=formulas, values=project.values)
    return [replace(item, prefix="baseline/") for item in obligations_for(replay, bindings)]


def solve(
    constraints: list, bindings: dict[str, Binding], timeout_ms: int
) -> dict[str, int] | None:
    solver = z3.Solver()
    solver.set(timeout=timeout_ms)
    solver.add(*constraints)
    outcome = solver.check()
    if outcome == z3.unknown:
        raise Inconclusive(solver.reason_unknown())
    if outcome == z3.unsat:
        return None
    model = solver.model()
    return {k: model.eval(b.symbol).as_long() for k, b in bindings.items()}


def validate(obligations: list[Obligation], values: dict[str, int], timeout_ms: int) -> None:
    """Independently search for counterexamples with every chosen value pinned."""
    for obligation in obligations:
        result = obligation.replay(values, timeout_ms)
        if result["status"] != "VERIFIED":
            raise Inconclusive(f"independent check of {obligation.label}: {result['status']}")


def suggestion(bindings: dict[str, Binding], values: dict[str, int]) -> dict:
    changes = {}
    cost = 0
    for key, binding in bindings.items():
        option = binding.parameter
        delta = abs(values[key] - binding.original) * option.weight
        changes[option.variable] = {
            **binding.source,
            "previous": binding.original,
            "suggested": values[key],
            "weight": option.weight,
            "cost": delta,
            "range": [option.minimum, option.maximum],
        }
        cost += delta
    return {"cost": cost, "parameters": changes}


def repair(
    project: Project,
    goal: str,
    allowed: list[Parameter],
    timeout_ms: int = 5000,
    max_rounds: int = 64,
    *,
    protect: Project | None = None,
) -> dict:
    """Minimize weighted absolute change under all affected universal obligations."""
    if timeout_ms < 1:
        raise ValueError("timeout must be positive")
    if max_rounds < 1:
        raise ValueError("max-rounds must be positive")
    bindings = bindings_for(project, goal, allowed)
    obligations = obligations_for(project, bindings)
    if protect is not None:
        obligations.extend(protected_obligations(project, protect, bindings, goal))
    rules = [b.bounds() for b in bindings.values()] + [o.condition() for o in obligations]
    cost = z3.Sum(*[b.cost() for b in bindings.values()])
    report = {"goal": goal, "initial": {}, "counterexamples": {}, "rounds": 0}
    for obligation in obligations:
        result = check(obligation.contract, timeout_ms)
        status = result["status"]
        report["initial"][obligation.label] = status
        if status == "REFUTED":
            report["counterexamples"][obligation.label] = result["results"][
                obligation.contract.name
            ]["counterexample"]
        if status in {"UNKNOWN", "INCONSISTENT"}:
            return dict(
                report,
                status=status,
                reason=f"cannot establish domain for {obligation.label}",
            )

    # Binary search on cost, never on a parameter's value. Feasibility need
    # not be monotonic in any particular parameter.
    lower = 0
    best = None
    try:
        for turn in range(1, max_rounds + 1):
            report["rounds"] = turn
            ceiling = None if best is None else (lower + best["cost"] - 1) // 2
            query = rules if ceiling is None else [*rules, cost <= ceiling]
            values = solve(query, bindings, timeout_ms)
            if values is None:
                if best is None:
                    return dict(
                        report,
                        status="INFEASIBLE",
                        reason="no assignment in the requested bounds",
                    )
                lower = ceiling + 1
            else:
                for key, binding in bindings.items():
                    if (
                        not binding.parameter.minimum
                        <= values[key]
                        <= binding.parameter.maximum
                    ):
                        raise Inconclusive("candidate outside authorized bounds")
                candidate = suggestion(bindings, values)
                if ceiling is not None and candidate["cost"] > ceiling:
                    raise Inconclusive("candidate exceeds cost ceiling")
                validate(obligations, values, timeout_ms)
                best = candidate
            if lower == best["cost"]:
                # A separate strict bound is the final optimality certificate.
                cheaper = solve([*rules, cost < best["cost"]], bindings, timeout_ms)
                if cheaper is not None:
                    raise Inconclusive("strict cost check found a cheaper candidate")
                return dict(
                    report,
                    **best,
                    status="OPTIMAL",
                    reason="strictly cheaper assignment is UNSAT",
                )
        reason = "round budget exhausted"
    except Inconclusive as exc:
        reason = str(exc)
    if best is None:
        return dict(report, status="UNKNOWN", reason=reason)
    return dict(report, **best, status="FEASIBLE", reason=reason)

"""Check satisfiability first, then search for independent counterexamples."""

import z3

from .contracts import Contract


def witness(model, variables):
    values = {}
    for name, symbol in variables.items():
        value = model.eval(symbol, model_completion=True)
        values[name] = z3.is_true(value) if z3.is_bool(value) else value.as_long()
    return values


def check(contract: Contract, timeout_ms: int = 5000) -> dict:
    solver = z3.Solver()
    solver.set(timeout=timeout_ms)
    solver.add(*contract.assumptions.values())
    report = {"contract": contract.name, "results": {}}
    baseline = solver.check()
    if baseline == z3.unsat:
        return dict(report, status="INCONSISTENT", reason="assumptions cannot hold together")
    if baseline == z3.unknown:
        return dict(report, status="UNKNOWN", reason=solver.reason_unknown())

    for name, guarantee in contract.guarantees.items():
        solver.push()
        solver.add(z3.Not(guarantee))
        outcome = solver.check()
        if outcome == z3.sat:
            result = {
                "status": "REFUTED",
                "counterexample": witness(solver.model(), contract.variables),
            }
        elif outcome == z3.unsat:
            result = {"status": "VERIFIED"}
        else:
            result = {"status": "UNKNOWN", "reason": solver.reason_unknown()}
        report["results"][name] = result
        solver.pop()

    statuses = {item["status"] for item in report["results"].values()}
    report["status"] = next(s for s in ("UNKNOWN", "REFUTED", "VERIFIED") if s in statuses)
    return report

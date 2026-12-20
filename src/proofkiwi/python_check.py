"""Bind a function body to an ordinary ProofKiwi contract, without loading the module."""

from __future__ import annotations

import ast
import warnings
from dataclasses import replace

import z3
from z3.z3util import get_vars

from .checker import check
from .composition import Composition
from .contracts import parse_contract
from .symbolic import Unsupported, select, signature


def parse_source(source: str, filename: str) -> ast.Module:
    if len(source.encode("utf8")) > 1024**2:
        raise ValueError("Source exceeds 1 MiB")
    # Parser warnings can quote untrusted source in public CI logs.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        warnings.simplefilter("ignore", DeprecationWarning)
        return ast.parse(source, filename=filename)


def prove(
    source: str | ast.Module, filename: str, function: str, raw: str, timeout_ms: int = 5000
) -> dict:
    metadata = {"schema": "proofkiwi-python/1", "source": filename, "function": function}
    try:
        if not 1 <= timeout_ms <= 2147483647:
            raise ValueError("Invalid timeout")
        model = parse_contract(raw)
        tree = parse_source(source, filename) if isinstance(source, str) else source
        node = select(tree, function)
        metadata["definition_line"] = node.lineno
        inputs = signature(node, "." in function, model.variables)
        output = model.variables["result"]

        def uses_output(term):
            return any(symbol.eq(output) for symbol in get_vars(term))

        if any(uses_output(term) for term in model.assumptions.values()):
            raise ValueError("Preconditions cannot constrain result")
        if not all(uses_output(term) for term in model.guarantees.values()):
            raise ValueError("Each postcondition must reference result")
        composition = Composition(tree)
        branches = composition.expand(node, inputs, output)
        if composition.helpers:
            metadata["helpers"] = sorted(composition.helpers)
        relation = z3.Or(*[z3.And(p.state.condition, output == p.value) for p in branches])
        bound = replace(model, assumptions={**model.assumptions, "$return": relation})
        report = check(bound, timeout_ms)
        for item in report["results"].values():
            if "counterexample" in item:
                values = item["counterexample"]
                bindings = [
                    (var, z3.BoolVal(values[k]) if z3.is_bool(var) else z3.IntVal(values[k]))
                    for k, var in inputs.items()
                ]
                matched = [
                    p
                    for p in branches
                    if z3.is_true(z3.simplify(z3.substitute(p.state.condition, *bindings)))
                ]
                if len(matched) != 1:
                    raise ValueError("Ambiguous witness path")
                item["trace"] = matched[0].trace()
        return dict(report, **metadata, paths=len(branches))
    except Unsupported as exc:
        return dict(
            metadata,
            contract=function,
            status="UNSUPPORTED",
            results={},
            line=exc.line,
            reason=str(exc),
        )
    except (ValueError, SyntaxError, OverflowError, RecursionError, z3.Z3Exception) as exc:
        return dict(metadata, contract=function, status="INVALID", results={}, reason=str(exc))

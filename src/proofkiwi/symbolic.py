"""Translate straight-line Python and bounded branch trees into typed return paths."""

from __future__ import annotations

import ast
from dataclasses import dataclass

import z3

from .contracts import identifier, translate


class Unsupported(ValueError):
    def __init__(self, node: ast.AST, message: str):
        super().__init__(message)
        self.line = node.lineno


@dataclass(frozen=True)
class State:
    names: dict[str, z3.ExprRef]
    condition: z3.BoolRef
    branches: tuple[tuple[int, bool], ...] = ()
    comparisons: tuple[int, ...] = ()


@dataclass(frozen=True)
class Return:
    state: State
    value: z3.ExprRef
    line: int

    def trace(self) -> dict:
        return {
            "branches": [{"line": n, "taken": b} for n, b in self.state.branches],
            "comparisons": list(self.state.comparisons),
            "return_line": self.line,
        }


def select(tree: ast.Module, name: str) -> ast.FunctionDef:
    """Select a definition by lexical location. Never resolve attributes dynamically."""
    parts = name.split(".")
    if len(parts) > 2:
        raise ValueError("Expected function or Class.method")
    body = tree.body
    for part in parts:
        identifier(part)
        matches = [node for node in body if getattr(node, "name", None) == part]
        if len(matches) != 1:
            raise ValueError("Expected one matching definition")
        target = matches[0]
        if isinstance(target, ast.ClassDef):
            body = target.body
        elif len(parts) == 2 and body is tree.body:
            raise ValueError("Expected a class")
    if not isinstance(target, ast.FunctionDef):
        raise Unsupported(target, "Expected a synchronous function")
    return target


def signature(node, method, symbols):
    params = node.args
    if (
        params.vararg
        or params.kwarg
        or params.kwonlyargs
        or params.defaults
        or getattr(node, "type_params", ())
    ):
        raise Unsupported(node, "Only fixed positional parameters are supported")
    args = [*params.posonlyargs, *params.args]
    if any(
        isinstance(part, ast.Name) and part.id == "__debug__" for part in ast.walk(node)
    ) or any(a.arg == "__debug__" for a in args):
        raise Unsupported(node, "Interpreter constants are unsupported")
    if len({a.arg for a in args}) != len(args):
        raise ValueError("Duplicate argument")
    if method:
        names = [a.arg for a in args] + [
            n.id for n in ast.walk(node) if isinstance(n, ast.Name)
        ]
        if any(n.startswith("__") and not n.endswith("__") for n in names):
            raise Unsupported(node, "Class name mangling is unsupported")
        if len(node.decorator_list) != 1 or not isinstance(node.decorator_list[0], ast.Name):
            raise Unsupported(node, "Only static methods and class methods are supported")
        decorator = node.decorator_list[0].id
        if decorator == "classmethod" and args:
            args = args[1:]  # No binding for the receiver. Access is rejected by translate.
        elif decorator != "staticmethod":
            raise Unsupported(node, "Unsupported method decorator")
    elif node.decorator_list:
        raise Unsupported(node, "Decorated function")
    if "result" in {a.arg for a in args} or set(symbols) != {"result", *(a.arg for a in args)}:
        raise ValueError("Contract must declare the parameters and result exactly")
    for key, annotation in [(a.arg, a.annotation) for a in args] + [("result", node.returns)]:
        if annotation is None:
            continue
        if not isinstance(annotation, ast.Name) or annotation.id not in {"bool", "int"}:
            raise Unsupported(annotation, "Unsupported type annotation")
        if (annotation.id == "bool") != z3.is_bool(symbols[key]):
            raise ValueError(f"Annotation mismatch for {key}")
    return {a.arg: symbols[a.arg] for a in args}


def expression(node, state, call):
    try:
        return translate(node, state.names, call=call)
    except Unsupported:
        raise
    except ValueError as exc:
        raise Unsupported(node, str(exc)) from exc


def paths(
    node: ast.FunctionDef, inputs: dict, output: z3.ExprRef | None, *, call=None
) -> list[Return]:
    """Check even infeasible syntactic branches. Never silently prune unsupported code."""
    if sum(1 for _ in ast.walk(node)) > 1024:
        raise Unsupported(node, "Function exceeds 1024 AST nodes")
    returns = []
    forks = 0

    def block(statements, active):
        nonlocal forks
        for stmt in statements:
            if not active:
                raise Unsupported(stmt, "Unreachable statement")
            following = []
            for state in active:
                lines = state.comparisons
                if isinstance(stmt, ast.If):
                    expr = stmt.test
                elif isinstance(stmt, (ast.Return, ast.Assign)) and stmt.value is not None:
                    expr = stmt.value
                else:
                    raise Unsupported(stmt, f"Unsupported statement: {type(stmt).__name__}")
                lines += tuple(n.lineno for n in ast.walk(expr) if isinstance(n, ast.Compare))
                value = expression(expr, state, call)
                if isinstance(stmt, ast.If):
                    forks += 1
                    if forks >= 128:
                        raise Unsupported(stmt, "Function exceeds 128 paths")
                    if not z3.is_bool(value):
                        raise Unsupported(expr, "Expected a boolean condition")
                    for taken, branch in ((True, stmt.body), (False, stmt.orelse)):
                        condition = z3.And(state.condition, value if taken else z3.Not(value))
                        child = State(
                            state.names,
                            condition,
                            (*state.branches, (expr.lineno, taken)),
                            lines,
                        )
                        following.extend(block(branch, [child]))
                elif isinstance(stmt, ast.Assign):
                    if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
                        raise Unsupported(stmt, "Expected a local variable")
                    key = stmt.targets[0].id
                    if key == "result":
                        raise Unsupported(stmt, "result is reserved")
                    if key in state.names and state.names[key].sort() != value.sort():
                        raise Unsupported(stmt, "Assignment changed type")
                    following.append(
                        State(
                            {**state.names, key: value}, state.condition, state.branches, lines
                        )
                    )
                else:
                    expected = (
                        output
                        if output is not None
                        else (returns[0].value if returns else value)
                    )
                    if expected.sort() != value.sort():
                        raise Unsupported(stmt, "Return type mismatch")
                    returns.append(
                        Return(
                            State({}, state.condition, state.branches, lines),
                            value,
                            expr.lineno,
                        )
                    )
            active = following
        return active

    body = node.body[1:] if ast.get_docstring(node) is not None else node.body
    if block(body, [State(inputs, z3.BoolVal(True))]):
        raise Unsupported(node, "Every path needs an explicit return")
    return returns

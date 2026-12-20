"""Parse a small, typed expression language without executing user code."""

from __future__ import annotations

import ast
import json
import keyword
import operator
import re
from dataclasses import dataclass

import z3


@dataclass
class Contract:
    name: str
    variables: dict[str, z3.ExprRef]
    assumptions: dict[str, z3.BoolRef]
    guarantees: dict[str, z3.BoolRef]


def unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"duplicate field: {key}")
        fields[key] = value
    return fields


def identifier(name: str) -> None:
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", name) or keyword.iskeyword(name):
        raise ValueError(f"invalid identifier: {name!r}")


def require(value, predicate, expected):
    if not predicate(value):
        raise ValueError(f"expected {expected}")
    return value


def boolean(value):
    return require(value, z3.is_bool, "a boolean expression")


def integer(value):
    return require(value, z3.is_int, "an integer expression")


COMPARISONS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def signed_literal(node: ast.AST) -> int | None:
    sign = 1
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        sign = -1 if isinstance(node.op, ast.USub) else 1
        node = node.operand
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return sign * node.value
    return None


def arithmetic(node: ast.BinOp, left, right):
    if isinstance(node.op, ast.Add):
        return left + right
    if isinstance(node.op, ast.Sub):
        return left - right
    literal = signed_literal(node.right)
    if isinstance(node.op, ast.Mult):
        if literal is None and signed_literal(node.left) is None:
            raise ValueError("multiplication needs an integer literal")
        return left * right
    if isinstance(node.op, (ast.FloorDiv, ast.Mod)):
        if not literal:
            raise ValueError("expected a nonzero integer literal divisor")
        # Z3 uses Euclidean division. Normalize to a positive divisor for
        # Python floor division, then derive the remainder with Python's sign.
        quotient = left / right if literal > 0 else (-left) / (-right)
        return quotient if isinstance(node.op, ast.FloorDiv) else left - right * quotient
    raise ValueError(f"unsupported operator: {type(node.op).__name__}")


def translate(node: ast.AST, variables: dict[str, z3.ExprRef], *, call=None) -> z3.ExprRef:
    def child(item):
        return translate(item, variables, call=call)

    if isinstance(node, ast.Call) and call is not None:
        return call(node, child)

    if isinstance(node, ast.Name):
        if node.id not in variables:
            raise ValueError(f"undeclared variable: {node.id}")
        return variables[node.id]
    if isinstance(node, ast.Constant):
        if type(node.value) is bool:
            return z3.BoolVal(node.value)
        if type(node.value) is int:
            return z3.IntVal(node.value)
    if isinstance(node, ast.BoolOp):
        combine = z3.And if isinstance(node.op, ast.And) else z3.Or
        return combine(*[boolean(child(item)) for item in node.values])
    if isinstance(node, ast.UnaryOp):
        if isinstance(node.op, ast.Not):
            return z3.Not(boolean(child(node.operand)))
        if isinstance(node.op, ast.USub):
            return -integer(child(node.operand))
        if isinstance(node.op, ast.UAdd):
            return integer(child(node.operand))
    if isinstance(node, ast.BinOp):
        return arithmetic(node, integer(child(node.left)), integer(child(node.right)))
    if isinstance(node, ast.IfExp):
        condition = boolean(child(node.test))
        yes, no = child(node.body), child(node.orelse)
        if yes.sort() != no.sort():
            raise ValueError("conditional branches must have the same type")
        return z3.If(condition, yes, no)
    if isinstance(node, ast.Compare):
        left = child(node.left)
        parts = []
        for op, other in zip(node.ops, node.comparators):
            right = child(other)
            if type(op) not in COMPARISONS or left.sort() != right.sort():
                raise ValueError("invalid comparison or incompatible types")
            if not isinstance(op, (ast.Eq, ast.NotEq)):
                integer(left)
            parts.append(COMPARISONS[type(op)](left, right))
            left = right
        return z3.And(*parts)
    raise ValueError(f"unsupported expression: {type(node).__name__}")


def parse_contract(raw: str) -> Contract:
    return compile_contract(json.loads(raw, object_pairs_hook=unique_fields))


def compile_contract(data: dict, *, validate_label=identifier) -> Contract:
    keys = {"name", "variables", "assumptions", "guarantees"}
    if not isinstance(data, dict) or set(data) != keys:
        raise ValueError("expected exactly: name, variables, assumptions, guarantees")
    if not isinstance(data["name"], str) or not data["name"].strip():
        raise ValueError("expected a nonempty contract name")
    for key in keys - {"name"}:
        if not isinstance(data[key], dict):
            raise ValueError(f"{key} must be an object")
    if not data["guarantees"]:
        raise ValueError("at least one guarantee is required")
    variables = {}
    for name, kind in data["variables"].items():
        identifier(name)
        if kind not in ("int", "bool"):
            raise ValueError(f"{name}: expected int or bool")
        variables[name] = z3.Int(name) if kind == "int" else z3.Bool(name)

    def expressions(section):
        result = {}
        for name, source in data[section].items():
            validate_label(name)
            if not isinstance(source, str) or not source.isascii() or "#" in source:
                raise ValueError(
                    f"{section}.{name}: expected ASCII expression without comments"
                )
            try:
                tree = ast.parse(source.strip(), mode="eval")
                result[name] = boolean(translate(tree.body, variables))
            except (SyntaxError, ValueError, RecursionError) as exc:
                raise ValueError(f"{section}.{name}: {exc}") from exc
        return result

    return Contract(
        data["name"], variables, expressions("assumptions"), expressions("guarantees")
    )

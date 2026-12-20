"""Compose total return relations for direct, statically named helpers."""

from __future__ import annotations

import ast
from functools import cached_property

import z3

from .symbolic import Return, Unsupported, paths, select, signature

MAX_DEPTH = 8
MAX_EXPANSIONS = 128


class Bindings(ast.NodeVisitor):
    """Conservatively collect names that could replace a top-level definition."""

    def __init__(self):
        self.names = set()

    def visit_Name(self, node):
        if not isinstance(node.ctx, ast.Load):
            self.names.add(node.id)

    def visit_alias(self, node):
        self.names.add(node.asname or node.name.split(".")[0])

    def visit_ExceptHandler(self, node):
        if node.name:
            self.names.add(node.name)
        self.generic_visit(node)

    def visit_MatchAs(self, node):
        self.names.add(node.name)
        self.generic_visit(node)

    visit_MatchStar = visit_MatchAs

    def visit_MatchMapping(self, node):
        self.names.add(node.rest)
        self.generic_visit(node)

    def visit_FunctionDef(self, node):
        self.names.add(node.name)
        # Definition-time expressions can contain assignment expressions.
        for child in ast.iter_child_nodes(node):
            if not isinstance(child, ast.stmt):
                self.visit(child)

    visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef


class Composition:
    def __init__(self, tree: ast.Module):
        self.tree = tree
        self.helpers: set[str] = set()
        self.expansions = 0

    @cached_property
    def rebound(self):
        collector = Bindings()
        for stmt in self.tree.body:
            if isinstance(stmt, ast.FunctionDef):
                # Duplicate definitions are rejected by select.
                for child in ast.iter_child_nodes(stmt):
                    if not isinstance(child, ast.stmt):
                        collector.visit(child)
            else:
                collector.visit(stmt)
        return collector.names

    def expand(self, node, inputs, output=None, stack=()) -> list[Return]:
        local = {arg.arg for arg in (*node.args.posonlyargs, *node.args.args)}
        local.update(
            n.id
            for n in ast.walk(node)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
        )

        def call(site, child):
            if not isinstance(site.func, ast.Name) or site.keywords:
                raise Unsupported(site, "Expected a positional call to a local helper")
            name = site.func.id
            if name in local or name in self.rebound or "*" in self.rebound:
                raise Unsupported(site, "Ambiguous helper binding")
            if name in stack or len(stack) >= MAX_DEPTH:
                raise Unsupported(site, "Recursive or too deeply nested helper call")
            try:
                helper = select(self.tree, name)
            except ValueError as exc:
                raise Unsupported(site, "Expected one synchronous module helper") from exc
            args = [child(arg) for arg in site.args]
            params = [*helper.args.posonlyargs, *helper.args.args]
            if len(args) != len(params):
                raise Unsupported(site, "Helper argument count mismatch")
            self.expansions += 1
            if self.expansions > MAX_EXPANSIONS:
                raise Unsupported(site, "Helper expansion limit exceeded")
            self.helpers.add(name)
            actual = {p.arg: value for p, value in zip(params, args)}
            # signature checks the declared return annotation against this sort.
            annotated = helper.returns
            expected = (
                z3.BoolVal(False)
                if isinstance(annotated, ast.Name) and annotated.id == "bool"
                else z3.IntVal(0)
            )
            try:
                signature(helper, False, {**actual, "result": expected})
            except ValueError as exc:
                raise Unsupported(site, str(exc)) from exc
            branches = self.expand(
                helper, actual, expected if annotated else None, (*stack, name)
            )
            # Every branch returns, so the final branch is the exhaustive fallback.
            value = branches[-1].value
            for branch in reversed(branches[:-1]):
                value = z3.If(branch.state.condition, branch.value, value)
            return value

        return paths(node, inputs, output, call=call)

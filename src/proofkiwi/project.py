"""Read a versioned proof project. All formulas share one typed namespace."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import z3
from z3.z3util import get_vars

from .contracts import Contract, compile_contract, identifier, unique_fields
from .graph import Graph


@dataclass(frozen=True)
class Project:
    name: str
    variables: dict[str, z3.ExprRef]
    formulas: dict[str, z3.BoolRef]
    origins: dict[str, dict]
    graph: Graph
    values: dict[str, int | bool]

    @property
    def goals(self) -> set[str]:
        return {name for name, origin in self.origins.items() if origin["kind"] == "goal"}

    def obligation(self, goal: str) -> Contract:
        """Expand the full premise closure so no unproved lemma becomes an axiom."""
        leaves = {
            key: self.formulas[key]
            for key in self.graph.paths(goal)
            if self.origins[key]["kind"] != "goal"
        }
        claim = self.formulas[goal]
        symbols = {str(v): v for expr in [*leaves.values(), claim] for v in get_vars(expr)}
        return Contract(goal, symbols, leaves, {goal: claim})


def qualified(name: str) -> None:
    if not isinstance(name, str) or name.count(".") != 1:
        raise ValueError(f"expected module.identifier, got {name!r}")
    for part in name.split("."):
        identifier(part)


def fields(value: object, keys: set[str], where: str) -> None:
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError(f"{where}: expected fields {sorted(keys)}")


def load_project(path: Path) -> Project:
    data = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique_fields)
    root = path.resolve().parent

    files = {}

    def read(name: str) -> str:
        source = (root / name).resolve()
        if not source.is_relative_to(root) or source.suffix != ".json":
            raise ValueError(f"{name}: expected JSON inside the project")
        metadata = source.stat()
        identity = (metadata.st_dev, metadata.st_ino)
        if identity in files:
            raise ValueError(f"configuration file alias: {name} and {files[identity]}")
        files[identity] = name
        return source.read_text(encoding="utf8")

    return compile_project(data, path.name, read)


def compile_project(data: dict, filename: str, read: Callable[[str], str]) -> Project:
    fields(data, {"schema", "name", "variables", "premises", "goals"}, "project")
    if data["schema"] != "proofkiwi/1":
        raise ValueError("unsupported project schema")
    premises, goals = data["premises"], data["goals"]
    if not isinstance(premises, dict) or not isinstance(goals, dict) or not goals:
        raise ValueError("expected premises and a nonempty goals object")
    if premises.keys() & goals.keys():
        raise ValueError("a goal cannot also be a premise")
    values = {}
    configs = {}
    origins = {}
    edges = {}
    expressions = {}
    for name, item in premises.items():
        qualified(name)
        if isinstance(item, str):
            expressions[name] = item
            origins[name] = {"kind": "declared", "file": filename, "key": name}
        else:
            fields(item, {"file", "key", "variable", "unit"}, name)
            if not all(isinstance(v, str) and v.strip() for v in item.values()):
                raise ValueError(f"{name}: source fields must be nonempty strings")
            source = item["file"]
            if source not in configs:
                configs[source] = json.loads(read(source), object_pairs_hook=unique_fields)
            config = configs[source]
            key = item["key"]
            if not isinstance(config, dict) or type(config.get(key)) not in (int, bool):
                raise ValueError(f"{name}: expected an integer or boolean at {key!r}")
            identifier(item["variable"])
            values[name] = config[key]
            expressions[name] = f"{item['variable']} == {config[key]}"
            origins[name] = {"kind": "extracted", **item}
        edges[name] = ()

    for name, item in goals.items():
        qualified(name)
        fields(item, {"claim", "requires"}, name)
        needs = item["requires"]
        if not isinstance(needs, list):
            raise ValueError(f"{name}: requires must be a list")
        for dependency in needs:
            qualified(dependency)
        if len(set(needs)) != len(needs):
            raise ValueError(f"{name}: duplicate requirement")
        edges[name] = tuple(sorted(needs))
        expressions[name] = item["claim"]
        origins[name] = {"kind": "goal", "file": filename, "key": name}

    graph = Graph.build(edges)
    contract = compile_contract(
        {
            "name": data["name"],
            "variables": data["variables"],
            "assumptions": {},
            "guarantees": expressions,
        },
        validate_label=qualified,
    )
    return Project(
        contract.name, contract.variables, contract.guarantees, origins, graph, values
    )

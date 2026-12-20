"""Compare executable upstream decisions with separately written ProofKiwi contracts."""

from __future__ import annotations

import json
import subprocess
import sys
from itertools import product
from pathlib import Path

from proofkiwi.checker import check
from proofkiwi.contracts import compile_contract

SOURCES = {
    "cachetools": (
        "tkem/cachetools",
        {
            "4d11ef92d57e9d838e9160cb5c023baff099c60a": "age <= ttl",
            "91aa4c63f5716d8717ee2f898a01f40ce26986ae": "age < ttl",
        },
    ),
    "httpx": (
        "encode/httpx",
        {
            "ff9813e84dab56f0f3c4ef3a159a4cce8c644a91": (
                "location and (code == 301 or code == 302 or code == 303 or code == 307 or code == 308)"
            ),
            "a761e17abc9649d62dd1ff4c9df975c5ed1c6f99": "300 <= code < 400",
        },
    ),
    "qinzora": (
        "vinidutraa/qinzora",
        {
            "8dab15003a180089a4b79f12c37e488a30c70f08": (
                "matching and same_subject and 0 <= age < 10 and prior >= limit"
            ),
        },
    ),
}


def samples(package):
    if package == "cachetools":
        return [{"age": a, "ttl": t} for t in range(1, 21) for a in range(23)]
    if package == "httpx":
        return [{"code": c, "location": h} for c, h in product(range(100, 600), (False, True))]
    if package == "qinzora":
        return [
            dict(zip(("prior", "limit", "age", "same_subject", "matching"), row))
            for row in product(
                range(5), range(1, 5), (-1, 0, 1, 9, 10, 11), (False, True), (False, True)
            )
        ]
    raise ValueError(package)


def observe(package, revision, rows):
    repo = SOURCES[package][0]
    pins = (
        []
        if package == "cachetools"
        else ["--with-requirements", str(Path(__file__).with_name(package + ".txt"))]
    )
    result = subprocess.run(
        [
            "uv",
            "run",
            "--no-project",
            "--isolated",
            "--python",
            sys.executable,
            *pins,
            "--with",
            f"{package} @ git+https://github.com/{repo}.git@{revision}",
            "python",
            "-I",
            str(Path(__file__).with_name("probe.py")),
            package,
            revision,
        ],
        check=True,
        text=True,
        input=json.dumps(rows),
        stdout=subprocess.PIPE,
        timeout=300,
    )
    data = json.loads(result.stdout)
    if len(data["outputs"]) != len(rows) or any(type(x) is not bool for x in data["outputs"]):
        raise ValueError("Invalid probe result")
    return data


def validate(row, formula, output):
    contract = compile_contract(
        {
            "name": "Observation",
            "variables": {k: "bool" if type(v) is bool else "int" for k, v in row.items()},
            "assumptions": {k: f"{k} == {v}" for k, v in row.items()},
            "guarantees": {"matches": f"({formula}) == {output}"},
        }
    )
    return check(contract)["status"]


def study(package, index=None):
    rows = samples(package)
    selection = range(len(rows)) if index is None else [index]
    inputs = [rows[i] for i in selection]
    observed = {}
    for revision, formula in SOURCES[package][1].items():
        probe = observe(package, revision, inputs)
        statuses = [validate(x, formula, y) for x, y in zip(inputs, probe["outputs"])]
        observed[revision] = dict(probe, model=formula, statuses=statuses)
    results = list(observed.values())
    changes = [
        i for i, a, b in zip(selection, results[0]["outputs"], results[-1]["outputs"]) if a != b
    ]
    return {"indices": list(selection), "inputs": inputs, "runs": observed, "changes": changes}

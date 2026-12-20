"""Check pinned upstream source files and controlled edits without importing them."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

from proofkiwi.python_check import prove

SOURCES = {
    "cpython": (
        "python/cpython/2dc476bcb9142cd25d7e1d52392b73a3dcdf1756/Lib/operator.py",
        "b2af20f67667203c1730e686cc5d0427becc94db4c97f1d3efe3ed2158473f6a",
    ),
    "calendar": (
        "python/cpython/2dc476bcb9142cd25d7e1d52392b73a3dcdf1756/Lib/calendar.py",
        "0010004d32c694e4afa554db2434952040819c09c438e88d465dcf6d9fb63718",
    ),
    "pydatetime": (
        "python/cpython/2dc476bcb9142cd25d7e1d52392b73a3dcdf1756/Lib/_pydatetime.py",
        "832de4317516c3a20ce4d536bfe94c02ad3db7eedf2aa89a2d597f7f3261de5e",
    ),
    "httpx_before": (
        "encode/httpx/ff9813e84dab56f0f3c4ef3a159a4cce8c644a91/httpx/_status_codes.py",
        "6f86c960402ee92b0d2b1d5585801a335500db487b4f2a24c14e7b93752e0aa1",
    ),
    "httpx": (
        "encode/httpx/a761e17abc9649d62dd1ff4c9df975c5ed1c6f99/httpx/_status_codes.py",
        "f69ef5710ea3ac64aafe4547ce84d1f10dcc39ebeaeb3dd6280d64625d923d66",
    ),
    "tomli": (
        "hukkin/tomli/43a86ade8b795c6ef9b4ec53372a607cd1ed426f/src/tomli/_parser.py",
        "3e782f1bc85639ecef630ae686df3d849f2bedd2e9c987d8f5109a5a154df131",
    ),
    "qinzora": (
        "vinidutraa/qinzora/8dab15003a180089a4b79f12c37e488a30c70f08/src/qinzora/engine.py",
        "a3027c70d06d3c42456133d01cea62f00c9b9ea62c297a4468cf2bce928b6e43",
    ),
}


def fetch(name):
    path, digest = SOURCES[name]
    with urlopen(f"https://raw.githubusercontent.com/{path}", timeout=30) as response:
        raw = response.read(1024**2 + 1)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected source for {name}")
    return raw.decode("utf8")


def cases():
    for repo, name in [("calendar", "isleap"), ("pydatetime", "_is_leap")]:
        yield (
            repo,
            name,
            ["year"],
            "year % 400 == 0 or (year % 4 == 0 and year % 100 != 0)",
            "year % 400 == 0",
            "year % 400 == 1",
            "0 == year % 400",
        )
    yield (
        "pydatetime",
        "_cmp",
        ["x", "y"],
        "-1 if x < y else 1 if x != y else 0",
        "0 if x == y else 1 if x > y else -1",
        "0 if x <= y else 1 if x > y else -1",
        "1 if y < x else -1 if y > x else 0",
    )
    yield (
        "pydatetime",
        "_days_before_year",
        ["year"],
        "365 * (year - 1) + (year - 1)//4 + (year - 1)//400 - (year - 1)//100",
        "y*365 + y//4 - y//100 + y//400",
        "y*365 + y//4 - y//100 + (y+1)//400",
        "365*y - y//100 + y//4 + y//400",
    )
    yield (
        "cpython",
        "lt",
        ["a", "b"],
        "b > a",
        "return a < b",
        "return a <= b",
        "return b > a",
    )
    yield (
        "tomli",
        "is_unicode_scalar_value",
        ["codepoint"],
        "0 <= codepoint < 1114112 and not (55296 <= codepoint < 57344)",
        "codepoint <= 55295",
        "codepoint < 55295",
        "codepoint < 55296",
    )
    for kind, low, high in [
        ("informational", 100, 199),
        ("success", 200, 299),
        ("redirect", 300, 399),
        ("client_error", 400, 499),
        ("server_error", 500, 599),
        ("error", 400, 599),
    ]:
        yield (
            "httpx",
            "codes.is_" + kind,
            ["value"],
            f"{low} <= value < {high + 1}",
            f"{low} <= value <= {high}",
            f"{low} <= value < {high}",
            f"{low} <= value < {high + 1}",
        )


def make_contract(name, params, predicate, *, result_type=None):
    if result_type is None:
        result_type = "int" if name in {"_cmp", "_days_before_year"} else "bool"
    return json.dumps(
        {
            "name": name,
            "variables": {**dict.fromkeys(params, "int"), "result": result_type},
            "assumptions": {},
            "guarantees": {"decision": f"result == ({predicate})"},
        }
    )


def run():
    source = {k: fetch(k) for k in SOURCES if k != "httpx_before"}
    results = []
    for repo, name, params, predicate, original, mutant, rewrite in cases():
        if source[repo].count(original) != 1:
            raise ValueError(f"Ambiguous change in {name}")
        contract = make_contract(name, params, predicate)
        for label, edit, expected in [
            ("upstream", original, "VERIFIED"),
            ("equivalent", rewrite, "VERIFIED"),
            ("boundary edit", mutant, "REFUTED"),
        ]:
            report = prove(
                source[repo].replace(original, edit), SOURCES[repo][0], name, contract
            )
            if report["status"] != expected:
                raise AssertionError(report)
            if label == "boundary edit":
                case = report["results"]["decision"]["counterexample"]
                if repo == "cpython" and case["a"] != case["b"]:
                    raise AssertionError(case)
            results.append({"variant": label, "report": report})
    # A domain object cannot be treated as an integer. Exercise the refusal path.
    report = prove(
        source["qinzora"],
        SOURCES["qinzora"][0],
        "matches",
        json.dumps(
            {
                "name": "Unsupported domain objects",
                "variables": {"policy": "int", "event": "int", "result": "bool"},
                "assumptions": {},
                "guarantees": {"decision": "result"},
            }
        ),
    )
    if report["status"] != "UNSUPPORTED":
        raise AssertionError(report)
    results.append({"variant": "unsupported control", "report": report})
    return results


if __name__ == "__main__":
    output = Path("benchmarks/local/python.json")
    output.parent.mkdir(exist_ok=True, parents=True)
    reports = run()
    output.write_text(json.dumps(reports, indent=2, sort_keys=True) + "\n")
    print(f"{len(reports)} expected outcomes written to {output}")

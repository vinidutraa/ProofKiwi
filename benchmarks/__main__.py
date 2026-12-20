"""Run the evaluation or inspect one named pair or upstream decision."""

from __future__ import annotations

import argparse
import json
import platform
import sys
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

import z3

from .corpus import pairs
from .measure import METHODS, measure, summarize
from .studies import SOURCES, samples, study


def table(rows, studies, env):
    lines = [
        "# Measured results",
        "",
        " · ".join(f"{k} {v}" for k, v in env.items()),
        "",
        "## Controlled pairs",
        "",
        "| Method | TP | TN | FP | FN | Inconclusive | Median ms | p95 ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for method in METHODS:
        lines.append("| " + " | ".join(map(str, [method, *summarize(rows, method)])) + " |")
    lines.extend(["", "## Cases requiring investigation", ""])
    for name in METHODS:
        for label in ("FP", "FN", "inconclusive"):
            ids = [r["case"] for r in rows if r["methods"][name]["result"] == label]
            if ids:
                lines.append(f"- {name} · {label} · " + ", ".join(f"`{i}`" for i in ids))
    if studies:
        lines.extend(
            [
                "",
                "## Executed upstream decisions",
                "",
                "| Project | Revision | Matched | Refuted | Other |",
                "|---|---|---:|---:|---:|",
            ]
        )
    for package, data in studies.items():
        for sha, run in data["runs"].items():
            repo = SOURCES[package][0]
            statuses = run["statuses"]
            ok, fail = statuses.count("VERIFIED"), statuses.count("REFUTED")
            link = f"[{sha[:8]}](https://github.com/{repo}/tree/{sha})"
            lines.append(
                f"| {package} | {link} | {ok} | {fail} | {len(statuses) - ok - fail} |"
            )
    for package, data in studies.items():
        if len(data["runs"]) == 2:
            lines.append(
                f"\n{package} changed decisions on {len(data['changes'])} of "
                f"{len(data['inputs'])} inputs."
            )
    lines.extend(["", "See the [protocol and limitations](../README.md)."])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="one controlled ID or upstream name:index")
    parser.add_argument(
        "--live", action="store_true", help="install and execute upstream revisions"
    )
    parser.add_argument("--out", type=Path, default=Path("benchmarks/local"))
    args = parser.parse_args()
    if args.live and sys.version_info < (3, 12):
        parser.error("The live studies require Python 3.12 or later and uv")
    if args.case:
        for pair in pairs():
            if args.case == pair.name:
                print(json.dumps({"inputs": asdict(pair), "result": measure(pair)}, indent=2))
                return
        name, _, key = args.case.partition(":")
        if args.live and name in SOURCES and key.isdecimal() and int(key) < len(samples(name)):
            print(json.dumps(study(name, int(key)), indent=2))
            return
        parser.error("Unknown case or missing --live")
    env = {
        "ProofKiwi": version("proofkiwi"),
        "Z3": z3.get_version_string(),
        "Python": platform.python_version(),
        "OS": platform.platform(),
        "Arch": platform.machine(),
    }
    rows = [measure(pair) for pair in pairs()]
    studies = {name: study(name) for name in SOURCES} if args.live else {}
    args.out.mkdir(exist_ok=True, parents=True)
    report = table(rows, studies, env)
    payload = {"environment": env, "pairs": rows, "studies": studies}
    (args.out / "raw.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf8")
    (args.out / "results.md").write_text(report, encoding="utf8")
    print(report)
    if any(
        s != "VERIFIED"
        for data in studies.values()
        for run in data["runs"].values()
        for s in run["statuses"]
    ):
        raise SystemExit("One or more model checks failed. Inspect raw.json.")


if __name__ == "__main__":
    main()

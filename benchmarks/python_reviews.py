"""Review pinned source files as Git changes. Never import downloaded modules."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .python_sources import SOURCES, cases, fetch, make_contract


def git(root, *args):
    return subprocess.check_output(
        [
            "git",
            "-c",
            "user.name=Benchmark",
            "-c",
            "user.email=bench@example.org",
            "-c",
            "commit.gpgSign=false",
            *args,
        ],
        cwd=root,
        text=True,
    ).strip()


def commit(root, source):
    (root / "target.py").write_text(source, encoding="utf8")
    git(root, "add", ".")
    git(root, "commit", "-qm", "source snapshot")
    return git(root, "rev-parse", "HEAD")


def compare(root, base, candidate, expected):
    head = commit(root, candidate)
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "proofkiwi",
            "review-python",
            "--base",
            base,
            "--head",
            head,
            "--json",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=60,
    )
    report = json.loads(proc.stdout)
    if (proc.returncode, report["status"]) != (int(expected == "BLOCKED"), expected):
        raise AssertionError(report)
    return {"verdict": report["status"], "findings": report["findings"]}


def experiment(repo, targets, variants, *, result_type=None):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        git(root, "init", "-q")
        entries = []
        for _, name, params, predicate, *_ in targets:
            contract = name + ".json"
            (root / contract).write_text(
                make_contract(name, params, predicate, result_type=result_type)
            )
            entries.append({"source": "target.py", "function": name, "contract": contract})
        path = root / ".proofkiwi/functions.json"
        path.parent.mkdir()
        path.write_text(json.dumps({"schema": "proofkiwi-functions/1", "functions": entries}))
        base = commit(root, repo)
        for label, source, expected in variants:
            yield {"variant": label, **compare(root, base, source, expected)}


def run():
    sources = {key: fetch(key) for key in SOURCES if key != "qinzora"}
    for case in cases():
        repo, name, _, _, original, mutant, rewrite = case
        src = sources[repo]
        if src.count(original) != 1:
            raise ValueError(f"Ambiguous edit in {name}")
        variants = [
            ("equivalent", src.replace(original, rewrite), "VERIFIED"),
            ("synthetic", src.replace(original, mutant), "BLOCKED"),
        ]
        for item in experiment(src, [case], variants):
            expected = "REFUTED" if item["variant"] == "synthetic" else "VERIFIED"
            if item["findings"][0]["status"] != expected:
                raise AssertionError(item)
            yield {"source": SOURCES[repo][0], **item}

    # Three predicates existed on both sides. The original redirect check
    # reads enum members and is outside the supported Python subset.
    names = {"codes.is_error", "codes.is_client_error", "codes.is_server_error"}
    shared = [case for case in cases() if case[1] in names]
    variants = [("upstream", sources["httpx"], "VERIFIED")]
    for item in experiment(sources["httpx_before"], shared, variants):
        if len(item["findings"]) != 3 or any(
            f["status"] != "VERIFIED" for f in item["findings"]
        ):
            raise AssertionError(item)
        yield {"source": SOURCES["httpx_before"][0], "head": SOURCES["httpx"][0], **item}


if __name__ == "__main__":
    output = Path("benchmarks/local/python-reviews.json")
    output.parent.mkdir(exist_ok=True, parents=True)
    reports = list(run())
    output.write_text(json.dumps(reports, indent=2, sort_keys=True) + "\n")
    print(f"{len(reports)} expected Git reviews written to {output}")

"""Measure three in-process decisions from the same serialized contracts."""

from __future__ import annotations

import json
from math import ceil
from statistics import median
from time import perf_counter_ns

from proofkiwi.audit import verdicts
from proofkiwi.comparison import compare
from proofkiwi.project import compile_project


def serialize(data):
    return json.dumps(data["project"], sort_keys=True), json.dumps({"budget": data["budget"]})


def compile_pair_side(files):
    return compile_project(json.loads(files[0]), "project.json", lambda _: files[1])


def recheck(before, after):
    statuses = set(verdicts(compile_pair_side(after), 5000).values())
    return next(s for s in ("UNKNOWN", "INCONSISTENT", "REFUTED", "VERIFIED") if s in statuses)


def semantic(before, after):
    return compare(compile_pair_side(before), compile_pair_side(after), {}, 5000)["status"]


def textual(before, after):
    return "CHANGED" if before != after else "VERIFIED"


METHODS = {"text": textual, "recheck": recheck, "diff": semantic}


def classify(expected, status):
    if status in ("UNKNOWN", "INCONSISTENT", "INVALID"):
        return "inconclusive"
    if status not in ("REVIEW", "CHANGED", "VERIFIED", "REFUTED"):
        raise ValueError(status)
    positive = status != "VERIFIED"
    return ("T" if positive == expected else "F") + ("P" if positive else "N")


def measure(pair, repeats=3):
    a, b = serialize(pair.before), serialize(pair.after)
    if recheck(None, a) != "VERIFIED":
        raise ValueError(f"broken baseline {pair.name}")
    data = {}
    for i in range(repeats):
        order = list(METHODS)
        for name in order[i:] + order[:i]:
            method = METHODS[name]
            start = perf_counter_ns()
            status = method(a, b)
            elapsed = perf_counter_ns() - start
            item = data.setdefault(name, {"status": status, "ns": []})
            if item["status"] != status:
                item["status"] = "UNKNOWN"
            item["ns"].append(elapsed)
    for item in data.values():
        item["result"] = classify(pair.alert, item["status"])
    return {"case": pair.name, "alert": pair.alert, "reason": pair.rationale, "methods": data}


def summarize(rows, name):
    timings = sorted(median(row["methods"][name]["ns"]) for row in rows)
    outcomes = [row["methods"][name]["result"] for row in rows]
    return [outcomes.count(k) for k in ("TP", "TN", "FP", "FN", "inconclusive")] + [
        f"{median(timings) / 1e6:.6f}",
        f"{timings[ceil(0.95 * len(rows)) - 1] / 1e6:.6f}",
    ]

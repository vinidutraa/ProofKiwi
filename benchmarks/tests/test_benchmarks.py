"""Offline checks on the reference results. No upstream packages or network required."""

import json
import unittest
from collections import Counter
from pathlib import Path

from benchmarks.__main__ import table
from benchmarks.corpus import LABELS, pairs
from benchmarks.measure import classify, measure, serialize, summarize
from benchmarks.studies import SOURCES, samples, validate

RESULTS = Path(__file__).resolve().parents[1] / "results"


class Protocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = json.loads((RESULTS / "raw.json").read_text())

    def test_distinct_pairs_and_balance(self):
        cases = list(pairs())
        self.assertEqual(
            Counter(p.name.split("-")[0] for p in cases), dict.fromkeys(LABELS, 20)
        )
        self.assertEqual(len({(serialize(p.before), serialize(p.after)) for p in cases}), 100)
        self.assertEqual(sum(p.alert for p in cases), 60)

    def test_unknown_never_counts_as_a_correct_decision(self):
        for expected in (True, False):
            self.assertEqual(classify(expected, "UNKNOWN"), "inconclusive")
        self.assertEqual(classify(False, "REVIEW"), "FP")
        with self.assertRaises(ValueError):
            classify(True, "NEW_STATUS")

    def test_nearest_rank_and_per_pair_medians(self):
        rows = [
            {"methods": {"a": {"ns": [0, n, 100_000_000], "result": "TP"}}}
            for n in range(1_000_000, 21_000_000, 1_000_000)
        ]
        self.assertEqual(summarize(rows, "a"), [20, 0, 0, 0, 0, "10.500000", "19.000000"])

    def test_raw_outcomes_can_be_reproduced(self):
        latest = json.loads((RESULTS / "controlled-1.1.json").read_text())
        self.assertEqual(
            table(latest["pairs"], {}, latest["environment"]),
            (RESULTS / "controlled-1.1.md").read_text(),
        )
        old = {r["case"]: r for r in self.raw["pairs"]}
        stored = {r["case"]: r for r in latest["pairs"]}
        self.assertEqual(old.keys(), stored.keys())
        self.assertEqual(
            {k for k, v in old.items() if v["methods"]["diff"]["result"] == "FP"},
            {"safe-04", "safe-09", "safe-14", "safe-19"},
        )
        self.assertEqual(len(stored), 100)
        for pair in pairs():
            result = measure(pair, 1)
            reference = stored[pair.name]
            self.assertEqual(result["alert"], reference["alert"])
            self.assertEqual(result["alert"], old[pair.name]["alert"])
            self.assertEqual(result["methods"]["diff"]["result"], "TP" if pair.alert else "TN")
            for method, current in result["methods"].items():
                for key in ("status", "result"):
                    self.assertEqual(current[key], reference["methods"][method][key], pair.name)

    def test_render_published_report(self):
        report = table(self.raw["pairs"], self.raw["studies"], self.raw["environment"])
        self.assertEqual(report, (RESULTS / "results.md").read_text())

    def test_real_observations_align_with_source_grids(self):
        for project, (_, models) in SOURCES.items():
            data = self.raw["studies"][project]
            self.assertEqual(samples(project), data["inputs"])
            self.assertEqual(set(models), set(data["runs"]))
            outputs = []
            for sha, formula in models.items():
                run = data["runs"][sha]
                self.assertEqual(run["model"], formula)
                self.assertEqual(len(run["outputs"]), len(data["inputs"]))
                outputs.append(run["outputs"])
                for index in (0, len(run["outputs"]) - 1, *data["changes"]):
                    status = validate(data["inputs"][index], formula, run["outputs"][index])
                    self.assertEqual(run["statuses"][index], status)
            changes = [i for i, v in enumerate(outputs[0]) if v != outputs[-1][i]]
            self.assertEqual(changes, data["changes"])

    def test_incorrect_observation_is_detected(self):
        self.assertEqual(validate({"age": 10, "ttl": 10}, "age < ttl", True), "REFUTED")

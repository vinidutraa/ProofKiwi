import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import z3

from proofkiwi.checker import check
from proofkiwi.cli import main
from proofkiwi.contracts import parse_contract

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def model(assumption="True", goal="x >= 0"):
    return parse_contract(
        json.dumps(
            {
                "name": "test",
                "variables": {"x": "int", "b": "bool"},
                "assumptions": {"a": assumption},
                "guarantees": {"g": goal},
            }
        )
    )


def run_cli(name, *args):
    with redirect_stdout(io.StringIO()) as output:
        code = main(["check", str(EXAMPLES / name), "--json", *args])
    return code, json.loads(output.getvalue())


class Contracts(unittest.TestCase):
    def test_verified_examples(self):
        for name in ["cache.json", "tenant.json"]:
            code, result = run_cli(name)
            self.assertEqual((code, result["status"]), (0, "VERIFIED"))

    def test_regression_and_independent_guarantees(self):
        code, report = run_cli("cache-regression.json")
        self.assertEqual(code, 1)
        results = report["results"]
        self.assertEqual(results["valid_ttl"]["status"], "VERIFIED")
        witness = results["record_still_present"]["counterexample"]
        self.assertEqual(witness["ttl"], 360)
        self.assertTrue(360 <= witness["delay"] <= 720)

    def test_boundary(self):
        for ttl, expected in [(720, "REFUTED"), (721, "VERIFIED")]:
            contract = model("1 <= x <= 720", f"x < {ttl}")
            self.assertEqual(check(contract)["status"], expected)

    def test_arithmetic(self):
        self.assertEqual(check(model("x >= -2", "x + 3 - 1 >= 0"))["status"], "VERIFIED")

    def test_boolean_witness(self):
        values = check(model("not b", "b"))["results"]["g"]["counterexample"]
        self.assertIs(values["b"], False)

    def test_contradiction_never_passes(self):
        report = check(model("x > 1 and x < 0"))
        self.assertEqual(report["status"], "INCONSISTENT")
        self.assertFalse(report["results"])

    def test_invalid_expressions(self):
        for expr in [
            "x",
            "unknown == 0",
            "b == 1",
            "x and b",
            "x < b",
            "b < b",
            "x + True == 0",
            "1.2 < x",
            "x ** 2 > 0",
            "__import__('os')",
            "x.real",
            "True # or False",
            "x = 2",
        ]:
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                model(goal=expr)

    def test_invalid_documents(self):
        raw = (EXAMPLES / "cache.json").read_text()
        for doc in [
            "{",
            "[]",
            raw.replace('"name":', '"name":"a","name":'),
            raw.replace('"int"', '"float"'),
            raw.replace('"delay":', '"if":'),
            raw.replace('"name":', '"extra":'),
            raw.replace('"name":', '"name":null,"extra":'),
        ]:
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                parse_contract(doc)

    def test_empty_guarantees(self):
        doc = json.loads((EXAMPLES / "tenant.json").read_text())
        doc["guarantees"] = {}
        with self.assertRaises(ValueError):
            parse_contract(json.dumps(doc))

    def test_unknown(self):
        for outcomes in [[z3.unknown], [z3.sat, z3.unknown, z3.unsat]]:
            with patch.object(z3.Solver, "check", side_effect=outcomes):
                code, report = run_cli("cache.json")
                self.assertEqual((code, report["status"]), (3, "UNKNOWN"))

    def test_cli_errors(self):
        self.assertEqual(run_cli("missing.json")[0], 2)
        self.assertEqual(run_cli("cache.json", "--timeout-ms", "0")[0], 2)

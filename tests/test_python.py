"""Compare the symbolic translation against trusted Python fixtures only."""

import ast
import inspect
import io
import json
import random
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import z3

from proofkiwi.cli import main
from proofkiwi.python_check import prove
from proofkiwi.symbolic import paths

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "python"
RAW = (EXAMPLES / "retry.json").read_text()
SOURCE = (EXAMPLES / "retry.py").read_text()


def adjusted(x: int, y: int, invert: bool) -> int:
    delta = x - y
    if invert and x != y:
        delta = -delta
    if -3 <= delta <= 3:
        return 0
    elif delta > 3:
        return delta - 3
    else:
        return delta + 3


def valid(x: int, y: int, invert: bool) -> bool:
    if x < 0 or y < 0:
        return False
    matched = x < y
    if invert:
        return not matched
    return matched


def scaled(x: int, y: int, invert: bool) -> int:
    value = -3 * x + y * +2
    return value // -7 if invert else value % -7


def prohibited(delay, ttl):
    return abs(delay) < ttl


def retry(delay, ttl):
    if delay < ttl:
        return True
    return False


class PythonProof(unittest.TestCase):
    def test_generated_inputs_match_cpython(self):
        randomizer = random.Random(80)
        limits = [-(2**100), -4, -3, -1, 0, 1, 3, 4, 2**100]
        samples = [(x, y, b) for x in limits for y in limits for b in (True, False)]
        samples.extend(
            (
                randomizer.randint(-5000, 5000),
                randomizer.randint(-5000, 5000),
                bool(randomizer.getrandbits(1)),
            )
            for _ in range(838)
        )
        for fn, result in [
            (adjusted, z3.Int("result")),
            (valid, z3.Bool("result")),
            (scaled, z3.Int("result")),
        ]:
            args = {"x": z3.Int("x"), "y": z3.Int("y"), "invert": z3.Bool("invert")}
            returns = paths(ast.parse(inspect.getsource(fn)).body[0], args, result)
            for x, y, b in samples:
                bindings = (
                    (args["x"], z3.IntVal(x)),
                    (args["y"], z3.IntVal(y)),
                    (args["invert"], z3.BoolVal(b)),
                )
                selected = [
                    p
                    for p in returns
                    if z3.is_true(z3.simplify(z3.substitute(p.state.condition, *bindings)))
                ]
                self.assertEqual(len(selected), 1)
                value = z3.simplify(z3.substitute(selected[0].value, *bindings))
                actual = z3.is_true(value) if z3.is_bool(value) else value.as_long()
                self.assertEqual(actual, fn(x, y, b))

    def test_rounding(self):
        src = (EXAMPLES / "rounding.py").read_text()
        contract = (EXAMPLES / "rounding.json").read_text()
        self.assertEqual(prove(src, "rounding.py", "blocks", contract)["status"], "VERIFIED")
        bad = prove(src, "rounding.py", "truncated", contract)
        self.assertEqual(bad["status"], "REFUTED")
        witness = bad["results"]["minimum_cover"]["counterexample"]
        self.assertNotEqual(witness["minutes"] % 15, 0)

    def test_signed_divisors(self):
        x = z3.Int("x")
        for divisor in (-7, -1, 1, 7):
            for op, index in (("//", 0), ("%", 1)):
                body = f"def f(x): return x {op} {divisor}"
                term = paths(ast.parse(body).body[0], {"x": x}, z3.Int("result"))[0].value
                for n in range(-22, 23):
                    actual = z3.simplify(z3.substitute(term, (x, z3.IntVal(n))))
                    self.assertEqual(actual.as_long(), divmod(n, divisor)[index])

    def test_boundary_and_location(self):
        result = prove(SOURCE, "retry.py", "off_by_one", RAW)
        self.assertEqual(result["status"], "REFUTED")
        finding = result["results"]["membership"]
        values = finding["counterexample"]
        self.assertEqual(values, {"delay": 360, "ttl": 360, "result": True})
        self.assertEqual(finding["trace"]["comparisons"], [9])
        self.assertEqual(finding["trace"]["return_line"], 9)

    def test_equivalent_forms_and_isolation(self):
        for name in ("present", "remaining"):
            source = "raise AssertionError('never execute')\n" + SOURCE
            report = prove(source, "retry.py", name, RAW)
            self.assertEqual(report["status"], "VERIFIED")
        self.assertEqual(report["paths"], 2)

    def test_witness_replays_in_trusted_fixture(self):
        data = json.loads(RAW)
        data["guarantees"]["membership"] = "result == (delay <= ttl)"
        result = prove(inspect.getsource(retry), "trusted.py", "retry", json.dumps(data))
        finding = result["results"]["membership"]
        c = finding["counterexample"]
        self.assertEqual(c["result"], retry(c["delay"], c["ttl"]))
        self.assertEqual(finding["trace"]["branches"], [{"line": 2, "taken": False}])
        self.assertEqual(finding["trace"]["return_line"], 4)

    def test_unproved_paths_are_rejected(self):
        for body in (
            "return f(delay, ttl)",
            "return float(ttl)",
            "return delay.x",
            "return 1.0",
            "return True or bad()",
            "delay += 1\nreturn True",
            "global shared\nreturn True",
            "while False:\n    return True\nreturn False",
            "return delay / ttl",
            "return delay * ttl > 0",
            "return delay % 0 == 0",
            "return delay // -0 == 0",
            "return delay // ttl == 0",
            "return delay % True == 0",
            "return True if delay else False",
            "return True if True else 1",
            "return True if True else bad()",
            "if False:\n    return bad()\nreturn True",
            "if delay > 0:\n    return True",
            "if delay:\n    return True\nreturn False",
            "return delay and ttl",
            "return True\nprint(1)",
            "return",
            "delay.x = 2\nreturn False",
            "if delay > 0:\n    flag = True\nreturn flag",
            "yield delay",
            "return [True][0]",
            "return delay ** ttl",
            "if delay > 0:\n    x = 1\n" * 8 + "return True",
        ):
            with self.subTest(body=body):
                source = "def f(delay, ttl):\n    " + body.replace("\n", "\n    ")
                self.assertEqual(prove(source, "x.py", "f", RAW)["status"], "UNSUPPORTED")

    def test_bad_signature_and_ambiguity(self):
        for header in (
            "@wrapper\ndef f(delay, ttl)",
            "async def f(delay, ttl)",
            "def f(delay, ttl=360)",
            "def f(*args)",
            "def f(delay: float, ttl)",
        ):
            report = prove(header + ":\n    return True", "x.py", "f", RAW)
            self.assertEqual(report["status"], "UNSUPPORTED")
        self.assertEqual(prove(SOURCE + SOURCE, "x.py", "present", RAW)["status"], "INVALID")
        self.assertEqual(prove(SOURCE, "x.py", "absent", RAW)["status"], "INVALID")
        self.assertEqual(prove("bad syntax", "x.py", "f", RAW)["status"], "INVALID")

    def test_classmethod_body(self):
        source = "class Status:\n    @classmethod\n    def test(cls, delay, ttl):\n        return delay < ttl"
        self.assertEqual(prove(source, "x.py", "Status.test", RAW)["status"], "VERIFIED")
        invalid = source.replace("delay < ttl", "cls.check(delay)")
        self.assertEqual(prove(invalid, "x.py", "Status.test", RAW)["status"], "UNSUPPORTED")

    def test_result_and_assumption_boundaries(self):
        for key, value, status in (
            ("assumptions", {"cheat": "result"}, "INVALID"),
            ("guarantees", {"irrelevant": "delay >= 0"}, "INVALID"),
            ("variables", {"delay": "int", "ttl": "int"}, "INVALID"),
            ("assumptions", {"empty": "delay < delay"}, "INCONSISTENT"),
        ):
            data = dict(json.loads(RAW), **{key: value})
            self.assertEqual(
                prove(SOURCE, "x.py", "present", json.dumps(data))["status"], status
            )
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.assertEqual(prove(SOURCE, "x.py", "present", RAW)["status"], "UNKNOWN")

    def test_cli_unsupported_and_invalid_input(self):
        for source, function, code in [
            (Path(__file__), "test_missing", 2),
            (Path(__file__), "prohibited", 4),
            (EXAMPLES / "absent.py", "absent", 2),
        ]:
            with redirect_stdout(io.StringIO()) as stream:
                actual = main(
                    [
                        "prove",
                        str(source),
                        str(EXAMPLES / "retry.json"),
                        "--function",
                        function,
                        "--json",
                    ]
                )
            report = json.loads(stream.getvalue())
            self.assertEqual(actual, code)
            self.assertEqual(report["schema"], "proofkiwi-python/1")

    def test_integer_result_and_reassignment(self):
        data = {
            "name": "Magnitude",
            "assumptions": {},
            "variables": {"x": "int", "result": "int"},
            "guarantees": {
                "nonnegative": "result >= 0",
                "exact": "result == x or result == -x",
            },
        }
        source = "def f(x):\n    if x < 0:\n        x = -x\n    return x"
        result = prove(source, "x.py", "f", json.dumps(data))
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["paths"], 2)

    def test_cli_exit_codes(self):
        for name, code in [("present", 0), ("off_by_one", 1), ("missing", 2)]:
            with redirect_stdout(io.StringIO()) as stream:
                actual = main(
                    [
                        "prove",
                        str(EXAMPLES / "retry.py"),
                        str(EXAMPLES / "retry.json"),
                        "--function",
                        name,
                        "--json",
                    ]
                )
            self.assertEqual(actual, code)
            self.assertEqual(json.loads(stream.getvalue())["schema"], "proofkiwi-python/1")

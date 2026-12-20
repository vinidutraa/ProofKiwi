import ast
import json
import unittest
from pathlib import Path

import z3
from git_fixture import GitFixture

from proofkiwi.composition import Composition
from proofkiwi.python_check import prove

EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "python"
DELIVERY = (EXAMPLES / "delivery.py").read_text()
RAW = (EXAMPLES / "delivery.json").read_text()


def check(source):
    return prove(source, "delivery.py", "free_delivery", RAW)


class Calls(unittest.TestCase):
    def test_chain_and_counterexample(self):
        good = check("raise RuntimeError()\n" + DELIVERY)
        self.assertEqual(good["status"], "VERIFIED")
        self.assertEqual(good["helpers"], ["net", "qualifies"])
        bad = check(DELIVERY.replace(">= 5000", "> 5000"))
        self.assertEqual(bad["status"], "REFUTED")
        c = bad["results"]["threshold"]["counterexample"]
        self.assertEqual(c["subtotal"] - c["discount"], 5000)
        self.assertIs(c["result"], False)

    def test_branch_composition_matches_concrete_values(self):
        tree = ast.parse(DELIVERY)
        x, y = z3.Ints("x y")
        (path,) = Composition(tree).expand(tree.body[-1], {"subtotal": x, "discount": y})
        for a in (-(10**30), -1, 0, 4999, 5000, 5001, 10**30):
            for b in (-1, 0, 1, 5000, 10**30):
                expr = z3.substitute(path.value, (x, z3.IntVal(a)), (y, z3.IntVal(b)))
                self.assertEqual(z3.is_true(z3.simplify(expr)), max(0, a - b) >= 5000)

    def test_unannotated_helpers_and_multiple_calls(self):
        source = """def delta(a,b):
    a = a - b
    return a
def free_delivery(subtotal, discount):
    if delta(discount, subtotal) > 0:
        return False
    return delta(subtotal, discount) >= 5000
"""
        self.assertEqual(check(source)["status"], "VERIFIED")

    def test_invalid_or_ambiguous_calls(self):
        for source in [
            DELIVERY.replace("amount: int", "amount: bool"),
            DELIVERY.replace("-> bool", "-> int", 1),
            DELIVERY.replace("return 0", "return True"),
            DELIVERY.replace(">= 5000", ">= unknown()"),
            DELIVERY.replace("net(subtotal, discount)", "net(subtotal)"),
            DELIVERY.replace("net(subtotal, discount)", "net(subtotal, discount=discount)"),
            DELIVERY.replace("def net", "@decorate\ndef net"),
            DELIVERY.replace("return 0", "return net(0, 0)"),
            DELIVERY.replace("return 0", "return alt()") + "\ndef alt(): return net(1, 1)",
            DELIVERY.replace("return qualifies", "net = 1\n    return qualifies"),
            DELIVERY + "\nnet = other",
            DELIVERY + "\nif flag: net = other",
            DELIVERY + "\nfrom other import net",
            DELIVERY + "\nfrom other import *",
            DELIVERY + "\ndef net(x,y): return 0",
        ]:
            with self.subTest(source=source):
                self.assertEqual(check(source)["status"], "UNSUPPORTED")

    def test_expansion_limit(self):
        source = "def h0(n): return n\n"
        source += "".join(
            f"def h{i}(n): return h{i - 1}(n) + h{i - 1}(n)\n" for i in range(1, 8)
        )
        report = check(source + DELIVERY.replace("return 0", "return h6(0)"))
        self.assertEqual(report["status"], "UNSUPPORTED")
        self.assertIn("limit", report["reason"])


class HelperReview(GitFixture):
    def test_transitive_changes_trigger_review(self):
        path = Path("delivery.py")
        base = (
            DELIVERY.replace("amount >= 5000", "eligible(amount)")
            + "\ndef eligible(x): return x >= 5000\n"
        )
        path.write_text(base)
        Path("contract.json").write_text(RAW)
        Path("functions.json").write_text(
            json.dumps(
                {
                    "schema": "proofkiwi-functions/1",
                    "functions": [
                        {
                            "source": str(path),
                            "function": "free_delivery",
                            "contract": "contract.json",
                        }
                    ],
                }
            )
        )
        ref = self.commit()
        for candidate, expected, code in [
            (base + "\nother = 1", "UNCHANGED", 0),
            (base.replace("x >= 5000", "x > 4999"), "VERIFIED", 0),
            (base.replace("x >= 5000", "x > 5000"), "REFUTED", 1),
            (base + "\neligible = secret", "UNSUPPORTED", 1),
            (base.split("def eligible")[0], "UNSUPPORTED", 1),
        ]:
            path.write_text(candidate)
            self.commit()
            exit_code, result = self.invoke(
                "review-python", "--base", ref, "--manifest", "functions.json", "--json"
            )
            self.assertEqual(exit_code, code)
            item = result["findings"][0]
            self.assertEqual(item["status"], expected)
            self.assertEqual(bool(item.get("dependency_changed")), expected != "UNCHANGED")
            self.assertNotIn("secret", json.dumps(item))

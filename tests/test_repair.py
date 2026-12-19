import io
import itertools
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from proofkiwi.cli import main
from proofkiwi.comparison import Inconclusive
from proofkiwi.project import load_project
from proofkiwi.repair import Parameter, repair

STORE = Path(__file__).resolve().parents[1] / "examples" / "store"
GOAL = "orders.retry_safe"
TTL = Parameter("ttl", 1, 1440)


class Recovery(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "project.json"
        self.data = json.loads((STORE / "project.json").read_text())
        self.config = {"retention_minutes": 360}

    def load(self):
        self.path.write_text(json.dumps(self.data))
        (self.folder / "config.json").write_text(json.dumps(self.config))
        return load_project(self.path)

    def test_minimum_and_neighbor(self):
        project = self.load()
        answer = repair(project, GOAL, [TTL])
        self.assertEqual(answer["status"], "OPTIMAL")
        self.assertEqual(answer["cost"], 361)
        self.assertEqual(answer["parameters"]["ttl"]["suggested"], 721)
        self.assertEqual(set(answer["initial"]), {"cache.covers_window", GOAL})
        for maximum in (700, 720):
            result = repair(project, GOAL, [Parameter("ttl", 1, maximum)])
            self.assertEqual(result["status"], "INFEASIBLE")
            self.assertNotIn("parameters", result)

    def test_already_valid(self):
        self.config["retention_minutes"] = 1000
        result = repair(self.load(), GOAL, [TTL])
        self.assertEqual(result["status"], "OPTIMAL")
        self.assertEqual(result["cost"], 0)

    def test_dependent_sibling_can_forbid_patch(self):
        self.data["goals"]["cache.memory_limit"] = {
            "claim": "ttl <= 720",
            "requires": ["cache.retention"],
        }
        answer = repair(self.load(), GOAL, [TTL])
        self.assertEqual(answer["status"], "INFEASIBLE")
        self.assertIn("cache.memory_limit", answer["initial"])

    def test_enforces_original_claim_for_every_input(self):
        self.data["goals"]["cache.covers_window"]["claim"] = "ttl > 0"
        self.data["premises"]["client.window"] = "1 <= delay <= 900"
        self.assertEqual(
            repair(self.load(), GOAL, [TTL])["parameters"]["ttl"]["suggested"], 901
        )

    def test_protected_window_is_not_editable(self):
        with self.assertRaisesRegex(ValueError, "configuration premise"):
            repair(self.load(), GOAL, [Parameter("delay", 1, 359)])
        self.data["premises"]["client.window"] = "delay <= ttl"
        with self.assertRaisesRegex(ValueError, "protected premise"):
            repair(self.load(), GOAL, [TTL])

    def test_empty_domain(self):
        self.data["premises"]["client.window"] = "False"
        self.assertEqual(repair(self.load(), GOAL, [TTL])["status"], "INCONSISTENT")

    def test_missing_dependency(self):
        self.data["goals"]["cache.other"] = {"claim": "ttl > 1", "requires": []}
        with self.assertRaisesRegex(ValueError, "missing explicit dependency"):
            repair(self.load(), GOAL, [TTL])

    def test_single_round_returns_feasible_only(self):
        answer = repair(self.load(), GOAL, [TTL], max_rounds=1)
        self.assertEqual(answer["status"], "FEASIBLE")
        self.assertGreaterEqual(answer["parameters"]["ttl"]["suggested"], 721)

    def test_solver_timeout(self):
        with patch("proofkiwi.repair.solve", side_effect=Inconclusive("timeout")):
            result = repair(self.load(), GOAL, [TTL])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertNotIn("parameters", result)

    def test_strict_cost_unknown_cannot_be_optimal(self):
        self.config["retention_minutes"] = 721
        with patch(
            "proofkiwi.repair.solve",
            side_effect=[{"cache.retention": 721}, Inconclusive("timeout")],
        ):
            result = repair(self.load(), GOAL, [TTL])
        self.assertEqual(result["status"], "FEASIBLE")

    def test_independent_replay_rejects_bad_candidate(self):
        with patch("proofkiwi.repair.solve", return_value={"cache.retention": 720}):
            result = repair(self.load(), GOAL, [TTL])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertNotIn("parameters", result)

    def test_read_only_cli_and_exit_codes(self):
        self.load()
        files = {p: p.read_bytes() for p in self.folder.iterdir()}
        for spec, expected in [
            ("ttl=1:1440", 0),
            ("ttl=1:700", 1),
            ("ttl=1:0", 2),
            ("ttl=1:2:0", 2),
            ("ttl", 2),
            ("delay=1:2", 2),
        ]:
            with self.subTest(spec=spec), redirect_stdout(io.StringIO()) as output:
                code = main(["repair", str(self.path), GOAL, "--allow", spec, "--json"])
                self.assertEqual(code, expected)
                self.assertIn("status", json.loads(output.getvalue()))
        self.assertEqual(files, {p: p.read_bytes() for p in self.folder.iterdir()})

    def test_two_knobs_against_exhaustive_oracle(self):
        self.config = {"x": 0, "y": 0}
        self.data = {
            "schema": "proofkiwi/1",
            "name": "Two controls",
            "variables": {"x": "int", "y": "int", "i": "int"},
            "premises": {
                **{
                    f"cfg.{n}": {
                        "variable": n,
                        "file": "config.json",
                        "key": n,
                        "unit": "items",
                    }
                    for n in ("x", "y")
                },
                "env.inputs": "0 <= i <= 4",
            },
            "goals": {
                GOAL: {
                    "claim": "(x + y >= i and x != 2) or x == -2",
                    "requires": ["cfg.x", "cfg.y", "env.inputs"],
                }
            },
        }
        for x0, y0, wx, wy in [
            (0, 0, 1, 4),
            (0, 0, 5, 1),
            (3, -1, 1, 2),
            (-1, 1, 4, 3),
            (2, 3, 1, 1),
        ]:
            self.config.update(x=x0, y=y0)
            with self.subTest(initial=self.config.copy(), weights=(wx, wy)):
                candidates = [
                    (wx * abs(x - x0) + wy * abs(y - y0), x, y)
                    for x, y in itertools.product(range(-2, 4), repeat=2)
                    if all((x + y >= i and x != 2) or x == -2 for i in range(5))
                ]
                answer = repair(
                    self.load(), GOAL, [Parameter("x", -2, 3, wx), Parameter("y", -2, 3, wy)]
                )
                self.assertEqual(answer["status"], "OPTIMAL")
                self.assertEqual(answer["cost"], min(candidates)[0])
                self.assertIn(
                    (
                        answer["cost"],
                        *[answer["parameters"][n]["suggested"] for n in ("x", "y")],
                    ),
                    candidates,
                )

    def test_preserve_original_after_silent_requirement_change(self):
        baseline = load_project(STORE / "project.json")
        self.data["premises"]["client.window"] = "1 <= delay <= 359"
        self.data["goals"]["cache.covers_window"]["claim"] = "ttl > 359"
        project = self.load()
        self.assertEqual(repair(project, GOAL, [TTL])["cost"], 0)
        result = repair(project, GOAL, [TTL], protect=baseline)
        self.assertEqual(result["status"], "OPTIMAL")
        self.assertEqual(result["parameters"]["ttl"]["suggested"], 721)
        self.assertEqual(result["initial"][GOAL], "VERIFIED")
        self.assertEqual(result["initial"]["baseline/" + GOAL], "REFUTED")
        self.assertGreaterEqual(result["counterexamples"]["baseline/" + GOAL]["delay"], 360)

    def test_reject_unit_mismatch_with_baseline(self):
        self.data["premises"]["cache.retention"]["unit"] = "seconds"
        with self.assertRaisesRegex(ValueError, "bindings"):
            repair(self.load(), GOAL, [TTL], protect=load_project(STORE / "project.json"))

    def test_alias_and_duplicate_controls(self):
        with self.assertRaisesRegex(ValueError, "exactly once"):
            repair(self.load(), GOAL, [TTL, TTL])
        self.data["variables"]["second"] = "int"
        self.data["premises"]["cache.alias"] = {
            **self.data["premises"]["cache.retention"],
            "variable": "second",
        }
        with self.assertRaisesRegex(ValueError, "multiple bindings"):
            repair(self.load(), GOAL, [TTL])

    def test_fixed_parameter_remains_fixed_in_protected_replay(self):
        self.data["variables"]["extra"] = "int"
        self.data["premises"]["cache.extra"] = {
            "variable": "extra",
            "file": "config.json",
            "key": "extra",
            "unit": "minutes",
        }
        self.data["goals"][GOAL]["requires"].append("cache.extra")
        self.data["goals"][GOAL]["claim"] = "delay + extra < ttl"
        self.config["extra"] = 0
        baseline = self.load()
        self.config["extra"] = 20
        self.data["goals"][GOAL]["claim"] = "delay < ttl"
        answer = repair(self.load(), GOAL, [TTL], protect=baseline)
        self.assertEqual(answer["parameters"]["ttl"]["suggested"], 741)

    def test_key_alias_through_symlink(self):
        self.data["variables"]["extra"] = "int"
        self.data["premises"]["cfg.alternate"] = {
            **self.data["premises"]["cache.retention"],
            "variable": "extra",
            "file": "alias.json",
        }
        (self.folder / "alias.json").symlink_to(self.folder / "config.json")
        with self.assertRaisesRegex(ValueError, "alias"):
            self.load()

    def test_out_of_bounds_proposal_cannot_pass(self):
        with patch("proofkiwi.repair.solve", return_value={"cache.retention": 1441}):
            result = repair(self.load(), GOAL, [TTL])
        self.assertEqual(result["status"], "UNKNOWN")
        self.assertNotIn("parameters", result)

    def test_cli_exhausted_budget_and_protected_path(self):
        self.load()
        with redirect_stdout(io.StringIO()) as output:
            result = main(
                [
                    "repair",
                    str(self.path),
                    GOAL,
                    "--allow",
                    "ttl=1:1440",
                    "--max-rounds",
                    "1",
                    "--protect",
                    str(STORE / "project.json"),
                    "--json",
                ]
            )
        self.assertEqual(result, 3)
        report = json.loads(output.getvalue())
        self.assertEqual(report["status"], "FEASIBLE")
        self.assertIn("baseline/" + GOAL, report["initial"])

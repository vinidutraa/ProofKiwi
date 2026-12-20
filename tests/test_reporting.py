import json
import shlex
from pathlib import Path
from unittest.mock import patch

import z3
from git_fixture import GOAL, STORE, GitFixture

from proofkiwi.reporting import markdown


class Review(GitFixture):
    def review(self, *args):
        return self.invoke("review", "--base", self.base, "--json", *args)

    def test_safe_config_matches_local_rerun(self):
        self.config["retention_minutes"] = 721
        head = self.commit()
        summary = self.external / "summary"
        code, report = self.review("--summary", summary)
        self.assertEqual((code, report["status"]), (0, "VERIFIED"))
        self.assertEqual(report["schema"], "proofkiwi-review/1")
        self.assertEqual(report["head"], head)
        self.assertEqual(summary.read_text(), markdown(report))
        self.commit()
        self.assertEqual(
            self.invoke(*shlex.split(report["reproduce"])[1:], "--json"), (code, report)
        )

    def test_regression_and_advisory(self):
        self.config["retention_minutes"] = 360
        self.commit()
        code, result = self.review()
        self.assertEqual((code, result["status"]), (1, "BLOCKED"))
        self.assertEqual(result["affected"], 2)
        for item in result["findings"]:
            self.assertEqual(item["candidate"], "REFUTED")
            self.assertEqual(item["witness"]["values"], {})
        advisory, report = self.review("--mode", "advisory")
        self.assertEqual((advisory, report["status"]), (0, "BLOCKED"))

    def test_both_verify_but_coverage_shrinks(self):
        project = STORE.parent / "short-window"
        self.data = json.loads((project / "project.json").read_text())
        self.config = json.loads((project / "config.json").read_text())
        self.commit()
        code, result = self.review("--show", "delay")
        self.assertEqual(code, 1)
        retry = next(i for i in result["findings"] if i["goal"] == GOAL)
        self.assertEqual(retry["domain"], "NARROWED")
        self.assertEqual(retry["candidate"], "VERIFIED")
        values = retry["witness"]["values"]
        self.assertEqual(set(values), {"delay"})
        self.assertIn(values["delay"], range(360, 721))
        self.assertIn("NARROWED", markdown(result))

    def test_timeout_both_modes(self):
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            for mode, expected in [("enforce", 3), ("advisory", 0)]:
                code, report = self.review("--mode", mode)
                self.assertEqual((code, report["status"]), (expected, "UNKNOWN"))

    def test_unavailable_base_fails_closed(self):
        code, result = self.invoke("review", "--base", "f" * 40, "--mode", "advisory", "--json")
        self.assertEqual((code, result["status"]), (2, "INVALID"))
        self.assertIn("f" * 40, result["reproduce"])

    def test_private_goals_and_errors_are_withheld(self):
        secret = "never_publish_this"
        self.data["goals"]["new." + secret] = {"claim": "True", "requires": []}
        self.commit()
        for expected in (1, 2):
            code, result = self.review()
            self.assertEqual(code, expected)
            self.assertNotIn(secret, json.dumps(result) + markdown(result))
            self.data["goals"][GOAL]["claim"] = secret
            self.commit()

    def test_invalid_show_or_path_cannot_inject_commands(self):
        for key in ("--project", "--show", "--head"):
            code, report = self.review(key, "abc; echo SECRET")
            self.assertEqual(code, 2)
            self.assertNotIn("SECRET", markdown(report))

    def test_inconsistent_context_blocks_both_modes(self):
        self.data["premises"]["client.window"] = "delay < 0"
        self.commit()
        for mode in ("enforce", "advisory"):
            code, report = self.review("--mode", mode)
            self.assertEqual((code, report["status"]), (2, "INVALID"))

    def test_normalized_manifest_cannot_turn_into_a_flag(self):
        code, report = self.review("--project", "./--flag.json")
        self.assertEqual(code, 2)
        self.assertNotIn("reproduce", report)

    def test_policy_edit_is_explicit(self):
        Path(".proofkiwi").write_text("candidate")
        self.commit()
        code, result = self.review()
        self.assertEqual(code, 1)
        self.assertTrue(result["policy_changed"])
        self.assertIn("Protected policy changed", markdown(result))

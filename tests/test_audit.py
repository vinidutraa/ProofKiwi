import json
from pathlib import Path
from unittest.mock import patch

import z3
from git_fixture import GOAL, GitFixture

from proofkiwi.audit import audit


class SpecVeto(GitFixture):
    def review(self, **args):
        return audit(base=self.base, **args)

    def approval(self, **extra):
        record = {
            "schema": "specveto/1",
            "base": self.base,
            "head": self.git("rev-parse", "HEAD"),
            "project": "project.json",
            "goals": [GOAL],
            "reviewer": "maintainer",
            "reason": "approved migration",
            "expires": "2099-01-01T00:00:00Z",
            **extra,
        }
        path = self.external / "review.json"
        path.write_text(json.dumps(record))
        return path

    def test_freeze_and_equivalent_rewrite(self):
        code, record = self.invoke("freeze")
        self.assertEqual(code, 0)
        self.assertEqual(record["base"], self.base)
        frozen = self.external / "record.json"
        frozen.write_text(json.dumps(record))
        self.data["goals"][GOAL]["claim"] = "delay <= ttl - 1"
        self.commit()
        Path("project.json").write_text("dirty")
        self.assertEqual(self.invoke("audit", "--frozen", frozen, "--json")[0], 0)
        record["goals"] = []
        frozen.write_text(json.dumps(record))
        self.assertEqual(self.invoke("audit", "--frozen", frozen, "--json")[0], 2)

    def test_no_freeze_of_failed_baseline(self):
        self.config["retention_minutes"] = 360
        self.commit()
        self.assertEqual(self.invoke("freeze")[0], 2)

    def test_lock_tampering_does_not_hide_narrowing(self):
        Path("project.proofkiwi.lock").write_text('{"status":"VERIFIED"}')
        self.data["premises"]["client.window"] = "1 <= delay <= 359"
        self.commit()
        result = self.review()
        self.assertEqual(result["blocked"], [GOAL])
        self.assertEqual(result["results"][GOAL]["candidate_check"], "VERIFIED")

    def test_symbolic_premise_cannot_make_tautology_pass(self):
        self.data["premises"]["cache.extra"] = "ttl > 720"
        self.data["goals"]["cache.covers_window"] = {
            "requires": ["cache.retention", "cache.extra"],
            "claim": "True",
        }
        self.commit()
        result = self.review()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIsNotNone(result["results"]["cache.covers_window"]["excluded_by_premises"])

    def test_policy_change_cannot_be_approved(self):
        folder = Path(".github/workflows")
        folder.mkdir(parents=True)
        (folder / "audit.yml").write_text("changed")
        self.commit()
        result = self.review(approval_file=self.approval(goals=[]))
        self.assertTrue(result["policy_changed"])
        self.assertEqual(result["status"], "BLOCKED")

    def test_binding_redirect(self):
        Path("shadow.json").write_text(json.dumps(self.config))
        self.data["premises"]["cache.retention"]["file"] = "shadow.json"
        self.commit()
        self.assertTrue(self.review()["results"][GOAL]["binding_changed"])

    def test_approval_is_scoped_to_exact_content(self):
        del self.data["goals"][GOAL]
        self.commit()
        self.assertEqual(self.review()["status"], "BLOCKED")
        auth = self.approval()
        self.assertEqual(self.review(approval_file=auth)["status"], "APPROVED")
        Path("notes").write_text("another change")
        self.commit()
        with self.assertRaisesRegex(ValueError, "exact revisions"):
            self.review(approval_file=auth)

    def test_reject_invalid_decisions(self):
        self.data["goals"][GOAL]["claim"] = "True"
        self.commit()
        for changes in [
            {"expires": "2000-01-01T00:00:00Z"},
            {"expires": "2099-01-01"},
            {"goals": []},
            {"base": "HEAD"},
            {"reason": " "},
            {"reviewer": ""},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.review(approval_file=self.approval(**changes))
        Path("inside.json").write_bytes(self.approval().read_bytes())
        with self.assertRaisesRegex(ValueError, "outside"):
            self.review(approval_file=Path("inside.json"))

    def test_cannot_waive_actual_candidate_failure(self):
        self.data["goals"][GOAL]["claim"] = "False"
        self.commit()
        self.assertEqual(self.review(approval_file=self.approval())["status"], "BLOCKED")

    def test_new_failing_goal_is_checked(self):
        self.data["goals"]["other.new"] = {"claim": "False", "requires": []}
        self.commit()
        result = self.review(approval_file=self.approval(goals=["other.new"]))
        self.assertEqual(result["status"], "BLOCKED")

    def test_missing_reference(self):
        self.assertEqual(self.invoke("audit", "--base", "missing", "--json")[0], 2)

    def test_timeout(self):
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.assertEqual(self.review()["status"], "UNKNOWN")

    def test_subdirectory_cannot_hide_policy(self):
        Path("child").mkdir()
        with (
            patch("proofkiwi.policy.git", return_value="child/"),
            self.assertRaisesRegex(ValueError, "root"),
        ):
            self.review()

    def test_git_symlink_refused(self):
        Path("shadow.json").write_text(json.dumps(self.config))
        Path("config.json").unlink()
        Path("config.json").symlink_to("shadow.json")
        self.git("add", "-A")
        self.git("commit", "-qm", "test symlink")
        with self.assertRaisesRegex(ValueError, "regular file"):
            self.review()

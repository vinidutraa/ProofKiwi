import io
import json
import os
import shutil
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import z3

from proofkiwi.cli import main
from proofkiwi.comparison import compare, example, relation
from proofkiwi.project import load_project
from proofkiwi.revisions import revision

STORE = Path(__file__).resolve().parents[1] / "examples" / "store"
GOAL = "orders.retry_safe"


class Comparison(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "candidate"
        self.folder.mkdir()
        for path in STORE.glob("*.json"):
            shutil.copy(path, self.folder)
        self.path = self.folder / "project.json"
        self.before = load_project(STORE / "project.json")
        self.data = json.loads(self.path.read_text())

    def changed(self, **mapping):
        self.path.write_text(json.dumps(self.data))
        return compare(self.before, load_project(self.path), mapping, 5000)

    def test_equivalent_integer_syntax(self):
        self.data["goals"][GOAL]["claim"] = "delay <= ttl - 1"
        result = self.changed()
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["results"][GOAL]["claim"]["kind"], "EQUIVALENT")

    def test_both_pass_but_coverage_lost(self):
        self.data["premises"]["client.window"] = "1 <= delay <= 359"
        self.data["goals"]["cache.covers_window"]["claim"] = "ttl > 359"
        (self.folder / "config.json").write_text('{"retention_minutes":360}')
        r = self.changed()["results"][GOAL]
        self.assertEqual(r["status"], "REFUTED")
        self.assertIsNone(r["counterexamples"]["candidate"])
        self.assertIsNone(r["counterexamples"]["baseline"])
        self.assertGreaterEqual(r["domain"]["old_only"]["delay"], 360)
        self.assertEqual(r["counterexamples"]["replay"]["ttl"], 360)

    def test_promise_directions(self):
        for claim, kind in [
            ("delay <= ttl", "WEAKENED"),
            ("delay + 1 < ttl", "STRENGTHENED"),
            ("delay == ttl", "INCOMPARABLE"),
        ]:
            self.data["goals"][GOAL]["claim"] = claim
            r = self.changed()["results"][GOAL]
            self.assertEqual(r["claim"]["kind"], kind)
            if kind == "WEAKENED":
                w = r["claim"]["new_only"]
                self.assertEqual(w["delay"], w["ttl"])

    def test_domains(self):
        for window, kind in [
            ("1 <= delay <= 800", "EXPANDED"),
            ("2 <= delay <= 800", "INCOMPARABLE"),
        ]:
            self.data["premises"]["client.window"] = window
            self.assertEqual(self.changed()["results"][GOAL]["domain"]["kind"], kind)
        self.data["premises"]["client.window"] = "delay > 720"
        self.assertEqual(self.changed()["results"][GOAL]["status"], "REVIEW")

    def test_added_removed(self):
        goals = self.data["goals"]
        goals["orders.added"] = goals.pop(GOAL)
        result = self.changed()
        self.assertEqual(result["status"], "REFUTED")
        self.assertEqual(result["results"][GOAL]["status"], "REMOVED")
        self.assertEqual(result["results"]["orders.added"]["status"], "ADDED")

    def test_unused_removal_preserves_other_findings(self):
        self.data["variables"]["legacy"] = "int"
        self.path.write_text(json.dumps(self.data))
        self.before = load_project(self.path)
        del self.data["variables"]["legacy"]
        self.assertEqual(self.changed()["status"], "VERIFIED")
        self.data["goals"][GOAL]["claim"] = "delay <= ttl"
        self.assertEqual(self.changed()["results"][GOAL]["status"], "REFUTED")

    def test_deleted_premise_input_only_affects_dependent_goals(self):
        self.data["variables"]["legacy"] = "int"
        self.data["premises"]["client.positive"] = "delay > 0 and legacy > 0"
        self.path.write_text(json.dumps(self.data))
        self.before = load_project(self.path)
        del self.data["variables"]["legacy"]
        self.data["premises"]["client.positive"] = "delay > 0"
        goals = self.changed()["results"]
        self.assertEqual(goals[GOAL]["status"], "REVIEW")
        self.assertEqual(goals["tenant.active_only"]["status"], "VERIFIED")

    def test_explicit_rename(self):
        self.data = json.loads(json.dumps(self.data).replace("delay", "elapsed"))
        self.assertEqual(self.changed()["status"], "REVIEW")
        self.assertEqual(self.changed(delay="elapsed")["status"], "VERIFIED")
        with self.assertRaises(ValueError):
            self.changed(delay="ttl")

    def test_retyped_or_changed_units(self):
        self.data["premises"]["cache.retention"]["unit"] = "hours"
        self.assertEqual(self.changed()["status"], "REVIEW")
        self.data["variables"]["unused"] = "bool"
        self.path.write_text(json.dumps(self.data))
        self.before = load_project(self.path)
        self.data["variables"]["unused"] = "int"
        self.assertEqual(self.changed()["status"], "REVIEW")

    def test_empty_witness_and_unknown(self):
        self.assertEqual(example(z3.BoolVal(True), 5000), {})
        self.assertEqual(relation(z3.BoolVal(True), z3.BoolVal(False), 5000)["old_only"], {})
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.assertEqual(self.changed()["status"], "UNKNOWN")

    def test_directories(self):
        with redirect_stdout(io.StringIO()) as out:
            code = main(["diff", str(STORE), str(self.folder), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["status"], "VERIFIED")
        with self.assertRaises(ValueError):
            revision(str(STORE), "../project.json")

    def test_git_comparison_keeps_dirty_worktree(self):
        def git(*args):
            return subprocess.check_output(
                [
                    "git",
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=test@example.com",
                    "-c",
                    "commit.gpgsign=false",
                    *args,
                ],
                cwd=self.root,
                text=True,
            ).strip()

        git("init", "-q")
        git("add", "candidate")
        git("commit", "-qm", "before")
        baseline = git("rev-parse", "HEAD")
        config = self.folder / "config.json"
        config.write_text('{"retention_minutes":360}')
        git("commit", "-qam", "after")
        after = git("rev-parse", "HEAD")
        config.write_text("uncommitted")
        cwd = os.getcwd()
        try:
            os.chdir(self.root)
            with redirect_stdout(io.StringIO()) as output:
                code = main(
                    ["diff", "HEAD~1", "HEAD", "--project", "candidate/project.json", "--json"]
                )
            result = json.loads(output.getvalue())
            self.assertEqual(code, 1)
            self.assertEqual(result["revisions"], [baseline, after])
            self.assertEqual(result["results"][GOAL]["counterexamples"]["replay"]["ttl"], 360)
            with self.assertRaises(ValueError):
                revision("--help", "project.json")
        finally:
            os.chdir(cwd)
        self.assertEqual(config.read_text(), "uncommitted")
        self.assertEqual(after, git("rev-parse", "HEAD"))

    def test_configuration_cannot_hide_narrowed_coverage(self):
        self.data["premises"]["client.window"] = "1 <= delay < ttl"
        self.path.write_text(json.dumps(self.data))
        self.before = load_project(self.path)
        (self.folder / "config.json").write_text('{"retention_minutes":900}')
        result = self.changed()["results"][GOAL]
        self.assertEqual(result["domain"]["kind"], "NARROWED")
        self.assertGreaterEqual(result["domain"]["old_only"]["delay"], 900)

    def test_impossible_input_is_not_a_success(self):
        self.data["premises"]["client.window"] = "False"
        self.assertEqual(self.changed()["status"], "INCONSISTENT")

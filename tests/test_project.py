import io
import json
import shutil
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import z3

from proofkiwi.analysis import explain, impact, verify_project
from proofkiwi.cli import main
from proofkiwi.project import load_project

STORE = Path(__file__).resolve().parents[1] / "examples" / "store"
RETRY = "orders.retry_safe"
CACHE = "cache.covers_window"
TENANT = "tenant.active_only"
TTL = "cache.retention"


class GhostPremise(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        folder = Path(work.name) / "store"
        folder.mkdir()
        for source in STORE.glob("*.json"):
            shutil.copy(source, folder)
        self.project = folder / "project.json"
        self.config = folder / "config.json"
        self.lock = folder / "project.proofkiwi.lock"
        self.data = json.loads(self.project.read_text())

    def write(self):
        self.project.write_text(json.dumps(self.data))

    def ttl(self, value):
        self.config.write_text(json.dumps({"retention_minutes": value}))

    def verify(self, incremental=True):
        return verify_project(self.project, 5000, incremental)

    def test_transitive_impact(self):
        report = impact(load_project(self.project), TTL)
        self.assertEqual(report["paths"], [[TTL, CACHE], [TTL, CACHE, RETRY]])
        self.assertEqual(report["source"]["unit"], "minutes")
        self.assertEqual(report["source"]["kind"], "extracted")

    def test_minimal_support(self):
        report = explain(load_project(self.project), RETRY, 5000)
        self.assertEqual(
            report["support"], {"status": "MINIMAL", "premises": [TTL, "client.window"]}
        )
        self.assertEqual(report["sources"]["client.positive"]["kind"], "declared")

    def test_tautology_has_empty_support(self):
        self.data["goals"][RETRY]["claim"] = "True"
        self.write()
        report = explain(load_project(self.project), RETRY, 5000)
        self.assertEqual(report["support"]["premises"], [])

    def test_stale_does_not_mean_refuted(self):
        self.verify()
        self.ttl(1080)
        results = self.verify()["results"]
        for goal in (RETRY, CACHE):
            self.assertEqual(results[goal]["previous_evidence"], "STALE")
            self.assertEqual(results[goal]["status"], "VERIFIED")
        self.assertEqual(results[TENANT]["evidence"], "REUSED")

    def test_incremental_matches_fresh_across_boundary(self):
        for ttl in (1440, 1080, 720, 721, 360, 1, 1440):
            with self.subTest(ttl=ttl):
                self.ttl(ttl)
                cached = self.verify()["results"]
                fresh = self.verify(False)["results"]
                for goal in cached:
                    self.assertEqual(cached[goal]["status"], fresh[goal]["status"])
                if ttl <= 720:
                    witness = cached[RETRY]["counterexample"]
                    self.assertTrue(ttl <= witness["delay"] <= 720)
                    self.assertEqual(set(witness), {"delay", "ttl"})

    def test_failing_goals_never_become_axioms(self):
        self.data["goals"][CACHE]["claim"] = "False"
        self.data["goals"][RETRY]["claim"] = "False"
        self.write()
        self.assertEqual(self.verify()["results"][RETRY]["status"], "REFUTED")
        self.assertNotIn("counterexample", self.lock.read_text())
        self.assertEqual(self.verify()["results"][RETRY]["evidence"], "RECHECKED")

    def test_cache_is_opt_in(self):
        self.verify()
        self.assertEqual(self.verify(False)["results"][TENANT]["evidence"], "RECHECKED")

    def test_whitespace_does_not_recheck(self):
        self.verify()
        self.data["goals"][RETRY]["claim"] = "  delay  <  ttl "
        self.write()
        with patch("proofkiwi.analysis.check", side_effect=AssertionError):
            self.assertEqual(self.verify()["status"], "VERIFIED")

    def test_solver_change_invalidates_each_goal(self):
        self.verify()
        with patch.object(z3, "get_full_version", return_value="another solver"):
            results = self.verify()["results"]
        self.assertTrue(all(r["previous_evidence"] == "STALE" for r in results.values()))

    def test_unknown_is_retried(self):
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.assertEqual(self.verify()["status"], "UNKNOWN")
        self.assertEqual(self.verify()["results"][RETRY]["evidence"], "RECHECKED")

    def test_corrupt_or_partial_lock_rebuilt(self):
        self.verify()
        original = self.lock.read_text()
        for invalid in [original[:30], original.replace("VERIFIED", "REFUTED"), "[]"]:
            self.lock.write_text(invalid)
            self.assertEqual(self.verify()["results"][RETRY]["evidence"], "NEW")

    def test_rejected_input_preserves_prior_lock(self):
        self.verify()
        previous = self.lock.read_bytes()
        self.data["goals"][CACHE]["requires"] = [RETRY]
        self.write()
        with self.assertRaisesRegex(ValueError, "cycle"):
            self.verify()
        self.assertEqual(self.lock.read_bytes(), previous)

    def test_removed_nodes_reported(self):
        self.verify()
        del self.data["goals"][TENANT]
        self.write()
        self.assertEqual(self.verify()["removed"], [TENANT])

    def test_reject_missing_dependency(self):
        del self.data["premises"][TTL]
        self.write()
        with self.assertRaisesRegex(ValueError, "missing requirements"):
            self.verify()

    def test_no_external_config(self):
        external = self.project.parents[1] / "external.json"
        external.write_text(self.config.read_text())
        self.config.unlink()
        self.config.symlink_to(external)
        with self.assertRaisesRegex(ValueError, "inside the project"):
            self.verify()

    def test_inconsistent_closure(self):
        self.data["premises"]["client.positive"] = "delay < 0"
        self.write()
        report = self.verify()
        self.assertEqual(report["status"], "INCONSISTENT")
        self.assertEqual(report["results"][CACHE]["status"], "VERIFIED")

    def test_commands(self):
        for command, args, code in [
            ("impact", [TTL], 0),
            ("impact", ["missing"], 2),
            ("explain", [RETRY], 0),
            ("explain", [TTL], 2),
            ("verify", [], 0),
            ("verify", ["--incremental"], 0),
        ]:
            with (
                self.subTest(command=command, args=args),
                redirect_stdout(io.StringIO()) as stream,
            ):
                self.assertEqual(main([command, str(self.project), *args, "--json"]), code)
                self.assertIsInstance(json.loads(stream.getvalue()), dict)

    def test_history_preserves_changes_without_duplicates(self):
        self.verify()
        self.verify()
        self.ttl(360)
        self.verify()
        self.verify()
        self.ttl(721)
        self.verify()
        with redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(main(["history", str(self.project), RETRY, "--json"]), 0)
            entries = json.loads(stream.getvalue())["history"]
        self.assertEqual([e["status"] for e in entries], ["VERIFIED", "REFUTED", "VERIFIED"])

    def test_symlink_lock_is_never_written(self):
        original = self.config.read_bytes()
        self.lock.symlink_to(self.config)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.verify()
        self.assertEqual(self.config.read_bytes(), original)

    def test_reject_duplicate_config_fields(self):
        self.config.write_text('{"retention_minutes": 360, "retention_minutes": 1440}')
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.verify()

    def test_minimization_timeout_never_claims_minimality(self):
        with patch.object(z3.Solver, "check", side_effect=[z3.sat, z3.unsat, z3.unknown]):
            report = explain(load_project(self.project), RETRY, 5000)
            self.assertEqual(report["support"]["status"], "UNKNOWN")
            self.assertNotIn("premises", report["support"])

    def test_missing_config_does_not_reuse_cache(self):
        self.verify()
        self.config.unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()

    def test_new_source_with_same_value_marks_dependents_stale(self):
        self.verify()
        alternate = self.config.with_name("other.json")
        shutil.copy(self.config, alternate)
        self.data["premises"][TTL]["file"] = alternate.name
        self.write()
        result = self.verify()["results"]
        self.assertEqual(result[RETRY]["previous_evidence"], "STALE")
        self.assertEqual(result[TENANT]["evidence"], "REUSED")

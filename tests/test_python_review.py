"""Exercise registered definitions and public summaries in disposable Git histories."""

import json
import shlex
from pathlib import Path
from unittest.mock import patch

import z3
from git_fixture import STORE, GitFixture

from proofkiwi.python_review import markdown, registry

EXAMPLES = STORE.parent / "python"
SOURCE = (EXAMPLES / "retry.py").read_text()
RAW = (EXAMPLES / "retry.json").read_text()
TARGET = {"source": "retry.py", "function": "present", "contract": "rules.json"}
REGISTRY = {"schema": "proofkiwi-functions/1", "functions": [TARGET]}


class PythonReview(GitFixture):
    def setUp(self):
        super().setUp()
        self.manifest = Path(".proofkiwi/functions.json")
        self.manifest.parent.mkdir()
        self.manifest.write_text(json.dumps(REGISTRY))
        self.source = Path("retry.py")
        self.source.write_text(SOURCE)
        Path("rules.json").write_text(RAW)
        self.base = self.commit()

    def review(self, *options):
        return self.invoke("review-python", "--json", "--base", self.base, *options)

    def test_unchanged_definition_ignores_formatting_and_unregistered_code(self):
        self.source.write_text(
            "raise RuntimeError()\n"
            + SOURCE.replace("delay < ttl", "(delay<ttl)").replace("delay <= ttl", "secret()")
        )
        self.commit()
        code, result = self.review()
        self.assertEqual((code, result["status"]), (0, "NO_CHANGES"))
        self.assertEqual(result["findings"][0]["status"], "UNCHANGED")

    def test_equivalent_edit_only_rechecks_changed_candidate(self):
        self.manifest.write_text(
            json.dumps(dict(REGISTRY, functions=[TARGET, dict(TARGET, function="remaining")]))
        )
        self.base = self.commit()
        self.source.write_text(SOURCE.replace("delay < ttl", "ttl > delay"))
        head = self.commit()
        self.source.write_text("invalid local edit")
        code, result = self.review()
        self.assertEqual((code, result["head"], result["status"]), (0, head, "VERIFIED"))
        self.assertEqual([r["status"] for r in result["findings"]], ["VERIFIED", "UNCHANGED"])

    def test_counterexample_is_private_by_default_and_reproducible(self):
        self.source.write_text(SOURCE.replace("delay < ttl", "delay <= ttl"))
        self.commit()
        summary = self.external / "summary"
        code, report = self.review("--summary", summary)
        self.assertEqual((code, report["status"]), (1, "BLOCKED"))
        self.assertEqual(report["findings"][0]["witness"], {})
        self.assertEqual(report["findings"][0]["line"], 5)
        self.assertEqual(summary.read_text(), markdown(report))
        self.assertNotIn("360", summary.read_text().split("### Reproduce")[0])
        code, report = self.review("--show", "delay", "--mode", "advisory")
        self.assertEqual((code, report["status"]), (0, "BLOCKED"))
        self.assertEqual(report["findings"][0]["witness"], {"delay": 360})
        self.commit()
        self.assertEqual(
            self.invoke(*shlex.split(report["reproduce"])[1:], "--json"), (code, report)
        )

    def test_weakening_contract_or_emptying_registry_cannot_hide_regression(self):
        self.source.write_text(SOURCE.replace("delay < ttl", "delay <= ttl"))
        Path("rules.json").write_text(RAW.replace("delay < ttl", "delay <= ttl"))
        self.manifest.write_text("secret")
        self.commit()
        code, report = self.review()
        self.assertEqual(code, 1)
        self.assertTrue(report["policy_changed"])
        self.assertEqual(report["findings"][0]["status"], "REFUTED")
        self.assertNotIn("secret", json.dumps(report))

    def test_protect_contract_outside_registry_directory_even_without_body_edit(self):
        Path("rules.json").unlink()
        self.commit()
        code, report = self.review()
        self.assertEqual(code, 1)
        self.assertTrue(report["policy_changed"])

    def test_signature_change_blocks_even_when_named_parameters_verify(self):
        self.source.write_text(SOURCE.replace("delay: int, ttl: int", "ttl: int, delay: int"))
        self.commit()
        code, report = self.review()
        self.assertEqual(code, 1)
        self.assertTrue(report["findings"][0]["signature_changed"])
        self.assertEqual(report["findings"][0]["status"], "VERIFIED")

    def test_removed_ambiguous_invalid_and_unsupported_targets(self):
        for edit, status in [
            ("", "UNAVAILABLE"),
            ("def secret(", "UNAVAILABLE"),
            (SOURCE * 2, "UNAVAILABLE"),
            (SOURCE.replace("delay < ttl", "secret()"), "UNSUPPORTED"),
        ]:
            with self.subTest(status=status):
                self.source.write_text(edit)
                self.commit()
                code, report = self.review()
                self.assertEqual(code, 1)
                self.assertEqual(report["findings"][0]["status"], status)
                self.assertNotIn("secret", json.dumps(report))

    def test_policy_change_blocks_unchanged_functions(self):
        workflow = Path(".github/workflows/check.yml")
        workflow.parent.mkdir(parents=True)
        workflow.write_text("changed")
        self.commit()
        code, result = self.review()
        self.assertEqual(code, 1)
        self.assertTrue(result["policy_changed"])

    def test_invalid_public_options_and_unknown_commit(self):
        for args in [
            ("--head", "missing"),
            ("--show", "secret|s"),
            ("--manifest", "../a.json"),
            ("--timeout-ms", 0),
        ]:
            code, report = self.review("--mode", "advisory", *args)
            self.assertEqual((code, report["status"]), (2, "INVALID"))
            self.assertNotIn("secret", json.dumps(report))

    def test_symlink_is_never_followed(self):
        self.source.unlink()
        self.source.symlink_to(EXAMPLES / "retry.py")
        self.commit()
        self.assertEqual(self.review()[0], 1)

    def test_invalid_base_and_unknown_solver(self):
        with patch.object(z3.Solver, "check", return_value=z3.unknown):
            self.assertEqual(self.review()[0], 3)
            self.assertEqual(self.review("--mode", "advisory")[0], 0)
        self.source.write_text(SOURCE.replace("delay < ttl", "delay <= ttl"))
        self.base = self.commit()
        self.assertEqual(self.review("--mode", "advisory")[0], 2)

    def test_registry_rejects_unsafe_or_ambiguous_inputs(self):
        for entries in (
            [],
            [TARGET] * 51,
            [TARGET, dict(TARGET, source="./retry.py")],
            [None],
            [dict(TARGET, source="../x.py")],
            [dict(TARGET, function="X.y.z")],
            [dict(TARGET, contract="a|b.json")],
            [dict(TARGET, source="a.txt")],
        ):
            with self.assertRaises(ValueError):
                registry(json.dumps(dict(REGISTRY, functions=entries)))
        with self.assertRaises(ValueError):
            registry('{"schema":null,' + json.dumps(REGISTRY)[1:])

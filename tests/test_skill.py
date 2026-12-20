"""Exercise the portable skill in both project layouts with the installed CLI."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from git_fixture import GOAL, STORE, GitFixture

SKILL = Path(__file__).resolve().parents[1] / "skills" / "proofkiwi"
SCRIPT = Path("scripts") / "guard.py"


class SkillTests(GitFixture):
    def guard(self, *args, code=0, script=SKILL / SCRIPT):
        proc = subprocess.run(
            [sys.executable, "-I", str(script), *args],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(proc.returncode, code, proc.stderr + proc.stdout)
        report = json.loads(proc.stdout)
        self.assertEqual(report["schema"], "proofkiwi-agent/1")
        return report

    def after(self, head, code, script=SKILL / SCRIPT):
        return self.guard(
            "after",
            "--base",
            self.base,
            "--head",
            head,
            "--project",
            "project.json",
            code=code,
            script=script,
        )

    def scenario(self, folder):
        installed = Path(folder) / "skills" / "proofkiwi"
        shutil.copytree(SKILL, installed)
        script = installed / SCRIPT
        locations = self.guard("discover", "--base", self.base, script=script)
        self.assertEqual(locations["projects"], ["project.json"])
        plan = self.guard(
            "plan",
            "--base",
            self.base,
            "--project",
            "project.json",
            "--node",
            "cache.retention",
            script=script,
        )
        self.assertEqual(set(plan["goals"]), {"cache.covers_window", GOAL})
        self.assertEqual(plan["premises"]["client.window"], "1 <= delay <= 720")
        self.assertEqual(plan["premises"]["cache.retention"]["variable"], "ttl")

        self.config["retention_minutes"] = 360
        regression = self.after(self.commit(), 1, script)
        self.assertEqual(regression["audit"]["results"][GOAL]["candidate_check"], "REFUTED")
        code, fix = self.invoke(
            "repair", "project.json", GOAL, "--allow", "ttl=1:1440", "--json"
        )
        self.assertEqual((code, fix["status"]), (0, "OPTIMAL"))
        self.config["retention_minutes"] = fix["parameters"]["ttl"]["suggested"]
        self.assertEqual(self.config["retention_minutes"], 721)
        self.assertEqual(self.after(self.commit(), 0, script)["status"], "VERIFIED")

        short = STORE.parent / "short-window"
        self.data = json.loads((short / "project.json").read_text())
        self.config = json.loads((short / "config.json").read_text())
        before = self.commit()
        report = self.after(before, 1, script)
        retry = report["audit"]["results"][GOAL]
        self.assertEqual(retry["candidate_check"], "VERIFIED")
        self.assertEqual(retry["domain"]["kind"], "NARROWED")
        self.assertIn(retry["counterexamples"]["replay"]["delay"], range(360, 721))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("rev-parse", "HEAD"), before)

    def test_codex_layout(self):
        self.scenario(".agents")

    def test_claude_layout(self):
        self.scenario(".claude")

    def test_uncommitted_and_moved_head_are_stale(self):
        Path("config.json").write_text("{}")
        self.assertEqual(self.after(self.base, 2)["status"], "STALE")
        self.commit()
        self.assertEqual(self.after(self.base, 2)["status"], "STALE")

    def test_missing_and_invalid_contract(self):
        Path("project.json").write_text("{")
        self.git("add", "project.json")
        self.git("commit", "-qm", "invalid manifest")
        head = self.git("rev-parse", "HEAD")
        report = self.guard("discover", "--base", head, code=2)
        self.assertEqual(report["status"], "NO_CONTRACT")
        self.assertEqual(report["skipped"], 1)
        self.assertEqual(self.after(head, 2)["status"], "INVALID")

    def test_uncovered_premise_and_mutable_base(self):
        self.data["premises"]["unused.flag"] = "active"
        head = self.commit()
        report = self.guard(
            "plan", "--base", head, "--project", "project.json", "--node", "unused.flag", code=2
        )
        self.assertEqual(report["status"], "NO_COVERAGE")
        self.assertEqual(self.guard("discover", "--base", "HEAD", code=2)["status"], "INVALID")

    def test_timeout_and_incompatible_evidence(self):
        spec = importlib.util.spec_from_file_location("guard", SKILL / SCRIPT)
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
        args = [
            "guard",
            "after",
            "--base",
            self.base,
            "--head",
            self.base,
            "--project",
            "project.json",
        ]
        with (
            patch.object(sys, "argv", args),
            patch("builtins.print") as log,
            patch.object(guard, "run") as run,
        ):
            run.side_effect = subprocess.TimeoutExpired("proofkiwi", 180)
            self.assertEqual(guard.main(), 3)
            self.assertEqual(json.loads(log.call_args.args[0])["status"], "UNKNOWN")
            run.side_effect = None
            for malformed in ("null", "[]", '{"status":"VERIFIED"}', "invalid"):
                run.return_value = subprocess.CompletedProcess([], 0, malformed)
                self.assertEqual(guard.main(), 2)
                self.assertEqual(json.loads(log.call_args.args[0])["status"], "INVALID")

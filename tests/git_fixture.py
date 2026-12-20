"""Small isolated repository shared by the audit and reporting integration suites."""

import io
import json
import os
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from proofkiwi.cli import main

STORE = Path(__file__).resolve().parents[1] / "examples" / "store"
GOAL = "orders.retry_safe"


class GitFixture(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.external = Path(temp.name).resolve()
        self.root = self.external / "work"
        self.root.mkdir()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        self.git("init", "-q")
        self.data = json.loads((STORE / "project.json").read_text())
        self.config = {"retention_minutes": 1440}
        self.base = self.commit()

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.email=test@example.org",
                "-c",
                "user.name=Tester",
                "-c",
                "commit.gpgSign=false",
                *args,
            ],
            text=True,
        ).strip()

    def commit(self):
        Path("project.json").write_text(json.dumps(self.data))
        Path("config.json").write_text(json.dumps(self.config))
        self.git("add", "-f", ".")
        self.git("commit", "-qm", "fixture", "--allow-empty")
        return self.git("rev-parse", "HEAD")

    def invoke(self, *args):
        with redirect_stdout(io.StringIO()) as stream:
            code = main(list(map(str, args)))
        return code, json.loads(stream.getvalue())

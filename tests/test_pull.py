"""Exercise the workflow's Git transport with a local pull request ref."""

import os
import shutil
import subprocess
import textwrap
import unittest
from pathlib import Path

from git_fixture import GitFixture

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/proofkiwi.yml"


@unittest.skipUnless(shutil.which("bash") and WORKFLOW.exists(), "needs a GitHub checkout")
class PullRequest(GitFixture):
    def test_fetch_exact_pr_without_checkout_and_reject_stale_head(self):
        fetch = WORKFLOW.read_text().split("name: Fetch both commits")[1]
        script = textwrap.dedent(fetch.split("run: |\n")[1].split("\n      - ")[0])
        remote = self.external / "repo.git"
        self.git("init", "--bare", "-q", str(remote))
        Path("candidate.py").write_text("raise SystemExit(1)")
        head = self.commit()
        self.git("push", "-q", str(remote), "HEAD:refs/pull/7/head")
        for expected, current in [(0, head), (1, self.base)]:
            temp = self.external / current
            temp.mkdir()
            env = {
                "PATH": os.environ["PATH"],
                "GITHUB_SERVER_URL": self.external.as_uri(),
                "GITHUB_REPOSITORY": "repo",
                "RUNNER_TEMP": str(temp),
                "READ_TOKEN": "dummy",
                "PR_NUMBER": "7",
                "BASE": self.base,
                "HEAD": current,
            }
            proc = subprocess.run(["bash", "-c", script], env=env, capture_output=True)
            self.assertEqual(proc.returncode, expected, proc.stderr)
            repo = temp / "input"
            self.assertEqual(list(repo.iterdir()), [repo / ".git"])
            self.assertEqual(self.git("-C", str(repo), "rev-parse", "FETCH_HEAD"), head)

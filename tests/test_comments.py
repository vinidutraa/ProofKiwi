"""Run the optional publisher with a fake GitHub CLI and no network."""

import os
import shutil
import subprocess
import textwrap
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

TEMPLATE = Path(__file__).resolve().parents[1] / "examples" / "github" / "comment.yml"


@unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "needs Bash and jq")
class CommentPublisher(unittest.TestCase):
    def test_create_update_and_stale_run(self):
        script = textwrap.dedent(TEMPLATE.read_text().split("run: |\n")[1])
        with TemporaryDirectory() as tmp:
            cli = Path(tmp) / "gh"
            cli.write_text(
                """#!/bin/bash
case "$*" in
  *--jq*) echo "$CURRENT" ;;
  *--paginate*) cat comments ;;
  *POST*|*PATCH*) echo "$*" >> writes ;;
  *) exit 1 ;;
esac
"""
            )
            cli.chmod(0o700)
            env = {
                "PATH": tmp + os.pathsep + os.environ["PATH"],
                "PR": "123",
                "RUN_ID": "99",
                "GITHUB_SERVER_URL": "https://github.com",
                "GITHUB_REPOSITORY": "owner/repo",
                "SHA": "a" * 40,
                "CURRENT": "a" * 40,
            }

            def publish():
                subprocess.run(["bash", "-c", script], env=env, cwd=tmp, check=True)

            comments = Path(tmp) / "comments"
            comments.write_text(
                '[[{"user":{"login":"visitor"},"id":1,"body":"<!-- proofkiwi-review/1 -->"}]]'
            )
            publish()
            comments.write_text(
                '[[],[{"user":{"login":"github-actions[bot]"},"id":42,"body":"<!-- proofkiwi-review/1 -->"}]]'
            )
            publish()
            env["CURRENT"] = "b" * 40
            publish()
            writes = (Path(tmp) / "writes").read_text().splitlines()
            self.assertEqual(len(writes), 2)
            self.assertIn("POST repos/owner/repo/issues/123/comments", writes[0])
            self.assertIn("PATCH repos/owner/repo/issues/comments/42", writes[1])

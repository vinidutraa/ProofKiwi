"""Optional integration test for installed clients. Sends no prompts or API keys."""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Timer

SKILL = Path(__file__).resolve().parents[1] / "skills" / "proofkiwi"


class ClientDiscovery(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name)
        (home / ".codex").mkdir()
        self.repo = home / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(home),
            "CODEX_HOME": str(home / ".codex"),
            "CLAUDE_CONFIG_DIR": str(home / ".claude"),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "ANTHROPIC_BASE_URL": "http://127.0.0.1:1",
            "ANTHROPIC_API_KEY": "local-discovery-only",
        }

    def request(self, folder, command, messages, key, expected):
        shutil.copytree(SKILL, self.repo / folder / "skills" / "proofkiwi")
        with subprocess.Popen(
            command,
            cwd=self.repo,
            env=self.env,
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
        ) as process:
            timer = Timer(30, process.kill)
            timer.start()
            try:
                for message in messages:
                    process.stdin.write(json.dumps(message) + "\n")
                process.stdin.flush()
                for line in process.stdout:
                    response = json.loads(line)
                    if response.get(key) == expected:
                        return response
                self.fail("Client closed before discovery completed")
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                timer.cancel()

    def test_codex(self):
        messages = [
            {
                "id": 1,
                "method": "initialize",
                "params": {"clientInfo": {"name": "discovery", "version": "1.0"}},
            },
            {"method": "initialized", "params": {}},
            {
                "id": 2,
                "method": "skills/list",
                "params": {"cwds": [str(self.repo)], "forceReload": True},
            },
        ]
        reply = self.request(".agents", ["codex", "app-server"], messages, "id", 2)
        skills = reply["result"]["data"][0]["skills"]
        self.assertTrue(
            any(
                s["name"] == "proofkiwi" and s["enabled"] and s["scope"] == "repo"
                for s in skills
            )
        )

    def test_claude(self):
        command = [
            "claude",
            "-p",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--verbose",
            "--no-session-persistence",
            "--strict-mcp-config",
        ]
        messages = [
            {"type": "control_request", "request_id": "1", "request": {"subtype": "initialize"}}
        ]
        reply = self.request(".claude", command, messages, "type", "control_response")
        commands = reply["response"]["response"]["commands"]
        self.assertTrue(
            any(c["name"] == "proofkiwi" and c["source"] == "project" for c in commands)
        )


if __name__ == "__main__":
    unittest.main()

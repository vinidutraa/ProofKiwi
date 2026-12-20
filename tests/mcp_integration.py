"""Exercise real stdio sessions with the official MCP client and an installed wheel."""

import asyncio
import json
import sys
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from git_fixture import GOAL, STORE, GitFixture
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def connect():
    params = StdioServerParameters(
        command=sys.executable, args=["-I", "-m", "proofkiwi", "mcp", "--root", str(Path.cwd())]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        yield client


class Integration(GitFixture):
    def test_cancel_does_not_end_session(self):
        asyncio.run(asyncio.wait_for(self.cancel(), 15))

    async def cancel(self):
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-m",
            "proofkiwi",
            "mcp",
            "--root",
            str(Path.cwd()),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )

        def send(method, params, number=None):
            msg = {"jsonrpc": "2.0", "method": method, "params": params}
            if number is not None:
                msg["id"] = number
            proc.stdin.write((json.dumps(msg) + "\n").encode())

        try:
            send(
                "initialize",
                {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "probe", "version": "1"},
                },
                1,
            )
            self.assertIn("result", json.loads(await proc.stdout.readline()))
            send("notifications/initialized", {})
            query = {"name": "verify", "arguments": {"path": "project.json"}}
            send("tools/call", query, 2)
            send("notifications/cancelled", {"requestId": 2})
            send("tools/call", query, 3)
            while True:
                response = json.loads(await proc.stdout.readline())
                if response.get("id") == 2:
                    self.assertNotIn("result", response)
                if response.get("id") == 3:
                    self.assertEqual(
                        response["result"]["structuredContent"]["report"]["status"], "VERIFIED"
                    )
                    break
            proc.stdin.close()
            self.assertEqual(await proc.wait(), 0)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()

    def test_read_only_sessions(self):
        for filename in ("retry.py", "retry.json"):
            Path(filename).write_bytes((STORE.parent / "python" / filename).read_bytes())
        Path("one.json").write_bytes((STORE.parent / "cache-regression.json").read_bytes())
        Path("malformed.json").write_text("PRIVATE_VALUE")
        Path("link.json").symlink_to(self.external / "secret.json")
        (self.external / "secret.json").write_bytes(Path("one.json").read_bytes())
        Path("large.json").write_text(
            json.dumps(
                {
                    "name": "x" * 50000,
                    "variables": {},
                    "assumptions": {},
                    "guarantees": {"ok": "True"},
                }
            )
        )
        self.config["retention_minutes"] = 360
        self.head = self.commit()
        asyncio.run(self.exercise())
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertFalse(Path("project.proofkiwi.lock").exists())

    async def exercise(self):
        async with connect() as client, connect() as other:
            tools = (await client.list_tools()).tools
            self.assertEqual(
                {t.name for t in tools},
                {"verify", "check", "impact", "repair", "diff", "prove"},
            )
            self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
            args = {"path": "project.json"}
            a, b = await asyncio.gather(
                client.call_tool("verify", args),
                other.call_tool("verify", dict(args, revision=self.base)),
            )
            self.assertEqual(a.structuredContent["schema"], "proofkiwi-mcp/1")
            self.assertEqual(a.structuredContent["report"]["status"], "REFUTED")
            self.assertEqual(b.structuredContent["report"]["status"], "VERIFIED")
            witness = a.structuredContent["report"]["results"][GOAL]["counterexample"]
            self.assertIn(witness["delay"], range(360, 721))
            for tool, fields, cli in [
                (
                    "prove",
                    {"source": "retry.py", "path": "retry.json", "function": "off_by_one"},
                    ["prove", "retry.py", "retry.json", "--function", "off_by_one"],
                ),
                ("check", {"path": "one.json"}, ["check", "one.json"]),
                (
                    "impact",
                    dict(args, node="cache.retention"),
                    ["impact", "project.json", "cache.retention"],
                ),
                ("diff", dict(args, base=self.base), ["diff", self.base, self.head]),
                (
                    "repair",
                    dict(args, goal=GOAL, allow=["ttl=1:1440"]),
                    ["repair", "project.json", GOAL, "--allow", "ttl=1:1440"],
                ),
            ]:
                reply = await client.call_tool(tool, fields)
                self.assertFalse(reply.isError, reply.content)
                report = reply.structuredContent["report"]
                expected = self.invoke(*cli, "--json")[1]
                if tool == "impact":
                    self.assertEqual(report, expected)
                else:
                    self.assertEqual(report["status"], expected["status"])
                if tool == "repair":
                    self.assertEqual(report["parameters"]["ttl"]["suggested"], 721)

            for tool, fields in [
                ("approve", args),
                (
                    "prove",
                    {"path": "retry.json", "source": "../outside.py", "function": "present"},
                ),
                ("verify", dict(args, approval="PRIVATE_VALUE")),
                ("check", {"path": "../secret.json"}),
                ("check", {"path": "link.json"}),
                ("check", {"path": "malformed.json"}),
                ("check", {"path": "large.json"}),
                ("verify", dict(args, revision="HEAD")),
                ("verify", dict(args, revision="f" * 40)),
                ("verify", dict(args, timeout_ms=0)),
                ("verify", {"path": str(self.root / "project.json")}),
            ]:
                result = await client.call_tool(tool, fields)
                self.assertTrue(result.isError, tool)
                self.assertNotIn("PRIVATE_VALUE", str(result.content))
            Path("config.json").write_text("PRIVATE_VALUE")
            self.config["retention_minutes"] = 721
            self.commit()
            self.assertEqual(
                (await client.call_tool("verify", args)).structuredContent["revision"],
                self.head,
            )
        async with connect() as restarted:
            report = await restarted.call_tool("verify", args)
            self.assertEqual(report.structuredContent["report"]["status"], "VERIFIED")


if __name__ == "__main__":
    unittest.main()

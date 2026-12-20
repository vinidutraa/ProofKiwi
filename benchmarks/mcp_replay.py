"""Replay archived upstream observations over stdio, without network access."""

import ast
import asyncio
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class Bind(ast.NodeTransformer):
    def __init__(self, row):
        self.row = row

    def visit_Name(self, node):
        return ast.Constant(value=self.row[node.id])


def fixtures(root):
    data = json.loads(Path(__file__).with_name("results").joinpath("raw.json").read_text())
    for name, study in data["studies"].items():
        for sha, run in study["runs"].items():
            checks = {}
            for i, row in enumerate(study["inputs"]):
                bound = Bind(row).visit(ast.parse(run["model"], mode="eval"))
                checks[f"case_{i}"] = f"({ast.unparse(bound)}) == {run['outputs'][i]}"
                if len(checks) == 200 or i + 1 == len(study["inputs"]):
                    path = root / f"{name}-{sha[:8]}-{i}.json"
                    path.write_text(
                        json.dumps(
                            {
                                "name": name,
                                "variables": {},
                                "assumptions": {},
                                "guarantees": checks,
                            }
                        )
                    )
                    yield path.name, len(checks)
                    checks = {}


async def replay(root):
    batches = list(fixtures(root))
    for args in (["init", "-q"], ["add", "-f", "."], ["commit", "-qm", "observations"]):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=test@example.org",
                "-c",
                "commit.gpgSign=false",
                "-c",
                "core.hooksPath=/dev/null",
                *args,
            ],
            cwd=root,
            check=True,
        )
    params = StdioServerParameters(
        command=sys.executable, args=["-I", "-m", "proofkiwi", "mcp", "--root", str(root)]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        total = 0
        for path, n in batches:
            result = await client.call_tool("check", {"path": path})
            if result.isError:
                raise RuntimeError(f"Rejected batch {path}")
            report = result.structuredContent["report"]
            if report["status"] != "VERIFIED" or len(report["results"]) != n:
                raise ValueError(f"Mismatch in {path}")
            total += n
        print(f"{total} archived decisions verified across {len(batches)} MCP calls")


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        asyncio.run(replay(Path(directory)))

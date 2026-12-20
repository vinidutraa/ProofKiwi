"""MCP stdio transport. Keep every solver and Git query out of the event loop."""

from __future__ import annotations

import json
import os
import sys
from importlib.metadata import version
from pathlib import Path

import anyio
from jsonschema import Draft202012Validator
from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server

from .mcp_worker import SCHEMA
from .revisions import git, resolve

SHA = {"type": "string", "pattern": "^([a-f0-9]{40}|[a-f0-9]{64})$"}
PATH = {"type": "string", "minLength": 1, "maxLength": 512}
NAME = {"type": "string", "minLength": 1, "maxLength": 160}
TIMEOUT = {"type": "integer", "minimum": 1, "maximum": 5000}
ALLOW = {"type": "array", "minItems": 1, "maxItems": 8, "items": NAME}


def definition(name, description, required, optional=None):
    properties = {"path": PATH, "revision": SHA, **required, **(optional or {})}
    if name != "impact":
        properties["timeout_ms"] = TIMEOUT
    return types.Tool(
        name=name,
        description=description,
        annotations=types.ToolAnnotations(
            readOnlyHint=True, destructiveHint=False, openWorldHint=False, idempotentHint=True
        ),
        inputSchema={
            "$id": f"urn:proofkiwi:{name}:input:1",
            "type": "object",
            "properties": properties,
            "required": ["path", *required],
            "additionalProperties": False,
        },
        outputSchema={
            "$id": f"urn:proofkiwi:{name}:output:1",
            "type": "object",
            "properties": {
                "schema": {"const": SCHEMA},
                "revision": SHA,
                "tool": {"const": name},
                "report": {"type": "object"},
            },
            "required": ["schema", "revision", "tool", "report"],
            "additionalProperties": False,
        },
    )


TOOLS = {
    tool.name: tool
    for tool in (
        definition(
            "prove",
            "Check a committed Python body against a JSON contract.",
            {"source": PATH, "function": NAME},
        ),
        definition("check", "Check an individual JSON contract at a commit.", {}),
        definition("verify", "Verify all project goals without reading or writing a lock.", {}),
        definition("impact", "Trace a premise or goal to its dependents.", {"node": NAME}),
        definition("diff", "Compare project guarantees to a base commit.", {"base": SHA}),
        definition(
            "repair",
            "Suggest a bounded repair. Use NAME=MIN:MAX for each allowed variable.",
            {"goal": NAME, "allow": ALLOW},
            {"protect": PATH},
        ),
    )
}


def error(message: str):
    return types.CallToolResult(
        isError=True, content=[types.TextContent(type="text", text=message)]
    )


async def execute(name, args, tip):
    result = await anyio.run_process(
        [sys.executable, "-I", "-m", "proofkiwi.mcp_worker"],
        input=json.dumps([name, args, tip]).encode(),
        check=False,
    )
    if result.returncode == 2:
        return error("Invalid or unavailable input.")
    if result.returncode:
        return error("Query exceeded its limits or failed.")
    return [types.TextContent(type="text", text=result.stdout.decode("ascii"))], json.loads(
        result.stdout
    )


def server(tip: str):
    app = Server("proofkiwi", version=version("proofkiwi"))
    slots = anyio.CapacityLimiter(2)

    @app.list_tools()
    async def tools():
        return list(TOOLS.values())

    @app.call_tool(validate_input=False)
    async def call(name: str, arguments: dict):
        # Avoid echoing supplied values in schema errors. Cancellation propagates
        # through run_process, which terminates and reaps the per-request worker.
        try:
            if name not in TOOLS or not Draft202012Validator(TOOLS[name].inputSchema).is_valid(
                arguments
            ):
                return error("Invalid tool request.")
            with anyio.fail_after(15):
                async with slots:
                    return await execute(name, arguments, tip)
        except TimeoutError:
            return error("Query timed out.")
        except (OSError, ValueError, RuntimeError):
            return error("Query failed.")

    return app


class Frames:
    """Bound each newline-delimited JSON request before handing it to the SDK."""

    def __init__(self):
        self.stream = sys.stdin.buffer

    async def __aiter__(self):
        while True:
            line = await anyio.to_thread.run_sync(self.stream.readline, 16385)
            if not line or len(line) > 16384:
                return
            yield line.decode("utf8", errors="replace")


async def run(tip: str):
    app = server(tip)
    async with stdio_server(stdin=Frames()) as (incoming, outgoing):
        await app.run(incoming, outgoing, app.create_initialization_options())


def serve(root: Path) -> int:
    try:
        if os.name != "posix":
            raise ValueError("POSIX required")
        os.chdir(root)
        for key in list(os.environ):
            if key.startswith("GIT_"):
                del os.environ[key]
        os.environ.update(
            GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_TERMINAL_PROMPT="0"
        )
        if Path(git("rev-parse", "--show-toplevel").strip()).resolve() != Path.cwd():
            raise ValueError("Expected repository root")
        tip = resolve("HEAD")
    except (ValueError, OSError):
        print("Expected a readable POSIX Git repository root with a commit.", file=sys.stderr)
        return 2
    anyio.run(run, tip)
    return 0

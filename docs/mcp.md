# Local MCP server

Connect a trusted [Model Context Protocol](https://modelcontextprotocol.io/) client
to a reviewed Git repository. The optional server uses the Python MCP SDK over
stdio. It exposes six read-only operations and has no network listener.

## Start from a checkout

Use macOS or Linux with Python 3.10+ and Git. Install in a trusted environment
outside an untrusted checkout. From the ProofKiwi repository, run

```sh
python -m pip install '.[mcp]'
python -I -m proofkiwi mcp --root "$PWD"
```

The process waits for a client on stdin. For a client that accepts a JSON
server map, use absolute paths to the installed interpreter and the Git root.

```json
{
  "mcpServers": {
    "proofkiwi": {
      "command": "/path/to/venv/bin/python",
      "args": ["-I", "-m", "proofkiwi", "mcp", "--root", "/path/to/repository"]
    }
  }
}
```

## Ask a question

A client can call `repair` with these arguments in a ProofKiwi checkout.

```json
{
  "path": "examples/short-window/project.json",
  "goal": "orders.retry_safe",
  "allow": ["ttl=1:1440"],
  "protect": "examples/store/project.json"
}
```

The suggested TTL is 721. No file changes. Both manifests come from the
selected revision. A repair suggestion does not authorize a change.

| Tool | Input in addition to the relative JSON path | Report |
|---|---|---|
| `prove` | Single contract at `path`, relative Python `source`, `function` selector | [Function proof](python.md) and witness trace |
| `check` | Single contract at `path` | Per-guarantee verdicts and witnesses |
| `verify` | Project at `path` | Fresh goal checks, without lock access |
| `impact` | `node` | Source and downstream paths |
| `diff` | `base` full commit ID | Coverage, claims and replay against `revision` |
| `repair` | `goal`, `allow` array, optional `protect` path | Bounded repair with validation |

All tools accept `revision`, defaulting to the server's startup HEAD. Use
full lowercase commit IDs reachable from that snapshot for both revisions.
Restart to include new commits. Uncommitted files are invisible. The client
receives input and output schemas via `tools/list`. A successful call returns
`proofkiwi-mcp/1` in `schema`, the tool name, resolved revision and a CLI-shaped
`report`. Inspect the nested verdict. A valid counterexample is a successful
tool call. Invalid input and resource failures return a generic tool error.

## Boundaries

- Grant access only to a trusted local Git repository and its history.
  Git configuration, object storage and the installed interpreter must be
  trustworthy. The server reads regular committed JSON and Python blobs directly,
  rejecting symlinks, absolute paths and parent traversal. No checkout,
  approval, shell, write or arbitrary Git tool is exposed.
- Results can contain private witnesses and source metadata. Use a client
  authorized to read them. Diagnostics stay off protocol stdout.
- Each model has a 4 MiB input budget. Requests over 16 KiB close the stream.
  The compact structured result is limited to 48 KiB before protocol wrapping.
- Two active workers per server. Each call has 15 seconds including queueing,
  10 CPU seconds soft and 12 hard, plus 1 GiB virtual memory on Linux.
  Solver queries default to 3,000 ms, configurable with `timeout_ms` up to
  5,000 except for `impact`. Up to eight parameters can be varied. Request
  cancellation terminates the worker. A fresh process starts a new session.

## Test with the official client

```sh
python tests/mcp_integration.py -v
python -m benchmarks.mcp_replay
```

The replay checks 3,400 archived decisions from cachetools, HTTPX and Qinzora
in 19 requests, with input values bound in each formula. To rerun upstream
code, use the separate [live benchmark](../benchmarks/README.md).

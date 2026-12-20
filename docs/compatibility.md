# ProofKiwi 1.x compatibility

## Install a tagged build

Use Python 3.9+ for the core CLI, or Python 3.10+ on macOS or Linux for MCP.
Create a virtual environment first. These commands build the reviewed Git
tag into a local wheel and install it with its dependencies.

```sh
python -m pip wheel --wheel-dir wheels 'proofkiwi @ git+https://github.com/vinidutraa/ProofKiwi.git@v1.2.0'
python -m pip install --no-index --find-links wheels proofkiwi==1.2.0
proofkiwi --version
```

For development use `python -m pip install -e .` from the checkout. Use
`python -m pip install '.[mcp]'` to include the optional server.

## Upgrade from 0.x

1. Keep existing single-contract JSON, `proofkiwi/1` project manifests and
   command lines. No schema rewrite is needed. Use the same installation
   version for helpers and the engine.
2. Run a full `verify` to refresh cached evidence. Fingerprints include both
   ProofKiwi and Z3 versions. Local locks are disposable caches.
3. Leave external `specveto/1` records in reviewer-controlled storage. Update
   pinned workflow and tool revisions together through policy review.
4. For Python proofs, create a separate single contract that declares
   `result`. Pass it to `prove` with the explicit function name. Existing
   JSON-only checks retain their original scope.

## Automation contract

Within 1.x, scripts can rely on documented subcommands, flags, exit meanings,
the required fields of existing versioned schemas, and the single-contract
and project inputs. New optional fields, tools and flags may be added.
Ignore unknown output fields. Human text, timing, path order, solver witness
choices and cache internals can vary. A breaking schema change requires
a new schema identifier and a migration note.

| Exit | Meaning for prove |
|---|---|
| 0 | VERIFIED for every postcondition |
| 1 | REFUTED with a counterexample |
| 2 | INVALID input or INCONSISTENT assumptions |
| 3 | UNKNOWN, including an inconclusive solver query |
| 4 | UNSUPPORTED function syntax, types or analysis bounds |

After successful argument parsing, `prove --json` returns
`schema: proofkiwi-python/1`, `source`, `function`, `contract`, `status`
and `results`. The result map is keyed by postcondition. A concrete
refutation includes `counterexample` and `trace` with `branches`,
`comparisons` and `return_line`. Lines are one-based. Other commands retain
their [documented statuses](reference.md). Parsing errors can exit 2 before
JSON production. Treat missing reports as unresolved.

| Interface | Version and reference |
|---|---|
| Project | [proofkiwi/1](reference.md) |
| Baseline and audit | [specveto/1 and proofkiwi-audit/1](specveto.md) |
| Registered functions and Python reviews | [proofkiwi-functions/1 and proofkiwi-python-review/1](github-actions.md#register-python-functions) |
| Public review | [proofkiwi-review/1](github-actions.md) |
| Agent guard | [proofkiwi-agent/1](agents.md) |
| MCP result envelope | [proofkiwi-mcp/1](mcp.md) |
| Python proof | [proofkiwi-python/1](python.md) |

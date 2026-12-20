# ProofKiwi CLI reference

[Back to the walkthrough](../README.md) · Run commands from the repository root.

See [Python proofs](python.md), [MCP](mcp.md) and [1.x compatibility](compatibility.md).

## Python pull requests

```sh
proofkiwi review-python --base HEAD --head HEAD --manifest .proofkiwi/functions.json --json
```

Run at the Git root. The command reads registered targets and their contracts
from the base commit. An unchanged registry and unchanged definitions give
`NO_CHANGES` when all baseline proofs hold and policy is intact. See the
[registry, flags and exit codes](github-actions.md#register-python-functions).

## Repair settings

- Each `--allow NAME=MIN:MAX[:WEIGHT]` grants permission to vary one extracted
  integer in an inclusive finite range. Repeat for multiple controls. The objective
  is the sum of absolute changes from the current values, each multiplied by a
  positive integer weight (default 1). Units come from the manifest.
- The editable source must be unique and reachable from the selected goal.
  Every use of its variable must explicitly depend on its binding. Editable
  variables in declared input premises are rejected to prevent narrowing coverage.
  Other parameters retain their current values. Boolean settings are fixed.
- Every affected goal must hold for **all** inputs in its original domain.
  Independent goals are outside the repair scope. The engine checks nonempty
  domains, searches over bounded costs using quantified Z3 constraints, and
  rechecks each candidate by looking for a violation with its parameters fixed.
- By default the supplied manifest defines the requirements. Pass a trusted
  `--protect PATH` to also enforce the affected goals in an earlier manifest,
  even when the current requirements have been weakened. Both must have matching
  configuration identifiers, files, keys, variable names, types and units.
  The baseline uses current configuration values for fixed parameters.
- `--max-rounds` limits search iterations (default 64). `--timeout-ms` applies
  to individual solver queries, including independent validation and the final
  strictly cheaper query. Neither is a wall-clock deadline for the entire command.

| Repair result | Exit | Interpretation |
| --- | --- | --- |
| OPTIMAL | 0 | A validated candidate and an unsatisfiable strictly cheaper query. |
| INFEASIBLE | 1 | No satisfying assignment inside the supplied ranges. |
| INVALID / INCONSISTENT | 2 | Invalid input or an impossible affected domain. |
| FEASIBLE | 3 | A validated candidate without a completed optimality proof. |
| UNKNOWN | 3 | No candidate could be independently verified within the budget. |

## Compare revisions without switching branches

```sh
proofkiwi diff v0.2.0 HEAD --project examples/store/project.json
proofkiwi diff examples/store examples/store --json
```

Each side accepts a Git revision or a directory. Run Git comparisons from the
repository root. Prefix a ref with `git:` if it also names a directory.
The default manifest is `project.json`. For renamed variables, repeat
`--rename OLD=NEW`. Goal identifiers are stable. Renaming a goal appears as a
removal and an addition. Git inputs are read from commit objects without checkout.
Only the project schema supports this operation.

For each shared goal, the report separates three questions.

1. **Domain** compares the declared premise sets in both directions. An
   `old_only` assignment identifies an input that lost coverage.
2. **Claim** compares the two promises over the shared domain, leaving configuration
   parameters symbolic. A `new_only` witness shows a behavior the new promise permits
   that the old one ruled out. It need not occur under the deployed configuration.
3. **Concrete checks** test each revision separately and replay the original domain
   and promise under the new configuration. A null counterexample means no violation
   was found by a conclusive solver check. An empty object is a valid witness.

The JSON includes revision IDs and premise origins. Loss of coverage, a weaker
promise, a failed replay, candidate failure or removal exits 1. Additions, missing
symbol mappings, incompatible types or units, disjoint domains and baseline-only
failures need review (also 1). Invalid inputs and inconsistent contexts exit 2.
Inconclusive solver results exit 3. Use a full check on the original manifest to
investigate a baseline failure.

## Track a change across modules

GhostPremise traces the assumptions behind each goal. Run these commands from the
repository root or the unpacked source distribution. Use a temporary copy to keep
the example unchanged.

```sh
work=$(mktemp -d)
cp examples/store/*.json "$work/"
project="$work/project.json"
proofkiwi verify "$project"
proofkiwi impact "$project" cache.retention
proofkiwi explain "$project" orders.retry_safe

printf '{"retention_minutes": 360}\n' > "$work/config.json"
proofkiwi verify "$project" --incremental
# Exit 1 is expected. Restore the guarantee and inspect the transitions.
printf '{"retention_minutes": 721}\n' > "$work/config.json"
proofkiwi verify "$project" --incremental
proofkiwi history "$project" orders.retry_safe
```

The impact query reports one shortest path to each affected node.

```text
cache.retention -> cache.covers_window
cache.retention -> cache.covers_window -> orders.retry_safe
```

At 360 minutes the two cache-dependent goals become stale and fail rechecking.
The tenant rule is unchanged and can reuse its previous evidence. At 721 minutes
the goals pass again. Use `repair` to calculate this change.

### Project semantics

The [store manifest](../examples/store/project.json) uses schema `proofkiwi/1`.
All modules share one typed variable namespace. Premises and goals have unique
`module.identifier` names. Use a string for a declared premise. To extract a
value from [configuration](../examples/store/config.json), specify a project-local
JSON file, a top-level integer or boolean key, a variable and a unit. Extraction
asserts equality. Units are labels with no automatic conversion.

Each goal specifies a boolean `claim` and a list of nodes it `requires`.
Only reachable premises constrain that goal. Referring to another goal imports
its transitive premises. Every goal is proved independently, so a false lemma
cannot make a dependent goal pass by contradiction. A project passes only when
every goal passes. Unused premises are parsed but never globally asserted.

`explain` computes one sufficient set from an unsatisfiable core, then tries
removing each remaining premise. MINIMAL means no single premise can be dropped
from that set. Other sufficient sets can be smaller. A timeout during minimization
leaves the proof result intact and marks only the support UNKNOWN.

### Evidence and trust

`verify` atomically replaces a reserved sibling file, e.g. `project.proofkiwi.lock`.
It contains normalized expressions (including configuration literals), source
locations, dependency fingerprints and the last 20 changes of input fingerprint
or verdict per current goal. It omits counterexamples. Keep this file local.
Deleting a goal removes its history on the next verification and is reported in
`removed`. Use `diff` to flag removed goals.

Default verification recomputes every goal. Use `--incremental` only with your
own trusted local cache. Its checksum catches accidental corruption, not malicious
edits. A valid cached VERIFIED result is reused only for unchanged dependency
fingerprints and tool versions. Stale evidence triggers a new check. An unreadable
JSON snapshot or checksum mismatch triggers a full rebuild. Invalid projects,
cycles or missing dependencies fail before replacing the snapshot. Use a full
check on untrusted branches and after editing the engine in place.

## Single-contract format (v0.1 compatible)

```json
{
  "name": "Cache retention",
  "variables": {"delay": "int", "ttl": "int"},
  "assumptions": {
    "retry_window": "1 <= delay <= 720",
    "retention": "ttl == 1440"
  },
  "guarantees": {
    "record_still_present": "delay < ttl",
    "valid_ttl": "ttl > 0"
  }
}
```

All four fields are required. Use unique ASCII identifiers (letters, digits and
underscores, no initial digit or Python keyword). An empty assumptions object means
true. Provide at least one guarantee. See also [a tenant policy](../examples/tenant.json).

Expressions follow Python precedence. Supported terms are mathematical integers,
`True`, `False`, declared variables, parentheses, `+`, subtraction, unary signs,
[restricted integer multiplication, floor division and remainder](python.md#integer-arithmetic),
same-type conditional expressions with a boolean test,
`and`, `or`, `not`, `==`, `!=`, `<`, `<=`, `>`, `>=` and comparison chains.
Use `not a or b` for implication. Every complete expression must be boolean.
The parser translates an allowlist of syntax nodes. Calls, attributes, comments,
implicit type coercion, floats and arbitrary Python execution are excluded.

## Results and automation

```sh
proofkiwi check examples/tenant.json --json --timeout-ms 5000
python -m unittest discover -s tests -v
```

First check satisfiability of all assumptions A. Then check A AND NOT G for
each guarantee G independently. A satisfiable query gives a witness. An
unsatisfiable query establishes the implication under A.

| Exit | Status | Meaning |
| --- | --- | --- |
| 0 | VERIFIED | Every guarantee follows from the supplied assumptions. |
| 1 | REFUTED | A witness contradicts at least one guarantee. |
| 2 | INCONSISTENT / INVALID | Contradictory assumptions or input error. |
| 3 | UNKNOWN | A solver query was inconclusive. Inspect individual results. |

For mixed results UNKNOWN takes precedence over REFUTED. The timeout is per
query. Verification JSON contains contract, status, results keyed by guarantee, and optional
reason or counterexample fields. Unconstrained variables may receive arbitrary values.

## Scope

The checker trusts the supplied model. A passing report says nothing about
whether the implementation enforces those assumptions. Contradictory assumptions
are rejected, but trivial guarantees and unreachable implication branches can
still pass. Use [prove](python.md) to bind a contract to a supported Python function.
Use trusted, small inputs. Solver timeouts do not limit parsing or total memory.

## Git review

See [SpecVeto](specveto.md) for `freeze`, `audit`, approval scope and exit codes.
See [GitHub Actions](github-actions.md) for `review`, public reports and enforcement modes.

See the [agent guide](agents.md) for the optional read-only guard and its JSON statuses.

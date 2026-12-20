# SpecVeto

A successful check can hide a change to the question being asked. SpecVeto
holds the original requirements fixed while it checks a proposed revision.

## Select a baseline

Run from the repository root with a trusted installation. Fetch both commits
first. For automation, take full commit IDs from the review system. A branch
name supplied by a contributor is unsuitable as a trust anchor.

```sh
proofkiwi audit --base HEAD --head HEAD --project examples/store/project.json
```

This self-check should return `VERIFIED`. Replace the second `HEAD` with the
candidate commit. For a long-lived baseline, capture the reviewed commit once.

```sh
records=$(mktemp -d)
proofkiwi freeze --base HEAD --project examples/store/project.json > "$records/store.json"
proofkiwi audit --frozen "$records/store.json" --head HEAD --json
```

The `specveto/1` receipt lists the commit, manifest, goals and protected paths.
Keep it outside the checkout in reviewer-controlled storage. Keep the commit
reachable too. Each audit reconstructs the baseline from Git and checks the
receipt against it. Uncommitted edits and local verification caches are ignored.
Each revision must use regular JSON files with a combined size of at most 4 MiB.

## Read the decision

- `VERIFIED` (0) means both projects verify, their requirements are compatible
  and the protected paths match. Equivalent rewrites are allowed.
- `BLOCKED` (1) covers removed or added goals, weaker claims, narrower input
  domains, newly restrictive symbolic premises, configuration source changes,
  incompatible symbols, failed replay or changes to the protected trees
  `.proofkiwi/` and `.github/workflows/`.
- `INVALID` (2) covers missing inputs, inconsistent assumptions, an invalid
  baseline or an invalid exception. `UNKNOWN` (3) means the solver was
  inconclusive. The default solver budget is 5,000 ms per query.

Inspect `--json` locally for the full `proofkiwi-audit/1` report. It can
contain config values, source paths, witnesses and approval details.

## Intentional requirement changes

For a deliberate migration, a reviewer can authorize the exact set of blocked
goals. Replace the illustrative fields below with the full commit IDs, the
sorted `blocked` list and a future expiry with a timezone.

```json
{
  "schema": "specveto/1",
  "base": "<full base commit>",
  "head": "<full head commit>",
  "project": "examples/store/project.json",
  "goals": ["orders.retry_safe"],
  "reviewer": "orders-team",
  "reason": "The client now rejects retries after six hours.",
  "expires": "2027-01-15T12:00:00Z"
}
```

Pass the reviewer-controlled file with `audit --approval /path/to/decision.json`
alongside the baseline and candidate. A matching decision returns `APPROVED`
(0). Any new commit requires a new decision. A decision cannot override a
failed candidate check, inconsistent inputs, an inconclusive result or a
protected path change. Review policy changes separately through your
repository's administrative process.

**Trust boundary.** These JSON records are unsigned. ProofKiwi checks scope and
expiry. Your review system must authenticate the reviewer, restrict writes to
the records and choose the trusted baseline and executable. Anyone who controls
those inputs controls the decision.

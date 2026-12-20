# Changelog

## 1.3.0

- Prove direct calls to same-module helpers by composing their return paths.
- Recheck registered callers after transitive helper changes, including rebindings.
- Add a [delivery example](examples/python/delivery.py) and [ten helper-only Git reviews](benchmarks/results/composition-1.3.json).

## 1.2.0

- Add `review-python` and a [function registry](.proofkiwi/functions.json) for Git-based Python reviews.
- Verify changed definitions against baseline contracts and report unchanged targets separately.
- Support model checks, Python checks or both in the reusable read-only GitHub workflow.
- Publish a [runnable PR example](examples/github/python-demo.sh) and [25 Git comparisons](benchmarks/results/python-reviews-1.2.json).

## 1.1.0

- Model signed literal scaling, floor division, remainder and conditional expressions in Python and JSON.
- Limit review of missing symbols to guarantees that depend on them. Type conflicts still require review.
- Add a quarter-hour billing example and four CPython bodies. Publish the [controlled rerun](benchmarks/results/controlled-1.1.md) alongside the original data.

## 1.0.0

- Check pure Python function bodies against explicit preconditions and postconditions with `prove`.
- Report source-linked counterexamples and distinguish unsupported targets with exit 4.
- Add the same check to MCP and publish the [1.x interface contract](docs/compatibility.md).
- Test eight upstream bodies, equivalent rewrites, synthetic boundary changes and an unsupported control.

## 0.9.0

- Serve five read-only MCP tools against an immutable Git snapshot over stdio.
- Isolate queries in cancellable workers with input, output and time limits.
- Test the official client, concurrent sessions and archived upstream observations.

## 0.8.0

- Add a portable ProofKiwi skill for Codex and Claude Code with a read-only JSON guard.
- Discover committed projects and list affected goals and premises before changes.
- Reject stale input and untrusted audit responses. Keep approvals outside the skill.
- Test both client layouts and provide optional local discovery checks.

## 0.7.0

- Publish 100 labelled contract pairs, three comparison methods and per-case measurements.
- Replay five pinned cachetools, HTTPX and Qinzora revisions in isolated environments.
- Include captured observations, false alarms and single-case reproduction commands.

## 0.6.0

- Add `review` with Markdown summaries, versioned JSON and reproducible Git commands.
- Run a reusable read-only GitHub Actions check in advisory or enforcing mode.
- Withhold candidate-only identifiers and witness values by default.
- Include an optional, separate comment workflow that updates its own link on reruns.

## 0.5.0

- Freeze verified Git baselines and audit commits with SpecVeto, independently of cached evidence.
- Detect restrictive configuration premises, changed bindings and edits to protected policies.
- Scope external review decisions to the exact commits, manifest, goals and expiry.
- Limit Git inputs to regular JSON files within a 4 MiB budget per project.

## 0.4.0

- Suggest read-only repairs for bounded integer configuration parameters.
- Minimize weighted change across affected guarantees, optionally including a trusted baseline.
- Replay candidates independently and distinguish feasibility from proved optimality.

## 0.3.0

- Compare coverage and promises across local directories and Git commits.
- Replay the original goal under new configuration with source-linked witnesses.
- Require explicit variable mappings and flag removal, incompatibility and ambiguity.

## 0.2.0

- Track declared premises and configuration across modules with GhostPremise.
- Add verify, impact, explain and history commands. Preserve the 0.1 check format.
- Add opt-in incremental verification and a bounded local history of verdicts.
- Ship examples and tests in the source archive.

## 0.1.0

- Check JSON contracts with independent Z3 queries and reject contradictory assumptions.
- Provide counterexamples, per-query timeouts, JSON reports and stable exit codes.
- Include examples for retention windows and tenant access.

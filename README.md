<h1 align="center">🥝 ProofKiwi</h1>
<p align="center"><strong>Prove a Python function keeps its promises across commits.</strong></p>

<p align="center">
  <a href="https://github.com/vinidutraa/ProofKiwi/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/vinidutraa/ProofKiwi/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/vinidutraa/ProofKiwi/tags"><img alt="Latest tag" src="https://img.shields.io/github/v/tag/vinidutraa/ProofKiwi?label=version&color=56852a"></a>
  <a href="pyproject.toml"><img alt="Python 3.9+" src="https://img.shields.io/badge/Python-3.9%2B-3776ab"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#pull-request-review">Pull requests</a> ·
  <a href="#benchmarks">Benchmarks</a> ·
  <a href="docs/reference.md">CLI reference</a> ·
  <a href="docs/github-actions.md">GitHub Actions</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

ProofKiwi is a local formal verification tool for Python. Give it a function and
a **contract** that describes valid inputs and the result you expect. ProofKiwi
uses [Z3](https://github.com/Z3Prover/z3) to search for an input that breaks
the contract, without importing your code.

Suppose a retry is valid only while its cache entry exists. A pull request
changes one character.

```diff
- return delay < ttl
+ return delay <= ttl
```

```text
Retry window  REFUTED
  REFUTED      membership
    counterexample {"delay": 360, "result": true, "ttl": 360}
    return examples/python/retry.py:9
```

At minute 360 the entry has expired, but the function still accepts the retry.
The counterexample gives you a regression test you can keep.

## Quick start

Use Python 3.9+ and Git. The commands below run in a macOS or Linux shell.

```sh
git clone https://github.com/vinidutraa/ProofKiwi.git
cd ProofKiwi
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
proofkiwi prove examples/python/retry.py examples/python/retry.json --function present
```

The [original function](examples/python/retry.py) returns `VERIFIED`. Reproduce
the failure above with the same [contract](examples/python/retry.json).

```sh
proofkiwi prove examples/python/retry.py examples/python/retry.json --function off_by_one
```

Exit code 1 is expected. Add `--json` for the witness and branch trace.
[Install a tagged version](docs/compatibility.md) · [Read the Python guide](docs/python.md)

## Write a contract

A contract names the function inputs and reserves `result` for the return value.
Assumptions define the input domain. Each guarantee must hold throughout it.

```json
{
  "name": "Retry window",
  "variables": {"delay": "int", "ttl": "int", "result": "bool"},
  "assumptions": {"valid_delay": "delay >= 0", "configured_ttl": "ttl == 360"},
  "guarantees": {"membership": "result == (delay < ttl)"}
}
```

Here the proof covers **every nonnegative whole-minute delay** at a fixed TTL
of 360. To cover every positive TTL, change the assumption to `ttl > 0`.

### Follow a call into a helper

A shop offers free delivery when the total after discounts reaches 5,000 cents.

```python
def free_delivery(subtotal: int, discount: int) -> bool:
    return qualifies(net(subtotal, discount))
```

```sh
proofkiwi prove examples/python/delivery.py examples/python/delivery.json --function free_delivery --json
```

ProofKiwi translates the branches in [both helpers](examples/python/delivery.py)
and passes their symbolic results into the caller. The [contract](examples/python/delivery.json)
checks the threshold against the original inputs. Changing only `qualifies`
from `>=` to `>` breaks the caller for any valid cart with a net total of 5,000.

## Pull request review

Run a complete review in a temporary Git repository.

```sh
bash examples/github/python-demo.sh
```

The demo registers the original functions, commits the one-character edit and
runs `review-python`. The review blocks the change. Here are two rows from its report.

| Function | Base | Candidate | Public witness |
|---|---|---|---|
| `retry.py:5` · `present` | VERIFIED | REFUTED | `{"delay": 360}` |
| `retry.py` · `remaining` | VERIFIED | UNCHANGED | — |

To use this in your repository, commit a [function registry](.proofkiwi/functions.json)
and its contracts on your base branch. From a checkout containing both commits, run

```sh
proofkiwi review-python --base origin/main --head HEAD
```

The review reads the base contracts, checks the original definitions and
rechecks changed functions and their local helpers. Contract edits, missing
targets and unsupported changes block enforcement. Witness values stay private
unless you allow specific names with `--show`.

[Configure GitHub Actions](docs/github-actions.md) for a Markdown summary and JSON artifact.

## What if the contract changes too?

A service promises to recognize retries for 12 hours. A change cuts retention
to 6 hours and narrows the contract to match. Both versions pass on their own.
Comparing them exposes the inputs that lost protection.

![Retries from minute 360 through 720 lose coverage. A TTL of 721 restores the original guarantee.](docs/retry-window.svg)

```sh
proofkiwi diff examples/store examples/short-window
```

The comparison exits with code 1. To find the smallest retention change that
restores the original guarantee, run

```sh
proofkiwi repair examples/short-window/project.json orders.retry_safe \
  --allow ttl=1:1440 --protect examples/store/project.json
```

The minimum is **721 minutes**. A retry at minute 720 must arrive strictly
before expiration. The solver checks whether a cheaper setting could work
and leaves the files untouched. [Explore model comparisons and repairs](docs/reference.md).

## Benchmarks

| Experiment | Observed result |
|---|---|
| [Function changes](benchmarks/results/python-reviews-1.2.json) | 12 equivalent rewrites accepted and 12 synthetic regressions blocked |
| [Helper changes](benchmarks/results/composition-1.3.json) | 5 equivalent rewrites accepted and 5 synthetic regressions blocked with unchanged callers |
| [Contract comparisons](benchmarks/results/controlled-1.1.md) | 60 of 60 labelled regressions detected and 0 false alarms on 40 safe pairs |

The source experiments use pinned open-source files. We wrote the contracts,
mutations and wrapper functions. The controlled pairs helped develop the
checker, so these figures describe regression coverage on known cases.
[Reproduce the experiments and inspect their limits](benchmarks/README.md).

## What a proof means

ProofKiwi converts a supported Python body into equations for each return path.
For every guarantee, it asks whether a valid input can reach a violating return.

| Verdict | Meaning |
|---|---|
| `VERIFIED` | No violating input exists in the model under the stated assumptions. |
| `REFUTED` | A concrete input violates a guarantee. |
| `UNKNOWN` | The solver could not settle the query within its budget. |
| `UNSUPPORTED` | The function exceeds the supported syntax or analysis limits. |
| `INVALID` / `INCONSISTENT` | The input is malformed or its assumptions cannot hold together. |

The [supported subset](docs/python.md) includes integers, booleans, branching,
local assignments, restricted arithmetic and direct calls to same-module helpers.
Loops, recursion, imports across modules, floating point and dynamic dispatch
fall outside the proof. A weak contract can still pass. Review the assumptions
and keep integration tests for runtime behavior.

## Documentation

- [Python proofs](docs/python.md) · [CLI reference](docs/reference.md) · [Exit codes and compatibility](docs/compatibility.md)
- [GitHub Actions](docs/github-actions.md) · [Protected baselines and approvals](docs/specveto.md)
- [Agent integration](docs/agents.md) · [Read-only MCP server](docs/mcp.md)
- [Engineering roadmap in Portuguese](ROADMAP.md) · [Changelog](CHANGELOG.md)

## Contributing

```sh
python -m unittest discover -s tests -v
python -m unittest discover -s benchmarks/tests -v
```

[Report an issue](https://github.com/vinidutraa/ProofKiwi/issues/new) with a minimal
function, contract, command, expected result and the output of `proofkiwi --version`.

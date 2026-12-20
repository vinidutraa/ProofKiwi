<h1 align="center">🥝 ProofKiwi</h1>
<p align="center"><strong>Find the input that breaks your Python code before you merge.</strong></p>

<p align="center">
  <a href="https://github.com/vinidutraa/ProofKiwi/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/vinidutraa/ProofKiwi/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/vinidutraa/ProofKiwi/tags"><img alt="Latest tag" src="https://img.shields.io/github/v/tag/vinidutraa/ProofKiwi?label=version&color=56852a"></a>
  <a href="pyproject.toml"><img alt="Python 3.9+" src="https://img.shields.io/badge/Python-3.9%2B-3776ab"></a>
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#review-a-python-pull-request">PR demo</a> ·
  <a href="docs/python.md">Python proofs</a> ·
  <a href="#benchmarks">Benchmarks</a> ·
  <a href="docs/agents.md">Agent skill</a> ·
  <a href="docs/mcp.md">MCP</a> ·
  <a href="docs/github-actions.md">GitHub Actions</a> ·
  <a href="docs/reference.md">CLI reference</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="ROADMAP.md">Roadmap (PT-BR)</a>
</p>

ProofKiwi checks changed Python functions against the contracts on your
base branch. It uses [Z3](https://github.com/Z3Prover/z3) to find a failing
input and point to the return line. It can also compare two versions of a
contract to show which inputs lost protection.

```diff
- return delay < ttl
+ return delay <= ttl
```

**What breaks?** A retry at minute 360 is accepted exactly when the cache
entry expires. ProofKiwi finds the boundary without a hand-written test case.

## Quickstart

Use Python 3.9+ and Git. The commands below use a macOS or Linux shell.
Verification runs locally without an API key.

```sh
git clone https://github.com/vinidutraa/ProofKiwi.git
cd ProofKiwi
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
proofkiwi prove examples/python/retry.py examples/python/retry.json --function present
```

The [correct implementation](examples/python/retry.py) returns `VERIFIED`.
Now check the one-character change against the [same contract](examples/python/retry.json).

```sh
proofkiwi prove examples/python/retry.py examples/python/retry.json --function off_by_one
```

```text
Retry window  REFUTED
  REFUTED      membership
    counterexample {"delay": 360, "result": true, "ttl": 360}
    return examples/python/retry.py:9
```

Exit 1 is expected. Try `--function remaining` to verify an equivalent
implementation with a branch. Add `--json` for a machine-readable trace.

[Supported Python](docs/python.md) · [Install a tagged wheel](docs/compatibility.md) · [Migration from 0.x](docs/compatibility.md#upgrade-from-0x)

## Review a Python pull request

Run a complete review in a temporary Git repository. The [demo](examples/github/python-demo.sh)
changes `<` to `<=` and makes only the delay public.

```sh
bash examples/github/python-demo.sh
```

**BLOCKED** · One changed function violates its original contract.

| Target | Base | Candidate | Witness |
|---|---|---|---|
| `retry.py:5` · `present` | VERIFIED | REFUTED | `{"delay": 360}` |
| `retry.py` · `remaining` | VERIFIED | UNCHANGED | — |
| `rounding.py` · `blocks` | VERIFIED | UNCHANGED | — |

**Try a safe change.** The last commit in v1.2 rewrites `minutes > 0` as
`minutes >= 1`. ProofKiwi verifies that rewrite over integers.

```sh
proofkiwi review-python --base v1.2.0~1 --head v1.2.0
```

[Register a function](docs/github-actions.md#register-python-functions) ·
[Set up GitHub Actions](docs/github-actions.md#use-it-in-another-repository) ·
[Inspect the example registry](.proofkiwi/functions.json)

<details>
<summary>How the review protects the original requirement</summary>

ProofKiwi loads the registry and contracts from the base commit. It checks
the original definitions, then compares their syntax trees with the PR.
Formatting and comments are ignored. Changing a contract or deleting a
registered target blocks the review. The report says `NO_CHANGES` when
all registered definitions are unchanged and the policy is intact.
Functions outside the registry are outside the review.

</details>

## Prove a rounding rule

A billing service charges one block for every started 15 minutes. Is adding
14 before division correct for **every nonnegative integer**?

```python
def blocks(minutes: int) -> int:
    return (minutes + 14) // 15
```

The [contract](examples/python/rounding.json) says the bill must cover the
duration with less than one block to spare. It expresses that rule as
`minutes <= 15 * result < minutes + 15`.

```sh
proofkiwi prove examples/python/rounding.py examples/python/rounding.json --function blocks
```

Try `--function truncated` to find an undercharge. [See how signed division works](docs/python.md#integer-arithmetic).

## When both contracts pass

An order service promises to recognize retries for 12 hours. A PR cuts cache
retention to 6 hours and shortens the retry window in the contract. Both
versions verify independently. The new model no longer covers minutes 360–720.

![The original covers minutes 1–720. The candidate covers 1–359. A TTL of 721 restores the original window.](docs/retry-window.svg)

```sh
bash examples/github/demo.sh
```

The [demo](examples/github/demo.sh) creates two commits in a temporary
repository, runs the PR check and cleans up. A **BLOCKED** review is the
expected result. Here is an excerpt from one run.

| Goal | Finding | Candidate | Witness |
|---|---|---|---|
| `cache.covers_window` | REFUTED, WEAKENED | VERIFIED | replay `hidden` |
| `orders.retry_safe` | REFUTED, NARROWED, restricted premises | VERIFIED | replay `{"delay": 507}` |

The service promised to handle a retry after 507 minutes. The new cache forgot
the order after 360. Any whole minute from 360 through 720 exposes the gap.
The demo allows only `delay` in the public report.

<details>
<summary>Windows PowerShell</summary>

```powershell
git clone https://github.com/vinidutraa/ProofKiwi.git
cd ProofKiwi
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\proofkiwi.exe diff examples/store examples/short-window
```

The comparison exits with code 1 when it finds the regression.

</details>

<details>
<summary>Trace the regression and find the smallest safe repair</summary>

**1. Verify each version on its own.** Both commands return `VERIFIED`.

```sh
proofkiwi verify examples/store/project.json
proofkiwi verify examples/short-window/project.json
```

**2. Compare the two versions.** This command intentionally exits with code 1.

```sh
proofkiwi diff examples/store examples/short-window
```

The report separates three findings that matter in review.

| Finding | What changed |
|---|---|
| `WEAKENED` · cache guarantee | A TTL of 360 now satisfies the cache requirement. |
| `NARROWED` · retry inputs | The revised contract excludes retries from minute 360 through 720. |
| `REFUTED` · original guarantee | Replaying the original window against the new TTL produces a counterexample. |

The unrelated tenant rule still passes. You can inspect the [original](examples/store/project.json) and [revised](examples/short-window/project.json) models side by side.

**3. Keep the original requirement and vary only the TTL.**

```sh
proofkiwi repair examples/short-window/project.json orders.retry_safe \
  --allow ttl=1:1440 --protect examples/store/project.json
```

One run produced the following output.

```text
orders.retry_safe OPTIMAL strictly cheaper assignment is UNSAT
  cache.covers_window VERIFIED
  orders.retry_safe VERIFIED
  baseline/cache.covers_window REFUTED
    counterexample {"ttl": 360}
  baseline/orders.retry_safe REFUTED
    counterexample {"delay": 360, "ttl": 360}
  ttl 360 -> 721 minutes (config.json / retention_minutes)
  total cost 361
```

**Why 721?** A retry at minute 720 must arrive strictly before expiration.
ProofKiwi checks the proposed value against every affected goal and asks Z3
whether a smaller change could work. Here, none can. The files stay unchanged.

Try lowering the upper bound to `--allow ttl=1:700`. The result becomes
`INFEASIBLE`. Without `--protect`, the revised contract already passes at 360.

</details>

## Benchmarks

### Python source checks

We checked **12 function bodies** from CPython, Tomli and HTTPX, including
leap years and day counts. All 12 originals and 12 equivalent rewrites
verified. ProofKiwi refuted all 12 **synthetic edits**. For example, changing CPython's
[`operator.lt`](https://github.com/python/cpython/blob/2dc476bcb9142cd25d7e1d52392b73a3dcdf1756/Lib/operator.py#L29)
to accept equality produced `a = b = 0` on line 29. A Qinzora function using
domain objects returned `UNSUPPORTED`.

[Inspect the 37 reports](benchmarks/results/python-1.1.json) · [Reproduce the source checks](benchmarks/README.md#python-source-experiments)

### Git reviews

The [Git experiment](benchmarks/README.md#python-reviews) ran the CLI in
isolated repositories using the pinned sources above. It accepted 12 equivalent
rewrites and blocked 12 synthetic regressions. In a separate **historical HTTPX
comparison**, three error predicates gained docstrings and kept their guarantees.

[Inspect all 25 reviews](benchmarks/results/python-reviews-1.2.json)

### Historical behavior

What happens at the exact instant a cache entry expires? We ran both sides
of a real cachetools change. **At age 1 with a TTL of 1, a hit became a miss.**
The same boundary moved for every TTL we tried.

| Executed project | Inputs per revision | Observed result |
|---|---:|---|
| [cachetools](https://github.com/tkem/cachetools/commit/91aa4c63f5716d8717ee2f898a01f40ce26986ae) | 460 | 20 membership decisions changed at expiration |
| [HTTPX](https://github.com/encode/httpx/commit/a761e17abc9649d62dd1ff4c9df975c5ed1c6f99) | 1,000 | 195 redirect classifications changed |
| [Qinzora](https://github.com/vinidutraa/qinzora/tree/8dab15003a180089a4b79f12c37e488a30c70f08) | 480 | All sampled rate-limit decisions matched the model |

Across five pinned revisions, the hand-written models matched 3,400 observed
decisions. These samples cover specific behaviors. The upstream changes were
intentional.

### Controlled comparison

On the same 100 labelled pairs, dropping an unused declaration no longer
triggers review. These cases informed the fix. Use them as regression tests.
Accuracy on other projects can vary.

| Method | Regressions caught | False alarms |
|---|---:|---:|
| Recheck the candidate alone | 20/60 | 0/40 |
| [Diff in v0.7](benchmarks/results/results.md) | 60/60 | 4/40 |
| [Diff in v1.1](benchmarks/results/controlled-1.1.md) | 60/60 | 0/40 |

[Reproduce the experiments](benchmarks/README.md) ·
[Controlled measurements](benchmarks/results/controlled-1.1.json) ·
[Historical observations](benchmarks/results/raw.json)

## Review a project contract

Run the model comparison locally from the repository root. Replace the second
`HEAD` with the commit under review.

```sh
proofkiwi review --base HEAD --head HEAD --project examples/store/project.json
```

[Set up GitHub Actions](docs/github-actions.md) to get a Markdown summary
and a versioned JSON artifact. Start in advisory mode, then require the
check when the team is ready. The workflow can run either check or both.
It reads committed files directly from Git and ignores candidate caches.

## Use with Codex or Claude Code

[Install the ProofKiwi skill](docs/agents.md) to trace dependencies before an
edit and audit the resulting commit. In Codex, try the request below.
In Claude Code, start it with `/proofkiwi`.

> $proofkiwi Can we reduce cache retention to 360 minutes without losing
> retry coverage? Trace the affected goals and show the smallest safe TTL.
> Keep the original contract unchanged.

The skill reports declared assumptions and checks the CLI verdict. Missing
coverage, stale evidence and inconclusive checks stay visible. Approval
remains with the reviewer.

### Connect an MCP client

The [local MCP server](docs/mcp.md) lets a client check Python functions, verify contracts,
trace dependencies, compare revisions and request a repair. It reads a fixed
Git snapshot and never writes evidence or approves a change.

```sh
python -m pip install '.[mcp]'
python -I -m proofkiwi mcp --root "$PWD"
```

Use Python 3.10+ on macOS or Linux for this optional integration.

## How it works

| Question | Command | Evidence |
|---|---|---|
| Does the function meet its contract? | [`prove`](docs/python.md) | A verdict or a source-linked witness |
| Did a changed function keep its guarantee? | [`review-python`](docs/github-actions.md#register-python-functions) | Per-function verdicts against the base contracts |
| Does the model hold? | `check` · `verify` | A verdict for each goal and counterexamples for failures |
| Which assumptions matter? | `impact` · `explain` | Dependency paths and a reduced set of supporting premises |
| What changed? | `diff` | Input coverage, claim strength and replay under the new settings |
| Can we keep the original promise? | `repair --protect` | A bounded configuration change and an optimality check |
| Who controls the baseline? | [`freeze` · `audit`](docs/specveto.md) | A verified Git revision and scoped, expiring review decisions |
| What should reviewers see? | [`review`](docs/github-actions.md) | A public summary with a command to reproduce the result |

<details>
<summary>Trace the retry guarantee back to its configuration</summary>

To see which guarantees depend on a setting, follow its path through the project.

```sh
proofkiwi impact examples/store/project.json cache.retention
```

```text
cache.retention -> cache.covers_window
cache.retention -> cache.covers_window -> orders.retry_safe
```

The dependency graph tracks possible impact. To see which assumptions suffice
for a particular proof, run `proofkiwi explain examples/store/project.json orders.retry_safe`.

</details>

## What a proof covers

`prove` checks a selected function body over exact integers and booleans.
It handles local assignments, branching and explicit returns. Calls, loops,
floats and object access fall outside [the supported subset](docs/python.md).
Source analysis never imports the target module.

A successful check depends on the supplied assumptions. The [Python review](docs/github-actions.md#register-python-functions)
covers registered lexical definitions. Runtime dispatch, module initialization
and unregistered callers remain outside its scope. Use `review` for explicit
project models and `review-python` for Python definitions.

## Contributing

```sh
python -m unittest discover -s tests -v
python -m unittest discover -s benchmarks/tests -v
```

The [review tests](tests/test_reporting.py) exercise real Git histories.
The [comparison tests](tests/test_comparison.py) reproduce lost coverage.
The [repair tests](tests/test_repair.py) compare solver results with exhaustive
search on small domains. [Report a reproducible issue](https://github.com/vinidutraa/ProofKiwi/issues/new)
with a minimal contract, the command you ran and the result you expected.

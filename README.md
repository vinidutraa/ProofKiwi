<h1 align="center">🥝 ProofKiwi</h1>
<p align="center"><strong>Both versions passed. Which guarantees did you lose?</strong></p>

<p align="center">
  <a href="https://github.com/vinidutraa/ProofKiwi/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/vinidutraa/ProofKiwi/actions/workflows/tests.yml/badge.svg?branch=main"></a>
  <a href="https://github.com/vinidutraa/ProofKiwi/tags"><img alt="Latest tag" src="https://img.shields.io/github/v/tag/vinidutraa/ProofKiwi?label=version&color=56852a"></a>
  <a href="pyproject.toml"><img alt="Python 3.9+" src="https://img.shields.io/badge/Python-3.9%2B-3776ab"></a>
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#find-the-regression">Run the example</a> ·
  <a href="docs/reference.md">CLI reference</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="ROADMAP.md">Roadmap (PT-BR)</a>
</p>

ProofKiwi is a local CLI that compares **what two versions of a contract guarantee**.
It uses [Z3](https://github.com/Z3Prover/z3) to find an input that lost protection,
trace the assumptions behind it, and calculate the smallest allowed configuration change that restores it.

## The retry that disappeared

An order service remembers processed requests so it can recognize retries.
A change cuts cache retention from 24 hours to 6 hours. The same change
shortens the retry window in the contract. Both versions still verify.

| What gets checked | Last retry covered by the contract | Cache expires at | Result |
|---|---:|---:|---|
| [Original contract](examples/store/project.json) | 720 min | 1,440 min | 🟢 Verified |
| [Revised contract](examples/short-window/project.json) | 359 min | 360 min | 🟢 Verified |
| Original contract with revised settings | 720 min | 360 min | 🔴 Refuted |
| Original contract with suggested repair | 720 min | **721 min** | 🟢 Verified |

**A retry at minute 360 exposes the regression.** The cache entry has just expired,
and the revised contract stopped checking one minute earlier. ProofKiwi can find
this gap even though the rule itself, `delay < ttl`, never changed.

## Quickstart

Use Python 3.9+ and Git. The commands below use a macOS or Linux shell.
Verification runs locally without an API key.

```sh
git clone https://github.com/vinidutraa/ProofKiwi.git
cd ProofKiwi
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

## Find the regression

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

Z3 can return any failing minute in that interval. The unrelated tenant rule still passes.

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

## Review a pull request

[SpecVeto](docs/specveto.md) rechecks the original requirements directly from
Git. Even a change that replaces both the contract and its cached evidence
must pass the comparison. Run this self-check, then replace the second
`HEAD` with a candidate commit.

```sh
proofkiwi audit --base HEAD --head HEAD --project examples/store/project.json
```

For a detailed comparison, run `diff` from the repository root.
Both revisions must contain the project manifest at the specified path.

```sh
proofkiwi diff v0.2.0 HEAD --project examples/store/project.json --json
```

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

## What a proof covers

ProofKiwi checks explicit JSON models over integers and booleans. A successful
check establishes a guarantee under the supplied assumptions. You still need
to confirm that your application implements those assumptions.

Start with a [single contract](examples/cache.json) for one rule or a
[project manifest](examples/store/project.json) for dependencies and configuration.
The [CLI reference](docs/reference.md) covers syntax, exit codes, cache trust,
solver timeouts and repair limits.

## Development

```sh
python -m unittest discover -s tests -v
```

The [comparison tests](tests/test_comparison.py) reproduce lost coverage.
The [repair tests](tests/test_repair.py) compare solver results with exhaustive
search on small domains. [Report a reproducible issue](https://github.com/vinidutraa/ProofKiwi/issues/new)
with a minimal contract, the command you ran and the result you expected.

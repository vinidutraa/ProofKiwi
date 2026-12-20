# Review pull requests with ProofKiwi

The [workflow](../.github/workflows/proofkiwi.yml) compares the PR base and head,
writes a Markdown job summary and uploads `review.json` for seven days.
This repository runs it against `examples/store/project.json`. The **Run workflow**
button on the trusted default branch accepts two commit IDs. Leaving both
blank checks that revision against itself.

## Use it in another repository

Resolve and review the release commit once.

```sh
git ls-remote https://github.com/vinidutraa/ProofKiwi.git refs/tags/v0.6.0
```

Replace **both** `REVIEWED_SHA` placeholders with that full 40-character ID.
Commit this as `.github/workflows/contracts.yml` on the trusted default branch.
Choose a project path already present in both revisions.

```yaml
name: ProofKiwi
on: pull_request
permissions:
  contents: read
jobs:
  contracts:
    uses: vinidutraa/ProofKiwi/.github/workflows/proofkiwi.yml@REVIEWED_SHA
    with:
      tool_sha: REVIEWED_SHA
      project: contracts/project.json
      mode: advisory
```

The reusable workflow expects a GitHub.com pull request event. Pin the workflow
and the engine together. The built-in PR job in ProofKiwi itself uses the base
commit as its engine. Avoid passing secrets or enabling write tokens for forks.

## From advisory to required

1. Start in `advisory`. Inspect the summary and download **proofkiwi-review**.
   Run the exact command shown there in a clone containing both commits.
2. Change `mode` to `enforce`. Have a maintainer review this policy change
   separately. Changes under `.github/workflows/` or `.proofkiwi/` are blocked
   by design, even when the model is unchanged.
3. In repository **Settings → Rules → Rulesets**, target the default branch.
   Require PRs, up-to-date branches and the review check using the name from
   a completed run. For a trusted enforcement boundary, require the centrally
   managed workflow where available. Otherwise require code-owner review
   of the caller, workflow files and CODEOWNERS, dismiss stale approvals and
   restrict bypasses. A check name alone cannot prevent a PR from editing its
   own workflow. Keep a separately controlled path for policy migrations.

| Verdict | Enforce exit | Advisory exit |
|---|---:|---:|
| VERIFIED | 0 | 0 |
| BLOCKED | 1 | 0 |
| INVALID | 2 | 2 |
| UNKNOWN | 3 | 0 |

Missing objects, setup failures and process limits fail the job in either
mode. An interrupted job may have no artifact. A solver timeout that returns
`UNKNOWN` is different from termination of the entire process.

## Public report and resource limits

`proofkiwi review --base HEAD --head HEAD --project examples/store/project.json`
renders Markdown. Add `--json` for `proofkiwi-review/1` or
`--summary PATH` to append the same Markdown to a job summary.

The report identifies the engine and solver, manifest, commits, verdict,
affected goal count, changes to policy and up to 100 findings. A finding
names the original goal and classifies the change. New goal names, free-form
diagnostics, approval records and configuration sources are withheld. Invalid
inputs can produce a partial report. Run [audit](specveto.md) privately for
the full evidence.

Witness values are hidden by default. Set `show: delay` in the caller to
publish one non-sensitive integer or boolean symbol. Locally, repeat
`--show NAME` up to eight times. Treat any value you expose as public.
Witness choices may differ across solver versions.

Only the engine is checked out. The input repository is initialized separately,
and both commits are fetched without populating the working tree. The job
checks the fetched PR head against the event before analysis. ProofKiwi reads
regular JSON blobs directly from Git, ignoring the PR's Python files and locks.
The job has eight minutes. The review process has 180 seconds and 1 GiB of
virtual memory. Each solver query defaults to five seconds.

## Optional comment

To link the latest review from same-repository PRs, copy the
[comment template](../examples/github/comment.yml) into `.github/workflows/`.
Keep the caller name `ProofKiwi` or adjust the trigger. This separate workflow
needs pull request write access. It uses GitHub event metadata, skips stale
heads and forks, and updates its own marked comment on reruns. It never
checks out code or reads artifacts. Leave it disabled for a read-only setup.

## Reproduce the review scenarios

```sh
python -m unittest discover -s tests -p 'test_reporting.py' -v
```

The integration tests create temporary Git histories for a safe change,
a broken configuration and a shrinking contract. They also inject an
inconclusive solver result deterministically so timeout behavior is testable
on fast and slow machines. The optional publisher is tested with a fake
GitHub CLI and paginated comments.

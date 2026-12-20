# ProofKiwi benchmarks

[1.1 comparison](results/controlled-1.1.md) · [0.7 results](results/results.md) · [Raw observations and timings](results/raw.json) · [Controlled pairs](corpus.py) · [Upstream models](studies.py)

The experiments answer different questions. The controlled pairs
measure how often an alert agrees with a manually specified label. The upstream
study checks hand-written models against code executed from five Git revisions.
A change between releases can be intentional. The [source](#python-source-experiments)
and [Git](#python-reviews) checks below exercise individual Python definitions.

## Reproduce from a clean checkout

Install Git and [uv](https://docs.astral.sh/uv/). At the repository root, run

```sh
uv run --no-project --python 3.12 --with . --with z3-solver==4.16.0.0 python -m benchmarks --live
```

Inspect `benchmarks/local/results.md` and `benchmarks/local/raw.json`.
The original tables were generated at tag `v0.7.0` with the same command
and `--out benchmarks/results`. Later releases can replay the same inputs.
Timing varies. Each probe installs the exact Git commit in a temporary Python
environment and checks the installed commit ID. Runtime dependencies for
[HTTPX](httpx.txt) and the rate-limit probe are pinned. Cachetools has none.
This command downloads, builds and runs third-party code. Use a disposable
machine without credentials. Environment isolation does not sandbox that code.

For offline checks with ProofKiwi installed, omit `--live`. The test suite
replays the controlled decisions and checks the archived observations without
downloading upstream projects.

```sh
python -m benchmarks
python -m benchmarks --case safe-04
python -m unittest discover -s benchmarks/tests -v
```

To replay an individual upstream observation, append `--case PROJECT:INDEX`
to the full live command. Indices are zero-based. For example, `cachetools:1`
checks age 1 at TTL 1, and `httpx:404` checks status 302 without a Location header.
Each live run stores inputs, outputs, model checks, dependency versions and
the indices where upstream decisions changed. A model disagreement or
inconclusive answer makes the live command exit unsuccessfully after writing
the evidence.

## Historical changes

**[cachetools · exact TTL boundary](https://github.com/tkem/cachetools/commit/91aa4c63f5716d8717ee2f898a01f40ce26986ae).**
A deterministic timer advances after inserting one item. Test membership for
20 TTLs and ages 0–22. All 20 differences occur at equality. A caller relying
on a hit at the expiration instant would see a miss after this change.

**[HTTPX · redirect semantics](https://github.com/encode/httpx/commit/a761e17abc9649d62dd1ff4c9df975c5ed1c6f99).**
Construct a response for each status 100–599 with and without Location.
The old predicate recognized five redirect codes with a Location. The new
predicate recognizes every 3xx status. That changes 195 of 1,000 answers.
The new API separates redirect classification from `has_redirect_location`.
No HTTP requests are made by the probe.

**Rate-limit policy.** Run the [pinned evaluation](studies.py)
with 0–4 previous attempts, thresholds 1–4, six ages, two subject matches
and two service matches. One route, a wildcard policy and a 10-second window
are fixed. All previous attempts in a sample share a timestamp and subject.
The model includes the current request, excludes events exactly at the
cutoff and ignores future events. The 480 observations do not cover SQL
counters, mixed histories, concurrency, other policies or service integration.

Each sample binds integer and boolean inputs, then ProofKiwi tests whether the
model equals the observed decision. The models were written after inspecting
upstream behavior. Agreement is a consistency check on these grids. It gives
no independent estimate of bug detection in arbitrary repositories.

## Controlled protocol

[The generator](corpus.py) defines expected labels and rationales without
calling ProofKiwi. Four sizes and five variations give 20 pairs per group.
These are related parameterized cases, separate from the store demo.

| Group | Expected alert | Independent reason |
|---|---|---|
| safe | No | The budget exceeds the maximum size or an unused declaration disappears. |
| equivalent | No | The rewritten integer comparison has the same truth set. |
| loss | Yes | Equality becomes possible for at least one input, or the consumer goal disappears. |
| premise | Yes | At least one previously valid batch size drops out. |
| modules | Yes | A positive pool budget can still fail to hold the largest batch. |

Every baseline must verify before measurement. Text flags any byte difference
in the two canonical JSON strings. Recheck verifies all candidate obligations
from scratch. Diff compares both revisions, including replay. Parsing and
solver work are timed in process. Serialization, Git, CLI startup, file I/O
and the baseline precheck are excluded. Each query has a 5,000 ms timeout.
The order rotates over three runs. The table uses the median of each pair,
then the median and nearest-rank p95 across the 100 pairs.

An alert is a positive. `REFUTED`, `CHANGED` and conservative `REVIEW` count
as alerts. `VERIFIED` is negative. Inconsistent, invalid, unknown and unstable
results are counted separately. All inputs differ textually by construction.
Recheck misses the 40 changes to the requirement or input domain where
the candidate still verifies. The [original run](results/results.md) raised four alarms
on harmless removals of the unused `legacy` symbol. The [1.1 rerun](results/controlled-1.1.md)
keeps the labels and detects all 60 regressions with zero false alarms.
The fix was developed with knowledge of those cases. The [raw measurements](results/controlled-1.1.json)
include the controlled pairs only. Compare verdicts across machines with care
when timeouts occur.

## Python source experiments

```sh
python -m benchmarks.python_sources
```

The [source runner](python_sources.py) downloads six pinned files, checks
their SHA-256 digests and analyzes them in memory. It never imports the
downloaded code. Results go to `benchmarks/local/python.json`.
[Current reports](results/python-1.1.json) and [1.0 reports](results/python.json) include witnesses and lines.

| Selected source | Original | Equivalent rewrite | Synthetic boundary edit |
|---|---:|---:|---:|
| [CPython operator.lt](https://github.com/python/cpython/blob/2dc476bcb9142cd25d7e1d52392b73a3dcdf1756/Lib/operator.py#L27) | 1 verified | 1 verified | 1 refuted |
| [CPython calendar.isleap](https://github.com/python/cpython/blob/2dc476bcb9142cd25d7e1d52392b73a3dcdf1756/Lib/calendar.py#L143) | 1 verified | 1 verified | 1 refuted |
| [CPython _pydatetime](https://github.com/python/cpython/blob/2dc476bcb9142cd25d7e1d52392b73a3dcdf1756/Lib/_pydatetime.py#L16) comparison, leap years and day counts | 3 verified | 3 verified | 3 refuted |
| [Tomli Unicode scalar values](https://github.com/hukkin/tomli/blob/43a86ade8b795c6ef9b4ec53372a607cd1ed426f/src/tomli/_parser.py#L779) | 1 verified | 1 verified | 1 refuted |
| [HTTPX status predicates](https://github.com/encode/httpx/blob/a761e17abc9649d62dd1ff4c9df975c5ed1c6f99/httpx/_status_codes.py#L42) | 6 verified | 6 verified | 6 refuted |

For CPython's pure Python definition, replacing `a < b` with `a <= b` produces
an equality witness on line 29. The original source remains unchanged.
The test concerns the Python body even if a runtime uses a native replacement.
A separate negative control is the 37th case. Its domain objects correctly produce `UNSUPPORTED`.
These hand-selected functions and injected changes exercise the boundary of
the supported syntax. They do not measure general Python bug prevalence.

The [differential test](../tests/test_python.py) separately compares three
trusted fixtures with CPython over 1,000 inputs each, including
large integers, negatives, equalities and booleans.

## Python reviews

From a checkout with Git and ProofKiwi installed in the current virtual environment, run

```sh
python -m benchmarks.python_reviews
```

The [runner](python_reviews.py) creates temporary Git histories and invokes
the installed CLI from each repository. Source files are pinned by commit and
SHA-256. Downloaded modules are parsed without importing them. Each base
includes a small registry and contracts written for this experiment.

| Inputs | Comparisons | Outcome |
|---|---:|---|
| Equivalent rewrites of 12 selected bodies | 12 | 12 verified |
| Single synthetic mutations of the same bodies | 12 | 12 blocked with a refutation |
| Historical HTTPX file change | 1 | 3 registered error predicates verified |

The last comparison uses the original HTTPX status code module
[before](https://github.com/encode/httpx/blob/ff9813e84dab56f0f3c4ef3a159a4cce8c644a91/httpx/_status_codes.py)
and [after](https://github.com/encode/httpx/blob/a761e17abc9649d62dd1ff4c9df975c5ed1c6f99/httpx/_status_codes.py)
a change. The three error predicates gained docstrings and retained their
integer ranges. The older redirect predicate reads enum members, outside
the supported subset. Its behavior is covered separately by runtime sampling.
These are local replays, with no pull requests sent upstream.

Compare `benchmarks/local/python-reviews.json` with the [published findings](results/python-reviews-1.2.json).
The report keeps upstream identifiers and omits temporary commit IDs.

## Helper-only changes

```sh
python -m benchmarks.composition
```

This runner appends one synthetic caller to each selected source, registers
only that caller and changes only its helper in a temporary Git history.
The five helpers are CPython's `isleap`, `_is_leap`, `_cmp`, `_days_before_year`
and Tomli's `is_unicode_scalar_value`. Each has one equivalent rewrite and
one synthetic regression. The CLI must identify a dependency change in both
cases. Compare `benchmarks/local/composition.json` with the
[published findings](results/composition-1.3.json).

# Preserve guarantees with a coding agent

The [ProofKiwi skill](../skills/proofkiwi/SKILL.md) asks the agent to inspect
dependencies before editing and compare the resulting commit with a trusted
baseline. The [guard](../skills/proofkiwi/scripts/guard.py) reads Git objects,
uses ProofKiwi's dependency graph and checks the CLI's JSON audit response.
It has no approval command. The CLI and the guard work offline after installation.

## Install in a project

Use a reviewed release and a virtual environment for the target repository.
The following example runs from its root in a POSIX shell. Keep the ProofKiwi
checkout outside the repository being reviewed.

```sh
SOURCE=$(mktemp -d)/ProofKiwi
git clone --branch v1.1.0 --depth 1 https://github.com/vinidutraa/ProofKiwi.git "$SOURCE"
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "$SOURCE"
python -I -m proofkiwi --version
```

Choose the location for your client. Copy the entire directory once.
If it already exists, review local changes before updating it.

| Client | Project folder | Invocation |
|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/proofkiwi` | `$proofkiwi` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/proofkiwi` | `/proofkiwi` |

```sh
DEST=.agents/skills/proofkiwi
# For Claude Code, set DEST=.claude/skills/proofkiwi instead.
mkdir -p "$(dirname "$DEST")"
test ! -e "$DEST" && cp -R "$SOURCE/skills/proofkiwi" "$DEST"
```

Start a new session with the environment active. For an untrusted PR,
use a trusted copy of the skill, script and environment outside the candidate
tree. Never run a script supplied by the PR to determine its own approval.
Use [the read-only workflow](github-actions.md) for enforcement.

## Try it in the ProofKiwi checkout

Replace the baseline placeholder with a reviewed commit. Keep that ID fixed
for the whole task. If you have only local edits, request a preview.

**Configuration only**

> $proofkiwi Starting from the approved commit <SHA>, trace cache.retention
> in examples/store/project.json. Would changing retention to 360 minutes
> preserve all guarantees? Find the smallest safe TTL between 1 and 1440.
> Leave the files unchanged.

The retry at minute 720 needs a TTL of at least 721. A 360-minute TTL
breaks the original guarantee.

**Configuration and contract**

> /proofkiwi Compare examples/store against examples/short-window.
> Explain why both verify, find a retry that loses coverage and suggest a
> repair that preserves the original window. Do not change either requirement.

The directory comparison reveals a narrower domain. A repair on the revised
manifest needs `--protect examples/store/project.json` to retain the original
promise. Only use that path if it comes from a trusted checkout.

**No matching contract**

> $proofkiwi Check whether our batch timeout has a declared guarantee.
> If coverage is missing, describe the gap and draft an unapproved model
> under proposals/batches/. Leave the baseline alone.

## Inspect the commands without an agent

In an unmodified release checkout, use a self-comparison as a smoke test.

```sh
GUARD="$PWD/skills/proofkiwi/scripts/guard.py"
BASE=$(git rev-parse HEAD)
PROJECT=examples/store/project.json
python -I "$GUARD" discover --base "$BASE"
python -I "$GUARD" plan --base "$BASE" --project "$PROJECT" --node cache.retention
python -I "$GUARD" after --base "$BASE" --head "$(git rev-parse HEAD)" --project "$PROJECT"
```

The JSON schema is `proofkiwi-agent/1`. Discovery inspects regular committed
JSON blobs up to 4 MiB each. An identified manifest still needs validation.
The plan lists reachable goals, declared formulas and configuration bindings.
The final command checks HEAD and Git status for the manifest, its current
configuration and protected paths before and after running the audit.
Its scope excludes application source and unrelated working files. The
reports can contain private source paths and values. Keep them local.

| Exit | Meaning |
|---|---|
| 0 | FOUND or PLANNED indicates progress. Only VERIFIED in the after phase confirms the scoped audit. |
| 1 | BLOCKED. Inspect affected goals and protected policy changes. |
| 2 | STALE, INVALID, NO_CONTRACT or NO_COVERAGE. Resolve the gap before claiming success. |
| 3 | UNKNOWN. The solver or the 180-second audit budget was inconclusive. |

## Validation

```sh
python -m unittest discover -s tests -p 'test_skill.py' -v
# Optional, with both clients installed and on PATH
python tests/client_discovery.py -v
```

The first suite executes the guard and CLI in both installation layouts
against temporary Git histories. It covers the TTL regression, optimal
repair, simultaneous weakening, dirty inputs and missing evidence.
The second test queries local command registration with isolated client
homes. Neither sends a prompt to a model. Agent reasoning and wording can vary.

#!/usr/bin/env bash
# Create a one-character regression without touching the current working tree.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
demo=$(mktemp -d)
trap 'rm -rf "$demo"' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY
cd "$demo"
git init -q
git config user.name 'ProofKiwi demo'
git config user.email 'demo@example.org'
git config commit.gpgSign false
git config core.hooksPath /dev/null
mkdir -p .proofkiwi examples/python
cp "$root/.proofkiwi/functions.json" .proofkiwi/
cp "$root"/examples/python/{retry,rounding,delivery}.{py,json} examples/python/
git add -f .proofkiwi examples/python
git commit -qm 'Register the baseline functions'
sed 's/return delay < ttl/return delay <= ttl/' "$root/examples/python/retry.py" > examples/python/retry.py
git commit -qam 'Accept equality at expiration'
status=0
proofkiwi review-python --base HEAD~1 --show delay > review.md || status=$?
sed '/^### Reproduce locally/,$d' review.md
if [[ "$status" != 1 ]] || ! grep -q REFUTED review.md; then
  echo 'Expected a refuted function and a blocked review' >&2
  exit 1
fi

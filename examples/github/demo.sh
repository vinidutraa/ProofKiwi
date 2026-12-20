#!/usr/bin/env bash
# Reproduce a PR that changes both settings and requirements in an isolated repo.
set -euo pipefail
examples=$(cd "$(dirname "$0")/.." && pwd)
demo=$(mktemp -d)
trap 'rm -rf "$demo"' EXIT

unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY
cd "$demo"
git init -q
git config user.name 'ProofKiwi demo'
git config user.email 'demo@example.org'
git config commit.gpgSign false
git config core.hooksPath /dev/null

snapshot() {
  cp "$examples/$1/project.json" "$examples/$1/config.json" .
  git add -f project.json config.json
  git commit -qm "$1"
}

snapshot store
base=$(git rev-parse HEAD)
snapshot short-window
status=0
proofkiwi review --base "$base" --head HEAD --show delay > review.md || status=$?
sed '/^### Reproduce locally/,$d' review.md
echo 'To recreate the temporary commits, run bash examples/github/demo.sh'
if [[ "$status" != 1 ]]; then
  echo "Expected a blocked review, got exit $status" >&2
  exit 1
fi

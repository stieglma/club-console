#!/bin/sh
# Run from the repository root before the first public push (and after changes).
# Never stages changes in the real index or writes secret-bearing reports.
set -eu
root=$(git rev-parse --show-toplevel)
cd "$root"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM

# Check the real index too: a clean working copy can mask a staged secret.
gitleaks git --pre-commit --staged --redact --ignore-gitleaks-allow

# Snapshot all publication candidates, including untracked/non-ignored files.
# Start from the actual index to retain any force-added ignored files.
index=$(git rev-parse --git-path index)
if [ -f "$index" ]; then
  cp "$index" "$tmp/index"
fi
export GIT_INDEX_FILE="$tmp/index"
git add --all
mkdir "$tmp/tree"
git checkout-index --all --prefix="$tmp/tree/"
gitleaks dir --redact --ignore-gitleaks-allow "$tmp/tree"
unset GIT_INDEX_FILE

if git show-ref --quiet; then
  gitleaks git --log-opts='--all --full-history' --redact --ignore-gitleaks-allow
else
  echo 'No committed history/refs exist yet; publication snapshot and index scanned.'
fi

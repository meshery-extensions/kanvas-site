#!/usr/bin/env bash
# This receives no PR number or files from the close signal. Verify each of the
# destination's published PRs against the source repository instead.
set -euo pipefail
script_dir=$(cd "$(dirname "$0")" && pwd)
cd "$GITHUB_WORKSPACE/.preview-pages"
git fetch --quiet origin refs/heads/gh-pages
if ! git cat-file -e 'FETCH_HEAD:pr-preview'; then
  printf 'complete=true\nresult_mode=sweep\nclosed_prs=\n' >> "$GITHUB_OUTPUT"
  exit 0
fi
# Read the committed directory listing, not state from a PR-supplied artifact.
list=$(git ls-tree --name-only -d 'FETCH_HEAD:pr-preview')
closed=()
while IFS= read -r entry; do
  if [[ "$entry" =~ ^pr-([1-9][0-9]*)$ ]]; then
    number=${BASH_REMATCH[1]}
    result=$(mktemp "$RUNNER_TEMP/close-preview.XXXXXX")
    if ! PR_NUMBER="$number" MODE=remove GITHUB_OUTPUT="$result" bash "$script_dir/publish-preview.sh"; then
      rm -f -- "$result"
      exit 1
    fi
    if grep -qx 'complete=true' "$result"; then closed+=("$number"); fi
    rm -f -- "$result"
  fi
done <<< "$list"
{ printf 'complete=true\nresult_mode=sweep\n'; printf 'closed_prs=%s\n' "${closed[*]}"; } >> "$GITHUB_OUTPUT"

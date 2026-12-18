#!/usr/bin/env bash
# Exercise ordinary publication and cleanup in a temporary local Pages repository.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
export GITHUB_WORKSPACE="$root/work" RUNNER_TEMP="$root/temp" GITHUB_REPOSITORY=example/production
export PR_NUMBER=8 HEAD_REPO_ID=42 PREVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
export GITHUB_OUTPUT="$root/result" FAKE_PR_STATE="$root/pr" MODE=publish
mkdir -p "$root/bin" "$GITHUB_WORKSPACE" "$RUNNER_TEMP/preview-static"
printf '%s\n' '#!/bin/sh' 'cat "$FAKE_PR_STATE"' > "$root/bin/gh"
chmod +x "$root/bin/gh"
export PATH="$root/bin:$PATH"
git init -q --bare -b gh-pages "$root/pages.git"
git clone -q "$root/pages.git" "$GITHUB_WORKSPACE/.preview-pages"
cd "$GITHUB_WORKSPACE/.preview-pages"
git config user.name Fixture
git config user.email fixture@example.invalid
printf '%s\n' 'Host configuration' > index.html
mkdir -p pr-preview/pr-1
printf '%s\n' 'Another preview' > pr-preview/pr-1/index.html
git add .
git commit -qm 'Set up fixture'
git push -q origin HEAD:gh-pages
printf '%s\n' 'Current preview' > "$RUNNER_TEMP/preview-static/index.html"
printf 'open\tmaster\t42\t%s\n' bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb > "$FAKE_PR_STATE"
bash "$src/publish-preview.sh"
[[ ! -e pr-preview/pr-8 && ! -e "$GITHUB_OUTPUT" ]]
printf 'open\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
bash "$src/publish-preview.sh"
[[ $(<pr-preview/pr-8/index.html) == 'Current preview' && $(<index.html) == 'Host configuration' ]]
grep -qx 'complete=true' "$GITHUB_OUTPUT"
MODE=remove bash "$src/publish-preview.sh"
[[ -f pr-preview/pr-8/index.html ]]
printf 'closed\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
MODE=remove bash "$src/publish-preview.sh"
[[ ! -e pr-preview/pr-8 && -f pr-preview/pr-1/index.html && $(<index.html) == 'Host configuration' ]]

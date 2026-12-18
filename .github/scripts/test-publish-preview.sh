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

# An API failure must fail the step rather than look like a superseded build.
printf '%s\n' '#!/bin/sh' 'exit 1' > "$root/bin/gh"
rm -f "$GITHUB_OUTPUT"
if bash "$src/publish-preview.sh" 2>/dev/null; then exit 1; fi
[[ ! -e "$GITHUB_OUTPUT" ]]
printf '%s\n' '#!/bin/sh' 'cat "$FAKE_PR_STATE"' > "$root/bin/gh"

# Retention: the new preview plus the five newest others are kept; older ones are evicted.
printf 'open\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
git fetch -q origin gh-pages && git reset -q --hard FETCH_HEAD
for n in 11 12 13 14 15 16 17; do
  mkdir -p "pr-preview/pr-$n"
  printf '%s\n' "preview $n" > "pr-preview/pr-$n/index.html"
  git add .
  GIT_COMMITTER_DATE="2030-01-0$((n - 10))T00:00:00Z" git commit -qm "preview $n"
done
git push -q origin HEAD:gh-pages
PR_NUMBER=9 bash "$src/publish-preview.sh"
git fetch -q origin gh-pages && git reset -q --hard FETCH_HEAD
kept=$(ls pr-preview | sort -V | tr '\n' ' ')
[[ "$kept" == 'pr-9 pr-13 pr-14 pr-15 pr-16 pr-17 ' || "$kept" == 'pr-13 pr-14 pr-15 pr-16 pr-17 pr-9 ' ]]
grep -qx 'removed=12 11 1' "$GITHUB_OUTPUT"

# Push retry: a destination that rejects the first push is retried and succeeds.
hook="$root/pages.git/hooks/pre-receive"
printf '%s\n' '#!/bin/sh' "if [ ! -e \"$root/rejected\" ]; then touch \"$root/rejected\"; echo busy >&2; exit 1; fi" > "$hook"
chmod +x "$hook"
git -C "$root/pages.git" config core.hooksPath "$root/pages.git/hooks"
printf '%s\n' 'Retried' > "$RUNNER_TEMP/preview-static/index.html"
PR_NUMBER=10 bash "$src/publish-preview.sh"
[[ -e "$root/rejected" ]]
git fetch -q origin gh-pages && git reset -q --hard FETCH_HEAD
[[ $(<pr-preview/pr-10/index.html) == 'Retried' ]]

# A close-only run before the first publication is a clean no-op. If a new
# open PR closes while its first preview is being pushed, the publisher itself
# must remove it even if no later close job is available to do so.
preview_ref() { git -C "$root/pages.git" rev-parse refs/heads/gh-pages; }
first=29
before=$(preview_ref)
printf 'closed\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
PR_NUMBER=$first MODE=remove bash "$src/publish-preview.sh"
[[ $(preview_ref) == "$before" && ! -e pr-preview/pr-$first ]]
printf 'open\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
cat > "$hook" <<'HOOK'
#!/bin/sh
if [ ! -e "$FAKE_PR_STATE.closed-on-push" ]; then
  touch "$FAKE_PR_STATE.closed-on-push"
  printf 'closed\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
fi
HOOK
rm -f "$GITHUB_OUTPUT"
PR_NUMBER=$first bash "$src/publish-preview.sh"
[[ -e "$FAKE_PR_STATE.closed-on-push" && $(preview_ref) != "$before" ]]
git fetch -q origin gh-pages && git reset -q --hard FETCH_HEAD
[[ ! -e pr-preview/pr-$first ]]
grep -qx 'result_mode=remove' "$GITHUB_OUTPUT"
after=$(preview_ref)
PR_NUMBER=$first MODE=remove bash "$src/publish-preview.sh"
[[ $(preview_ref) == "$after" ]]

# Post-write reconciliation. Each case publishes PR 31 while the destination
# changes the PR's state after the push, then checks what remains at the tip.
rm -f "$hook" "$hook".*
clear_hooks() { rm -f "$root/pages.git/hooks/pre-receive" "$root/pages.git/hooks/post-receive"; }
sync_tip() { git fetch -q origin gh-pages && git reset -q --hard FETCH_HEAD; }
race_case() { # <new state line> : change state on first push
  clear_hooks; rm -f "$FAKE_PR_STATE.raced"
  printf 'open\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
  cat > "$root/pages.git/hooks/pre-receive" <<HOOK
#!/bin/sh
if [ ! -e "$FAKE_PR_STATE.raced" ]; then touch "$FAKE_PR_STATE.raced"; printf '%b\n' '$1' > "$FAKE_PR_STATE"; fi
HOOK
  chmod +x "$root/pages.git/hooks/pre-receive"
  rm -f "$GITHUB_OUTPUT"
  PR_NUMBER=31 bash "$src/publish-preview.sh"
  sync_tip
}
# Changed head and retargeted base both withdraw this writer's own preview.
race_case "open\tmaster\t42\tcccccccccccccccccccccccccccccccccccccccc"
[[ ! -e pr-preview/pr-31 && $(<index.html) == 'Host configuration' && ! -e "$GITHUB_OUTPUT" ]]
race_case "open\tdevelop\t42\t$PREVIEW_SHA"
[[ ! -e pr-preview/pr-31 && $(<index.html) == 'Host configuration' && ! -e "$GITHUB_OUTPUT" ]]
# A close of a retargeted PR is still cleaned up (identity, not the old base).
mkdir -p pr-preview/pr-32 && printf x > pr-preview/pr-32/index.html
git add . && git commit --signoff -qm 'pr 32' && git push -q origin HEAD:gh-pages
printf 'closed\tdevelop\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
clear_hooks
PR_NUMBER=32 MODE=remove bash "$src/publish-preview.sh"
sync_tip
[[ ! -e pr-preview/pr-32 && $(<index.html) == 'Host configuration' ]]
# Another writer's replacement at the same path must be left intact.
clear_hooks; rm -f "$FAKE_PR_STATE.raced"
printf 'open\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
cat > "$root/pages.git/hooks/pre-receive" <<HOOK
#!/bin/sh
if [ ! -e "$FAKE_PR_STATE.raced" ]; then touch "$FAKE_PR_STATE.raced"; printf 'open\tmaster\t42\tdddddddddddddddddddddddddddddddddddddddd\n' > "$FAKE_PR_STATE"; fi
HOOK
cat > "$root/pages.git/hooks/post-receive" <<'HOOK'
#!/bin/sh
[ -e "$GIT_DIR/replaced" ] && exit 0
touch "$GIT_DIR/replaced"
export GIT_INDEX_FILE="$GIT_DIR/tmp-index"
unset GIT_QUARANTINE_PATH
git read-tree refs/heads/gh-pages
blob=$(printf 'Replacement' | git hash-object -w --stdin)
git update-index --add --cacheinfo 100644,"$blob",pr-preview/pr-33/index.html
tree=$(git write-tree)
commit=$(git commit-tree "$tree" -p refs/heads/gh-pages -m replacement)
git update-ref refs/heads/gh-pages "$commit"
rm -f "$GIT_INDEX_FILE"
HOOK
chmod +x "$root/pages.git/hooks/"*-receive
PR_NUMBER=33 bash "$src/publish-preview.sh"
sync_tip
[[ $(<pr-preview/pr-33/index.html) == 'Replacement' ]]
clear_hooks

# Aggregate budget: an oversized host fails before anything is pushed.
before=$(preview_ref)
printf 'open\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
if PR_NUMBER=34 PREVIEW_BUDGET_BYTES=10 bash "$src/publish-preview.sh" 2>/dev/null; then exit 1; fi
[[ $(preview_ref) == "$before" ]]

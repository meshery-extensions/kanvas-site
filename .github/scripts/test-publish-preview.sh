#!/usr/bin/env bash
# Exercise ordinary publication and cleanup in a temporary local Pages repository.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
root=$(mktemp -d)
trap 'rm -rf -- "$root"' EXIT
export GITHUB_WORKSPACE="$root/work" RUNNER_TEMP="$root/temp" GITHUB_REPOSITORY=example/production
export GITHUB_RUN_ID=501 GITHUB_RUN_ATTEMPT=1 PR_NUMBER=8 HEAD_REPO_ID=42 PREVIEW_SHA=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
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
printf 'closed\tother-base\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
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
grep -qx 'result_mode=rollback' "$GITHUB_OUTPUT"
after=$(preview_ref)
PR_NUMBER=$first MODE=remove bash "$src/publish-preview.sh"
[[ $(preview_ref) == "$after" ]]

# New head or base can also arrive during the push. Remove only this run's
# version and leave unrelated previews and the Pages root unchanged.
cat > "$hook" <<'HOOK'
#!/bin/sh
if [ ! -e "$FAKE_PR_STATE.changed-on-push" ]; then
  touch "$FAKE_PR_STATE.changed-on-push"
  printf 'open\t%s\t42\t%s\n' "$CHANGED_BASE" "$CHANGED_SHA" > "$FAKE_PR_STATE"
fi
HOOK
for scenario in head base; do
  if [[ "$scenario" == head ]]; then
    export CHANGED_BASE=master CHANGED_SHA=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
  else
    export CHANGED_BASE=other-base CHANGED_SHA="$PREVIEW_SHA"
  fi
  rm -f "$FAKE_PR_STATE.changed-on-push" "$GITHUB_OUTPUT"
  printf 'open\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
  PR_NUMBER=30 GITHUB_RUN_ATTEMPT=2 bash "$src/publish-preview.sh"
  git fetch -q origin gh-pages && git reset -q --hard FETCH_HEAD
  [[ ! -e pr-preview/pr-30 && $(<index.html) == 'Host configuration' ]]
  grep -qx 'result_mode=rollback' "$GITHUB_OUTPUT"
done

# Even if another writer replaces the just-published subtree before the fetch
# for rollback, the publisher may not delete that newer version.
rm -f "$hook" "$GITHUB_OUTPUT"
printf 'open\tmaster\t42\t%s\n' "$PREVIEW_SHA" > "$FAKE_PR_STATE"
post="$root/pages.git/hooks/post-receive"
cat > "$post" <<'HOOK'
#!/usr/bin/env bash
set -eu
[[ ! -e "$FAKE_PR_STATE.external-writer" ]] || exit 0
touch "$FAKE_PR_STATE.external-writer"
printf 'open\tmaster\t42\t%s\n' bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb > "$FAKE_PR_STATE"
branch=refs/heads/gh-pages
commit=$(git rev-parse "$branch")
export GIT_INDEX_FILE="$FAKE_PR_STATE.external-index"
export GIT_AUTHOR_NAME=Fixture GIT_AUTHOR_EMAIL=fixture@example.invalid
export GIT_COMMITTER_NAME=Fixture GIT_COMMITTER_EMAIL=fixture@example.invalid
git read-tree "$commit"
blob=$(printf 'Other version\n' | git hash-object -w --stdin)
git update-index --add --cacheinfo "100644,$blob,pr-preview/pr-31/index.html"
next=$(git commit-tree "$(git write-tree)" -p "$commit" -m 'Replace fixture preview')
git update-ref "$branch" "$next" "$commit"
HOOK
chmod +x "$post"
PR_NUMBER=31 GITHUB_RUN_ATTEMPT=3 bash "$src/publish-preview.sh"
git fetch -q origin gh-pages && git reset -q --hard FETCH_HEAD
[[ $(<pr-preview/pr-31/index.html) == 'Other version' && ! -e "$GITHUB_OUTPUT" ]]

# A generic close signal is not trusted to name a PR. The sweep discovers
# published previews, and removes only the one GitHub confirms is closed.
rm -f "$post" "$GITHUB_OUTPUT"
cat > "$root/bin/gh" <<'MOCK'
#!/bin/sh
case "$2" in
  */pulls/31) printf 'closed\tother-base\t42\t%s\n' "$PREVIEW_SHA" ;;
  *) printf 'open\tmaster\t42\t%s\n' "$PREVIEW_SHA" ;;
esac
MOCK
bash "$src/sweep-closed-previews.sh"
[[ ! -e pr-preview/pr-31 && -f pr-preview/pr-17/index.html ]]
grep -Fxq 'result_mode=sweep' "$GITHUB_OUTPUT"
grep -Fxq 'closed_prs=31' "$GITHUB_OUTPUT"
rm -f "$GITHUB_OUTPUT"
before=$(preview_ref)
bash "$src/sweep-closed-previews.sh"
[[ $(preview_ref) == "$before" ]]
grep -Fxq 'closed_prs=' "$GITHUB_OUTPUT"

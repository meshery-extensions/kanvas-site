#!/usr/bin/env bash
# Run only from the trusted publisher; use the source token for PR state and the
# destination checkout's restricted credential for git. Never run preview files.
set -euo pipefail
[[ "$PR_NUMBER" =~ ^[1-9][0-9]*$ ]]
path="pr-preview/pr-$PR_NUMBER"

still_current() {
  local current
  if ! current=$(gh api "repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER" --jq \
    '[.state, .base.ref, (.head.repo.id // 0), .head.sha] | @tsv'); then
    printf 'Unable to read pull request state.\n' >&2
    return 2
  fi
  if [[ "$MODE" == remove ]]; then
    [[ "$current" == "closed"$'\t'"master"$'\t'* ]]
  else
    [[ "$MODE" == publish && "$current" == "open"$'\t'"master"$'\t'"$HEAD_REPO_ID"$'\t'"$PREVIEW_SHA" ]]
  fi
}

# Exit quietly when superseded (status 1); fail the step when state is unknown (2+).
require_current() {
  local status=0
  still_current || status=$?
  if (( status == 1 )); then exit 0; fi
  if (( status > 1 )); then exit "$status"; fi
}

cd "$GITHUB_WORKSPACE/.preview-pages"
git config core.hooksPath /dev/null
git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
for attempt in 1 2 3 4 5; do
  git fetch --quiet origin refs/heads/gh-pages
  git reset --quiet --hard FETCH_HEAD
  # Each retry is rebuilt against the current destination branch.
  require_current
  # Refuse any non-directory parent (including a symlink) in the deployment tree.
  if [[ -L pr-preview || ( -e pr-preview && ! -d pr-preview ) ]]; then exit 1; fi
  rm -rf -- "$path"
  if [[ "$MODE" == publish ]]; then
    mkdir -p -- "$path"
    cp -R -- "$RUNNER_TEMP/preview-static/." "$path/"
    # Retain the six newest preview directories, protecting the one being published.
    mapfile -t previews < <(
      for old in pr-preview/pr-*; do
        if [[ "$old" =~ ^pr-preview/pr-[1-9][0-9]*$ && "$old" != "$path" && -d "$old" && ! -L "$old" ]]; then
          printf '%s %s\n' "$(git log -1 --format=%ct -- "$old" || true)" "$old"
        fi
      done | sort -k1,1nr -k2,2 | awk 'NF == 2 {print $2}'
    )
    removed=()
    for old in "${previews[@]:5}"; do rm -rf -- "$old"; removed+=("${old#pr-preview/pr-}"); done
  else
    removed=()
  fi
  # The branch's root Pages configuration and all non-preview paths are untouched.
  if [[ -e pr-preview ]] || git ls-files --error-unmatch pr-preview >/dev/null 2>&1; then
    git add -Af -- pr-preview
  fi
  if ! git diff --cached --quiet; then
    git commit --quiet -m "Update preview for PR #$PR_NUMBER"
    require_current
    if ! git push --quiet origin HEAD:refs/heads/gh-pages; then
      sleep "$attempt"
      continue
    fi
  fi
  { printf 'complete=true\n'; printf 'removed=%s\n' "${removed[*]}"; } >> "$GITHUB_OUTPUT"
  exit 0
done
printf 'Preview destination changed during each publication attempt.\n' >&2
exit 1

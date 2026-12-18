#!/usr/bin/env bash
# Run only from the trusted publisher; use the source token for PR state and the
# destination checkout's restricted credential for git. Never run preview files.
set -euo pipefail
[[ "$PR_NUMBER" =~ ^[1-9][0-9]*$ ]]
path="pr-preview/pr-$PR_NUMBER"

read_current() {
  local current
  if ! current=$(gh api "repos/$GITHUB_REPOSITORY/pulls/$PR_NUMBER" --jq \
    '[.state, .base.ref, (.head.repo.id // 0), .head.sha] | @tsv'); then
    printf 'Unable to read pull request state.\n' >&2
    return 2
  fi
  IFS=$'\t' read -r state base head_repo head_sha <<< "$current"
  if [[ "$state" != open && "$state" != closed ]]; then
    printf 'Unexpected pull request state.\n' >&2
    return 2
  fi
}

still_current() {
  read_current || return $?
  if [[ "$MODE" == reconcile ]]; then
    true
  elif [[ "$MODE" == remove ]]; then
    # Closure is the only requirement; a retargeted PR must still be cleaned up.
    [[ "$state" == closed ]]
  else
    [[ "$MODE" == publish && "$state" == open && "$base" == master &&
       "$head_repo" == "$HEAD_REPO_ID" && "$head_sha" == "$PREVIEW_SHA" ]]
  fi
}

# Exit quietly when superseded (status 1); fail when state is unknown (2+).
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
# Stay well under the 1 GiB Pages limit; the whole host counts, not one preview.
BUDGET_BYTES=${PREVIEW_BUDGET_BYTES:-$((800 * 1024 * 1024))}
evicted=()
guard_tree=
# A finished publication can need a second pass to reconcile a concurrent close.
for reconcile in initial after-close; do
  for attempt in 1 2 3 4 5; do
    git fetch --quiet origin refs/heads/gh-pages
    git reset --quiet --hard FETCH_HEAD
    # Each retry is rebuilt against the current destination branch.
    require_current
    # Refuse any non-directory parent (including a symlink) in the deployment tree.
    if [[ -L pr-preview || ( -e pr-preview && ! -d pr-preview ) ]]; then exit 1; fi
    # A reconcile pass removes only the subtree this writer published, never a replacement.
    if [[ "$MODE" != reconcile || "$(git rev-parse -q --verify "HEAD:$path" || true)" == "$guard_tree" ]]; then
      rm -rf -- "$path"
    fi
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
    used=$(du -sb --exclude=.git . | cut -f1)
    if (( used > BUDGET_BYTES )); then
      printf 'Pages site would use %s bytes, over the %s byte budget.\n' "$used" "$BUDGET_BYTES" >&2
      exit 1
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
    evicted+=("${removed[@]}")
    if [[ "$MODE" == publish ]]; then guard_tree=$(git rev-parse -q --verify "HEAD:$path" || true); fi
    read_current
    if [[ "$reconcile" == initial ]]; then
      if [[ "$MODE" == publish && "$state" == closed ]]; then
        # A close can win after the last pre-push read, including on the first
        # publish. Reconcile from the fresh branch while the publisher lock is held.
        MODE=remove
        continue 2
      elif [[ "$MODE" == publish && ( "$state" != open || "$base" != master || "$head_repo" != "$HEAD_REPO_ID" || "$head_sha" != "$PREVIEW_SHA" ) ]]; then
        # Base or head changed after the write: withdraw only what was published.
        MODE=reconcile
        continue 2
      elif [[ "$MODE" == remove && "$state" != closed ]]; then
        exit 0
      fi
    fi
    if [[ "$MODE" == reconcile ]]; then exit 0; fi
    if [[ "$MODE" == publish && ( "$state" != open || "$base" != master || "$head_repo" != "$HEAD_REPO_ID" || "$head_sha" != "$PREVIEW_SHA" ) ]]; then
      exit 0
    fi
    if [[ "$MODE" == remove && "$state" != closed ]]; then
      exit 0
    fi
    { printf 'complete=true\n'; printf 'removed=%s\n' "${evicted[*]}"; printf 'result_mode=%s\n' "$MODE"; } >> "$GITHUB_OUTPUT"
    exit 0
  done
  printf 'Preview destination changed during each publication attempt.\n' >&2
  exit 1
done

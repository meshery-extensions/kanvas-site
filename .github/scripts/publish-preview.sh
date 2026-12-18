#!/usr/bin/env bash
# Run only from the trusted publisher; use the source token for PR state and the
# destination checkout's restricted credential for git. Never run preview files.
set -euo pipefail
[[ "$PR_NUMBER" =~ ^[1-9][0-9]*$ ]]
path="pr-preview/pr-$PR_NUMBER"
script_dir=$(cd "$(dirname "$0")" && pwd)
case "$MODE" in
  publish) [[ "${GITHUB_RUN_ID:-}" =~ ^[1-9][0-9]*$ && "${GITHUB_RUN_ATTEMPT:-}" =~ ^[1-9][0-9]*$ ]] ;;
  remove) ;;
  *) exit 2 ;;
esac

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

publication_current() {
  [[ "$state" == open && "$base" == master && "$head_repo" == "$HEAD_REPO_ID" && "$head_sha" == "$PREVIEW_SHA" ]]
}

still_current() {
  read_current || return $?
  case "$MODE" in
    remove) [[ "$state" == closed ]] ;;
    publish) publication_current ;;
    rollback) ! publication_current ;;
  esac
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
evicted=()
# A finished publication can need a second pass to reconcile a concurrent close.
for reconcile in initial recheck; do
  for attempt in 1 2 3 4 5; do
    git fetch --quiet origin refs/heads/gh-pages
    git reset --quiet --hard FETCH_HEAD
    # Each retry is rebuilt against the current destination branch.
    require_current
    # Refuse any non-directory parent (including a symlink) in the deployment tree.
    if [[ -L pr-preview || ( -e pr-preview && ! -d pr-preview ) ]]; then exit 1; fi
    if [[ "$MODE" == rollback ]]; then
      # A later or manual write may have replaced the subtree. Delete only the
      # exact version this run installed (its tree includes our run marker).
      actual_tree=$(git rev-parse --verify "HEAD:$path" 2>/dev/null || true)
      if [[ "$actual_tree" != "$installed_tree" ]]; then exit 0; fi
    fi
    rm -rf -- "$path"
    if [[ "$MODE" == publish ]]; then
      mkdir -p -- "$path"
      cp -R -- "$RUNNER_TEMP/preview-static/." "$path/"
      printf '%s:%s:%s\n' "$GITHUB_RUN_ID" "$GITHUB_RUN_ATTEMPT" "$PREVIEW_SHA" > "$path/.kanvas-preview-build"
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
      # Evict additional oldest previews only if needed to stay below the Pages size limit.
      budget_evictions=$(python3 "$script_dir/check-preview-budget.py" . 800000000 "$path" "${previews[@]:0:5}")
      while IFS= read -r old; do
        [[ -n "$old" ]] || continue
        rm -rf -- "$old"
        removed+=("${old#pr-preview/pr-}")
      done <<< "$budget_evictions"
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
    evicted+=("${removed[@]}")
    read_current
    if [[ "$MODE" == publish && "$reconcile" == initial ]] && ! publication_current; then
      # Close, retargeting, or a new head can win after the last pre-push read.
      installed_tree=$(git rev-parse --verify "HEAD:$path")
      MODE=rollback
      continue 2
    fi
    if [[ "$MODE" == remove && "$state" != closed ]]; then exit 0; fi
    { printf 'complete=true\n'; printf 'removed=%s\n' "${evicted[*]}"; printf 'result_mode=%s\n' "$MODE"; } >> "$GITHUB_OUTPUT"
    exit 0
  done
  printf 'Preview destination changed during each publication attempt.\n' >&2
  exit 1
done

#!/usr/bin/env bash
# Fetch upstream/main (taixuann/rstack) and cleanly merge updates into t3-rstack.
# Usage:
#   scripts/sync_upstream.sh [--check [--fetch]]
set -euo pipefail

UPSTREAM_REMOTE="${UPSTREAM_REMOTE:-upstream}"
UPSTREAM_URL="${UPSTREAM_URL:-https://github.com/taixuann/rstack.git}"
UPSTREAM_BRANCH="${UPSTREAM_BRANCH:-main}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

CHECK_ONLY=0
CHECK_FETCH=0

while [ $# -gt 0 ]; do
  case "$1" in
    --check|--dry-run)
      CHECK_ONLY=1
      ;;
    --fetch)
      CHECK_FETCH=1
      ;;
    -h|--help)
      sed -n '2,4p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "sync_upstream.sh: unknown option '$1'" >&2
      exit 2
      ;;
  esac
  shift
done

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "sync_upstream.sh: $ROOT is not a git repository" >&2
  exit 1
fi

ensure_remote() {
  if git remote get-url "$UPSTREAM_REMOTE" >/dev/null 2>&1; then
    current_url=$(git remote get-url "$UPSTREAM_REMOTE")
    if [ "$current_url" != "$UPSTREAM_URL" ]; then
      echo "Warning: remote '$UPSTREAM_REMOTE' points to '$current_url' (expected '$UPSTREAM_URL')" >&2
    fi
  elif [ "$CHECK_ONLY" -eq 1 ]; then
    echo "Missing remote '$UPSTREAM_REMOTE' (expected '$UPSTREAM_URL')" >&2
    return 1
  else
    git remote add "$UPSTREAM_REMOTE" "$UPSTREAM_URL"
    echo "Added remote '$UPSTREAM_REMOTE' -> $UPSTREAM_URL"
  fi
}

ensure_remote
ref="$UPSTREAM_REMOTE/$UPSTREAM_BRANCH"

if [ "$CHECK_ONLY" -eq 1 ]; then
  bash -n "$0"
  if [ "$CHECK_FETCH" -eq 1 ]; then
    git fetch --quiet "$UPSTREAM_REMOTE" "$UPSTREAM_BRANCH"
  fi
  dirty=$(git status --porcelain)
  if [ -n "$dirty" ]; then
    echo "check: working tree has uncommitted changes (clean required before merging)"
  else
    echo "check: working tree is clean"
  fi
  if git rev-parse --verify "$ref" >/dev/null 2>&1; then
    counts=$(git rev-list --left-right --count "HEAD...$ref")
    ahead=$(printf '%s\n' "$counts" | awk '{print $1}')
    behind=$(printf '%s\n' "$counts" | awk '{print $2}')
    echo "check: $UPSTREAM_REMOTE ($UPSTREAM_URL) -> ahead=$ahead behind=$behind relative to $ref"
  else
    echo "check: ref $ref not fetched yet; run 'scripts/sync_upstream.sh --check --fetch' or 'scripts/sync_upstream.sh'"
  fi
  exit 0
fi

if [ -n "$(git status --porcelain)" ]; then
  echo "sync_upstream.sh: working tree is dirty; commit or stash changes before syncing." >&2
  exit 1
fi

echo "==> Fetching $UPSTREAM_REMOTE/$UPSTREAM_BRANCH ($UPSTREAM_URL)..."
git fetch "$UPSTREAM_REMOTE" "$UPSTREAM_BRANCH"

if git merge-base --is-ancestor "$ref" HEAD; then
  echo "Already up to date with $ref ($(git rev-parse --short "$ref"))."
  exit 0
fi

echo "==> Incoming commits from $ref:"
git log --oneline "HEAD..$ref"

echo "==> Merging $ref into $(git rev-parse --abbrev-ref HEAD)..."
if ! git merge --no-edit "$ref"; then
  echo "" >&2
  echo "Merge conflicts detected. Overlay files to preserve for t3-rstack:" >&2
  echo "  plugin.json, .antigravity-plugin/plugin.json, .claude-plugin/plugin.json, .codex-plugin/plugin.json, hooks/, hooks.json, models.json, README.md" >&2
  echo "Conflicting files:" >&2
  git diff --name-only --diff-filter=U >&2
  exit 1
fi

if [ -f "$ROOT/scripts/check_plugin.py" ] && command -v python3 >/dev/null 2>&1; then
  echo "==> Running scripts/check_plugin.py..."
  python3 "$ROOT/scripts/check_plugin.py"
fi

echo "Synced with $ref ($(git rev-parse --short "$ref"))."

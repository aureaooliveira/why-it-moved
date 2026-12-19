#!/usr/bin/env bash
# Opens a documentation PR with the documenter's changes, if there are any.
# Only README.md, CHANGELOG.md and docs/ may change; anything else is discarded.
# Env: PUSH_TOKEN, SOURCE_SHA.
set -euo pipefail

# Commits are authored by the repository owner. No agent identity, no co-author trailer.
COMMIT_AUTHOR_NAME="${COMMIT_AUTHOR_NAME:-Áurea Oliveira}"
COMMIT_AUTHOR_EMAIL="${COMMIT_AUTHOR_EMAIL:-aureasoliveiraa@gmail.com}"

# Push with PIPELINE_TOKEN explicitly. The Claude action leaves a git credential helper
# that answers with GH_TOKEN (the read-only default token), so pushes must not rely on
# the checkout's stored credentials.
push_branch() {
  git -c credential.helper= -c "http.https://github.com/.extraheader=" \
    push -q "https://x-access-token:${PUSH_TOKEN}@github.com/${GH_REPO}.git" "HEAD:refs/heads/$1"
}
: "${PUSH_TOKEN:?}" "${GH_REPO:?}" "${SOURCE_SHA:?}"

changed=$(git status --porcelain --untracked-files=all | cut -c4- | grep -v '^\.agent/' || true)
if [ -z "$changed" ]; then
  echo "Documentation is already up to date."
  exit 0
fi

outside=$(grep -vE '^(README\.md|CHANGELOG\.md|docs/)' <<<"$changed" || true)
if [ -n "$outside" ]; then
  echo "The documenter changed files outside the docs and they were discarded: $outside"
  git checkout -- . 2>/dev/null || true
  git clean -fdq -e .agent
  exit 0
fi

short=${SOURCE_SHA:0:7}
branch="docs/agent-$short"
git switch -q -c "$branch"
git config user.name "$COMMIT_AUTHOR_NAME"
git config user.email "$COMMIT_AUTHOR_EMAIL"
git add -A  # only docs changes are left at this point
git commit -q -m "docs: update for $short"
push_branch "$branch"
GH_TOKEN="$PUSH_TOKEN" gh pr create --base main --head "$branch" \
  --title "docs: update for $short" \
  --body "Documentation update for commit $SOURCE_SHA, written by the documenter agent." \
  --label agent-pr --label docs --draft
# Opened as a draft so the labels are in place before the review starts.
GH_TOKEN="$PUSH_TOKEN" gh pr ready "$branch"

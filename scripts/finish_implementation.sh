#!/usr/bin/env bash
# Commits the implementer's changes, pushes them, and opens or updates the pull request.
# Usage: finish_implementation.sh new <issue-number>
#        finish_implementation.sh fix <pr-number>
# Env: RESULT (the agent's structured output), GH_TOKEN (comments and labels),
#      PUSH_TOKEN (opens the PR, so that CI and the review run on it).
set -euo pipefail

# Commits are authored by the repository owner. No agent identity, no co-author trailer.
COMMIT_AUTHOR_NAME="${COMMIT_AUTHOR_NAME:-Áurea Oliveira}"
COMMIT_AUTHOR_EMAIL="${COMMIT_AUTHOR_EMAIL:-aureasoliveiraa@gmail.com}"

# Push with PIPELINE_TOKEN explicitly. The Claude action leaves a git credential helper
# that answers with GH_TOKEN (the read-only default token), so pushes must not rely on
# the checkout's stored credentials.
push_branch() {  # $1 = branch, $2 = optional extra flag such as --force
  git -c credential.helper= -c "http.https://github.com/.extraheader=" \
    push -q ${2:-} "https://x-access-token:${PUSH_TOKEN}@github.com/${GH_REPO}.git" "HEAD:refs/heads/$1"
}
mode="$1"
target="$2"
: "${PUSH_TOKEN:?}" "${GH_REPO:?}"

json=${RESULT:-}
[ -n "$json" ] || json='{}'
branch=$(git rev-parse --abbrev-ref HEAD)

stop() {
  local msg="The implementer agent stopped: $1"
  if [ "$mode" = "new" ]; then
    gh issue edit "$target" --remove-label in-progress --add-label needs-human
    gh issue comment "$target" --body "$msg"
  else
    gh pr edit "$target" --add-label needs-human
    gh pr comment "$target" --body "$msg"
  fi
  exit 0
}

status=$(jq -r '.status // "blocked"' <<<"$json")
if [ "$status" != "done" ]; then
  stop "$(jq -r '.blocker // "the run returned no result."' <<<"$json")"
fi

changed=$(git status --porcelain --untracked-files=all | cut -c4- | grep -v '^\.agent/' || true)
[ -n "$changed" ] || stop "the run produced no file changes."

protected=$(grep -E '^(\.github/|\.claude/|scripts/|CLAUDE\.md$)' <<<"$changed" || true)
[ -z "$protected" ] || stop "the change touches protected files: $(tr '\n' ' ' <<<"$protected")"

title=$(jq -r '.title // "Agent change"' <<<"$json")
git config user.name "$COMMIT_AUTHOR_NAME"
git config user.email "$COMMIT_AUTHOR_EMAIL"
git add -A  # .agent/ is ignored through .gitignore

if [ "$mode" = "new" ]; then
  git commit -q -m "$title" -m "Implements #$target"
  push_branch "$branch" --force
  {
    echo "Closes #$target"
    echo
    echo "## Summary"
    jq -r '.summary // ""' <<<"$json"
    echo
    echo "## Tests"
    jq -r '.tests // ""' <<<"$json"
    echo
    echo "_Opened by the implementer agent. The reviewer agent decides whether it merges._"
  } > .agent/pr-body.md
  GH_TOKEN="$PUSH_TOKEN" gh pr create --base main --head "$branch" \
    --title "$title" --body-file .agent/pr-body.md --label agent-pr --draft
  # Opened as a draft so the label is in place before the review starts.
  GH_TOKEN="$PUSH_TOKEN" gh pr ready "$branch"
else
  git commit -q -m "Address review feedback" -m "$title"
  push_branch "$branch"
  {
    echo "<!-- agent-fix -->"
    echo "The implementer pushed changes after the review:"
    echo
    jq -r '.summary // ""' <<<"$json"
  } > .agent/fix-comment.md
  gh pr comment "$target" --body-file .agent/fix-comment.md
fi

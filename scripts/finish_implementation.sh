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
mode="$1"
target="$2"
: "${PUSH_TOKEN:?}"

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
  git push -q -u origin "$branch"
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
  git push -q origin "$branch"
  {
    echo "<!-- agent-fix -->"
    echo "The implementer pushed changes after the review:"
    echo
    jq -r '.summary // ""' <<<"$json"
  } > .agent/fix-comment.md
  gh pr comment "$target" --body-file .agent/fix-comment.md
fi

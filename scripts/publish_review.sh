#!/usr/bin/env bash
# Posts the reviewer's verdict and acts on it:
#   approve          -> enable auto-merge (merges once every required check is green)
#   request_changes  -> start the fix workflow, up to MAX_FIX_ROUNDS times
# Exits non-zero when changes are requested, so the "agent-review" check fails.
# Env: PR, RESULT, ROUNDS, DOCS_ONLY, GH_TOKEN, PUSH_TOKEN, OWNER_LOGIN, MAX_FIX_ROUNDS (default 3).
set -euo pipefail
: "${PR:?}" "${PUSH_TOKEN:?}" "${OWNER_LOGIN:?}"

json=${RESULT:-}
if [ "${DOCS_ONLY:-false}" = "true" ]; then
  # Documenter PRs that only change README.md, CHANGELOG.md or docs/ skip the AI review.
  json='{"verdict":"approve","summary":"Documentation-only PR from the documenter agent: it changes only README.md, CHANGELOG.md or docs/, so it merges without an AI review once CI passes.","findings":[]}'
fi
[ -n "$json" ] || json='{"verdict":"request_changes","summary":"The reviewer returned no result.","findings":[]}'
rounds=${ROUNDS:-0}
max_rounds=${MAX_FIX_ROUNDS:-3}
verdict=$(jq -r '.verdict // "request_changes"' <<<"$json")
protected=""
[ -f .agent/protected.txt ] && protected=$(tr '\n' ' ' < .agent/protected.txt)

{
  echo "<!-- agent-review -->"
  if [ "$verdict" = "approve" ]; then
    echo "### Agent review: approved"
  else
    echo "### Agent review: changes requested"
  fi
  echo
  jq -r '.summary // ""' <<<"$json"
  if [ "$(jq '.findings // [] | length' <<<"$json")" -gt 0 ]; then
    echo
    echo "| Severity | Where | Finding |"
    echo "| --- | --- | --- |"
    jq -r '.findings[] | "| \(.severity) | `\(.file)\(if .line then ":\(.line)" else "" end)` | \(.comment | gsub("\n"; " ") | gsub("\\|"; "\\|")) |"' <<<"$json"
  fi
} > .agent/review.md
gh pr comment "$PR" --body-file .agent/review.md

if [ "$verdict" = "approve" ]; then
  if [ -n "$protected" ]; then
    gh pr edit "$PR" --add-label needs-human
    gh pr comment "$PR" --body "This PR changes protected files ($protected), so it will not merge on its own. @$OWNER_LOGIN, please review and merge it yourself."
    exit 0
  fi
  # The repository deletes merged branches itself.
  GH_TOKEN="$PUSH_TOKEN" gh pr merge "$PR" --auto --squash
  echo "Auto-merge enabled. The PR merges once every required check is green."
  exit 0
fi

next=$((rounds + 1))
if [ "$next" -gt "$max_rounds" ]; then
  gh pr edit "$PR" --add-label needs-human
  gh pr comment "$PR" --body "The review loop reached $max_rounds rounds without approval. Stopping here for @$OWNER_LOGIN."
  exit 1
fi
gh workflow run fix.yml -f pr="$PR"
echo "Changes requested (round $next of $max_rounds). Started the fix workflow."
exit 1

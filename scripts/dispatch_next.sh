#!/usr/bin/env bash
# Starts the implementer on the oldest issue the owner approved, one issue at a time.
# Env: GH_TOKEN, GH_REPO, OWNER_LOGIN.
set -euo pipefail
: "${GH_REPO:?}" "${OWNER_LOGIN:?}"

busy_issues=$(gh issue list --state open --label in-progress --json number --jq 'length')
open_agent_prs=$(gh pr list --state open --label agent-pr --json number --jq 'length')
if [ "$busy_issues" -gt 0 ] || [ "$open_agent_prs" -gt 0 ]; then
  echo "Pipeline busy: $busy_issues issue(s) in progress, $open_agent_prs agent PR(s) open."
  exit 0
fi

candidates=$(gh issue list --state open --label approved --limit 100 --json number,labels \
  --jq '[.[] | select([.labels[].name] | (index("core") or index("needs-human") or index("in-progress")) | not) | .number] | sort | .[]')

for n in $candidates; do
  # Only the owner can approve: check who added the label most recently.
  approver=$(gh api "repos/$GH_REPO/issues/$n/events?per_page=100" \
    --jq '[.[] | select(.event == "labeled" and .label.name == "approved")] | last | .actor.login // ""')
  if [ "$approver" != "$OWNER_LOGIN" ]; then
    echo "Issue #$n: 'approved' was added by '$approver', not by $OWNER_LOGIN. Skipping."
    continue
  fi
  # Wait until every "Depends on #N" in the issue body is closed.
  deps=$(gh issue view "$n" --json body --jq '.body // ""' | grep -oiE 'depends on #[0-9]+' | grep -oE '[0-9]+' | sort -un || true)
  waiting=""
  for d in $deps; do
    state=$(gh issue view "$d" --json state --jq .state 2>/dev/null || echo "MISSING")
    [ "$state" = "CLOSED" ] || waiting="$waiting #$d"
  done
  if [ -n "$waiting" ]; then
    echo "Issue #$n waits for:$waiting"
    continue
  fi
  gh issue edit "$n" --add-label in-progress
  gh workflow run implement.yml -f issue="$n"
  echo "Started the implementer on issue #$n."
  exit 0
done

echo "No approved issue is waiting."

#!/usr/bin/env bash
# One-time repository setup for the agent pipeline. Run it once, as the repository owner,
# after the first commit is on main:  ./scripts/setup_repo.sh
# Needs the GitHub CLI signed in with admin rights on the repository (gh auth login).
set -euo pipefail
REPO=${1:-aureaooliveira/why-it-moved}

echo "Creating labels..."
gh label create approved    --repo "$REPO" --color 0E8A16 --description "Owner approved: the pipeline may implement it" --force
gh label create in-progress --repo "$REPO" --color FBCA04 --description "An agent is working on it" --force
gh label create agent-pr    --repo "$REPO" --color 5319E7 --description "Pull request opened by the pipeline" --force
gh label create needs-human --repo "$REPO" --color D93F0B --description "The pipeline stopped and waits for the owner" --force
gh label create core        --repo "$REPO" --color 1D76DB --description "The owner implements this herself" --force
gh label create docs        --repo "$REPO" --color C5DEF5 --description "Documentation only" --force

echo "Enabling squash merge, auto-merge and branch cleanup..."
gh repo edit "$REPO" --enable-squash-merge --enable-auto-merge --delete-branch-on-merge

echo "Protecting main: CI and the agent review must pass before anything merges..."
gh api -X PUT "repos/$REPO/branches/main/protection" --input - <<'JSON'
{
  "required_status_checks": { "strict": false, "contexts": ["tests", "agent-review"] },
  "enforce_admins": false,
  "required_pull_request_reviews": null,
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON

echo "Done. Remaining: add the CLAUDE_CODE_OAUTH_TOKEN and PIPELINE_TOKEN secrets (see docs/pipeline.md)."

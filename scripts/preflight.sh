#!/usr/bin/env bash
# Checks that PIPELINE_TOKEN can push and use the API before an agent spends its run.
# Env: PUSH_TOKEN, GH_REPO.
set -euo pipefail
: "${PUSH_TOKEN:?PIPELINE_TOKEN is empty or missing}" "${GH_REPO:?}"

# A dry-run push asks GitHub for write access without changing anything.
if ! git -c credential.helper= -c "http.https://github.com/.extraheader=" \
    push --dry-run -q "https://x-access-token:${PUSH_TOKEN}@github.com/${GH_REPO}.git" \
    "HEAD:refs/heads/preflight/check-${GITHUB_RUN_ID:-local}" 2>/dev/null; then
  echo "::error::PIPELINE_TOKEN cannot push to $GH_REPO. Check that it is valid and has read and write access to Contents."
  exit 1
fi

if ! GH_TOKEN="$PUSH_TOKEN" gh api "repos/$GH_REPO/pulls?per_page=1" --silent; then
  echo "::error::PIPELINE_TOKEN cannot read pull requests in $GH_REPO. Check its Pull requests permission."
  exit 1
fi
echo "PIPELINE_TOKEN can push and use the API."

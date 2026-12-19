# Agent pipeline

why-it-moved is built by four AI agents running in GitHub Actions. The owner's only routine task is to approve issues. Everything after that is automatic, behind two gates: CI must pass, and an independent reviewer agent must approve.

## Flow

1. **Plan.** The owner describes what she wants to the planner agent (`.claude/agents/planner.md`), which writes small issues with acceptance criteria and a test plan.
2. **Approve.** The owner adds the `approved` label to an issue. Only the owner's label counts: the dispatcher checks who added it.
3. **Dispatch.** The dispatcher (`dispatcher.yml`) starts the implementer on the oldest approved issue whose dependencies (`Depends on #N` lines) are all closed, one issue at a time. It runs when a label is added, when a PR closes, and every 30 minutes.
4. **Implement.** The implementer agent (`implement.yml`) changes the code and runs the tests. The workflow, not the agent, commits, pushes and opens the PR with the `agent-pr` label.
5. **Review.** The reviewer agent (`review.yml`) reads the issue, the diff and the code, runs the tests, and returns a verdict. Its verdict is the required `agent-review` check.
   - **Approve:** auto-merge is enabled, and the PR merges into main once `tests` and `agent-review` are green.
   - **Request changes:** the fix workflow (`fix.yml`) sends the findings to the implementer, which pushes a fix, and the review runs again. After 3 rounds without approval, the PR gets `needs-human` and stops.
6. **Document.** Once a day, the documenter agent (`docs.yml`) updates README, CHANGELOG and docs for everything merged since the last documentation update, in one PR. It runs only when there is new code. That PR skips the AI review when it only changes those files, and merges once CI passes.

## Safeguards

- Agents never run git or open PRs themselves; deterministic scripts in `scripts/` do.
- Agent changes to `.github/`, `.claude/`, `scripts/` or `CLAUDE.md` are blocked, so agents cannot weaken their own gates.
- The reviewer runs in a separate job with read-only tools and never sees the implementer's conversation.
- Issues labelled `core` are never picked up: the owner writes those herself. In v1 no issue uses `core`: the pipeline implements everything (see [ADR 0002](decisions/0002-v1-decisions.md)).
- Before an agent runs, a preflight check (`scripts/preflight.sh`) confirms that `PIPELINE_TOKEN` can push and use the API. A bad token fails fast.
- Scripts push agent branches with `PIPELINE_TOKEN` explicitly, never with stored credentials.
- If a run fails after the agent worked, its changes are saved as a patch artifact (`agent-work-<run id>`) for 14 days.
- Every failure hands the issue or PR back with `needs-human` and a link to the run.
- Agent runs get a local PostgreSQL 16 service and Node 22, so they can run the same checks as CI.

## Setup (once)

1. Install the Claude GitHub App on this repository: https://github.com/apps/claude
2. Generate a token for your Claude subscription with `claude setup-token`, and add it as the repository secret `CLAUDE_CODE_OAUTH_TOKEN`.
3. Create a fine-grained personal access token limited to this repository, with read and write access to Contents, Issues and Pull requests. Add it as the secret `PIPELINE_TOKEN`. The pipeline uses it so that its PRs and merges trigger the other workflows, which GitHub does not do for the default token.
4. Run `./scripts/setup_repo.sh` once, signed in to the GitHub CLI, to create the labels, enable auto-merge and protect main.

## Costs

- Agent runs use the Claude subscription behind `CLAUDE_CODE_OAUTH_TOKEN` and count toward its usage limits.
- GitHub Actions minutes are free for public repositories.

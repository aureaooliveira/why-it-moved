# 0001. Build the project with an automated agent pipeline

Date: 2026-12-17
Status: accepted

## Context

The owner has limited weekly hours and wants the project to move forward while she focuses on reviewing decisions. She wants her routine role reduced to approving issues.

## Decision

Four agents run in GitHub Actions: planner, implementer, reviewer and documenter. Deterministic scripts handle git, pull requests and merges. A PR merges automatically when CI passes and the reviewer agent, running separately from the implementer, approves it.

## Alternatives considered

- **Agent teams in a local Claude Code session.** Good for parallel exploration, but tied to an open terminal, experimental, and with no lasting record of decisions.
- **Owner reviews every PR.** Safer, but it brings back the bottleneck the pipeline is meant to remove.

## Consequences

- Every change leaves a trail in issues, PRs and review comments.
- The reviewer is the main quality gate, so its instructions and the test suite must stay strict.
- The pipeline files are protected: agents cannot change their own rules.
- Core logic (detection and attribution) can be reserved for the owner with the `core` label.

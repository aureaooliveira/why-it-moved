# why-it-moved: rules for every agent

why-it-moved is a live crypto market monitor. It streams public prices, flags unusual price and volume moves, and links each move to its possible causes (news and official exchange announcements) published before or during the move.

The project is built by a pipeline of agents and reviewed by its owner, Aurea Oliveira (@aureaooliveira). See docs/pipeline.md for how the pipeline works.

## Stack and commands

- Python 3.12, managed with uv. Package code lives in `src/whyitmoved/`, tests in `tests/`.
- Install: `uv sync`
- Tests: `uv run pytest -q`
- Lint: `uv run ruff check .`
- Format: `uv run ruff format .` (CI runs `uv run ruff format --check .`)

A change is done only when tests, lint and format checks all pass locally.

## Conventions

- Everything in English: code, comments, docs, commit messages, PR text.
- Type hints on all public functions. Small, focused modules.
- Every behaviour change comes with tests. Never weaken, skip or delete a test to make a change pass.
- Tests never touch the network. Use recorded fixtures under `tests/fixtures/`.
- Keep changes scoped to the issue. Note follow-up ideas in the PR description instead of implementing them.
- New dependencies only when the issue needs them; add them with `uv add`.

## Domain rules

- Always say "possible causes". The product never claims that a source caused a move.
- A source counts as a possible cause only if it was published before or during the move. Anything published later is "later coverage".
- No investment advice: never recommend buying, selling or holding an asset.
- v1 covers crypto pairs from public exchange streams. Stocks come later.
- Respect each data source's terms of use and robots.txt. Prefer RSS feeds and official announcement pages.
- The LLM explains detected events only. It never decides on its own whether a move is unusual.

## Protected files (agents must not change them)

- `.github/` (workflows, templates)
- `.claude/` (agent definitions)
- `scripts/` (pipeline scripts)
- `CLAUDE.md`

The pipeline blocks agent PRs that touch these paths. If a task seems to need a change there, stop and explain why.

## Issue labels

- `approved`: the owner approved the issue; the pipeline may implement it.
- `in-progress`: an agent is working on it.
- `agent-pr`: a pull request opened by the pipeline.
- `needs-human`: the pipeline stopped and is waiting for the owner.
- `core`: the owner implements this one herself; agents never pick it up.
- `docs`: documentation-only work.

## Quality bar

Before a PR is approved it needs: tests that cover the change, green CI, no secrets, docs updated when behaviour changes, and clear names a reviewer can follow without the issue at hand.

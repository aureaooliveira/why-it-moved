# why-it-moved

A live crypto market monitor that flags unusual price and volume moves and shows their **possible causes**: news and official exchange announcements published before or during each move.

> Status: in design. See [docs/overview.md](docs/overview.md) for the scope of v1 and [docs/architecture.md](docs/architecture.md) for the planned design.

## What it does (v1 scope)

- Streams public trades for about 20 crypto pairs over exchange WebSockets.
- Detects unusual moves in price and volume over rolling windows.
- Collects news (RSS) and official exchange announcements.
- Links each move to sources published **before or during** it. Anything published later is shown as later coverage, never as a cause.
- Shows a live dashboard: the chart, the flagged moves, and the sources behind each one.
- Summarises each flagged move with an LLM that cites its sources, and measures how often that attribution is right.

why-it-moved explains market moves. It never gives investment advice.

## How it is built

The project is built by a pipeline of AI agents with an automated quality gate: the owner approves issues, an implementer agent opens pull requests, an independent reviewer agent approves or requests changes, and approved work merges once CI is green. See [docs/pipeline.md](docs/pipeline.md).

## Development

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest -q
uv run ruff check .
```

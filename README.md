# why-it-moved

A live crypto market monitor that flags unusual price and volume moves and shows their **possible causes**: news and official exchange announcements published before or during each move.

> Status: v1 is complete. v2 is partly built: recent history and second-by-second prices work; the new interface pages are planned. See [docs/overview.md](docs/overview.md) for the scope and [docs/architecture.md](docs/architecture.md) for the design.

## What it does (v1 scope)

- Streams public trades for five Coinbase USD pairs (BTC, ETH, SOL, XRP, DOGE) over the Coinbase Exchange WebSocket.
- Detects unusual moves in price and volume over rolling windows.
- Collects news (RSS) and official exchange announcements.
- Links each move to sources published **before or during** it. Anything published later is shown as later coverage, never as a cause.
- Shows a live dashboard: the chart, the flagged moves, and the sources behind each one.
- Summarises each flagged move with an LLM that cites its sources, and measures how often that attribution is right.

why-it-moved explains market moves. It never gives investment advice.

## How it is built

The project is built by a pipeline of AI agents with an automated quality gate: the owner approves issues, an implementer agent opens pull requests, an independent reviewer agent approves or requests changes, and approved work merges once CI is green. See [docs/pipeline.md](docs/pipeline.md).

## Run locally

The dashboard shows **possible causes**, not confirmed causes, and is not investment advice.

### With Docker

Prerequisites: Docker with the Compose plugin.

```bash
docker compose up --build
```

This starts two services: `postgres` (PostgreSQL 16, data in the named volume `pgdata`) and `app`. The `app` service waits for a healthy Postgres, runs `alembic upgrade head`, then runs `whyitmoved serve`. Open <http://localhost:8000>. The API is under `/api`, for example <http://localhost:8000/api/health>.

The compose file uses throwaway local credentials (`whyitmoved`/`whyitmoved`); do not reuse them anywhere else. Stop with `docker compose down` (add `-v` to delete the data).

To change pairs, thresholds and other settings, copy `.env.example` to `.env` and edit it, for example `WHYITMOVED_MARKET_PAIRS=BTC-USD,ETH-USD` or `WHYITMOVED_DETECTOR_PRICE_SCORE_THRESHOLD=5.0`. Compose passes `.env` to the `app` service; run `docker compose up --build` again to apply it. `DATABASE_URL` is set by the compose file.

### Without Docker

Prerequisites: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 22 or newer and a local PostgreSQL 16.

```bash
export DATABASE_URL=postgresql://whyitmoved:whyitmoved@localhost:5432/whyitmoved
uv sync
uv run alembic upgrade head
uv run whyitmoved serve                  # pipeline and API on http://127.0.0.1:8000
npm --prefix frontend ci
npm --prefix frontend run dev            # dashboard on http://localhost:5173, proxies /api to port 8000
```

Settings come from environment variables (see `.env.example`; the app does not read `.env` itself, so export them or use `set -a; . ./.env; set +a`). To serve the built dashboard from the API instead of the dev server, run `npm --prefix frontend run build`; `serve` then publishes `frontend/dist` at `/`. Set `WHYITMOVED_API_STATIC_DIR` to use another directory.

## Development

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest -q
uv run ruff check .
```

## Frontend development

The dashboard lives in `frontend/` (React, Vite, TypeScript) and needs Node 22 or newer. Run npm from the repository root with `--prefix frontend`.

```bash
npm --prefix frontend ci
npm --prefix frontend run dev            # dev server; proxies /api (HTTP and WebSocket) to http://localhost:8000
npm --prefix frontend run lint
npm --prefix frontend run format:check   # or `run format` to fix
npm --prefix frontend test
npm --prefix frontend run build
```

Start the API first so the dev server proxy has a backend.

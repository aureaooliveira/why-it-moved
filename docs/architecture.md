# Architecture

This is the design for v1. Most components are built; the explainer (LLM summaries) is not. Decisions are recorded in [ADR 0002](decisions/0002-v1-decisions.md); items still open are listed under "Open decisions".

## Components

| Component | Responsibility |
| --- | --- |
| Stream ingester | Connects to exchange WebSockets, normalises trades, reconnects with backoff, drops duplicates. |
| Window aggregator | Builds rolling price and volume statistics per asset. |
| Move detector | Flags moves that are unusual for the asset, with the window and the size of the move. |
| Source collector | Polls RSS feeds and official announcement pages; stores each item with its publish time and the assets it mentions. |
| Attribution engine | Links each move to sources by asset and time; splits them into possible causes (published before or during), later coverage, unknown time and a separate market context group for market-wide news. |
| Explainer | Writes a short summary of a move with an LLM, citing only the linked sources. |
| API and live feed | Serves moves and sources, and pushes new moves to the dashboard over WebSocket. |
| Dashboard | Live chart with flagged moves and their sources. |
| Eval harness | Replays past moves with known causes and scores attribution, for rules and for the LLM. |

## Domain models

`src/whyitmoved/domain.py` holds the shared models. It uses the standard library only and does no I/O.

- Models: `Pair`, `Trade`, `Candle`, `Move`, `PublishTime`, `Source`, `AttributionEntry` and `Attribution`.
- All are frozen dataclasses. They check their values on creation.
- All datetimes are timezone-aware UTC. Prices and sizes are `Decimal`.
- Every model has `to_dict` and `from_dict` for JSON. Datetimes are ISO strings ending in `Z`. Decimals are strings.
- A `PublishTime` is known only when its precision is `exact`.
- An `Attribution` has four groups for one move: possible causes, later coverage, unknown time and market context. Each entry carries its timing: before, during, after or unknown.

## Code layout

Packages in `src/whyitmoved/`:

- `exchanges`, `ingest`: exchange adapter (Coinbase) and the WebSocket trade stream.
- `aggregate`: trades to 1-minute candles.
- `detect`: move detector.
- `sources`: source registry (from `docs/sources.md`), RSS collector, asset mention matcher.
- `attribute`: attribution engine.
- `storage`: Postgres schema, Alembic migrations, repositories, in-memory repositories for tests, raw trade retention.
- `runtime`: the live runner and the in-process live bus.
- `api`: FastAPI app, schemas and the live WebSocket.
- `evals`: case loading, replay and metrics.
- `cli.py`: the `whyitmoved` command with `api`, `run`, `serve` and `eval`.

## Interfaces

- `whyitmoved run` runs the live pipeline. `whyitmoved serve` runs the pipeline and the API in one process, sharing a live bus. `whyitmoved api` serves the API read-only.
- REST: `GET /api/health`, `/api/pairs`, `/api/pairs/{pair}/candles`, `/api/moves` and `/api/moves/{move_id}`.
- WebSocket: `/api/live` pushes live candles and moves. It also sends `candle_update` messages (same fields as `candle`) with the candle in progress, at most once per `WHYITMOVED_AGGREGATOR_LIVE_UPDATE_SECONDS` per pair (0 turns them off). They are never stored or detected, and a closed candle replaces them. The client sends a `subscribe` message to choose pairs. A `history` message tells the client that stored candles of a pair were repaired. The frontend opens one shared connection for all configured pairs (`LiveProvider`); the chart, the moves list and the move detail listen to it, and `useLivePrice(pair)` gives the latest price of a pair.
- If a built frontend directory exists (`frontend/dist` or `WHYITMOVED_API_STATIC_DIR`), the API serves it at `/` with a single-page-app fallback. `/api` routes keep priority.
- The frontend in `frontend/` has a typed API client, a live price chart with move markers, a moves list and a move detail view. The detail view shows possible causes, later coverage, unknown time and market context separately.
- Local run: `Dockerfile` and `docker-compose.yml` start Postgres and the app. See the README.

## v2: history and faster prices

Decisions are in [ADR 0003](decisions/0003-v2-decisions.md).

- Planned, not built: pages landing (`/`), market (`/markets/:pair`), news feed (`/news`) and design system reference (`/design-system`), in a dark theme with plain CSS and `react-router`.
- A history backfill from the public Coinbase Exchange REST endpoint (`exchanges/coinbase_history.py`) at startup and after an outage (7 days by default). Each candle records its origin: live trades, incomplete minute, exchange history or flat filler. This replaces the v1 position that gaps are not backfilled. At startup, `whyitmoved run` and `whyitmoved serve` fetch only the missing minutes of the last `WHYITMOVED_HISTORY_BACKFILL_DAYS` days (0 turns it off), replay each pair through the detector, and send one `history` message on `/api/live` per pair. Live detection of a pair starts once its replay has caught up; a pending replay is remembered in the `pending_replays` table so an interrupted start is finished by the next one.
- While the app runs, a repair task checks every minute for flat or partial candles left by an outage. It replaces them with exchange history and replays them. It skips minutes after the last live candle, and retries a failed pair with a growing wait (1 to 30 minutes).
- Past candles pass through the detector, so past moves are flagged without being announced as new live moves.
- The candle in progress is sent to the interface about once per second. It is never stored and never reaches the detector, which uses closed candles only.

## Evals

`whyitmoved eval` replays labelled cases from `evals/cases/` through the detector and the attribution engine. It reports detection recall, hit@1, hit@3 and cause recall. See `evals/README.md`.

## Data flow

1. Trades stream in and are normalised.
2. The aggregator updates each asset's rolling statistics.
3. The detector emits a move event when a window is unusual.
4. The attribution engine matches the move against stored sources and groups them: possible causes, later coverage, unknown time and market context (market-wide news, never a possible cause of a specific asset's move).
5. The explainer summarises the move from the matched sources.
6. The API pushes the move, its sources and its summary to the dashboard.

## Decisions

Detail and alternatives are in [ADR 0002](decisions/0002-v1-decisions.md).

- **Exchange:** Coinbase only, via the public Coinbase Exchange WebSocket `matches` channel, behind a generic exchange adapter.
- **Pairs:** BTC-USD, ETH-USD, SOL-USD, XRP-USD, DOGE-USD.
- **Storage:** plain Postgres. Raw trades kept 7 days (configurable); candles, moves, sources and attributions kept.
- **API and dashboard:** FastAPI backend, React + Vite + TypeScript frontend.
- **Detection:** per pair, 1-minute candles, windows of 1, 5 and 15 minutes. The price score is the window log return against the median and scaled MAD of the last 24 hours; the volume score is the window volume over the median volume. A minimum history is required, overlapping alerts merge into one move, and thresholds are configurable.
- **Attribution windows:** possible causes are published from 2 hours before the move start up to the move end; later coverage is up to 24 hours after the move end. Sources without a clear time are "unknown time". Market-wide news goes to market context. Windows are configurable.
- **Sources:** only those listed as allowed in `docs/sources.md`, which the owner writes.

## Open decisions

- LLM provider and how summaries are cached.
- Hosting.

## Design rules

- The detector and the attribution engine are deterministic and testable without the network.
- The LLM only explains; deterministic code decides what is unusual and what counts as a possible cause.
- Every external source is read through an adapter, so tests use recorded fixtures.

# Changelog

## Unreleased

- Project skeleton, agent pipeline and design docs.
- The pipeline checks its token before agents run, pushes agent branches with it, and keeps the agent's work as an artifact when a run fails.
- Domain models (pairs, trades, candles, moves, sources, attribution) in `whyitmoved.domain`, with synthetic test fixtures.
- Settings module with environment overrides and validation.
- Coinbase trade stream ingestion with reconnect and deduplication, and 1-minute candle aggregation.
- Postgres storage with Alembic migrations, repositories and raw trade retention.
- Move detector using robust price and volume scores over rolling windows.
- Asset mention matcher, source registry and RSS collector.
- Attribution engine that splits sources into possible causes, later coverage, unknown time and market context.
- REST API for pairs, candles, moves and move detail, and a live WebSocket feed.
- `whyitmoved run` and `whyitmoved serve` commands for the live pipeline and the API in one process.
- React dashboard with a live price chart, move markers, a moves list and move detail.
- Eval harness (`whyitmoved eval`) with a synthetic seed set and attribution metrics.
- Dockerfile and docker compose setup, and "Run locally" docs.
- Candles record their origin: live trades, incomplete minute, exchange history or flat filler.
- Recent history (7 days by default) is loaded from the Coinbase Exchange at startup, replayed through the detector to flag past moves, and repaired after an outage while the app runs.
- The live feed sends the candle in progress every second, and the dashboard uses one shared live connection for second-by-second prices.

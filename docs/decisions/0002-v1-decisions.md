# 0002. v1 decisions

Date: 2026-12-19
Status: accepted

## Context

The owner has made the v1 design decisions. `architecture.md` and `overview.md` listed them as open, and [ADR 0001](0001-agent-pipeline.md) reserved detection and attribution for the owner. Agents read these docs before every task, so the decisions are recorded here before the implementation issues run.

## Decision

- **Exchange:** Coinbase only, through the public Coinbase Exchange WebSocket feed (`matches` channel, no authentication). It sits behind a generic exchange adapter so other exchanges can be added later.
- **Pairs:** BTC-USD, ETH-USD, SOL-USD, XRP-USD and DOGE-USD. USD is the standard quote currency on Coinbase. USDT is the standard on offshore exchanges and can come with a later exchange, as a separate pair.
- **Storage:** plain Postgres. TimescaleDB may be considered later if volume requires it. Raw trades are kept 7 days (configurable). Candles, moves, sources and attributions are kept.
- **API and dashboard:** FastAPI backend, React + Vite + TypeScript frontend.
- **Implementation:** in v1 every issue, including the move detector and the attribution engine, is implemented by the pipeline. This supersedes the point in ADR 0001 that reserved detection and attribution for the owner. The `core` label stays available.
- **Fixtures:** synthetic fixtures built from documentation, with `synthetic` in the file name. The owner adds recorded fixtures later.
- **Detection method:** per pair, 1-minute candles, with windows of 1, 5 and 15 minutes.
  - The price score is the window log return against the median and the MAD (scaled by 1.4826) of the same window's returns over the last 24 hours.
  - The volume score is the window volume divided by the median volume of the same window over the same 24 hours.
  - No alerts are raised before a minimum history.
  - Overlapping alerts for the same pair merge into one move.
  - All thresholds are configurable.
- **Attribution windows:** a source is a possible cause if it was published from 2 hours before the move start up to the move end. It is later coverage if it was published after the move end and up to 24 hours later. Sources with no date, a date without a time, or an ambiguous time are shown as "unknown time" and are never possible causes. All windows are configurable.
- **Market context:** market-wide news (no specific tracked asset) is shown in a separate market context section, with the same timing rules. It never counts as a possible cause of a specific asset's move and is excluded from the main attribution metric.
- **Sources:** the owner researches terms of use and robots.txt and writes `docs/sources.md`. The pipeline only uses sources listed there as allowed.
- **Deferred:** the LLM explainer (provider, caching) and hosting.

## Alternatives considered

- **Several exchanges in v1.** More coverage, but more adapters, pair mapping and quote-currency handling before the core flow works.
- **TimescaleDB from the start.** Better for large time series, but extra setup the v1 volume does not need.
- **Fixed thresholds on raw returns.** Simpler, but not unusual for the asset; the median and MAD baseline adapts to each pair.
- **Keeping detection and attribution for the owner.** Safer for core logic, but it keeps the owner as the bottleneck the pipeline is meant to remove.

## Consequences

- Implementation issues can rely on these decisions without asking the owner.
- Only Coinbase USD pairs are live in v1; a new exchange means a new adapter.
- Rolling statistics need 24 hours of history, so detection stays silent until the minimum history exists.
- Market-wide news never inflates the attribution metric.
- Sources not listed as allowed in `docs/sources.md` are not collected.
- The LLM provider, summary caching and hosting remain open.

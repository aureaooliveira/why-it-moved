# 0003. v2 decisions

Date: 2026-12-26
Status: accepted

## Context

v1 is finished. v2 focuses on the interface: a dark, animated, premium look with a landing page, a news feed and a richer chart page. It also adds recent history from the exchange and faster prices. `overview.md` used to describe v2 as stocks. Agents read the docs before every task, so the decisions are recorded here before the implementation issues run. None of the v2 work below is built yet.

## Decision

### Interface

- **Pages:** a landing page at `/`, the market page at `/markets/:pair`, the news feed at `/news` and a design system reference at `/design-system`.
- **Theme:** dark only, on a pure black background (`#000000`). The accent is lime (`#98F51F`). Green means rising and red means falling; neither is used as the accent.
- **Technology:** plain CSS with custom properties, `react-router`, and locally bundled fonts and icons. No CSS framework and no animation library.
- **One design system:** pages use shared components and do not define their own versions.
- **Motion:** all animation respects `prefers-reduced-motion`.
- **Time:** interface times are in UTC.
- **"Alerts":** in the interface this means moves flagged by the detector, not user notifications.
- **News feed:** it uses the five sources allowed in `docs/sources.md`.
- **News is not a cause:** news listed by date is never presented as possible causes. Only the attribution engine links sources to moves, using the timing rules of [ADR 0002](0002-v1-decisions.md).
- **Design references:** inspiration only. Their layouts, text, logos and assets are not copied.

### Data

- **History backfill:** recent 1-minute candles are fetched from the public Coinbase Exchange REST endpoint at startup and after an outage. The default depth is 7 days and is configurable. This replaces the v1 position that gaps are not backfilled.
- **Why:** when more than half of the baseline is flat filler candles, the MAD and the median volume are 0, so nothing can be flagged.
- **Candle origin:** each candle records its origin: live trades, incomplete minute, exchange history or flat filler.
- **Past moves:** past candles also pass through the detector, so past moves are flagged. They are not announced as new live moves.
- **Candle in progress:** it is sent to the interface about once per second. It is never stored and never reaches the detector: detection uses closed candles only.

### Stocks

Stocks move to a later version and are still planned, with delayed data clearly labelled.

## Alternatives considered

- **Light and dark themes.** More reach, but double the design and testing work for a premium look built around black.
- **A CSS framework or an animation library.** Faster to start, but heavier bundles and a look that follows the library; plain CSS with custom properties keeps one design system.
- **Leaving gaps unfilled (the v1 position).** Simple, but after a restart the baseline holds flat filler candles, and nothing can be flagged until enough live data exists.
- **Storing or detecting on the candle in progress.** Faster signals, but unstable values would produce false moves.
- **Showing news by date as causes.** Looks helpful, but it would claim a link the attribution engine has not checked.
- **Stocks in v2.** Delayed data and a new adapter would compete with the interface work.

## Consequences

- Implementation issues can rely on these decisions without asking the owner.
- Startup and recovery need a REST call to Coinbase; tests use synthetic fixtures and never touch the network.
- Candles gain an origin field, so storage needs a migration.
- Past moves can appear after a backfill without being announced as live.
- The interface shows prices about once per second, while the detector stays on closed candles.
- Every page must be built from the shared components, and the design system page documents them.
- The product keeps saying "possible causes" and gives no investment advice.
- Stocks wait for a later version.

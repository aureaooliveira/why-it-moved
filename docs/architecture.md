# Architecture

This is the planned design for v1. Sections marked "to decide" are open; the planner agent turns each decision into an issue for the owner.

## Components

| Component | Responsibility |
| --- | --- |
| Stream ingester | Connects to exchange WebSockets, normalises trades, reconnects with backoff, drops duplicates. |
| Window aggregator | Builds rolling price and volume statistics per asset. |
| Move detector | Flags moves that are unusual for the asset, with the window and the size of the move. |
| Source collector | Polls RSS feeds and official announcement pages; stores each item with its publish time and the assets it mentions. |
| Attribution engine | Links each move to sources by asset and time; splits them into possible causes (published before or during) and later coverage. |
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

## Data flow

1. Trades stream in and are normalised.
2. The aggregator updates each asset's rolling statistics.
3. The detector emits a move event when a window is unusual.
4. The attribution engine matches the move against stored sources.
5. The explainer summarises the move from the matched sources.
6. The API pushes the move, its sources and its summary to the dashboard.

## Decisions to make

- Exchanges and pairs for v1.
- Detection method and thresholds (to decide; owner-written core).
- Storage engine and retention.
- Dashboard stack.
- LLM provider and how summaries are cached.

## Design rules

- The detector and the attribution engine are deterministic and testable without the network.
- The LLM only explains; deterministic code decides what is unusual and what counts as a possible cause.
- Every external source is read through an adapter, so tests use recorded fixtures.

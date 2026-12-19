# Evals

The main success measure of why-it-moved is attribution accuracy on past moves with known causes. This directory holds the labelled cases; the harness lives in `src/whyitmoved/evals/`.

```bash
uv run whyitmoved eval [--cases evals/cases] [--output report.json]
```

It prints a summary table and, with `--output`, writes the JSON report. The method is `rules`: candles go through `MoveDetector`, then the deterministic `attribute` engine runs on the case sources. Detector and attribution settings come from the usual settings (defaults plus `WHYITMOVED_` overrides) and are recorded in the report. The same input gives the same report.

## Case format

One JSON file per case in `evals/cases/`. Synthetic cases are named `*_synthetic.json`.

| Field | Meaning |
| --- | --- |
| `id`, `description` | Unique id and what the case shows. |
| `provenance` | Who labelled the case and how. |
| `pair` | For example `BTC-USD`. |
| `candles` | 1-minute candles (domain `Candle` shape), in time order, covering at least `min_history_minutes` (default 360) before the move and some time after. |
| `sources` | Domain `Source` shape: publish time and precision, `mentioned_assets`, `market_wide`. |
| `expected.move_window` | `start` and `end` (UTC): the approximate window of the move. |
| `expected.cause_source_ids` | Ids of the labelled correct sources. They must exist in `sources`, mention the pair's base asset and not be market-wide. |

Invalid cases fail with a message naming the file and the field.

## Adding a real case

1. Export 1-minute candles for the pair, with at least 6 hours of history before the move and some time after.
2. Add the candidate news and official announcements as `sources`, with their real publish times and precision.
3. Set `expected.move_window` around the move and list the correct source ids; say in `provenance` who labelled it and how.
4. Run `uv run whyitmoved eval` and check that the case loads.

## Metrics

The replay picks the detected move that overlaps `expected.move_window` the most (ties go to the earliest). Market context is excluded from every metric, and so is any market-wide source.

- `detected`: a move overlapping the window was found. `detection_recall` is the fraction of cases detected.
- `hit_at_1`, `hit_at_3`: an expected source is among the first 1 or 3 `possible_causes`.
- `cause_recall`: the fraction of expected sources found in `possible_causes`.
- `expected_in_later_coverage`, `expected_in_unknown_time`: diagnostic counts of expected sources found in those groups.

Aggregates divide by all cases, so a case where no move is detected counts as a miss. A source in `later_coverage` never counts as a hit, because it was published after the move.

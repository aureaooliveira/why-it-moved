# Overview

## Problem

When a crypto asset jumps or drops, people want to know why, right away. Charts show that something happened; news sites show what people wrote, often hours later and mixed with commentary written after the fact. Nobody lines the two up in time.

why-it-moved watches the market live, flags the moves that are unusual for each asset, and shows the sources that were published before or during each move. Those are the move's possible causes.

## Who it is for

- People who follow crypto markets and want context for a sudden move, not a trading signal.
- Engineers and recruiters reading this repository as a portfolio project.

## v1 scope

1. **Market stream**: public trade streams for five Coinbase USD pairs (BTC, ETH, SOL, XRP, DOGE) from the Coinbase Exchange WebSocket, with reconnection and deduplication.
2. **Move detection**: unusual price and volume moves over rolling windows, per asset.
3. **Source collection**: news via RSS and official exchange announcements, with publish times.
4. **Attribution**: each move is linked to sources by asset and time window. Only sources published before or during the move count as possible causes; later ones are shown as later coverage. Market-wide news with no specific tracked asset is shown in a separate market context section and never counts as a possible cause of a specific asset's move.
5. **Live dashboard**: price chart, flagged moves, and the sources behind each move.
6. **LLM summary**: a short explanation for each flagged move, citing its sources. The LLM never decides whether a move is unusual.
7. **Evals**: a set of past moves with known causes, used to measure how often attribution finds the right source. Rules and LLM are compared on the same set.

## Out of scope for v1

- Stocks and other markets (planned for v2, with delayed data clearly labelled).
- Any recommendation to buy, sell or hold.
- User accounts and alerts.

## Success measures

- Attribution accuracy on the eval set, published in the README.
- Detection latency from trade to flagged move.
- The dashboard runs live and publicly.

## Open questions

- Which news sources allow this use under their terms (owner, in `docs/sources.md`).
- LLM provider.
- Hosting.

The other v1 decisions are recorded in [ADR 0002](decisions/0002-v1-decisions.md).

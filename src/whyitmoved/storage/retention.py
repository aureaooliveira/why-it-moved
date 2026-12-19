"""Retention of raw trades. Candles, moves, sources and attributions are never pruned."""

from __future__ import annotations

from datetime import datetime, timedelta

from whyitmoved.storage.repositories import TradeRepository


async def prune_raw_trades(repo: TradeRepository, now: datetime, days: int) -> int:
    """Delete trades with ``trade_time < now - days``. Returns the number deleted."""
    return await repo.delete_before(now - timedelta(days=days))

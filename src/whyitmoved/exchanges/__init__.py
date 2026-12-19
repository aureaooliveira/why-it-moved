"""Exchange adapters and their registry."""

from __future__ import annotations

from whyitmoved.exchanges.base import ExchangeAdapter, ExchangeError, ExchangeMessageError
from whyitmoved.exchanges.coinbase import CoinbaseAdapter

_ADAPTERS: dict[str, type[CoinbaseAdapter]] = {"coinbase": CoinbaseAdapter}


def get_adapter(exchange_id: str) -> ExchangeAdapter:
    """Return a new adapter for ``exchange_id``; raise ``KeyError`` if unknown."""
    return _ADAPTERS[exchange_id]()


__all__ = [
    "CoinbaseAdapter",
    "ExchangeAdapter",
    "ExchangeError",
    "ExchangeMessageError",
    "get_adapter",
]

"""Generic exchange adapter interface: message formats only, no I/O."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol, runtime_checkable

from whyitmoved.domain import Pair, Trade


class ExchangeMessageError(ValueError):
    """A trade message is malformed (missing or invalid fields)."""


class ExchangeError(Exception):
    """The exchange sent an error message."""


@runtime_checkable
class ExchangeAdapter(Protocol):
    exchange_id: str
    websocket_url: str

    def subscribe_messages(self, pairs: Sequence[Pair]) -> list[str]: ...

    def parse_message(self, raw: str | bytes, received_at: datetime) -> list[Trade]: ...

    def to_exchange_symbol(self, pair: Pair) -> str: ...

    def from_exchange_symbol(self, symbol: str) -> Pair: ...

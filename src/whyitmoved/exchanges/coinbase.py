"""Coinbase Exchange WebSocket adapter (``matches`` channel, no authentication)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from whyitmoved.domain import Pair, Side, Trade
from whyitmoved.exchanges.base import ExchangeError, ExchangeMessageError

_TRADE_TYPES = {"match", "last_match"}

# In the Coinbase feed, ``side`` is the side of the MAKER order, see
# https://docs.cdp.coinbase.com/exchange/docs/websocket-channels#match
# ("the side field indicates the maker order side"). The domain stores the aggressor (taker)
# side, so a maker "sell" means the taker bought.
_TAKER_SIDE = {"sell": Side.BUY, "buy": Side.SELL}


class CoinbaseAdapter:
    exchange_id = "coinbase"
    websocket_url = "wss://ws-feed.exchange.coinbase.com"

    def subscribe_messages(self, pairs: Sequence[Pair]) -> list[str]:
        message = {
            "type": "subscribe",
            "product_ids": [self.to_exchange_symbol(p) for p in pairs],
            "channels": ["matches"],
        }
        return [json.dumps(message)]

    def to_exchange_symbol(self, pair: Pair) -> str:
        return str(pair)

    def from_exchange_symbol(self, symbol: str) -> Pair:
        try:
            return Pair.parse(symbol)
        except ValueError as exc:
            raise ExchangeMessageError(f"invalid product id: {symbol!r}") from exc

    def parse_message(self, raw: str | bytes, received_at: datetime) -> list[Trade]:
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeDecodeError) as exc:
            raise ExchangeMessageError("message is not valid JSON") from exc
        if not isinstance(data, dict):
            raise ExchangeMessageError("message is not a JSON object")
        kind = data.get("type")
        if kind == "error":
            detail = data.get("reason")
            text = str(data.get("message", "unknown error"))
            raise ExchangeError(f"{text}: {detail}" if detail else text)
        if kind in _TRADE_TYPES:
            return [self._parse_trade(data, received_at)]
        # subscriptions, heartbeat and any other non-trade type
        return []

    def _parse_trade(self, data: dict[str, Any], received_at: datetime) -> Trade:
        try:
            side = _TAKER_SIDE[data["side"]]
            trade_time = datetime.fromisoformat(data["time"])
            if trade_time.tzinfo is None:
                raise ValueError("time has no timezone")
            return Trade(
                exchange=self.exchange_id,
                pair=self.from_exchange_symbol(data["product_id"]),
                trade_id=str(data["trade_id"]),
                price=_decimal(data["price"]),
                size=_decimal(data["size"]),
                side=side,
                trade_time=trade_time.astimezone(UTC),
                received_time=received_at,
            )
        except ExchangeMessageError:
            raise
        except (KeyError, TypeError, ValueError) as exc:
            raise ExchangeMessageError(f"invalid {data.get('type')} message: {exc!r}") from exc


def _decimal(value: object) -> Decimal:
    if not isinstance(value, str):
        raise ValueError(f"expected a decimal string, got {value!r}")
    try:
        return Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"invalid decimal: {value!r}") from exc

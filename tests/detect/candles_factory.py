"""Deterministic synthetic candle generator: a seeded random walk plus injected shocks."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from whyitmoved.domain import Candle, Pair

START = datetime(2026, 1, 1, tzinfo=UTC)
BTC = Pair("BTC", "USD")
ETH = Pair("ETH", "USD")


@dataclass(frozen=True, slots=True)
class Shock:
    """From candle index ``at``, for ``minutes`` candles: spread ``total_return`` (a log return)
    evenly over them and multiply the volume by ``volume_mult``."""

    at: int
    minutes: int = 1
    total_return: float = 0.0
    volume_mult: float = 1.0


def _dec(value: float) -> Decimal:
    return Decimal(f"{value:.8f}")


def make_candles(
    n: int,
    *,
    pair: Pair = BTC,
    seed: int = 1,
    shocks: tuple[Shock, ...] = (),
    noise: float = 0.0005,
    base_price: float = 30000.0,
    base_volume: float = 10.0,
    start: datetime = START,
) -> list[Candle]:
    """Return ``n`` contiguous 1-minute candles starting at ``start``."""
    rng = random.Random(seed)
    price = base_price
    candles: list[Candle] = []
    for i in range(n):
        step = rng.gauss(0.0, noise)
        volume = base_volume * (1.0 + 0.2 * rng.random())
        for shock in shocks:
            if shock.at <= i < shock.at + shock.minutes:
                step += shock.total_return / shock.minutes
                volume *= shock.volume_mult
        close = price * (1.0 + step)
        o, c = _dec(price), _dec(close)
        candles.append(
            Candle(
                pair=pair,
                minute_start=start + timedelta(minutes=i),
                open=o,
                high=max(o, c),
                low=min(o, c),
                close=c,
                volume=_dec(volume),
                trade_count=5,
            )
        )
        price = float(c)
    return candles


def constant_candles(n: int, *, price: float = 100.0, volume: float = 0.0) -> list[Candle]:
    """Candles with a constant price and a constant volume."""
    d = _dec(price)
    return [
        Candle(BTC, START + timedelta(minutes=i), d, d, d, d, _dec(volume), 0) for i in range(n)
    ]

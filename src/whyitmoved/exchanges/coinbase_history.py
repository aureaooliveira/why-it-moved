"""Coinbase Exchange historical candles (public REST endpoint, no authentication)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from time import monotonic
from typing import Any

import httpx

from whyitmoved.domain import Candle, CandleOrigin, Pair
from whyitmoved.exchanges.base import ExchangeError, ExchangeMessageError
from whyitmoved.settings import SourceSettings

BASE_URL = "https://api.exchange.coinbase.com"
MAX_CANDLES_PER_REQUEST = 300
MAX_REQUESTS_PER_SECOND = 5
_MINUTE = timedelta(minutes=1)


class CoinbaseHistory:
    """``HistoricalCandles`` for Coinbase. One instance shares one rate limit across pairs."""

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        settings: SourceSettings | None = None,
        *,
        clock: Callable[[], float] = monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        max_attempts: int = 5,
        backoff_base: float = 0.5,
        backoff_cap: float = 30.0,
    ) -> None:
        self._settings = settings or SourceSettings()
        self._client = client or httpx.AsyncClient(follow_redirects=False)
        self._clock = clock
        self._sleep = sleep
        self._now = now
        self._max_attempts = max_attempts
        self._backoff_base = backoff_base
        self._backoff_cap = backoff_cap
        self._interval = 1 / MAX_REQUESTS_PER_SECOND
        self._next_slot: float | None = None
        self._lock = asyncio.Lock()

    async def aclose(self) -> None:
        await self._client.aclose()

    async def fetch_candles(
        self, pair: Pair, start: datetime, end: datetime
    ) -> AsyncIterator[list[Candle]]:
        """Yield blocks of at most 300 candles in ``[start, end)``, newest block first."""
        for name, value in (("start", start), ("end", end)):
            if value.tzinfo is None or value.utcoffset() != timedelta(0):
                raise ValueError(name + " must be timezone-aware UTC")
        first = _ceil_minute(start)
        # The minute in progress is excluded: only minutes that ended by now are fetched.
        stop = min(_floor_minute(end), _floor_minute(self._now()))
        block_span = _MINUTE * MAX_CANDLES_PER_REQUEST
        while first < stop:
            block_start = max(first, stop - block_span)
            candles = await self._fetch_block(pair, block_start, stop)
            yield candles
            stop = block_start

    async def _fetch_block(self, pair: Pair, start: datetime, end: datetime) -> list[Candle]:
        # The API's ``end`` is inclusive, so the last requested minute is ``end - 1 minute``.
        params = {
            "granularity": "60",
            "start": _iso(start),
            "end": _iso(end - _MINUTE),
        }
        response = await self._get(pair, params)
        candles = _parse_response(response, pair)
        return [c for c in candles if start <= c.minute_start < end]

    async def _get(self, pair: Pair, params: dict[str, str]) -> httpx.Response:
        url = BASE_URL + "/products/" + str(pair) + "/candles"
        last_error = "no attempt made"
        for attempt in range(self._max_attempts):
            await self._wait_for_slot()
            retry_after: float | None = None
            try:
                response = await self._client.get(
                    url,
                    params=params,
                    headers={"User-Agent": self._settings.user_agent},
                    timeout=self._settings.request_timeout_seconds,
                )
            except httpx.TransportError as exc:
                last_error = "network error: " + repr(exc)
            else:
                status = response.status_code
                if status == 404:
                    raise ExchangeError("unknown product " + repr(str(pair)))
                if status == 429 or status >= 500:
                    last_error = "HTTP " + str(status)
                    retry_after = _retry_after(response)
                elif status != 200:
                    raise ExchangeError("unexpected HTTP status " + str(status))
                else:
                    return response
            if attempt + 1 < self._max_attempts:
                delay = min(self._backoff_base * 2**attempt, self._backoff_cap)
                if retry_after is not None:
                    delay = max(delay, min(retry_after, self._backoff_cap))
                await self._sleep(delay)
        raise ExchangeError(
            "giving up after " + str(self._max_attempts) + " attempts: " + last_error
        )

    async def _wait_for_slot(self) -> None:
        async with self._lock:
            now = self._clock()
            slot = now if self._next_slot is None else max(now, self._next_slot)
            if slot > now:
                await self._sleep(slot - now)
            self._next_slot = slot + self._interval


def _floor_minute(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(second=0, microsecond=0)


def _ceil_minute(value: datetime) -> datetime:
    floored = _floor_minute(value)
    return floored if floored == value else floored + _MINUTE


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _retry_after(response: httpx.Response) -> float | None:
    raw = response.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _parse_response(response: httpx.Response, pair: Pair) -> list[Candle]:
    try:
        data = json.loads(response.content, parse_float=Decimal)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ExchangeMessageError("candles response is not valid JSON") from exc
    if not isinstance(data, list):
        raise ExchangeMessageError("candles response is not a JSON array")
    candles = [_parse_row(row, pair) for row in data]
    times = [c.minute_start for c in candles]
    if len(set(times)) != len(times):
        raise ExchangeMessageError("candles response has duplicate minutes")
    return sorted(candles, key=lambda c: c.minute_start)


def _number(value: Any, name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        raise ExchangeMessageError("candle " + name + " is not a number: " + repr(value))
    return Decimal(value)


def _parse_row(row: Any, pair: Pair) -> Candle:
    if not isinstance(row, list) or len(row) != 6:
        raise ExchangeMessageError("malformed candle row: " + repr(row))
    seconds = row[0]
    if isinstance(seconds, bool) or not isinstance(seconds, int):
        raise ExchangeMessageError("candle time is not an integer: " + repr(seconds))
    low, high, open_, close, volume = (
        _number(v, n)
        for v, n in zip(row[1:], ("low", "high", "open", "close", "volume"), strict=True)
    )
    try:
        return Candle(
            pair=pair,
            minute_start=datetime.fromtimestamp(seconds, UTC),
            open=open_,
            high=high,
            low=low,
            close=close,
            volume=volume,
            trade_count=0,
            origin=CandleOrigin.EXCHANGE,
        )
    except (ValueError, OverflowError, OSError) as exc:
        raise ExchangeMessageError("invalid candle row " + repr(row) + ": " + str(exc)) from exc

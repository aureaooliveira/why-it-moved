from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from whyitmoved.domain import CandleOrigin, Pair
from whyitmoved.exchanges import ExchangeError, ExchangeMessageError
from whyitmoved.exchanges.coinbase_history import CoinbaseHistory
from whyitmoved.exchanges.history import HistoricalCandles
from whyitmoved.settings import SourceSettings

FIXTURE = Path(__file__).parent.parent / "fixtures" / "coinbase" / "candles_synthetic.json"
PAIR = Pair("BTC", "USD")
T0 = datetime(2026, 1, 1, tzinfo=UTC)
NOW = T0 + timedelta(days=30)


class Env:
    """Fake clock and sleep: sleeping advances the clock."""

    def __init__(self) -> None:
        self.t = 1000.0
        self.sleeps: list[float] = []
        self.request_times: list[float] = []

    def clock(self) -> float:
        return self.t

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


def make(handler, env: Env | None = None, now: datetime = NOW, **kw) -> tuple[CoinbaseHistory, Env]:
    env = env or Env()

    def wrapped(request: httpx.Request) -> httpx.Response:
        env.request_times.append(env.t)
        return handler(request)

    client = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
    hist = CoinbaseHistory(client, clock=env.clock, sleep=env.sleep, now=lambda: now, **kw)
    return hist, env


def row(t: datetime) -> list:
    return [int(t.timestamp()), 1, 3, 2, 2, 1]


def full_handler(request: httpx.Request) -> httpx.Response:
    start = datetime.fromisoformat(request.url.params["start"])
    end = datetime.fromisoformat(request.url.params["end"])
    rows = []
    t = end
    while t >= start:
        rows.append(row(t))
        t -= timedelta(minutes=1)
    return httpx.Response(200, json=rows)


async def collect(hist, start, end, pair=PAIR):
    return [block async for block in hist.fetch_candles(pair, start, end)]


async def test_protocol() -> None:
    hist, _ = make(full_handler)
    assert isinstance(hist, HistoricalCandles)


async def test_seven_days_split_without_gaps_or_overlap() -> None:
    hist, _ = make(full_handler)
    start, end = T0, T0 + timedelta(days=7)
    blocks = await collect(hist, start, end)
    assert all(0 < len(b) <= 300 for b in blocks)
    assert len(blocks) == 34
    # newest block first, each block in time order, contiguous across blocks
    assert blocks[0][-1].minute_start == end - timedelta(minutes=1)
    assert blocks[-1][0].minute_start == start
    flat = [c.minute_start for b in reversed(blocks) for c in b]
    assert flat == [start + timedelta(minutes=i) for i in range(7 * 24 * 60)]


async def test_request_params_and_headers() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return full_handler(request)

    hist, _ = make(handler)
    await collect(hist, T0, T0 + timedelta(minutes=300))
    assert len(seen) == 1
    req = seen[0]
    assert req.url.path == "/products/BTC-USD/candles"
    assert req.url.params["granularity"] == "60"
    assert req.url.params["start"] == "2026-01-01T00:00:00Z"
    assert req.url.params["end"] == "2026-01-01T04:59:00Z"
    assert req.headers["User-Agent"] == SourceSettings().user_agent


async def test_field_order_and_exact_decimals_and_gaps() -> None:
    body = FIXTURE.read_bytes()
    hist, _ = make(lambda r: httpx.Response(200, content=body))
    blocks = await collect(hist, T0, T0 + timedelta(minutes=5))
    (block,) = blocks
    assert [c.minute_start.minute for c in block] == [0, 1, 3, 4]  # minute 2 is not invented
    first, _, third, last = block
    assert (first.low, first.high, first.open, first.close) == (
        Decimal("99.7"),
        Decimal("100.5"),
        Decimal("100.0"),
        Decimal("100.3"),
    )
    assert str(last.high) == "101.25"
    assert str(third.volume) == "2.12345678"
    assert block[1].volume.as_tuple() == Decimal("0.00000001").as_tuple()
    assert all(c.origin is CandleOrigin.EXCHANGE and c.pair == PAIR for c in block)


async def test_candles_outside_range_are_dropped() -> None:
    body = FIXTURE.read_bytes()
    hist, _ = make(lambda r: httpx.Response(200, content=body))
    # range covers minutes 1..3 only
    blocks = await collect(hist, T0 + timedelta(minutes=1), T0 + timedelta(minutes=4))
    assert [c.minute_start.minute for c in blocks[0]] == [1, 3]


async def test_minute_in_progress_is_never_requested() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return full_handler(request)

    now = T0 + timedelta(minutes=10, seconds=30)
    hist, _ = make(handler, now=now)
    blocks = await collect(hist, T0, T0 + timedelta(hours=1))
    assert seen[0].url.params["end"] == "2026-01-01T00:09:00Z"
    assert blocks[0][-1].minute_start == T0 + timedelta(minutes=9)


async def test_empty_range_makes_no_request() -> None:
    hist, env = make(full_handler)
    assert await collect(hist, T0, T0) == []
    assert await collect(hist, NOW, NOW + timedelta(hours=1)) == []
    assert env.request_times == []


async def test_naive_datetimes_are_rejected() -> None:
    hist, _ = make(full_handler)
    with pytest.raises(ValueError):
        await collect(hist, datetime(2026, 1, 1), T0)


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b'{"message": "oops"}',
        b"[[1767225600, 1, 2]]",
        b'[[1767225600, "1", 2, 2, 2, 1]]',
        b"[[1767225600, 1, 3, 2, null, 1]]",
        b"[[1767225601, 1, 3, 2, 2, 1]]",  # not minute aligned
        b"[[1767225600.0, 1, 3, 2, 2, 1]]",  # time is not an integer
        b"[[1767225600, 5, 3, 2, 2, 1]]",  # low above high
        b"[[1767225600, 1, 3, 2, 2, -1]]",  # negative volume
        b"[[1767225600, 1, 3, 2, 2, 1], [1767225600, 1, 3, 2, 2, 1]]",  # duplicate
        b"[17]",
    ],
)
async def test_malformed_response_raises(body: bytes) -> None:
    hist, _ = make(lambda r: httpx.Response(200, content=body))
    with pytest.raises(ExchangeMessageError):
        await collect(hist, T0, T0 + timedelta(minutes=5))


async def test_unknown_product_raises() -> None:
    hist, env = make(lambda r: httpx.Response(404, json={"message": "NotFound"}))
    with pytest.raises(ExchangeError, match="unknown product"):
        await collect(hist, T0, T0 + timedelta(minutes=5), Pair("FOO", "USD"))
    assert len(env.request_times) == 1


async def test_other_client_error_is_not_retried() -> None:
    hist, env = make(lambda r: httpx.Response(400, json={"message": "bad"}))
    with pytest.raises(ExchangeError, match="400"):
        await collect(hist, T0, T0 + timedelta(minutes=5))
    assert len(env.request_times) == 1


async def test_429_retry_after_is_honoured() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "7"})
        return full_handler(request)

    hist, env = make(handler)
    blocks = await collect(hist, T0, T0 + timedelta(minutes=5))
    assert len(blocks[0]) == 5
    assert calls == 2
    assert 7.0 in env.sleeps


async def test_backoff_is_exponential_capped_then_raises() -> None:
    hist, env = make(
        lambda r: httpx.Response(503),
        max_attempts=5,
        backoff_base=1.0,
        backoff_cap=3.0,
    )
    with pytest.raises(ExchangeError, match="giving up after 5 attempts"):
        await collect(hist, T0, T0 + timedelta(minutes=5))
    assert len(env.request_times) == 5
    # backoff sleeps (1, 2, 3, 3) are the ones that are not rate-limit waits
    assert [s for s in env.sleeps if s >= 1.0] == [1.0, 2.0, 3.0, 3.0]


async def test_network_errors_are_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls < 3:
            raise httpx.ConnectError("boom")
        return full_handler(request)

    hist, _ = make(handler)
    blocks = await collect(hist, T0, T0 + timedelta(minutes=5))
    assert len(blocks[0]) == 5
    assert calls == 3


async def test_rate_limit_is_five_per_second_across_pairs() -> None:
    hist, env = make(full_handler)
    await collect(hist, T0, T0 + timedelta(minutes=900), Pair("BTC", "USD"))
    await collect(hist, T0, T0 + timedelta(minutes=900), Pair("ETH", "USD"))
    times = env.request_times
    assert len(times) == 6
    gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
    assert all(g >= 0.2 - 1e-9 for g in gaps)
    assert json.dumps(sum(gaps) >= 1.0 - 1e-9) == "true"

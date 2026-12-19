import json
import random
from collections.abc import Callable
from pathlib import Path

from whyitmoved.domain import Pair, Trade
from whyitmoved.exchanges.coinbase import CoinbaseAdapter
from whyitmoved.ingest.stream import ConnectionClosed, TradeStream

FIXTURES = Path(__file__).parent.parent / "fixtures" / "coinbase"
BTC = Pair("BTC", "USD")
ETH = Pair("ETH", "USD")

Script = list[str | Exception]


def raw(name: str) -> str:
    return (FIXTURES / f"{name}_synthetic.json").read_text(encoding="utf-8")


class Done(BaseException):
    """Stops the stream from the fake sleep."""


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


class FakeConnection:
    def __init__(self, script: Script, on_close: Callable[[], None]) -> None:
        self.script = list(script)
        self.sent: list[str] = []
        self.closed = False
        self._on_close = on_close

    async def send(self, message: str) -> None:
        self.sent.append(message)

    async def recv(self) -> str | bytes:
        if not self.script:
            raise ConnectionClosed("closed")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    async def close(self) -> None:
        self.closed = True
        self._on_close()


class FakeConnector:
    """Scripted connector; once scripts run out, connects are refused."""

    def __init__(self, scripts: list[Script], clock: FakeClock, uptimes: list[float]) -> None:
        self.scripts = list(scripts)
        self.uptimes = list(uptimes)
        self.connections: list[FakeConnection] = []
        self.urls: list[str] = []
        self.clock = clock

    async def connect(self, url: str) -> FakeConnection:
        self.urls.append(url)
        if not self.scripts:
            raise ConnectionRefusedError("no more scripts")
        uptime = self.uptimes.pop(0) if self.uptimes else 0.0
        conn = FakeConnection(self.scripts.pop(0), lambda: self.clock.advance(uptime))
        self.connections.append(conn)
        return conn


class MaxRng(random.Random):
    def uniform(self, a: float, b: float) -> float:
        return b


def make(
    scripts: list[Script],
    pairs: list[Pair] | None = None,
    max_sleeps: int = 100,
    uptimes: list[float] | None = None,
) -> tuple[TradeStream, FakeConnector, list[float]]:
    clock = FakeClock()
    connector = FakeConnector(scripts, clock, uptimes or [])
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) >= max_sleeps:
            raise Done

    stream = TradeStream(
        CoinbaseAdapter(), pairs or [BTC, ETH], connector, clock=clock, sleep=sleep, rng=MaxRng()
    )
    return stream, connector, sleeps


async def collect(stream: TradeStream) -> list[Trade]:
    trades: list[Trade] = []
    try:
        async for trade in stream:
            trades.append(trade)
    except Done:
        pass
    return trades


async def test_yields_trades_in_order_and_subscribes() -> None:
    script = [raw("subscriptions"), raw("match_btc_usd"), raw("heartbeat"), raw("match_eth_usd")]
    stream, connector, _ = make([script], max_sleeps=1)
    trades = await collect(stream)
    assert [t.pair for t in trades] == [BTC, ETH]
    assert json.loads(connector.connections[0].sent[0])["product_ids"] == ["BTC-USD", "ETH-USD"]
    assert connector.urls == ["wss://ws-feed.exchange.coinbase.com"]
    assert stream.stats.emitted == 2
    assert connector.connections[0].closed


async def test_capped_exponential_backoff() -> None:
    stream, _, sleeps = make([[raw("match_btc_usd")]], max_sleeps=9)
    trades = await collect(stream)
    assert len(trades) == 1
    assert sleeps == [1, 2, 4, 8, 16, 32, 60, 60, 60]
    assert stream.stats.reconnects == 9


async def test_resubscribes_after_reconnect() -> None:
    stream, connector, _ = make([[raw("match_btc_usd")], [raw("match_eth_usd")]], max_sleeps=3)
    trades = await collect(stream)
    assert [t.pair for t in trades] == [BTC, ETH]
    assert len(connector.connections) == 2
    assert all(len(c.sent) == 1 for c in connector.connections)


async def test_backoff_resets_after_long_connection() -> None:
    stream, _, sleeps = make([[], [], []], max_sleeps=4, uptimes=[0, 0, 61])
    await collect(stream)
    assert sleeps == [1, 2, 1, 2]


async def test_duplicates_dropped_within_and_across_connections() -> None:
    m = raw("match_btc_usd")
    stream, _, _ = make([[m, m], [m, raw("last_match_btc_usd")]], max_sleeps=2)
    trades = await collect(stream)
    assert [t.trade_id for t in trades] == ["101", "12"]
    assert stream.stats.duplicates == 2
    assert stream.stats.received == 4


async def test_unconfigured_pairs_dropped() -> None:
    stream, _, _ = make([[raw("match_eth_usd"), raw("match_btc_usd")]], pairs=[BTC], max_sleeps=1)
    trades = await collect(stream)
    assert [t.pair for t in trades] == [BTC]


async def test_malformed_counted_and_stream_continues() -> None:
    script = [raw("match_bad_size"), "not json", raw("match_missing_price"), raw("match_btc_usd")]
    stream, _, _ = make([script], max_sleeps=1)
    trades = await collect(stream)
    assert len(trades) == 1
    assert stream.stats.malformed == 3


async def test_exchange_error_triggers_reconnect() -> None:
    stream, connector, sleeps = make([[raw("error")], [raw("match_btc_usd")]], max_sleeps=2)
    trades = await collect(stream)
    assert len(trades) == 1
    assert len(connector.connections) == 2
    assert sleeps[0] == 1

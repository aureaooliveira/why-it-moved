from datetime import UTC, datetime, timedelta
from pathlib import Path

from whyitmoved.settings import Settings
from whyitmoved.sources.collector import SourceCollector
from whyitmoved.sources.http import FetchResult
from whyitmoved.sources.mentions import AssetMatcher
from whyitmoved.sources.registry import SourceEntry
from whyitmoved.storage.memory import InMemorySourceRepository

FIX = Path(__file__).parent.parent / "fixtures" / "rss"
T0 = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)


def entry(id_: str, poll: int = 5) -> SourceEntry:
    return SourceEntry(id_, id_, "news", "rss", "https://" + id_ + ".example/f", "https://t", poll)


class FakeFetcher:
    def __init__(self) -> None:
        self.responses: dict[str, FetchResult | Exception] = {}
        self.calls: list[tuple[str, str | None, str | None]] = []

    async def fetch(self, entry, etag, last_modified):
        self.calls.append((entry.id, etag, last_modified))
        r = self.responses[entry.id]
        if isinstance(r, Exception):
            raise r
        return r

    def count(self, id_: str) -> int:
        return [c[0] for c in self.calls].count(id_)


def ok(name: str = "news_rss_synthetic.xml", etag: str | None = '"e"') -> FetchResult:
    return FetchResult(200, (FIX / name).read_bytes(), etag, "LM")


def make(entries: list[SourceEntry]):
    fetcher = FakeFetcher()
    repo = InMemorySourceRepository()
    collector = SourceCollector(entries, fetcher, AssetMatcher.from_file(), repo, Settings())
    return collector, fetcher, repo


def minutes(n: int) -> datetime:
    return T0 + timedelta(minutes=n)


async def test_interval_respected_and_new_sources_returned() -> None:
    c, f, _ = make([entry("a")])
    f.responses["a"] = ok()
    assert len(await c.poll_due(T0)) == 2
    assert await c.poll_due(minutes(4)) == []
    assert len(f.calls) == 1
    assert await c.poll_due(minutes(5)) == []  # fetched again, nothing new
    assert len(f.calls) == 2


async def test_conditional_headers_and_304_stores_nothing() -> None:
    c, f, repo = make([entry("a")])
    f.responses["a"] = ok()
    await c.poll_due(T0)
    f.responses["a"] = FetchResult(304, None)
    assert await c.poll_due(minutes(5)) == []
    assert f.calls[1] == ("a", '"e"', "LM")
    assert len(await repo.candidates("BTC", T0 - timedelta(days=1), T0)) == 2


async def test_duplicates_stored_once() -> None:
    c, f, _ = make([entry("a")])
    f.responses["a"] = ok("duplicates_synthetic.xml")
    assert len(await c.poll_due(T0)) == 1


async def test_failure_backs_off_and_isolated() -> None:
    c, f, _ = make([entry("bad"), entry("good")])
    f.responses["bad"] = RuntimeError("boom")
    f.responses["good"] = ok()
    assert len(await c.poll_due(T0)) == 2  # good feed unaffected
    await c.poll_due(minutes(5))  # bad: 1 failure -> interval 10
    assert f.count("bad") == 1
    await c.poll_due(minutes(10))  # 2 failures -> interval 20
    assert f.count("bad") == 2
    await c.poll_due(minutes(29))
    assert f.count("bad") == 2
    await c.poll_due(minutes(30))  # 3 failures -> 40
    assert f.count("bad") == 3
    await c.poll_due(minutes(69))
    assert f.count("bad") == 3
    await c.poll_due(minutes(70))  # 4 failures -> capped at 60
    assert f.count("bad") == 4
    await c.poll_due(minutes(129))
    assert f.count("bad") == 4
    f.responses["bad"] = ok()
    assert len(await c.poll_due(minutes(130))) == 0  # already stored by "good"
    assert f.count("bad") == 5
    await c.poll_due(minutes(135))  # success reset the interval to 5
    assert f.count("bad") == 6


async def test_5xx_and_malformed_are_failures() -> None:
    c, f, _ = make([entry("a"), entry("b")])
    f.responses["a"] = FetchResult(503, b"")
    f.responses["b"] = ok("malformed_synthetic.xml")
    assert await c.poll_due(T0) == []
    await c.poll_due(minutes(5))
    assert len(f.calls) == 2  # both backed off to 10 minutes
    await c.poll_due(minutes(10))
    assert len(f.calls) == 4

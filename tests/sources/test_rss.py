from datetime import UTC, datetime
from pathlib import Path

import pytest

from whyitmoved.domain import SourceKind, TimePrecision
from whyitmoved.sources.mentions import AssetMatcher
from whyitmoved.sources.registry import SourceEntry
from whyitmoved.sources.rss import FeedParseError, canonical_url, parse_feed, parse_publish_time

FIX = Path(__file__).parent.parent / "fixtures" / "rss"
NOW = datetime(2024, 1, 1, 12, 0, tzinfo=UTC)


def entry(kind: str = "news") -> SourceEntry:
    return SourceEntry("feed", "Feed", kind, "rss", "https://x.example/f", "https://x.example/t", 5)


def parse(name: str, kind: str = "news"):
    return parse_feed(entry(kind), (FIX / name).read_bytes(), NOW, AssetMatcher.from_file())


def test_rss_fixture() -> None:
    first, second = parse("news_rss_synthetic.xml")
    assert first.title == "Bitcoin jumps as ETF demand grows"
    assert first.summary == "BTC rose & held gains."
    assert first.url == "https://news.example/btc-etf?id=7"
    assert first.kind is SourceKind.NEWS
    assert first.feed_id == "feed"
    assert first.mentioned_assets == {"BTC"}
    assert not first.market_wide
    assert first.publish_time.timestamp == datetime(2024, 1, 1, 8, 0, tzinfo=UTC)
    assert first.publish_time.precision is TimePrecision.EXACT
    assert second.market_wide and not second.mentioned_assets
    assert first.id != second.id and len(first.id) == 32


def test_atom_fixture() -> None:
    (src,) = parse("atom_synthetic.xml")
    assert src.url == "https://atom.example/eth-upgrade"
    assert src.mentioned_assets == {"ETH"}
    assert src.publish_time.timestamp == datetime(2024, 1, 1, 11, 0, tzinfo=UTC)


def test_official_fixture_kind_from_registry() -> None:
    (src,) = parse("official_synthetic.xml", "official")
    assert src.kind is SourceKind.OFFICIAL
    assert src.mentioned_assets == {"SOL"}
    assert src.publish_time.timestamp == datetime(2024, 1, 1, 11, 0, tzinfo=UTC)


def test_duplicate_urls_share_id() -> None:
    sources = parse("duplicates_synthetic.xml")
    assert len(sources) == 1
    assert sources[0].url == "https://dup.example/a"
    assert canonical_url("https://dup.example/a#x") == canonical_url(
        "https://dup.example/a?utm_a=1"
    )


def test_edge_dates_fixture() -> None:
    precisions = {s.title: s.publish_time.precision for s in parse("edge_dates_synthetic.xml")}
    assert precisions == {
        "Date only": TimePrecision.DAY,
        "No timezone": TimePrecision.AMBIGUOUS,
        "Future": TimePrecision.AMBIGUOUS,
        "Missing": TimePrecision.MISSING,
        "Unparseable": TimePrecision.MISSING,
    }


def test_malformed_xml_raises() -> None:
    with pytest.raises(FeedParseError):
        parse("malformed_synthetic.xml")


@pytest.mark.parametrize(
    ("raw", "precision"),
    [
        ("Mon, 01 Jan 2024 10:00:00 +0200", TimePrecision.EXACT),
        ("2024-01-01T10:00:00+02:00", TimePrecision.EXACT),
        ("2024-01-01T10:00:00Z", TimePrecision.EXACT),
        ("2024-01-01", TimePrecision.DAY),
        ("Mon, 01 Jan 2024", TimePrecision.DAY),
        ("2024-01-01T10:00:00", TimePrecision.AMBIGUOUS),
        ("Mon, 01 Jan 2024 10:00:00 -0000", TimePrecision.AMBIGUOUS),
        ("2024-01-01T12:11:00Z", TimePrecision.AMBIGUOUS),
        ("2024-01-01T12:10:00Z", TimePrecision.EXACT),
        (None, TimePrecision.MISSING),
        ("", TimePrecision.MISSING),
        ("not a date", TimePrecision.MISSING),
    ],
)
def test_publish_time_precision(raw: str | None, precision: TimePrecision) -> None:
    result = parse_publish_time(raw, NOW)
    assert result.precision is precision
    assert (result.timestamp is not None) == (precision is TimePrecision.EXACT)


def test_unparseable_logs_warning(caplog: pytest.LogCaptureFixture) -> None:
    parse_publish_time("not a date", NOW)
    assert "unparseable" in caplog.text

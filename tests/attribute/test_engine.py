from datetime import UTC, datetime, timedelta

import pytest

from whyitmoved.attribute.engine import attribute
from whyitmoved.domain import (
    Direction,
    Move,
    MoveKind,
    MoveStatus,
    Pair,
    PublishTime,
    Source,
    SourceKind,
    TimePrecision,
    Timing,
)
from whyitmoved.settings import AttributionSettings

S = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
E = S + timedelta(minutes=5)
US = timedelta(microseconds=1)
SETTINGS = AttributionSettings(lookback_minutes=120, later_coverage_minutes=1440)
FETCHED = E + timedelta(minutes=30)


def make_move(end: datetime = E, base: str = "BTC") -> Move:
    return Move(
        id="m1",
        pair=Pair(base, "USD"),
        kind=MoveKind.PRICE,
        status=MoveStatus.OPEN,
        start=S,
        end=end,
        direction=Direction.UP,
        price_change_pct=1,  # type: ignore[arg-type]
        peak_price_score=1,  # type: ignore[arg-type]
        peak_volume_score=1,  # type: ignore[arg-type]
        peak_window_minutes=5,
    )


def make_source(
    sid: str,
    published: datetime | None,
    assets: tuple[str, ...] = ("BTC",),
    market_wide: bool = False,
    precision: TimePrecision = TimePrecision.EXACT,
    fetched: datetime = FETCHED,
) -> Source:
    return Source(
        id=sid,
        kind=SourceKind.NEWS,
        feed_id="f",
        title="t",
        summary=None,
        url="https://example.com/" + sid,
        publish_time=PublishTime(published, precision),
        fetched_time=fetched,
        mentioned_assets=frozenset(assets),
        market_wide=market_wide,
    )


def ids(entries: tuple) -> list[str]:  # type: ignore[type-arg]
    return [e.source_id for e in entries]


L = timedelta(minutes=SETTINGS.lookback_minutes)
C = timedelta(minutes=SETTINGS.later_coverage_minutes)


def test_boundaries() -> None:
    sources = [
        make_source("at-lookback", S - L),
        make_source("too-early", S - L - US),
        make_source("at-end", E),
        make_source("just-after", E + US),
        make_source("at-coverage", E + C),
        make_source("too-late", E + C + US),
    ]
    result = attribute(make_move(), sources, SETTINGS)
    timing = {e.source_id: e.timing for e in result.possible_causes + result.later_coverage}
    assert timing == {
        "at-lookback": Timing.BEFORE,
        "at-end": Timing.DURING,
        "just-after": Timing.AFTER,
        "at-coverage": Timing.AFTER,
    }


def test_start_is_during_and_just_before_is_before() -> None:
    result = attribute(make_move(), [make_source("a", S), make_source("b", S - US)], SETTINGS)
    assert {e.source_id: e.timing for e in result.possible_causes} == {
        "a": Timing.DURING,
        "b": Timing.BEFORE,
    }


@pytest.mark.parametrize(
    ("lookback", "coverage"), [(0, 0), (1, 1), (10, 60), (120, 1440), (100000, 100000)]
)
def test_after_end_is_never_a_possible_cause(lookback: int, coverage: int) -> None:
    settings = AttributionSettings(lookback, coverage)
    sources = [make_source(f"s{i}", E + US + timedelta(minutes=i)) for i in range(0, 200, 7)]
    result = attribute(make_move(), sources, settings)
    assert result.possible_causes == ()


def test_unknown_precisions() -> None:
    inside = FETCHED
    sources = [
        make_source("day", S.replace(hour=0), precision=TimePrecision.DAY, fetched=inside),
        make_source("amb", None, precision=TimePrecision.AMBIGUOUS, fetched=inside),
        make_source("miss", None, precision=TimePrecision.MISSING, fetched=inside),
        make_source("old", None, precision=TimePrecision.MISSING, fetched=S - L - US),
        make_source("late", None, precision=TimePrecision.MISSING, fetched=E + C + US),
        make_source("edge-lo", None, precision=TimePrecision.MISSING, fetched=S - L),
        make_source("edge-hi", None, precision=TimePrecision.MISSING, fetched=E + C),
        make_source(
            "mkt",
            None,
            market_wide=True,
            assets=(),
            precision=TimePrecision.MISSING,
            fetched=inside,
        ),
        make_source(
            "mkt-old",
            None,
            market_wide=True,
            assets=(),
            precision=TimePrecision.MISSING,
            fetched=S - L - US,
        ),
    ]
    result = attribute(make_move(), sources, SETTINGS)
    assert sorted(ids(result.unknown_time)) == ["amb", "day", "edge-hi", "edge-lo", "miss"]
    assert all(e.timing is Timing.UNKNOWN for e in result.unknown_time)
    assert [(e.source_id, e.timing) for e in result.market_context] == [("mkt", Timing.UNKNOWN)]
    assert result.possible_causes == () and result.later_coverage == ()


def test_market_wide_only_in_market_context() -> None:
    sources = [
        make_source("m-before", S - timedelta(minutes=1), assets=(), market_wide=True),
        make_source("m-during", S + timedelta(minutes=1), assets=(), market_wide=True),
        make_source("m-after", E + timedelta(minutes=1), assets=(), market_wide=True),
    ]
    result = attribute(make_move(), sources, SETTINGS)
    assert result.possible_causes == () and result.later_coverage == ()
    assert [e.timing for e in result.market_context] == [
        Timing.BEFORE,
        Timing.DURING,
        Timing.AFTER,
    ]


def test_other_assets_ignored_and_multi_asset_sources_count_for_each() -> None:
    both = make_source("both", S - timedelta(minutes=1), assets=("BTC", "ETH"))
    eth = make_source("eth", S - timedelta(minutes=1), assets=("ETH",))
    none = make_source("none", S - timedelta(minutes=1), assets=())
    btc_result = attribute(make_move(base="BTC"), [both, eth, none], SETTINGS)
    eth_result = attribute(make_move(base="ETH"), [both, eth, none], SETTINGS)
    assert ids(btc_result.possible_causes) == ["both"]
    assert ids(eth_result.possible_causes) == ["both", "eth"]
    assert btc_result.market_context == ()


def test_ranking_possible_causes_by_distance_then_id() -> None:
    sources = [
        make_source("far", S - timedelta(minutes=30)),
        make_source("z-tie", S - timedelta(minutes=2)),
        make_source("a-tie", S + timedelta(minutes=2)),
        make_source("near", S + US),
    ]
    result = attribute(make_move(), sources, SETTINGS)
    assert ids(result.possible_causes) == ["near", "a-tie", "z-tie", "far"]


def test_ranking_later_coverage_and_unknown_time() -> None:
    sources = [
        make_source("late", E + timedelta(minutes=50)),
        make_source("early", E + timedelta(minutes=5)),
        make_source("u2", None, precision=TimePrecision.MISSING, fetched=S + timedelta(hours=2)),
        make_source("u1", None, precision=TimePrecision.DAY, fetched=S + timedelta(hours=1)),
    ]
    result = attribute(make_move(), sources, SETTINGS)
    assert ids(result.later_coverage) == ["early", "late"]
    assert ids(result.unknown_time) == ["u1", "u2"]


def test_ranking_market_context() -> None:
    def mk(sid: str, published: datetime | None, fetched: datetime = FETCHED) -> Source:
        precision = TimePrecision.EXACT if published else TimePrecision.MISSING
        return make_source(
            sid, published, assets=(), market_wide=True, precision=precision, fetched=fetched
        )

    sources = [
        mk("unk", None, S + timedelta(hours=1)),
        mk("after-b", E + timedelta(minutes=9)),
        mk("after-a", E + timedelta(minutes=3)),
        mk("far", S - timedelta(minutes=40)),
        mk("near", S + timedelta(minutes=1)),
    ]
    result = attribute(make_move(), sources, SETTINGS)
    assert ids(result.market_context) == ["near", "far", "after-a", "after-b", "unk"]


def test_settings_change_groups() -> None:
    source_before = make_source("b", S - timedelta(minutes=60))
    source_after = make_source("a", E + timedelta(minutes=60))
    wide = attribute(make_move(), [source_before, source_after], SETTINGS)
    assert ids(wide.possible_causes) == ["b"] and ids(wide.later_coverage) == ["a"]
    narrow = attribute(make_move(), [source_before, source_after], AttributionSettings(30, 30))
    assert narrow.possible_causes == () and narrow.later_coverage == ()
    longer = attribute(make_move(), [source_before], AttributionSettings(61, 30))
    assert ids(longer.possible_causes) == ["b"]


def test_open_move_extends_and_is_idempotent() -> None:
    source = make_source("x", E + timedelta(minutes=3))
    first = attribute(make_move(), [source], SETTINGS)
    assert ids(first.later_coverage) == ["x"] and first.possible_causes == ()
    assert attribute(make_move(), [source], SETTINGS) == first

    extended = attribute(make_move(end=E + timedelta(minutes=10)), [source], SETTINGS)
    assert ids(extended.possible_causes) == ["x"]
    assert extended.possible_causes[0].timing is Timing.DURING
    assert extended.later_coverage == ()

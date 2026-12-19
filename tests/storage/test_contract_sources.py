from dataclasses import replace
from datetime import UTC, datetime

from whyitmoved.domain import PublishTime, Source, TimePrecision
from whyitmoved.storage.repositories import SourceRepository

START = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
END = datetime(2026, 1, 1, 12, 5, tzinfo=UTC)


def _ids(sources: list[Source]) -> list[str]:
    return [s.id for s in sources]


async def test_add_many_round_trip(
    source_repo: SourceRepository, fixture_sources: list[Source]
) -> None:
    added = await source_repo.add_many(fixture_sources)
    assert _ids(added) == _ids(fixture_sources)
    stored = await source_repo.get_many([s.id for s in fixture_sources] + ["nope"])
    assert sorted(stored, key=lambda s: s.id) == sorted(fixture_sources, key=lambda s: s.id)
    assert await source_repo.get_many([]) == []


async def test_existing_url_is_not_duplicated_or_returned(
    source_repo: SourceRepository, fixture_sources: list[Source]
) -> None:
    await source_repo.add_many(fixture_sources[:2])
    again = replace(fixture_sources[0], id="other-id")
    added = await source_repo.add_many([again, fixture_sources[2], fixture_sources[2]])
    assert _ids(added) == [fixture_sources[2].id]
    assert await source_repo.get_many(["other-id"]) == []
    assert len(await source_repo.get_many(_ids(fixture_sources))) == 3


async def test_candidates_apply_time_rules(
    source_repo: SourceRepository, fixture_sources: list[Source]
) -> None:
    by_id = {s.id: s for s in fixture_sources}
    unknown_in = replace(
        by_id["src-missing"],
        id="unknown-in",
        url="https://example.com/unknown-in",
        fetched_time=START,
    )
    day_in = replace(
        by_id["src-day"], id="day-in", url="https://example.com/day-in", fetched_time=END
    )
    eth = replace(
        by_id["src-during"],
        id="eth",
        url="https://example.com/eth",
        mentioned_assets=frozenset({"ETH"}),
    )
    await source_repo.add_many([*fixture_sources, unknown_in, day_in, eth])
    found = await source_repo.candidates("BTC", START, END)
    # src-during is exact in range; src-before/after are exact out of range; src-day and
    # src-missing were fetched at 13:00 (out of range); src-market is exact at 11:45 (out).
    assert _ids(found) == ["day-in", "src-during", "unknown-in"]


async def test_candidates_include_market_wide_and_exclude_other_assets(
    source_repo: SourceRepository, fixture_sources: list[Source]
) -> None:
    market = replace(
        next(s for s in fixture_sources if s.id == "src-market"),
        publish_time=PublishTime(START, TimePrecision.EXACT),
    )
    btc = replace(
        next(s for s in fixture_sources if s.id == "src-during"),
        id="btc",
        url="https://example.com/btc",
    )
    await source_repo.add_many([market, btc])
    assert _ids(await source_repo.candidates("BTC", START, END)) == ["btc", "src-market"]
    assert _ids(await source_repo.candidates("ETH", START, END)) == ["src-market"]

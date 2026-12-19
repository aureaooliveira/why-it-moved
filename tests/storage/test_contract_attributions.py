from whyitmoved.domain import Attribution, AttributionEntry, Move, Source, Timing
from whyitmoved.storage.repositories import (
    AttributionRepository,
    MoveRepository,
    SourceRepository,
)


def _entry(source_id: str, timing: Timing) -> AttributionEntry:
    return AttributionEntry(source_id, timing)


async def test_replace_and_get_preserve_group_relation_and_rank(
    move_repo: MoveRepository,
    source_repo: SourceRepository,
    attribution_repo: AttributionRepository,
    fixture_move: Move,
    fixture_sources: list[Source],
) -> None:
    await move_repo.upsert(fixture_move)
    await source_repo.add_many(fixture_sources)
    attribution = Attribution(
        move_id=fixture_move.id,
        possible_causes=(
            _entry("src-during", Timing.DURING),
            _entry("src-before", Timing.BEFORE),
        ),
        later_coverage=(_entry("src-after", Timing.AFTER),),
        unknown_time=(_entry("src-missing", Timing.UNKNOWN), _entry("src-day", Timing.UNKNOWN)),
        market_context=(_entry("src-market", Timing.BEFORE),),
    )
    await attribution_repo.replace(attribution)
    assert await attribution_repo.get(fixture_move.id) == attribution


async def test_replace_leaves_exactly_the_new_rows(
    move_repo: MoveRepository,
    source_repo: SourceRepository,
    attribution_repo: AttributionRepository,
    fixture_move: Move,
    fixture_sources: list[Source],
) -> None:
    await move_repo.upsert(fixture_move)
    await source_repo.add_many(fixture_sources)
    first = Attribution(
        fixture_move.id,
        (_entry("src-before", Timing.BEFORE), _entry("src-during", Timing.DURING)),
        (_entry("src-after", Timing.AFTER),),
        (),
        (),
    )
    second = Attribution(fixture_move.id, (_entry("src-during", Timing.DURING),), (), (), ())
    await attribution_repo.replace(first)
    await attribution_repo.replace(second)
    assert await attribution_repo.get(fixture_move.id) == second


async def test_get_unknown_move_is_none(attribution_repo: AttributionRepository) -> None:
    assert await attribution_repo.get("missing") is None

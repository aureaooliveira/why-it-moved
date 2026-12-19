from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from whyitmoved.domain import Move, MoveStatus, Pair
from whyitmoved.storage.repositories import MoveRepository

ETH = Pair("ETH", "USD")
T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def _at(move: Move, move_id: str, offset_min: int, **changes: object) -> Move:
    start = T0 + timedelta(minutes=offset_min)
    return replace(move, id=move_id, start=start, end=start + timedelta(minutes=5), **changes)


async def test_round_trip_is_exact(move_repo: MoveRepository, fixture_move: Move) -> None:
    await move_repo.upsert(fixture_move)
    assert await move_repo.get(fixture_move.id) == fixture_move
    assert await move_repo.get("missing") is None


async def test_upsert_same_id_updates_status_end_and_scores(
    move_repo: MoveRepository, fixture_move: Move
) -> None:
    open_move = replace(fixture_move, status=MoveStatus.OPEN)
    await move_repo.upsert(open_move)
    updated = replace(
        open_move,
        status=MoveStatus.CLOSED,
        end=open_move.end + timedelta(minutes=3),
        peak_price_score=Decimal("9.9"),
        peak_volume_score=Decimal("4.4"),
        price_change_pct=Decimal("3.1"),
    )
    await move_repo.upsert(updated)
    assert await move_repo.get(fixture_move.id) == updated
    assert len(await move_repo.list()) == 1


async def test_list_filters_orders_and_limits(
    move_repo: MoveRepository, fixture_move: Move
) -> None:
    for move in (
        _at(fixture_move, "a", 0),
        _at(fixture_move, "b", 10),
        _at(fixture_move, "c", 20),
        _at(fixture_move, "e", 15, pair=ETH),
    ):
        await move_repo.upsert(move)
    assert [m.id for m in await move_repo.list()] == ["c", "e", "b", "a"]
    assert [m.id for m in await move_repo.list(pair=fixture_move.pair)] == ["c", "b", "a"]
    assert [m.id for m in await move_repo.list(limit=2)] == ["c", "e"]
    window = await move_repo.list(start=T0 + timedelta(minutes=10), end=T0 + timedelta(minutes=20))
    assert [m.id for m in window] == ["e", "b"]


async def test_list_recent_closed(move_repo: MoveRepository, fixture_move: Move) -> None:
    await move_repo.upsert(_at(fixture_move, "old", 0, status=MoveStatus.CLOSED))
    await move_repo.upsert(_at(fixture_move, "new", 30, status=MoveStatus.CLOSED))
    await move_repo.upsert(_at(fixture_move, "open", 40, status=MoveStatus.OPEN))
    result = await move_repo.list_recent_closed(T0 + timedelta(minutes=20))
    assert [m.id for m in result] == ["new"]

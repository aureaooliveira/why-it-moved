from datetime import UTC, datetime, timedelta

from whyitmoved.domain import Pair
from whyitmoved.storage.repositories import ReplayMarkerRepository

BTC = Pair("BTC", "USD")
ETH = Pair("ETH", "USD")
T0 = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


async def test_nothing_is_pending_at_first(replay_repo: ReplayMarkerRepository) -> None:
    assert await replay_repo.get(BTC) is None


async def test_mark_keeps_the_earliest_minute(replay_repo: ReplayMarkerRepository) -> None:
    await replay_repo.mark(BTC, T0)
    await replay_repo.mark(BTC, T0 + timedelta(minutes=5))
    assert await replay_repo.get(BTC) == T0
    await replay_repo.mark(BTC, T0 - timedelta(minutes=5))
    assert await replay_repo.get(BTC) == T0 - timedelta(minutes=5)


async def test_pairs_are_independent_and_clear_forgets(replay_repo: ReplayMarkerRepository) -> None:
    await replay_repo.mark(BTC, T0)
    await replay_repo.mark(ETH, T0 + timedelta(minutes=1))
    await replay_repo.clear(BTC)
    assert await replay_repo.get(BTC) is None
    assert await replay_repo.get(ETH) == T0 + timedelta(minutes=1)
    await replay_repo.clear(BTC)  # clearing again is harmless

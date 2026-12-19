import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from whyitmoved.api.app import Repositories, create_app
from whyitmoved.domain import Attribution, AttributionEntry, Candle, Move, Source, Timing
from whyitmoved.settings import ApiSettings, Settings
from whyitmoved.storage.memory import (
    InMemoryAttributionRepository,
    InMemoryCandleRepository,
    InMemoryMoveRepository,
    InMemorySourceRepository,
)

NOW = datetime(2026, 1, 1, 13, 0, tzinfo=UTC)


def make_client(load: Callable[[str], Any], settings: Settings | None = None) -> TestClient:
    repos = Repositories(
        candles=InMemoryCandleRepository(),
        moves=InMemoryMoveRepository(),
        sources=InMemorySourceRepository(),
        attributions=InMemoryAttributionRepository(),
    )
    move = Move.from_dict(load("domain/move_btc_usd_synthetic.json"))
    sources = [Source.from_dict(d) for d in load("domain/sources_synthetic.json")]
    candles = [Candle.from_dict(d) for d in load("domain/candles_btc_usd_synthetic.json")]

    def entries(ids: list[str], timing: Timing) -> tuple[AttributionEntry, ...]:
        return tuple(AttributionEntry(i, timing) for i in ids)

    attribution = Attribution(
        move_id=move.id,
        possible_causes=entries(["src-during", "src-before"], Timing.BEFORE),
        later_coverage=entries(["src-after"], Timing.AFTER),
        unknown_time=entries(["src-day", "src-missing"], Timing.UNKNOWN),
        market_context=entries(["src-market"], Timing.BEFORE),
    )

    async def seed() -> None:
        await repos.sources.add_many(sources)
        await repos.candles.upsert_many(candles)
        await repos.moves.upsert(move)
        await repos.attributions.replace(attribution)

    asyncio.run(seed())
    return TestClient(create_app(settings or Settings(), repos, clock=lambda: NOW))


@pytest.fixture
def client(load_fixture: Callable[[str], Any]) -> TestClient:
    return make_client(load_fixture)


@pytest.fixture
def client_with_static_dir(load_fixture: Callable[[str], Any]) -> Callable[..., TestClient]:
    def build(static_dir: Path) -> TestClient:
        return make_client(load_fixture, Settings(api=ApiSettings(static_dir=str(static_dir))))

    return build


@pytest.fixture
def client_with_origins(load_fixture: Callable[[str], Any]) -> Callable[..., TestClient]:
    def build(*origins: str) -> TestClient:
        return make_client(load_fixture, Settings(api=ApiSettings(cors_origins=tuple(origins))))

    return build

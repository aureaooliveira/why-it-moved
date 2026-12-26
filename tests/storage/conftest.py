from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest

from whyitmoved.domain import Candle, Move, Source, Trade
from whyitmoved.settings import DatabaseSettings
from whyitmoved.storage.db import create_engine
from whyitmoved.storage.memory import (
    InMemoryAttributionRepository,
    InMemoryCandleRepository,
    InMemoryMoveRepository,
    InMemoryReplayMarkerRepository,
    InMemorySourceRepository,
    InMemoryTradeRepository,
)
from whyitmoved.storage.postgres import (
    PostgresAttributionRepository,
    PostgresCandleRepository,
    PostgresMoveRepository,
    PostgresReplayMarkerRepository,
    PostgresSourceRepository,
    PostgresTradeRepository,
)
from whyitmoved.storage.repositories import (
    AttributionRepository,
    CandleRepository,
    MoveRepository,
    ReplayMarkerRepository,
    SourceRepository,
    TradeRepository,
)

BACKENDS = ["memory", pytest.param("postgres", marks=pytest.mark.db)]


@pytest.fixture(params=BACKENDS)
async def repositories(
    request: pytest.FixtureRequest,
) -> AsyncIterator[tuple[TradeRepository, CandleRepository]]:
    if request.param == "memory":
        yield InMemoryTradeRepository(), InMemoryCandleRepository()
        return
    url = request.getfixturevalue("migrated_database")
    engine = create_engine(DatabaseSettings(url=url))
    try:
        yield PostgresTradeRepository(engine), PostgresCandleRepository(engine)
    finally:
        await engine.dispose()


@pytest.fixture
def trade_repo(repositories: tuple[TradeRepository, CandleRepository]) -> TradeRepository:
    return repositories[0]


@pytest.fixture
def candle_repo(repositories: tuple[TradeRepository, CandleRepository]) -> CandleRepository:
    return repositories[1]


@pytest.fixture
def fixture_trades(load_fixture: Callable[[str], Any]) -> list[Trade]:
    return [Trade.from_dict(d) for d in load_fixture("domain/trades_btc_usd_synthetic.json")]


@pytest.fixture
def fixture_candles(load_fixture: Callable[[str], Any]) -> list[Candle]:
    return [Candle.from_dict(d) for d in load_fixture("domain/candles_btc_usd_synthetic.json")]


@pytest.fixture(params=BACKENDS)
async def replay_repo(request: pytest.FixtureRequest) -> AsyncIterator[ReplayMarkerRepository]:
    if request.param == "memory":
        yield InMemoryReplayMarkerRepository()
        return
    url = request.getfixturevalue("migrated_database")
    engine = create_engine(DatabaseSettings(url=url))
    try:
        yield PostgresReplayMarkerRepository(engine)
    finally:
        await engine.dispose()


_Knowledge = tuple[MoveRepository, SourceRepository, AttributionRepository]


@pytest.fixture(params=BACKENDS)
async def knowledge_repositories(request: pytest.FixtureRequest) -> AsyncIterator[_Knowledge]:
    if request.param == "memory":
        yield InMemoryMoveRepository(), InMemorySourceRepository(), InMemoryAttributionRepository()
        return
    url = request.getfixturevalue("migrated_database")
    engine = create_engine(DatabaseSettings(url=url))
    try:
        yield (
            PostgresMoveRepository(engine),
            PostgresSourceRepository(engine),
            PostgresAttributionRepository(engine),
        )
    finally:
        await engine.dispose()


@pytest.fixture
def move_repo(knowledge_repositories: _Knowledge) -> MoveRepository:
    return knowledge_repositories[0]


@pytest.fixture
def source_repo(knowledge_repositories: _Knowledge) -> SourceRepository:
    return knowledge_repositories[1]


@pytest.fixture
def attribution_repo(knowledge_repositories: _Knowledge) -> AttributionRepository:
    return knowledge_repositories[2]


@pytest.fixture
def fixture_move(load_fixture: Callable[[str], Any]) -> Move:
    return Move.from_dict(load_fixture("domain/move_btc_usd_synthetic.json"))


@pytest.fixture
def fixture_sources(load_fixture: Callable[[str], Any]) -> list[Source]:
    return [Source.from_dict(d) for d in load_fixture("domain/sources_synthetic.json")]

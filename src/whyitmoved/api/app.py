"""FastAPI application factory. Repositories are injected so tests use the in-memory ones."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from whyitmoved.api import schemas
from whyitmoved.api.live import register_live
from whyitmoved.domain import AttributionEntry, Pair
from whyitmoved.runtime.bus import LiveBus
from whyitmoved.settings import Settings
from whyitmoved.storage.repositories import (
    AttributionRepository,
    CandleRepository,
    MoveRepository,
    SourceRepository,
)

MAX_CANDLE_RANGE = timedelta(days=7)
DEFAULT_CANDLE_RANGE = timedelta(hours=24)
DEFAULT_MOVE_LIMIT = 50
MAX_MOVE_LIMIT = 500
_GROUPS = ("possible_causes", "later_coverage", "unknown_time", "market_context")


@dataclass(frozen=True, slots=True)
class Repositories:
    candles: CandleRepository
    moves: MoveRepository
    sources: SourceRepository
    attributions: AttributionRepository


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _mount_frontend(app: FastAPI, static_dir: Path) -> None:
    """Serve the built frontend at ``/`` with an SPA fallback; ``/api`` routes keep priority."""
    index = static_dir / "index.html"
    if not index.is_file():
        return
    root = static_dir.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "not found")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            return FileResponse(candidate)
        return FileResponse(index)


def create_app(
    settings: Settings,
    repos: Repositories,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    bus: LiveBus | None = None,
) -> FastAPI:
    app = FastAPI(title="why-it-moved API", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.api.cors_origins),
        allow_methods=["GET"],
        allow_headers=["*"],
    )
    configured = {str(p): p for p in settings.market.pairs}
    exchange = settings.market.exchange

    @app.get("/api/health", response_model=schemas.Health)
    async def health() -> schemas.Health:
        return schemas.Health(status="ok")

    @app.get("/api/pairs", response_model=list[schemas.PairOut])
    async def pairs() -> list[schemas.PairOut]:
        return [schemas.PairOut.build(p, exchange) for p in settings.market.pairs]

    @app.get("/api/pairs/{pair}/candles", response_model=schemas.CandlesOut)
    async def candles(
        pair: str, start: datetime | None = None, end: datetime | None = None
    ) -> schemas.CandlesOut:
        known = configured.get(pair)
        if known is None:
            raise HTTPException(404, f"unknown pair: {pair}")
        end_utc = _utc(end) if end else clock()
        start_utc = _utc(start) if start else end_utc - DEFAULT_CANDLE_RANGE
        if end_utc < start_utc:
            raise HTTPException(400, "end must not be before start")
        if end_utc - start_utc > MAX_CANDLE_RANGE:
            raise HTTPException(400, "the range must not be longer than 7 days")
        found = await repos.candles.list_range(known, start_utc, end_utc)
        return schemas.CandlesOut(
            pair=pair,
            start=schemas.iso(start_utc),
            end=schemas.iso(end_utc),
            candles=[schemas.CandleOut.build(c) for c in found],
        )

    @app.get("/api/moves", response_model=list[schemas.MoveListItem])
    async def list_moves(
        pair: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: Annotated[int, Query(ge=1, le=MAX_MOVE_LIMIT)] = DEFAULT_MOVE_LIMIT,
    ) -> list[schemas.MoveListItem]:
        parsed: Pair | None = None
        if pair is not None:
            parsed = configured.get(pair)
            if parsed is None:
                raise HTTPException(404, f"unknown pair: {pair}")
        found = await repos.moves.list(
            pair=parsed,
            start=_utc(start) if start else None,
            end=_utc(end) if end else None,
            limit=limit,
        )
        items = []
        for move in found:
            counts = schemas.group_counts(await repos.attributions.get(move.id))
            items.append(
                schemas.MoveListItem(**schemas.MoveOut.build(move).model_dump(), counts=counts)
            )
        return items

    @app.get("/api/moves/{move_id}", response_model=schemas.MoveDetail)
    async def move_detail(move_id: str) -> schemas.MoveDetail:
        move = await repos.moves.get(move_id)
        if move is None:
            raise HTTPException(404, f"unknown move: {move_id}")
        attribution = await repos.attributions.get(move_id)
        entries: dict[str, list[AttributionEntry]] = {
            g: list(getattr(attribution, g)) if attribution else [] for g in _GROUPS
        }
        ids = [e.source_id for group in entries.values() for e in group]
        by_id = {s.id: s for s in await repos.sources.get_many(ids)}
        groups: dict[str, list[schemas.SourceEntryOut]] = {}
        for name, group in entries.items():
            groups[name] = [
                schemas.SourceEntryOut.build(by_id[e.source_id], e.timing.value, rank)
                for rank, e in enumerate((e for e in group if e.source_id in by_id), start=1)
            ]
        return schemas.MoveDetail(
            **schemas.MoveOut.build(move).model_dump(), **groups, note=schemas.NOTE
        )

    register_live(app, settings, bus)
    _mount_frontend(app, Path(settings.api.static_dir))
    return app

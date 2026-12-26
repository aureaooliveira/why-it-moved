"""WebSocket endpoint ``/api/live``: candles and move updates from the live bus."""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from whyitmoved.api import schemas
from whyitmoved.runtime.bus import (
    CandleClosed,
    CandleProgress,
    Event,
    HistoryUpdated,
    LiveBus,
    Subscription,
)
from whyitmoved.settings import Settings

CLOSE_INTERNAL_ERROR = 1011


def _message(event: Event) -> tuple[str, dict[str, Any]]:
    """The pair of an event and the JSON message sent to clients."""
    if isinstance(event, CandleClosed):
        data = schemas.LiveCandleOut.build_live(event.candle).model_dump()
        return str(event.candle.pair), {"type": "candle", "data": data}
    if isinstance(event, CandleProgress):
        data = schemas.LiveCandleOut.build_live(event.candle).model_dump()
        return str(event.candle.pair), {"type": "candle_update", "data": data}
    if isinstance(event, HistoryUpdated):
        span = {
            "pair": str(event.pair),
            "start": schemas.iso(event.start),
            "end": schemas.iso(event.end),
        }
        return str(event.pair), {"type": "history", "data": span}
    move = schemas.MoveOut.build(event.move)
    item = schemas.MoveListItem(**move.model_dump(), counts=schemas.group_counts(event.attribution))
    return move.pair, {"type": "move", "data": item.model_dump()}


async def _sender(
    ws: WebSocket,
    sub: Subscription,
    selected: dict[str, set[str] | None],
    ping_seconds: float,
) -> None:
    reported = 0
    while True:
        try:
            event = await asyncio.wait_for(sub.get(), ping_seconds)
        except TimeoutError:
            await ws.send_json({"type": "ping"})
            continue
        if sub.dropped > reported:
            await ws.send_json({"type": "lagged", "dropped": sub.dropped - reported})
            reported = sub.dropped
        pair, message = _message(event)
        pairs = selected["pairs"]
        if pairs is None or pair in pairs:
            await ws.send_json(message)


async def _receiver(ws: WebSocket, known: set[str], selected: dict[str, set[str] | None]) -> None:
    while True:
        text = await ws.receive_text()
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
        requested = payload.get("subscribe") if isinstance(payload, dict) else None
        if not isinstance(requested, list) or not all(isinstance(p, str) for p in requested):
            await ws.send_json(
                {"type": "error", "message": 'expected {"subscribe": ["BTC-USD", ...]}'}
            )
            continue
        unknown = [p for p in requested if p not in known]
        if unknown:
            await ws.send_json({"type": "error", "message": f"unknown pairs: {', '.join(unknown)}"})
            continue
        selected["pairs"] = set(requested)


def _consume(task: asyncio.Task[None]) -> None:
    """Mark a finished task's exception as retrieved."""
    if not task.cancelled():
        task.exception()


def register_live(app: FastAPI, settings: Settings, bus: LiveBus | None) -> None:
    known = {str(p) for p in settings.market.pairs}
    ping_seconds = settings.api.live_ping_seconds

    @app.websocket("/api/live")
    async def live(ws: WebSocket) -> None:
        await ws.accept()
        if bus is None:
            await ws.close(code=CLOSE_INTERNAL_ERROR, reason="live feed is not available")
            return
        sub = bus.subscribe()
        selected: dict[str, set[str] | None] = {"pairs": None}
        tasks = [
            asyncio.create_task(_sender(ws, sub, selected, ping_seconds)),
            asyncio.create_task(_receiver(ws, known, selected)),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            # Clean up without awaiting, so that a cancelled handler still unsubscribes.
            bus.unsubscribe(sub)
            for task in tasks:
                task.cancel()
                task.add_done_callback(_consume)
        for task in done:
            error = task.exception()
            if error is not None and not isinstance(error, WebSocketDisconnect | RuntimeError):
                raise error
        with contextlib.suppress(RuntimeError):
            await ws.close()

"""Real WebSocket connector built on the ``websockets`` library (not used in tests)."""

from __future__ import annotations

import websockets
from websockets.asyncio.client import ClientConnection

from whyitmoved.ingest.stream import ConnectionClosed, WebSocketConnection


class _Connection:
    def __init__(self, ws: ClientConnection) -> None:
        self._ws = ws

    async def send(self, message: str) -> None:
        try:
            await self._ws.send(message)
        except websockets.ConnectionClosed as exc:
            raise ConnectionClosed(str(exc)) from exc

    async def recv(self) -> str | bytes:
        try:
            return await self._ws.recv()
        except websockets.ConnectionClosed as exc:
            raise ConnectionClosed(str(exc)) from exc

    async def close(self) -> None:
        await self._ws.close()


class WebsocketsConnector:
    async def connect(self, url: str) -> WebSocketConnection:
        return _Connection(await websockets.connect(url))

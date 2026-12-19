"""HTTP fetching of registered feeds, with conditional GET."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

import httpx

from whyitmoved.settings import SourceSettings
from whyitmoved.sources.registry import SourceEntry


class UnregisteredUrlError(ValueError):
    """The URL is not in the source registry, so it must not be fetched."""


@dataclass(frozen=True, slots=True)
class FetchResult:
    status: int
    body: bytes | None
    etag: str | None = None
    last_modified: str | None = None


class FeedFetcher(Protocol):
    async def fetch(
        self, entry: SourceEntry, etag: str | None, last_modified: str | None
    ) -> FetchResult: ...


class HttpxFeedFetcher:
    def __init__(
        self,
        registry: Iterable[SourceEntry],
        settings: SourceSettings | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._settings = settings or SourceSettings()
        self._urls = {e.url for e in registry}
        self._client = client or httpx.AsyncClient(follow_redirects=False)

    async def fetch(
        self, entry: SourceEntry, etag: str | None, last_modified: str | None
    ) -> FetchResult:
        if entry.url not in self._urls:
            raise UnregisteredUrlError(f"{entry.url} is not in the source registry")
        headers = {"User-Agent": self._settings.user_agent}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        response = await self._client.get(
            entry.url, headers=headers, timeout=self._settings.request_timeout_seconds
        )
        return FetchResult(
            status=response.status_code,
            body=None if response.status_code == 304 else response.content,
            etag=response.headers.get("ETag"),
            last_modified=response.headers.get("Last-Modified"),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

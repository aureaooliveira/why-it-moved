"""Poll the registered feeds and store new sources."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from whyitmoved.domain import Source
from whyitmoved.settings import Settings
from whyitmoved.sources.http import FeedFetcher
from whyitmoved.sources.mentions import AssetMatcher
from whyitmoved.sources.registry import SourceEntry
from whyitmoved.sources.rss import parse_feed
from whyitmoved.storage.repositories import SourceRepository

log = logging.getLogger(__name__)

MAX_BACKOFF_MINUTES = 60


@dataclass
class _FeedState:
    last_attempt: datetime | None = None
    failures: int = 0
    etag: str | None = None
    last_modified: str | None = None


class SourceCollector:
    def __init__(
        self,
        registry: list[SourceEntry],
        fetcher: FeedFetcher,
        matcher: AssetMatcher,
        source_repo: SourceRepository,
        settings: Settings,
    ) -> None:
        self._registry = registry
        self._fetcher = fetcher
        self._matcher = matcher
        self._repo = source_repo
        self._settings = settings
        self._state = {e.id: _FeedState() for e in registry}

    def _interval(self, entry: SourceEntry, state: _FeedState) -> timedelta:
        minutes = entry.poll_minutes
        if state.failures:
            minutes = max(minutes, min(minutes * 2**state.failures, MAX_BACKOFF_MINUTES))
        return timedelta(minutes=minutes)

    def _is_due(self, entry: SourceEntry, state: _FeedState, now: datetime) -> bool:
        if state.last_attempt is None:
            return True
        return now >= state.last_attempt + self._interval(entry, state)

    async def poll_due(self, now: datetime) -> list[Source]:
        """Fetch the feeds that are due and return the newly stored sources."""
        new: list[Source] = []
        for entry in self._registry:
            state = self._state[entry.id]
            if not self._is_due(entry, state, now):
                continue
            state.last_attempt = now
            try:
                sources = await self._poll_one(entry, state, now)
            except Exception as exc:
                state.failures += 1
                log.warning("feed %s failed (%d in a row): %s", entry.id, state.failures, exc)
                continue
            state.failures = 0
            if sources:
                new.extend(await self._repo.add_many(sources))
        return new

    async def _poll_one(self, entry: SourceEntry, state: _FeedState, now: datetime) -> list[Source]:
        result = await self._fetcher.fetch(entry, state.etag, state.last_modified)
        if result.status == 304:
            return []
        if result.status != 200 or result.body is None:
            raise RuntimeError(f"HTTP status {result.status}")
        sources = parse_feed(entry, result.body, now, self._matcher)
        state.etag = result.etag
        state.last_modified = result.last_modified
        return sources

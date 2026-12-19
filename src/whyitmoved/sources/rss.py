"""Parse RSS and Atom feeds into sources, with conservative publish times."""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser

from whyitmoved.domain import PublishTime, Source, SourceKind, TimePrecision
from whyitmoved.sources.mentions import AssetMatcher
from whyitmoved.sources.registry import SourceEntry

log = logging.getLogger(__name__)

FUTURE_TOLERANCE = timedelta(minutes=10)
_TAG_RE = re.compile(r"<[^>]*>")
_SPACE_RE = re.compile(r"\s+")
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_HAS_TIME_RE = re.compile(r"\d{1,2}:\d{2}")

_MISSING = PublishTime(None, TimePrecision.MISSING)
_DAY = PublishTime(None, TimePrecision.DAY)
_AMBIGUOUS = PublishTime(None, TimePrecision.AMBIGUOUS)


class FeedParseError(ValueError):
    """The feed body is not usable (for example malformed XML)."""


def plain_text(value: str | None) -> str:
    return _SPACE_RE.sub(" ", unescape(_TAG_RE.sub(" ", value or ""))).strip()


def canonical_url(url: str) -> str:
    """Drop ``utm_*`` query parameters and the fragment."""
    parts = urlsplit(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_")
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


def source_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:32]


def _parse_raw(raw: str) -> datetime | PublishTime | None:
    """A datetime (naive or aware), a PublishTime for date-only, or None if unparseable."""
    if _ISO_DATE_RE.match(raw):
        try:
            datetime.fromisoformat(raw)
        except ValueError:
            return None
        return _DAY
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        pass
    if not _HAS_TIME_RE.search(raw):
        try:
            datetime.strptime(raw.split(",")[-1].strip(), "%d %b %Y")
        except ValueError:
            return None
        return _DAY
    try:
        return parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None


def parse_publish_time(raw: str | None, fetched_at: datetime) -> PublishTime:
    """Classify a raw date string. Any doubt gives a non-exact precision."""
    if raw is None or not raw.strip():
        return _MISSING
    raw = raw.strip()
    parsed = _parse_raw(raw)
    if parsed is None:
        log.warning("unparseable publish date %r", raw)
        return _MISSING
    if isinstance(parsed, PublishTime):
        return parsed
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return _AMBIGUOUS
    utc = parsed.astimezone(UTC)
    if utc > fetched_at + FUTURE_TOLERANCE:
        return _AMBIGUOUS
    return PublishTime(utc, TimePrecision.EXACT)


def parse_feed(
    entry: SourceEntry, body: bytes | str, fetched_at: datetime, matcher: AssetMatcher
) -> list[Source]:
    parsed = feedparser.parse(body)
    if parsed.bozo and not parsed.entries:
        raise FeedParseError(f"{entry.id}: malformed feed: {parsed.get('bozo_exception')}")
    sources: dict[str, Source] = {}
    for item in parsed.entries:
        link = item.get("link")
        title = plain_text(item.get("title"))
        if not link or not title:
            log.warning("%s: skipping item without link or title", entry.id)
            continue
        url = canonical_url(link)
        sid = source_id(url)
        if sid in sources:
            continue
        summary = plain_text(item.get("summary")) or None
        raw_date = item.get("published") or item.get("updated")
        mentions = matcher.match(title, summary)
        sources[sid] = Source(
            id=sid,
            kind=SourceKind(entry.kind),
            feed_id=entry.id,
            title=title,
            summary=summary,
            url=url,
            publish_time=parse_publish_time(raw_date, fetched_at),
            fetched_time=fetched_at,
            mentioned_assets=mentions.assets,
            market_wide=mentions.market_wide,
        )
    return list(sources.values())

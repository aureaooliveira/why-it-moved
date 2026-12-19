"""Registry of the news and announcement sources the collector may fetch.

The registry is transcribed from ``docs/sources.md`` and validated on load.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_REGISTRY_FILE = Path(__file__).with_name("registry.toml")
KINDS = frozenset({"news", "official"})
FORMATS = frozenset({"rss"})


class RegistryError(ValueError):
    """The registry file has invalid content."""


@dataclass(frozen=True)
class SourceEntry:
    id: str
    name: str
    kind: str
    format: str
    url: str
    terms_url: str
    poll_minutes: int
    notes: str = ""


def _text(raw: dict[str, object], key: str, where: str, *, required: bool = True) -> str:
    value = raw.get(key, None if required else "")
    if not isinstance(value, str) or (required and not value.strip()):
        raise RegistryError(f"{where}: '{key}' must be a non-empty string")
    return value


def _https(url: str, key: str, where: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise RegistryError(f"{where}: '{key}' must be an https URL, got {url!r}")


def load_registry(path: Path | str = DEFAULT_REGISTRY_FILE) -> list[SourceEntry]:
    """Load and validate the source registry."""
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise RegistryError(f"invalid TOML: {exc}") from exc
    raw_entries = data.get("source", [])
    if not isinstance(raw_entries, list):
        raise RegistryError("'source' must be an array of tables")

    entries: list[SourceEntry] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_entries):
        where = f"source #{index + 1}"
        entry_id = _text(raw, "id", where)
        where = f"source {entry_id!r}"
        if entry_id in seen:
            raise RegistryError(f"{where}: duplicate id")
        seen.add(entry_id)
        kind = _text(raw, "kind", where)
        if kind not in KINDS:
            raise RegistryError(f"{where}: unknown kind {kind!r}")
        fmt = _text(raw, "format", where)
        if fmt not in FORMATS:
            raise RegistryError(f"{where}: unknown format {fmt!r}")
        url = _text(raw, "url", where)
        _https(url, "url", where)
        terms_url = _text(raw, "terms_url", where)
        _https(terms_url, "terms_url", where)
        poll = raw.get("poll_minutes")
        if isinstance(poll, bool) or not isinstance(poll, int) or poll < 1:
            raise RegistryError(f"{where}: 'poll_minutes' must be an integer >= 1")
        entries.append(
            SourceEntry(
                id=entry_id,
                name=_text(raw, "name", where),
                kind=kind,
                format=fmt,
                url=url,
                terms_url=terms_url,
                poll_minutes=poll,
                notes=_text(raw, "notes", where, required=False),
            )
        )
    return entries

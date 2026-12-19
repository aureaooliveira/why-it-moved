"""Deterministic asset-mention tagging for news and announcements."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from whyitmoved.domain import Pair
from whyitmoved.settings import MarketSettings

DEFAULT_ASSETS_FILE = Path(__file__).with_name("assets.toml")


@dataclass(frozen=True, slots=True)
class MentionResult:
    assets: frozenset[str]
    market_wide: bool


def _compile(insensitive: Iterable[str], sensitive: Iterable[str]) -> list[re.Pattern[str]]:
    """One whole-word pattern per term.

    Case-insensitive terms also match a trailing plural "s".
    """
    patterns = [
        re.compile(rf"(?<!\w){re.escape(term)}s?(?!\w)", re.IGNORECASE) for term in insensitive
    ]
    patterns += [re.compile(rf"(?<!\w){re.escape(term)}(?!\w)") for term in sensitive]
    return patterns


class AssetMatcher:
    def __init__(
        self,
        assets: dict[str, list[re.Pattern[str]]],
        market_wide: list[re.Pattern[str]],
        pairs: Iterable[Pair] | None = None,
    ) -> None:
        allowed = {p.base for p in (MarketSettings().pairs if pairs is None else pairs)}
        self._assets = {a: p for a, p in assets.items() if a in allowed}
        self._market_wide = market_wide

    @classmethod
    def from_file(
        cls, path: str | Path = DEFAULT_ASSETS_FILE, pairs: Iterable[Pair] | None = None
    ) -> AssetMatcher:
        """Load synonyms from a TOML file.

        Only assets of ``pairs`` are tagged (default: ``MarketSettings.pairs``).
        """
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
        assets = {
            name: _compile(e.get("case_insensitive", []), e.get("case_sensitive", []))
            for name, e in data.get("assets", {}).items()
        }
        mw = data.get("market_wide", {})
        market = _compile(mw.get("case_insensitive", []), mw.get("case_sensitive", []))
        return cls(assets, market, pairs)

    def match(self, title: str, summary: str | None = None) -> MentionResult:
        text = f"{title}\n{summary or ''}"
        found = frozenset(
            a for a, pats in self._assets.items() if any(p.search(text) for p in pats)
        )
        if found:
            return MentionResult(found, False)
        return MentionResult(frozenset(), any(p.search(text) for p in self._market_wide))

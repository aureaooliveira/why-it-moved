"""Typed settings with defaults, environment overrides and validation."""

from __future__ import annotations

import math
import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, fields, replace
from typing import Any

from whyitmoved import __version__
from whyitmoved.domain import Pair

ENV_PREFIX = "WHYITMOVED_"
DATABASE_URL_VAR = "DATABASE_URL"


class SettingsError(ValueError):
    """Raised when a setting is invalid; the message names the variable."""


@dataclass(frozen=True, slots=True)
class MarketSettings:
    exchange: str = "coinbase"
    pairs: tuple[Pair, ...] = (
        Pair("BTC", "USD"),
        Pair("ETH", "USD"),
        Pair("SOL", "USD"),
        Pair("XRP", "USD"),
        Pair("DOGE", "USD"),
    )


@dataclass(frozen=True, slots=True)
class DetectorSettings:
    windows_minutes: tuple[int, ...] = (1, 5, 15)
    baseline_minutes: int = 1440
    min_history_minutes: int = 360
    price_score_threshold: float = 4.0
    volume_score_threshold: float = 5.0
    mad_scale: float = 1.4826
    close_after_quiet_minutes: int = 5


@dataclass(frozen=True, slots=True)
class AggregatorSettings:
    close_grace_seconds: int = 2
    live_update_seconds: float = 1.0  # seconds between candle updates; 0 turns it off


@dataclass(frozen=True, slots=True)
class AttributionSettings:
    lookback_minutes: int = 120
    later_coverage_minutes: int = 1440


@dataclass(frozen=True, slots=True)
class RetentionSettings:
    raw_trades_days: int = 7


@dataclass(frozen=True, slots=True)
class HistorySettings:
    backfill_days: int = 7  # days of history loaded at startup; 0 turns it off


@dataclass(frozen=True, slots=True)
class SourceSettings:
    default_poll_minutes: int = 5
    user_agent: str = (
        "why-it-moved/" + __version__ + " (+https://github.com/aureaooliveira/why-it-moved)"
    )
    request_timeout_seconds: int = 10


@dataclass(frozen=True, slots=True)
class DatabaseSettings:
    url: str | None = None


@dataclass(frozen=True, slots=True)
class ApiSettings:
    cors_origins: tuple[str, ...] = ("http://localhost:5173",)
    live_ping_seconds: float = 30.0
    static_dir: str = "frontend/dist"


@dataclass(frozen=True, slots=True)
class Settings:
    market: MarketSettings = field(default_factory=MarketSettings)
    detector: DetectorSettings = field(default_factory=DetectorSettings)
    aggregator: AggregatorSettings = field(default_factory=AggregatorSettings)
    attribution: AttributionSettings = field(default_factory=AttributionSettings)
    retention: RetentionSettings = field(default_factory=RetentionSettings)
    history: HistorySettings = field(default_factory=HistorySettings)
    source: SourceSettings = field(default_factory=SourceSettings)
    database: DatabaseSettings = field(default_factory=DatabaseSettings)
    api: ApiSettings = field(default_factory=ApiSettings)


def variable_name(group: str, name: str) -> str:
    """Environment variable that overrides ``Settings.<group>.<name>``."""
    if group == "database" and name == "url":
        return DATABASE_URL_VAR
    return ENV_PREFIX + group.upper() + "_" + name.upper()


def variable_names() -> list[str]:
    """Every supported environment variable, in declaration order."""
    defaults = Settings()
    return [
        variable_name(g.name, f.name)
        for g in fields(Settings)
        for f in fields(getattr(defaults, g.name))
    ]


def _parse_int(var: str, raw: str) -> int:
    try:
        return int(raw.strip())
    except ValueError:
        raise SettingsError(f"{var}: expected an integer, got {raw!r}") from None


def _parse_float(var: str, raw: str) -> float:
    try:
        return float(raw.strip())
    except ValueError:
        raise SettingsError(f"{var}: expected a number, got {raw!r}") from None


def _split(var: str, raw: str) -> list[str]:
    parts = raw.split(",")
    if any(not p.strip() for p in parts):
        raise SettingsError(f"{var}: expected a non-empty comma-separated list, got {raw!r}")
    return parts


def _parse_ints(var: str, raw: str) -> tuple[int, ...]:
    return tuple(_parse_int(var, p) for p in _split(var, raw))


def _parse_pairs(var: str, raw: str) -> tuple[Pair, ...]:
    try:
        return tuple(Pair.parse(p.strip()) for p in _split(var, raw))
    except ValueError as exc:
        raise SettingsError(f"{var}: {exc}") from None


def _parse_str(var: str, raw: str) -> str:
    if not raw.strip():
        raise SettingsError(f"{var}: must not be empty")
    return raw.strip()


def _parse_strs(var: str, raw: str) -> tuple[str, ...]:
    return tuple(p.strip() for p in _split(var, raw))


_PARSERS: dict[tuple[str, str], Callable[[str, str], Any]] = {
    ("market", "pairs"): _parse_pairs,
    ("api", "cors_origins"): _parse_strs,
    ("api", "live_ping_seconds"): _parse_float,
    ("aggregator", "live_update_seconds"): _parse_float,
    ("detector", "windows_minutes"): _parse_ints,
    ("detector", "price_score_threshold"): _parse_float,
    ("detector", "volume_score_threshold"): _parse_float,
    ("detector", "mad_scale"): _parse_float,
}


def _parser_for(group: str, name: str, default: object) -> Callable[[str, str], Any]:
    if (group, name) in _PARSERS:
        return _PARSERS[(group, name)]
    return _parse_int if isinstance(default, int) else _parse_str


def _fail(group: str, name: str, message: str) -> None:
    raise SettingsError(f"{variable_name(group, name)}: {message}")


def _validate(s: Settings) -> None:
    d = s.detector
    for name in (
        "price_score_threshold",
        "volume_score_threshold",
        "mad_scale",
        "baseline_minutes",
        "min_history_minutes",
        "close_after_quiet_minutes",
    ):
        if getattr(d, name) <= 0:
            _fail("detector", name, "must be greater than 0")
    w = d.windows_minutes
    if any(x <= 0 for x in w):
        _fail("detector", "windows_minutes", "windows must be positive")
    if len(set(w)) != len(w):
        _fail("detector", "windows_minutes", "windows must be unique")
    if list(w) != sorted(w):
        _fail("detector", "windows_minutes", "windows must be sorted ascending")
    if d.baseline_minutes <= max(w):
        _fail("detector", "baseline_minutes", "must be greater than the largest window")
    if d.min_history_minutes > d.baseline_minutes:
        _fail("detector", "min_history_minutes", "must not exceed baseline_minutes")
    for group, name in (
        ("attribution", "lookback_minutes"),
        ("attribution", "later_coverage_minutes"),
        ("aggregator", "close_grace_seconds"),
        ("retention", "raw_trades_days"),
        ("history", "backfill_days"),
        ("source", "default_poll_minutes"),
        ("source", "request_timeout_seconds"),
    ):
        if getattr(getattr(s, group), name) < 0:
            _fail(group, name, "must be >= 0")
    live = s.aggregator.live_update_seconds
    if not math.isfinite(live) or live < 0:
        _fail("aggregator", "live_update_seconds", "must be a number >= 0")
    if not s.market.pairs:
        _fail("market", "pairs", "must not be empty")


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Build settings from defaults plus environment overrides.

    Reads ``os.environ`` when ``env`` is None. Raises ``SettingsError`` naming
    the variable for invalid values and for unknown ``WHYITMOVED_`` variables.
    """
    source = dict(os.environ if env is None else env)
    known = set(variable_names())
    for key in sorted(source):
        if key.startswith(ENV_PREFIX) and key not in known:
            raise SettingsError(f"{key}: unknown setting")

    defaults = Settings()
    groups: dict[str, object] = {}
    for g in fields(Settings):
        default_group = getattr(defaults, g.name)
        values: dict[str, object] = {}
        for f in fields(default_group):
            var = variable_name(g.name, f.name)
            if var not in source:
                continue
            raw = source[var]
            if g.name == "database":
                values[f.name] = raw.strip() or None
            else:
                parser = _parser_for(g.name, f.name, getattr(default_group, f.name))
                values[f.name] = parser(var, raw)
        groups[g.name] = replace(default_group, **values)
    settings = Settings(**groups)  # type: ignore[arg-type]
    _validate(settings)
    return settings

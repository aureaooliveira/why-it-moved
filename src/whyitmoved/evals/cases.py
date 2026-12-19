"""Eval case format: loading and validation.

One JSON file per case. Every error names the file and the field.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from whyitmoved.domain import Candle, Pair, Source


class CaseError(ValueError):
    """An invalid case file; the message names the file and the field."""


@dataclass(frozen=True, slots=True)
class EvalCase:
    id: str
    description: str
    provenance: str
    pair: Pair
    candles: tuple[Candle, ...]
    sources: tuple[Source, ...]
    window_start: datetime
    window_end: datetime
    cause_source_ids: tuple[str, ...]


def _fail(path: Path, field: str, message: str) -> CaseError:
    return CaseError(f"{path}: {field}: {message}")


def _get(path: Path, data: Any, key: str, field: str, kind: type) -> Any:
    if not isinstance(data, dict) or key not in data:
        raise _fail(path, field, "missing field")
    value = data[key]
    if not isinstance(value, kind):
        raise _fail(path, field, f"expected {kind.__name__}")
    return value


def _text(path: Path, data: Any, key: str, field: str) -> str:
    value: str = _get(path, data, key, field, str)
    if not value.strip():
        raise _fail(path, field, "must not be empty")
    return value


def _parse_time(path: Path, raw: str, field: str) -> datetime:
    from whyitmoved.domain import _dt_from_str, _require_utc

    try:
        moment = _dt_from_str(raw)
        _require_utc(moment, field)
    except ValueError as exc:
        raise _fail(path, field, str(exc)) from None
    return moment


def parse_case(data: Any, path: Path) -> EvalCase:
    """Validate a decoded case; ``path`` only names the file in errors."""
    case_id = _text(path, data, "id", "id")
    description = _text(path, data, "description", "description")
    provenance = _text(path, data, "provenance", "provenance")
    try:
        pair = Pair.parse(_get(path, data, "pair", "pair", str))
    except ValueError as exc:
        raise _fail(path, "pair", str(exc)) from None

    candles: list[Candle] = []
    for i, item in enumerate(_get(path, data, "candles", "candles", list)):
        try:
            candle = Candle.from_dict(item)
        except (KeyError, TypeError, ValueError) as exc:
            raise _fail(path, f"candles[{i}]", f"invalid candle ({exc!r})") from None
        if candle.pair != pair:
            raise _fail(path, f"candles[{i}].pair", f"expected {pair}, got {candle.pair}")
        if candles and candle.minute_start <= candles[-1].minute_start:
            raise _fail(path, f"candles[{i}].minute_start", "candles must be in time order")
        candles.append(candle)
    if not candles:
        raise _fail(path, "candles", "must not be empty")

    sources: list[Source] = []
    for i, item in enumerate(_get(path, data, "sources", "sources", list)):
        try:
            source = Source.from_dict(item)
        except (KeyError, TypeError, ValueError) as exc:
            raise _fail(path, f"sources[{i}]", f"invalid source ({exc!r})") from None
        if any(source.id == other.id for other in sources):
            raise _fail(path, f"sources[{i}].id", f"duplicate source id {source.id!r}")
        sources.append(source)

    expected = _get(path, data, "expected", "expected", dict)
    window = _get(path, expected, "move_window", "expected.move_window", dict)
    start = _parse_time(
        path,
        _get(path, window, "start", "expected.move_window.start", str),
        "expected.move_window.start",
    )
    end = _parse_time(
        path,
        _get(path, window, "end", "expected.move_window.end", str),
        "expected.move_window.end",
    )
    if end <= start:
        raise _fail(path, "expected.move_window", "end must be after start")

    ids = _get(path, expected, "cause_source_ids", "expected.cause_source_ids", list)
    if not ids:
        raise _fail(path, "expected.cause_source_ids", "must not be empty")
    by_id = {s.id: s for s in sources}
    for i, source_id in enumerate(ids):
        field = f"expected.cause_source_ids[{i}]"
        if not isinstance(source_id, str) or source_id not in by_id:
            raise _fail(path, field, f"unknown source id {source_id!r}")
        if by_id[source_id].market_wide:
            raise _fail(
                path, field, f"{source_id!r} is market-wide; expected causes must be asset-specific"
            )
        if pair.base not in by_id[source_id].mentioned_assets:
            raise _fail(path, field, f"{source_id!r} does not mention {pair.base}")
    if len(set(ids)) != len(ids):
        raise _fail(path, "expected.cause_source_ids", "duplicate ids")

    return EvalCase(
        case_id, description, provenance, pair, tuple(candles), tuple(sources), start, end,
        tuple(ids),
    )  # fmt: skip


def load_case(path: Path) -> EvalCase:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CaseError(f"{path}: file: cannot read case ({exc})") from None
    return parse_case(data, path)


def load_cases(directory: Path) -> list[EvalCase]:
    """Load every ``*.json`` case in ``directory``, sorted by file name."""
    if not directory.is_dir():
        raise CaseError(f"{directory}: not a directory")
    cases = [load_case(p) for p in sorted(directory.glob("*.json"))]
    ids = [c.id for c in cases]
    for case_id in ids:
        if ids.count(case_id) > 1:
            raise CaseError(f"{directory}: id: duplicate case id {case_id!r}")
    if not cases:
        raise CaseError(f"{directory}: no case files (*.json) found")
    return cases

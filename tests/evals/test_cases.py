import copy
import json
from pathlib import Path
from typing import Any

import pytest

from whyitmoved.evals.cases import CaseError, load_case, load_cases

ROOT = Path(__file__).parent.parent.parent
SEED_DIR = ROOT / "evals" / "cases"


def _candle(minute: int) -> dict[str, Any]:
    return {
        "pair": "BTC-USD",
        "minute_start": f"2026-01-01T00:{minute:02d}:00Z",
        "open": "100",
        "high": "101",
        "low": "99",
        "close": "100",
        "volume": "1",
        "trade_count": 1,
    }


def _source(source_id: str, *, market_wide: bool = False, assets: list[str] | None = None):
    return {
        "id": source_id,
        "kind": "news",
        "feed_id": "synthetic-news",
        "title": "t",
        "summary": None,
        "url": "https://example.com/" + source_id,
        "publish_time": {"timestamp": "2026-01-01T00:00:00Z", "precision": "exact"},
        "fetched_time": "2026-01-01T01:00:00Z",
        "mentioned_assets": ["BTC"] if assets is None else assets,
        "market_wide": market_wide,
    }


VALID: dict[str, Any] = {
    "id": "case-1",
    "description": "d",
    "provenance": "p",
    "pair": "BTC-USD",
    "candles": [_candle(0), _candle(1)],
    "sources": [_source("s1"), _source("wide", market_wide=True, assets=[])],
    "expected": {
        "move_window": {"start": "2026-01-01T00:00:00Z", "end": "2026-01-01T00:05:00Z"},
        "cause_source_ids": ["s1"],
    },
}


def _write(tmp_path: Path, data: dict[str, Any]) -> Path:
    path = tmp_path / "case_synthetic.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_valid_case_loads(tmp_path: Path) -> None:
    case = load_case(_write(tmp_path, VALID))
    assert case.id == "case-1"
    assert len(case.candles) == 2
    assert case.cause_source_ids == ("s1",)


def test_seed_cases_load() -> None:
    cases = load_cases(SEED_DIR)
    assert 4 <= len(cases) <= 6
    assert all(p.name.endswith("_synthetic.json") for p in SEED_DIR.glob("*.json"))
    assert all(len(c.candles) >= 360 for c in cases)


def _without(*keys: str) -> dict[str, Any]:
    data = copy.deepcopy(VALID)
    target = data
    for key in keys[:-1]:
        target = target[key]
    del target[keys[-1]]
    return data


def _with_expected_ids(ids: list[str]) -> dict[str, Any]:
    data = copy.deepcopy(VALID)
    data["expected"]["cause_source_ids"] = ids
    return data


@pytest.mark.parametrize(
    ("data", "field"),
    [
        (_without("id"), "id"),
        (_without("description"), "description"),
        (_without("provenance"), "provenance"),
        (_without("pair"), "pair"),
        (_without("candles"), "candles"),
        (_without("sources"), "sources"),
        (_without("expected"), "expected"),
        (_without("expected", "move_window"), "expected.move_window"),
        (_without("expected", "move_window", "end"), "expected.move_window.end"),
        (_without("expected", "cause_source_ids"), "expected.cause_source_ids"),
        (_with_expected_ids(["wide"]), "expected.cause_source_ids[0]"),
        (_with_expected_ids(["nope"]), "expected.cause_source_ids[0]"),
        (_with_expected_ids([]), "expected.cause_source_ids"),
    ],
)
def test_invalid_case_names_file_and_field(
    tmp_path: Path, data: dict[str, Any], field: str
) -> None:
    path = _write(tmp_path, data)
    with pytest.raises(CaseError) as exc:
        load_case(path)
    assert str(exc.value).startswith(f"{path}: {field}:")


def test_market_wide_expected_id_message(tmp_path: Path) -> None:
    with pytest.raises(CaseError, match="market-wide"):
        load_case(_write(tmp_path, _with_expected_ids(["wide"])))


def test_bad_candle_names_index(tmp_path: Path) -> None:
    data = copy.deepcopy(VALID)
    del data["candles"][1]["close"]
    with pytest.raises(CaseError, match=r"candles\[1\]"):
        load_case(_write(tmp_path, data))


def test_invalid_json_names_file(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(CaseError, match="bad.json"):
        load_case(path)


def test_load_cases_rejects_duplicate_ids(tmp_path: Path) -> None:
    (tmp_path / "a.json").write_text(json.dumps(VALID), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(VALID), encoding="utf-8")
    with pytest.raises(CaseError, match="duplicate case id"):
        load_cases(tmp_path)

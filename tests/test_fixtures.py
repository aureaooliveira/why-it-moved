from collections.abc import Callable
from pathlib import Path
from typing import Any

from whyitmoved.domain import Candle, Move, Source, TimePrecision, Trade

DOMAIN_DIR = Path(__file__).parent / "fixtures" / "domain"
EXPECTED = {
    "trades_btc_usd_synthetic.json",
    "candles_btc_usd_synthetic.json",
    "move_btc_usd_synthetic.json",
    "sources_synthetic.json",
}


def test_fixture_files_exist_and_are_synthetic() -> None:
    names = {p.name for p in DOMAIN_DIR.glob("*.json")}
    assert names >= EXPECTED
    assert all("synthetic" in n for n in names)


def test_fixtures_load_into_models(load_fixture: Callable[[str], Any]) -> None:
    trades = [Trade.from_dict(d) for d in load_fixture("domain/trades_btc_usd_synthetic.json")]
    candles = [Candle.from_dict(d) for d in load_fixture("domain/candles_btc_usd_synthetic.json")]
    sources = [Source.from_dict(d) for d in load_fixture("domain/sources_synthetic.json")]
    assert trades and sources
    assert any(c.volume == 0 and c.trade_count == 0 for c in candles)
    Move.from_dict(load_fixture("domain/move_btc_usd_synthetic.json"))


def test_sources_cover_required_cases(load_fixture: Callable[[str], Any]) -> None:
    move = Move.from_dict(load_fixture("domain/move_btc_usd_synthetic.json"))
    sources = [Source.from_dict(d) for d in load_fixture("domain/sources_synthetic.json")]
    exact = [s.publish_time.timestamp for s in sources if s.publish_time.is_known]
    assert any(t < move.start for t in exact)
    assert any(move.start <= t <= move.end for t in exact)
    assert any(t > move.end for t in exact)
    precisions = {s.publish_time.precision for s in sources}
    assert {TimePrecision.DAY, TimePrecision.MISSING} <= precisions
    assert any(s.market_wide for s in sources)

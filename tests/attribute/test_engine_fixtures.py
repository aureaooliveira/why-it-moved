from collections.abc import Callable
from typing import Any

from whyitmoved.attribute.engine import attribute
from whyitmoved.domain import Move, Source, Timing
from whyitmoved.settings import AttributionSettings


def test_synthetic_fixture_groups(load_fixture: Callable[[str], Any]) -> None:
    move = Move.from_dict(load_fixture("domain/move_btc_usd_synthetic.json"))
    sources = [Source.from_dict(d) for d in load_fixture("domain/sources_synthetic.json")]
    result = attribute(move, sources, AttributionSettings())

    assert [(e.source_id, e.timing) for e in result.possible_causes] == [
        ("src-during", Timing.DURING),
        ("src-before", Timing.BEFORE),
    ]
    assert [e.source_id for e in result.later_coverage] == ["src-after"]
    assert [e.source_id for e in result.unknown_time] == ["src-day", "src-missing"]
    assert [(e.source_id, e.timing) for e in result.market_context] == [
        ("src-market", Timing.BEFORE)
    ]

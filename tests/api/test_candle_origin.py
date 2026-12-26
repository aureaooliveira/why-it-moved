from datetime import UTC, datetime
from decimal import Decimal

import pytest

from whyitmoved.api.schemas import CandleOut, LiveCandleOut
from whyitmoved.domain import Candle, CandleOrigin, Pair

START = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def make(origin: CandleOrigin, trade_count: int) -> Candle:
    p = Decimal("100")
    return Candle(Pair("BTC", "USD"), START, p, p, p, p, Decimal("1"), trade_count, origin)


@pytest.mark.parametrize("origin", [o for o in CandleOrigin if o is not CandleOrigin.EXCHANGE])
def test_trade_count_is_kept_unless_the_candle_comes_from_the_exchange(
    origin: CandleOrigin,
) -> None:
    assert CandleOut.build(make(origin, 3)).trade_count == 3
    assert LiveCandleOut.build_live(make(origin, 3)).trade_count == 3


def test_trade_count_is_null_for_exchange_candles() -> None:
    candle = make(CandleOrigin.EXCHANGE, 0)
    assert CandleOut.build(candle).trade_count is None
    assert LiveCandleOut.build_live(candle).model_dump()["trade_count"] is None

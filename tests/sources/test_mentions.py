import json
from pathlib import Path
from typing import Any

import pytest

from whyitmoved.domain import Pair
from whyitmoved.sources.mentions import DEFAULT_ASSETS_FILE, AssetMatcher, MentionResult

FIXTURE = Path(__file__).parents[1] / "fixtures" / "sources" / "headlines_synthetic.json"
CASES: list[dict[str, Any]] = json.loads(FIXTURE.read_text())


@pytest.fixture(scope="module")
def matcher() -> AssetMatcher:
    return AssetMatcher.from_file(DEFAULT_ASSETS_FILE)


def test_fixture_has_enough_cases() -> None:
    assert len(CASES) >= 30


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["title"])
def test_headlines(matcher: AssetMatcher, case: dict[str, Any]) -> None:
    result = matcher.match(case["title"], case["summary"])
    assert result == MentionResult(frozenset(case["expected_assets"]), case["expected_market_wide"])


def test_only_configured_pairs_are_returned() -> None:
    m = AssetMatcher.from_file(DEFAULT_ASSETS_FILE, pairs=[Pair("BTC", "USD")])
    assert m.match("Bitcoin and Ethereum rise", "").assets == frozenset({"BTC"})
    assert m.match("Ethereum rises", "") == MentionResult(frozenset(), False)


def test_default_pairs_cover_all_five(matcher: AssetMatcher) -> None:
    result = matcher.match("bitcoin ethereum solana xrp dogecoin", "")
    assert result.assets == {"BTC", "ETH", "SOL", "XRP", "DOGE"}


def test_summary_may_be_none(matcher: AssetMatcher) -> None:
    assert matcher.match("Bitcoin up", None).assets == frozenset({"BTC"})

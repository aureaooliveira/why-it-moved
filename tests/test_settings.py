from pathlib import Path

import pytest

from whyitmoved.domain import Pair
from whyitmoved.settings import (
    Settings,
    SettingsError,
    load_settings,
    variable_names,
)


def test_defaults() -> None:
    s = load_settings({})
    assert s == Settings()
    assert s.market.exchange == "coinbase"
    assert [str(p) for p in s.market.pairs] == [
        "BTC-USD",
        "ETH-USD",
        "SOL-USD",
        "XRP-USD",
        "DOGE-USD",
    ]
    assert s.detector.windows_minutes == (1, 5, 15)
    assert s.detector.baseline_minutes == 1440
    assert s.detector.min_history_minutes == 360
    assert s.detector.price_score_threshold == 4.0
    assert s.detector.volume_score_threshold == 5.0
    assert s.detector.mad_scale == 1.4826
    assert s.detector.close_after_quiet_minutes == 5
    assert s.aggregator.close_grace_seconds == 2
    assert s.attribution.lookback_minutes == 120
    assert s.attribution.later_coverage_minutes == 1440
    assert s.retention.raw_trades_days == 7
    assert s.history.backfill_days == 7
    assert s.source.default_poll_minutes == 5
    assert s.source.request_timeout_seconds == 10
    assert s.source.user_agent.startswith("why-it-moved/")
    assert s.database.url is None


def test_load_reads_os_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WHYITMOVED_RETENTION_RAW_TRADES_DAYS", "3")
    assert load_settings().retention.raw_trades_days == 3


@pytest.mark.parametrize(
    ("var", "value", "group", "field", "expected"),
    [
        ("WHYITMOVED_MARKET_EXCHANGE", "kraken", "market", "exchange", "kraken"),
        (
            "WHYITMOVED_MARKET_PAIRS",
            "BTC-USD, ETH-EUR",
            "market",
            "pairs",
            (Pair("BTC", "USD"), Pair("ETH", "EUR")),
        ),
        ("WHYITMOVED_DETECTOR_WINDOWS_MINUTES", "2,10", "detector", "windows_minutes", (2, 10)),
        (
            "WHYITMOVED_DETECTOR_PRICE_SCORE_THRESHOLD",
            "3.5",
            "detector",
            "price_score_threshold",
            3.5,
        ),
        ("WHYITMOVED_DETECTOR_BASELINE_MINUTES", "2000", "detector", "baseline_minutes", 2000),
        ("WHYITMOVED_AGGREGATOR_CLOSE_GRACE_SECONDS", "5", "aggregator", "close_grace_seconds", 5),
        ("WHYITMOVED_ATTRIBUTION_LOOKBACK_MINUTES", "30", "attribution", "lookback_minutes", 30),
        ("WHYITMOVED_RETENTION_RAW_TRADES_DAYS", "14", "retention", "raw_trades_days", 14),
        ("WHYITMOVED_HISTORY_BACKFILL_DAYS", "3", "history", "backfill_days", 3),
        ("WHYITMOVED_HISTORY_BACKFILL_DAYS", "0", "history", "backfill_days", 0),
        ("WHYITMOVED_SOURCE_USER_AGENT", "test-agent", "source", "user_agent", "test-agent"),
        ("DATABASE_URL", "postgresql://u:p@h/db", "database", "url", "postgresql://u:p@h/db"),
    ],
)
def test_overrides(var: str, value: str, group: str, field: str, expected: object) -> None:
    s = load_settings({var: value})
    assert getattr(getattr(s, group), field) == expected


@pytest.mark.parametrize(
    ("var", "value"),
    [
        ("WHYITMOVED_DETECTOR_PRICE_SCORE_THRESHOLD", "0"),
        ("WHYITMOVED_DETECTOR_VOLUME_SCORE_THRESHOLD", "-1"),
        ("WHYITMOVED_DETECTOR_MAD_SCALE", "0"),
        ("WHYITMOVED_DETECTOR_PRICE_SCORE_THRESHOLD", "abc"),
        ("WHYITMOVED_DETECTOR_WINDOWS_MINUTES", "0,5"),
        ("WHYITMOVED_DETECTOR_WINDOWS_MINUTES", "1,1,5"),
        ("WHYITMOVED_DETECTOR_WINDOWS_MINUTES", "15,5,1"),
        ("WHYITMOVED_DETECTOR_WINDOWS_MINUTES", "1,,5"),
        ("WHYITMOVED_DETECTOR_BASELINE_MINUTES", "15"),
        ("WHYITMOVED_DETECTOR_MIN_HISTORY_MINUTES", "1441"),
        ("WHYITMOVED_HISTORY_BACKFILL_DAYS", "-1"),
        ("WHYITMOVED_HISTORY_BACKFILL_DAYS", "week"),
        ("WHYITMOVED_ATTRIBUTION_LOOKBACK_MINUTES", "-1"),
        ("WHYITMOVED_ATTRIBUTION_LATER_COVERAGE_MINUTES", "-1"),
        ("WHYITMOVED_MARKET_PAIRS", "BTCUSD"),
        ("WHYITMOVED_MARKET_PAIRS", "BTC-USD,ETH"),
    ],
)
def test_validation_names_variable(var: str, value: str) -> None:
    with pytest.raises(SettingsError, match=var):
        load_settings({var: value})


def test_unknown_variable() -> None:
    with pytest.raises(SettingsError, match="WHYITMOVED_DETECTOR_PRICE_SCORE_THRESHLD"):
        load_settings({"WHYITMOVED_DETECTOR_PRICE_SCORE_THRESHLD": "3"})


def test_unrelated_variables_ignored() -> None:
    assert load_settings({"PATH": "/bin"}) == Settings()


def test_env_example_lists_every_variable() -> None:
    text = (Path(__file__).parent.parent / ".env.example").read_text()
    names = [
        line.split("=", 1)[0]
        for line in text.splitlines()
        if "=" in line and not line.startswith("#")
    ]
    assert sorted(names) == sorted(variable_names())

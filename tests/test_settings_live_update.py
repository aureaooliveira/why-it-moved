import pytest

from whyitmoved.settings import SettingsError, load_settings

VAR = "WHYITMOVED_AGGREGATOR_LIVE_UPDATE_SECONDS"


def test_default_and_overrides() -> None:
    assert load_settings({}).aggregator.live_update_seconds == 1.0
    assert load_settings({VAR: "0.5"}).aggregator.live_update_seconds == 0.5
    assert load_settings({VAR: "0"}).aggregator.live_update_seconds == 0


@pytest.mark.parametrize("bad", ["-1", "nan", "inf", "soon"])
def test_invalid_values_name_the_variable(bad: str) -> None:
    with pytest.raises(SettingsError, match=VAR):
        load_settings({VAR: bad})

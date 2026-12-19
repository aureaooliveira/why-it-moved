import pytest

from whyitmoved.exchanges import CoinbaseAdapter, get_adapter


def test_get_coinbase_adapter() -> None:
    assert isinstance(get_adapter("coinbase"), CoinbaseAdapter)


def test_unknown_exchange() -> None:
    with pytest.raises(KeyError):
        get_adapter("nope")

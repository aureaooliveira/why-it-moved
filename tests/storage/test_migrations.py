import os
from typing import Any

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect

from whyitmoved.settings import DatabaseSettings
from whyitmoved.storage.db import DatabaseNotConfiguredError, to_driver_url
from whyitmoved.storage.db import create_engine as create_async


def _tables() -> set[str]:
    engine = create_engine(to_driver_url(os.environ["DATABASE_URL"]))
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


@pytest.mark.db
def test_upgrade_creates_and_downgrade_removes_tables(alembic_config: Any) -> None:
    config = alembic_config
    try:
        command.downgrade(config, "base")
        assert not {"trades", "candles"} & _tables()
        command.upgrade(config, "head")
        assert {"trades", "candles"} <= _tables()
        command.downgrade(config, "base")
        assert not {"trades", "candles"} & _tables()
    finally:
        command.upgrade(config, "head")


@pytest.mark.db
def test_new_revision_upgrades_and_downgrades_on_top_of_0001(alembic_config: Any) -> None:
    config = alembic_config
    new = {"moves", "sources", "attributions"}
    try:
        command.downgrade(config, "base")
        command.upgrade(config, "0001")
        assert {"trades", "candles"} <= _tables()
        assert not new & _tables()
        command.upgrade(config, "head")
        assert new <= _tables()
        command.downgrade(config, "0001")
        assert not new & _tables()
        assert {"trades", "candles"} <= _tables()
    finally:
        command.upgrade(config, "head")


def test_missing_url_raises_clear_error() -> None:
    with pytest.raises(DatabaseNotConfiguredError, match="DATABASE_URL"):
        create_async(DatabaseSettings(url=None))


def test_url_scheme_is_converted_for_psycopg() -> None:
    assert to_driver_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"

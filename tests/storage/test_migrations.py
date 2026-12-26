import os
from typing import Any

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text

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


@pytest.mark.db
def test_origin_migration_converts_existing_rows_and_reverses(alembic_config: Any) -> None:
    config = alembic_config
    engine = create_engine(to_driver_url(os.environ["DATABASE_URL"]))
    row = (
        "INSERT INTO candles (pair, minute_start, open, high, low, close, volume, trade_count) "
        "VALUES ('BTC-USD', :ts, 1, 1, 1, 1, :volume, :count)"
    )
    try:
        command.downgrade(config, "base")
        command.upgrade(config, "0002")
        with engine.begin() as conn:
            conn.execute(text(row), {"ts": "2026-01-01T12:00:00Z", "volume": 0, "count": 0})
            conn.execute(text(row), {"ts": "2026-01-01T12:01:00Z", "volume": 2, "count": 3})
        command.upgrade(config, "head")
        with engine.connect() as conn:
            origins = (
                conn.execute(text("SELECT origin FROM candles ORDER BY minute_start"))
                .scalars()
                .all()
            )
        assert origins == ["filler", "trades"]
        command.downgrade(config, "0002")
        columns = {c["name"] for c in inspect(engine).get_columns("candles")}
        assert "origin" not in columns
        command.upgrade(config, "head")
    finally:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE candles"))
        engine.dispose()
        command.upgrade(config, "head")


@pytest.mark.db
def test_pending_replays_migration_creates_and_drops_the_table(alembic_config: Any) -> None:
    config = alembic_config
    try:
        command.downgrade(config, "base")
        command.upgrade(config, "0003")
        assert "pending_replays" not in _tables()
        command.upgrade(config, "head")
        assert "pending_replays" in _tables()
        command.downgrade(config, "0003")
        assert "pending_replays" not in _tables()
        assert "candles" in _tables()
    finally:
        command.upgrade(config, "head")


def test_missing_url_raises_clear_error() -> None:
    with pytest.raises(DatabaseNotConfiguredError, match="DATABASE_URL"):
        create_async(DatabaseSettings(url=None))


def test_url_scheme_is_converted_for_psycopg() -> None:
    assert to_driver_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"

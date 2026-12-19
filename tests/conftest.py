import json
import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parent.parent


@pytest.fixture
def load_fixture() -> Callable[[str], Any]:
    """Load a JSON fixture by path relative to ``tests/fixtures/``."""

    def _load(path: str) -> Any:
        return json.loads((FIXTURES / path).read_text(encoding="utf-8"))

    return _load


@pytest.fixture(autouse=True)
def _require_database(request: pytest.FixtureRequest) -> None:
    """Skip ``db`` tests without DATABASE_URL, or fail when running in CI."""
    if request.node.get_closest_marker("db") is None:
        return
    if os.environ.get("DATABASE_URL"):
        return
    if os.environ.get("CI"):
        pytest.fail("DATABASE_URL not set (required in CI)")
    pytest.skip("DATABASE_URL not set")


@pytest.fixture(scope="session")
def alembic_config() -> Any:
    from alembic.config import Config

    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "src/whyitmoved/storage/migrations"))
    return config


@pytest.fixture(scope="session")
def _migrated_schema(alembic_config: Any) -> None:
    from alembic import command

    config = alembic_config
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture
def migrated_database(request: pytest.FixtureRequest, _migrated_schema: None) -> Iterator[str]:
    """A database with the migrated schema and empty tables."""
    from sqlalchemy import create_engine, text

    from whyitmoved.storage.db import to_driver_url

    url = os.environ["DATABASE_URL"]
    engine = create_engine(to_driver_url(url))
    with engine.begin() as conn:
        conn.execute(
            text("TRUNCATE trades, candles, attributions, sources, moves RESTART IDENTITY")
        )
    engine.dispose()
    yield url

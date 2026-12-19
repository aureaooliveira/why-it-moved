import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def load_fixture() -> Callable[[str], Any]:
    """Load a JSON fixture by path relative to ``tests/fixtures/``."""

    def _load(path: str) -> Any:
        return json.loads((FIXTURES / path).read_text(encoding="utf-8"))

    return _load

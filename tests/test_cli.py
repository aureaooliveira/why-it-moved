import pytest

from whyitmoved.cli import build_runner, main
from whyitmoved.runtime.runner import Runner
from whyitmoved.settings import DatabaseSettings, Settings
from whyitmoved.storage.db import DatabaseNotConfiguredError


def test_run_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["run", "--help"])
    assert exc.value.code == 0
    assert "live pipeline" in capsys.readouterr().out


def test_top_level_help_lists_run(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "run" in capsys.readouterr().out


async def test_build_runner_wires_components_without_connecting() -> None:
    settings = Settings(database=DatabaseSettings(url="postgresql://u:p@127.0.0.1:1/none"))
    runner, close = build_runner(settings)
    assert isinstance(runner, Runner)
    await close()


def test_build_runner_needs_a_database_url() -> None:
    with pytest.raises(DatabaseNotConfiguredError):
        build_runner(Settings())


def test_run_without_database_url_exits_with_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert main(["run"]) == 2
    assert "DATABASE_URL" in capsys.readouterr().err

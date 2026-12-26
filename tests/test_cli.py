import asyncio
import json
from pathlib import Path
from typing import cast

import pytest

from whyitmoved.cli import build_runner, main, serve_together
from whyitmoved.runtime.bus import LiveBus
from whyitmoved.runtime.runner import Runner
from whyitmoved.settings import DatabaseSettings, HistorySettings, Settings
from whyitmoved.storage.db import DatabaseNotConfiguredError


def test_run_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["run", "--help"])
    assert exc.value.code == 0
    assert "live pipeline" in capsys.readouterr().out


def test_eval_runs_on_the_seed_set_and_writes_the_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "report.json"
    assert main(["eval", "--output", str(output)]) == 0
    assert "btc_clear_hit" in capsys.readouterr().out
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["method"] == "rules"
    assert report["aggregate"]["cases"] == 5


def test_eval_reports_an_invalid_cases_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["eval", "--cases", str(tmp_path / "missing")]) == 2
    assert "missing" in capsys.readouterr().err


def test_top_level_help_lists_run(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "run" in capsys.readouterr().out


async def test_build_runner_wires_components_without_connecting() -> None:
    settings = Settings(database=DatabaseSettings(url="postgresql://u:p@127.0.0.1:1/none"))
    runner, close = build_runner(settings)
    assert isinstance(runner, Runner)
    await close()


async def test_build_runner_loads_history_unless_it_is_turned_off() -> None:
    url = DatabaseSettings(url="postgresql://u:p@127.0.0.1:1/none")
    on, close_on = build_runner(Settings(database=url))
    off, close_off = build_runner(Settings(database=url, history=HistorySettings(backfill_days=0)))
    assert on._history is not None
    assert off._history is None
    await close_on()
    await close_off()


def test_build_runner_needs_a_database_url() -> None:
    with pytest.raises(DatabaseNotConfiguredError):
        build_runner(Settings())


def test_run_without_database_url_exits_with_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert main(["run"]) == 2
    assert "DATABASE_URL" in capsys.readouterr().err


def test_serve_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["serve", "--help"])
    assert exc.value.code == 0
    assert "one process" in capsys.readouterr().out


def test_serve_without_database_url_exits_with_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert main(["serve"]) == 2
    assert "DATABASE_URL" in capsys.readouterr().err


class FakeRunner:
    def __init__(self, ends_first: bool = False, fail: bool = False) -> None:
        self.stopped = asyncio.Event()
        self.ends_first = ends_first
        self.fail = fail

    def stop(self) -> None:
        self.stopped.set()

    async def run(self) -> None:
        if self.fail:
            raise RuntimeError("runner failed")
        if not self.ends_first:
            await self.stopped.wait()


class FakeServer:
    def __init__(self, ends_first: bool = False) -> None:
        self.should_exit = False
        self.ends_first = ends_first
        self.finished = False

    async def serve(self) -> None:
        while not self.should_exit and not self.ends_first:
            await asyncio.sleep(0.005)
        self.finished = True


async def test_serve_together_stops_the_server_when_the_runner_ends() -> None:
    runner, server = FakeRunner(ends_first=True), FakeServer()
    await serve_together(cast(Runner, runner), server)
    assert server.finished
    assert server.should_exit


async def test_serve_together_stops_the_runner_when_the_server_ends() -> None:
    runner, server = FakeRunner(), FakeServer(ends_first=True)
    await serve_together(cast(Runner, runner), server)
    assert runner.stopped.is_set()


async def test_serve_together_propagates_a_runner_failure() -> None:
    server = FakeServer()
    with pytest.raises(RuntimeError, match="runner failed"):
        await serve_together(cast(Runner, FakeRunner(fail=True)), server)
    assert server.finished


async def test_build_runner_shares_the_given_bus() -> None:
    bus = LiveBus()
    settings = Settings(database=DatabaseSettings(url="postgresql://u:p@127.0.0.1:1/none"))
    runner, close = build_runner(settings, bus)
    assert runner._bus is bus
    await close()

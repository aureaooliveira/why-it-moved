"""Command line entry point: ``whyitmoved <command>``."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path
from typing import Protocol

from fastapi import FastAPI

from whyitmoved.runtime.bus import LiveBus
from whyitmoved.runtime.runner import Runner
from whyitmoved.settings import Settings, SettingsError, load_settings
from whyitmoved.storage.db import DatabaseNotConfiguredError, create_engine


def build_api_app(settings: Settings) -> FastAPI:
    """The API app backed by Postgres repositories (used read-only)."""
    from whyitmoved.api.app import Repositories, create_app
    from whyitmoved.storage.postgres import (
        PostgresAttributionRepository,
        PostgresCandleRepository,
        PostgresMoveRepository,
        PostgresSourceRepository,
    )

    engine = create_engine(settings.database)
    repos = Repositories(
        candles=PostgresCandleRepository(engine),
        moves=PostgresMoveRepository(engine),
        sources=PostgresSourceRepository(engine),
        attributions=PostgresAttributionRepository(engine),
    )
    return create_app(settings, repos)


def _wants_history(settings: Settings) -> bool:
    """Whether to load history at startup: enabled, and the exchange has a history client."""
    return settings.history.backfill_days > 0 and settings.market.exchange == "coinbase"


def build_runner(
    settings: Settings, bus: LiveBus | None = None
) -> tuple[Runner, Callable[[], Awaitable[None]]]:
    """Build the live runner with the real components, without opening any connection.

    Returns the runner and a coroutine function that closes the database and HTTP clients.
    """
    from whyitmoved.aggregate.candles import CandleAggregator
    from whyitmoved.detect.detector import MoveDetector
    from whyitmoved.exchanges import get_adapter
    from whyitmoved.exchanges.coinbase_history import CoinbaseHistory
    from whyitmoved.ingest.stream import TradeStream
    from whyitmoved.ingest.websockets_connector import WebsocketsConnector
    from whyitmoved.runtime.runner import RunnerRepositories, SystemClock
    from whyitmoved.sources.collector import SourceCollector
    from whyitmoved.sources.http import HttpxFeedFetcher
    from whyitmoved.sources.mentions import AssetMatcher
    from whyitmoved.sources.registry import load_registry
    from whyitmoved.storage.postgres import (
        PostgresAttributionRepository,
        PostgresCandleRepository,
        PostgresMoveRepository,
        PostgresReplayMarkerRepository,
        PostgresSourceRepository,
        PostgresTradeRepository,
    )

    try:
        adapter = get_adapter(settings.market.exchange)
    except KeyError:
        raise SettingsError(f"unknown exchange: {settings.market.exchange}") from None
    engine = create_engine(settings.database)
    repos = RunnerRepositories(
        trades=PostgresTradeRepository(engine),
        candles=PostgresCandleRepository(engine),
        moves=PostgresMoveRepository(engine),
        sources=PostgresSourceRepository(engine),
        attributions=PostgresAttributionRepository(engine),
        replays=PostgresReplayMarkerRepository(engine),
    )
    history = CoinbaseHistory(settings=settings.source) if _wants_history(settings) else None
    registry = load_registry()
    fetcher = HttpxFeedFetcher(registry, settings.source)
    stream = TradeStream(adapter, settings.market.pairs, WebsocketsConnector(), sleep=asyncio.sleep)
    runner = Runner(
        settings,
        stream,
        CandleAggregator(settings.market.pairs, settings.aggregator.close_grace_seconds),
        MoveDetector(settings.detector),
        SourceCollector(registry, fetcher, AssetMatcher.from_file(), repos.sources, settings),
        repos,
        bus or LiveBus(),
        SystemClock(),
        history,
    )

    async def close() -> None:
        await fetcher.aclose()
        if history is not None:
            await history.aclose()
        await engine.dispose()

    return runner, close


async def run_live(settings: Settings) -> None:
    runner, close = build_runner(settings)
    try:
        await runner.run(install_signal_handlers=True)
    finally:
        await close()


class ApiServer(Protocol):
    should_exit: bool

    async def serve(self) -> None: ...


async def serve_together(runner: Runner, server: ApiServer) -> None:
    """Run the runner and the API server in this loop; when one ends, stop the other."""
    runner_task = asyncio.create_task(runner.run(), name="runner")
    server_task = asyncio.create_task(server.serve(), name="api")
    try:
        await asyncio.wait({runner_task, server_task}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        runner.stop()
        server.should_exit = True
        results = await asyncio.gather(runner_task, server_task, return_exceptions=True)
    for result in results:
        if isinstance(result, BaseException):
            raise result


async def run_serve(settings: Settings, host: str, port: int) -> None:
    import uvicorn

    from whyitmoved.api.app import Repositories, create_app

    bus = LiveBus()
    runner, close = build_runner(settings, bus)
    repos = runner.repos
    api_repos = Repositories(repos.candles, repos.moves, repos.sources, repos.attributions)
    app = create_app(settings, api_repos, bus=bus)
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port))
    try:
        await serve_together(runner, server)
    finally:
        await close()


def run_eval_command(cases_dir: Path, output: Path | None) -> int:
    from whyitmoved.evals.cases import CaseError, load_cases
    from whyitmoved.evals.report import format_summary, run_eval, write_report

    try:
        settings = load_settings()
        report = run_eval(load_cases(cases_dir), settings.detector, settings.attribution)
    except (SettingsError, CaseError) as exc:
        print(f"whyitmoved: {exc}", file=sys.stderr)
        return 2
    print(format_summary(report))
    if output is not None:
        write_report(report, output)
        print(f"report written to {output}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="whyitmoved")
    sub = parser.add_subparsers(dest="command", required=True)
    api = sub.add_parser("api", help="serve the HTTP API")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    live = "run the live pipeline: ingest, detect, attribute and store"
    sub.add_parser("run", help=live, description=live)
    serve = "run the live pipeline and the HTTP/WebSocket API in one process"
    serve_parser = sub.add_parser("serve", help=serve, description=serve)
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    eval_help = "replay labelled past moves and report attribution accuracy"
    eval_parser = sub.add_parser("eval", help=eval_help, description=eval_help)
    eval_parser.add_argument("--cases", type=Path, default=Path("evals/cases"))
    eval_parser.add_argument("--output", type=Path, default=None, help="write the JSON report here")
    args = parser.parse_args(argv)

    if args.command == "api":
        import uvicorn

        uvicorn.run(build_api_app(load_settings()), host=args.host, port=args.port)
    elif args.command == "run":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
        try:
            asyncio.run(run_live(load_settings()))
        except (SettingsError, DatabaseNotConfiguredError) as exc:
            print(f"whyitmoved: {exc}", file=sys.stderr)
            return 2
    elif args.command == "eval":
        return run_eval_command(args.cases, args.output)
    elif args.command == "serve":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
        try:
            asyncio.run(run_serve(load_settings(), args.host, args.port))
        except (SettingsError, DatabaseNotConfiguredError) as exc:
            print(f"whyitmoved: {exc}", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Command line entry point: ``whyitmoved <command>``."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from collections.abc import Awaitable, Callable, Sequence

from fastapi import FastAPI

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


def build_runner(settings: Settings) -> tuple[Runner, Callable[[], Awaitable[None]]]:
    """Build the live runner with the real components, without opening any connection.

    Returns the runner and a coroutine function that closes the database and HTTP clients.
    """
    from whyitmoved.aggregate.candles import CandleAggregator
    from whyitmoved.detect.detector import MoveDetector
    from whyitmoved.exchanges import get_adapter
    from whyitmoved.ingest.stream import TradeStream
    from whyitmoved.ingest.websockets_connector import WebsocketsConnector
    from whyitmoved.runtime.bus import LiveBus
    from whyitmoved.runtime.runner import RunnerRepositories, SystemClock
    from whyitmoved.sources.collector import SourceCollector
    from whyitmoved.sources.http import HttpxFeedFetcher
    from whyitmoved.sources.mentions import AssetMatcher
    from whyitmoved.sources.registry import load_registry
    from whyitmoved.storage.postgres import (
        PostgresAttributionRepository,
        PostgresCandleRepository,
        PostgresMoveRepository,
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
    )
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
        LiveBus(),
        SystemClock(),
    )

    async def close() -> None:
        await fetcher.aclose()
        await engine.dispose()

    return runner, close


async def run_live(settings: Settings) -> None:
    runner, close = build_runner(settings)
    try:
        await runner.run(install_signal_handlers=True)
    finally:
        await close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="whyitmoved")
    sub = parser.add_subparsers(dest="command", required=True)
    api = sub.add_parser("api", help="serve the HTTP API")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    live = "run the live pipeline: ingest, detect, attribute and store"
    sub.add_parser("run", help=live, description=live)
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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

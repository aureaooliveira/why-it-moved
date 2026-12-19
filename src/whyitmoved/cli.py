"""Command line entry point: ``whyitmoved <command>``."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from fastapi import FastAPI

from whyitmoved.settings import Settings, load_settings


def build_api_app(settings: Settings) -> FastAPI:
    """The API app backed by Postgres repositories (used read-only)."""
    from whyitmoved.api.app import Repositories, create_app
    from whyitmoved.storage.db import create_engine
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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="whyitmoved")
    sub = parser.add_subparsers(dest="command", required=True)
    api = sub.add_parser("api", help="serve the HTTP API")
    api.add_argument("--host", default="127.0.0.1")
    api.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    if args.command == "api":
        import uvicorn

        uvicorn.run(build_api_app(load_settings()), host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

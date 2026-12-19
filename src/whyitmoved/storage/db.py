"""Async SQLAlchemy engine creation."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from whyitmoved.settings import DatabaseSettings


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when no database URL is configured."""


def to_driver_url(url: str) -> str:
    """Convert a plain ``postgresql://`` URL to the ``postgresql+psycopg://`` driver URL."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def create_engine(settings: DatabaseSettings) -> AsyncEngine:
    if not settings.url:
        raise DatabaseNotConfiguredError(
            "DATABASE_URL is not set: configure the database URL to use Postgres storage"
        )
    return create_async_engine(to_driver_url(settings.url))

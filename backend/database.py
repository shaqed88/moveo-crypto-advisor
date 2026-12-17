"""Database engine and sessions.

DATABASE_URL decides the backend:
  - set to postgresql://...  -> PostgreSQL / Supabase (production)
  - not set                  -> local SQLite file backend/crypto_advisor.db (zero setup)

The same SQLAlchemy models work on both, so moving from local SQLite to a
managed Postgres is a one-line .env change.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DEFAULT_SQLITE_URL = f"sqlite:///{(Path(__file__).resolve().parent / 'crypto_advisor.db').as_posix()}"


def _normalize(url: str) -> str:
    # Supabase/Heroku hand out "postgres://"; SQLAlchemy wants "postgresql+<driver>://".
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def make_engine(url: str | None = None) -> Engine:
    url = _normalize(url or os.getenv("DATABASE_URL") or DEFAULT_SQLITE_URL)
    if url.startswith("sqlite"):
        # FastAPI may touch one connection from different threads.
        return create_engine(url, connect_args={"check_same_thread": False})
    # pool_pre_ping: drop connections a managed Postgres closed while idle.
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def backend_name() -> str:
    return engine.dialect.name  # "sqlite" | "postgresql"


def init_db() -> None:
    """Create missing tables and add missing columns.

    A real product would use Alembic migrations. Here every schema change so far only
    ADDS nullable columns, so a small additive step is enough: an existing database
    (a developer's SQLite file, the deployed Postgres) upgrades itself on startup.
    """
    import models  # noqa: F401  - registers the tables on Base.metadata

    Base.metadata.create_all(engine)
    _add_missing_columns()


def _add_missing_columns() -> None:
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            existing = {c["name"] for c in insp.get_columns(table.name)}
            missing = [c for c in table.columns if c.name not in existing]
            for col in missing:
                ddl_type = col.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {ddl_type}'))
            if missing:
                for index in table.indexes:  # e.g. the unique index on users.email
                    index.create(conn, checkfirst=True)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one DB session per request, always closed."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

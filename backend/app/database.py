"""Database engine and session management (SQLite local & PostgreSQL-compatible)."""

from __future__ import annotations

from typing import Generator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


def _normalize_database_url(db_url: str) -> str:
    """Normalize legacy postgres:// URLs from Render/Railway to SQLAlchemy 2.0 postgresql+psycopg2://."""
    if db_url.startswith("postgres://"):
        return "postgresql+psycopg2://" + db_url[len("postgres://"):]
    if db_url.startswith("postgresql://") and "+psycopg2" not in db_url and "+asyncpg" not in db_url:
        return "postgresql+psycopg2://" + db_url[len("postgresql://"):]
    return db_url


def _build_engine(db_url: str):
    db_url = _normalize_database_url(db_url)
    connect_args = {}
    if db_url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
    eng = create_engine(
        db_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )
    if db_url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return eng


engine = _build_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


class Base(DeclarativeBase):
    """Base ORM class."""


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency providing a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_dataset_columns() -> None:
    """Idempotently add new Google Drive / cache columns to existing datasets tables without losing data."""
    insp = inspect(engine)
    if "datasets" not in insp.get_table_names():
        return
    existing_cols = {col["name"] for col in insp.get_columns("datasets")}
    alter_stmts = {
        "source_type": "ALTER TABLE datasets ADD COLUMN source_type VARCHAR(32) NOT NULL DEFAULT 'manual_upload'",
        "source_file_id": "ALTER TABLE datasets ADD COLUMN source_file_id VARCHAR(128)",
        "source_url": "ALTER TABLE datasets ADD COLUMN source_url VARCHAR(512)",
        "checksum_sha256": "ALTER TABLE datasets ADD COLUMN checksum_sha256 VARCHAR(64)",
        "is_default": "ALTER TABLE datasets ADD COLUMN is_default BOOLEAN NOT NULL DEFAULT 0",
        "last_synced_at": "ALTER TABLE datasets ADD COLUMN last_synced_at DATETIME",
        "last_sync_error": "ALTER TABLE datasets ADD COLUMN last_sync_error TEXT",
        "cache_status": "ALTER TABLE datasets ADD COLUMN cache_status VARCHAR(32) NOT NULL DEFAULT 'cached'",
    }
    with engine.begin() as conn:
        for col_name, ddl in alter_stmts.items():
            if col_name not in existing_cols:
                conn.execute(text(ddl))


def init_db() -> None:
    """Create database tables if they do not yet exist and apply lightweight column upgrades."""
    from app import models  # noqa: F401
    Base.metadata.create_all(bind=engine)
    _ensure_dataset_columns()

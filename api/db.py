"""
Database connection management — SQLite/aiosqlite.

Replaces the asyncpg/PostgreSQL implementation.

The database is a single SQLite file in the shared Docker volume
(SQLITE_PATH env var, default /data/gaia.db).
Both acq-api and ingestor mount the same volume.

WAL journal mode is enabled for safe concurrent access.

Usage in routers:
    from db import get_conn

    async with get_conn() as conn:
        async with conn.execute("SELECT * FROM users WHERE id = ?", (uid,)) as cur:
            row = await cur.fetchone()   # aiosqlite.Row — dict-like
        await conn.execute("UPDATE ...", (a, b))
        await conn.commit()
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import aiosqlite

from config import settings

log = logging.getLogger("db")


async def init_db() -> None:
    """
    Called once at API startup.
    Applies the SQLite schema (idempotent — all DDL uses IF NOT EXISTS).
    """
    async with aiosqlite.connect(settings.sqlite_path) as conn:
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode = WAL")
        await conn.execute("PRAGMA foreign_keys = ON")
        with open(settings.sqlite_schema) as fh:
            await conn.executescript(fh.read())
        await conn.commit()
    log.info("SQLite database ready: %s", settings.sqlite_path)


async def close_db() -> None:
    """No persistent pool to close — connections are per-request."""
    pass


@asynccontextmanager
async def get_conn():
    """
    Async context manager yielding an open aiosqlite connection.
    Row factory set to aiosqlite.Row (supports index and key access).
    """
    async with aiosqlite.connect(settings.sqlite_path) as conn:
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode = WAL")
        await conn.execute("PRAGMA foreign_keys = ON")
        yield conn

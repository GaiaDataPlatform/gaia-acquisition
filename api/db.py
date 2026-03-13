"""
Database connection management.

Uses asyncpg directly (not SQLAlchemy) for consistency with the ingestor
and to avoid ORM overhead in a small application.

The pool is initialized at startup and closed at shutdown via FastAPI
lifespan context manager.
"""
import asyncpg
from config import settings

# Module-level pool — set by lifespan, used everywhere via get_pool()
_pool: asyncpg.Pool | None = None


async def init_pool():
    global _pool
    # asyncpg uses plain postgresql:// scheme
    dsn = settings.postgres_dsn.replace("postgresql+asyncpg://", "postgresql://")
    _pool = await asyncpg.create_pool(dsn=dsn, min_size=2, max_size=10)


async def close_pool():
    global _pool
    if _pool:
        await _pool.close()


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database pool not initialized")
    return _pool

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from supabase import Client, create_client

from config.settings import get_settings
from database.models import Base

logger = logging.getLogger(__name__)

_supabase_client: Optional[Client] = None
_async_engine: Optional[AsyncEngine] = None
_session_factory: Optional[async_sessionmaker[AsyncSession]] = None

DEFAULT_LOCAL_DB_URL = "sqlite+aiosqlite:///./decentralised_network.db"


def get_effective_database_url() -> str:
    """Return configured DATABASE_URL or fallback to local SQLite for offline/dev."""
    settings = get_settings()
    url = (settings.database_url or "").strip()
    if url:
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url
    return DEFAULT_LOCAL_DB_URL


def get_supabase_client() -> Optional[Client]:
    """Return a singleton Supabase client if credentials are configured."""
    global _supabase_client
    settings = get_settings()
    if not settings.supabase_url or not (settings.supabase_service_role_key or settings.supabase_anon_key):
        return None
    if _supabase_client is None:
        key = settings.supabase_service_role_key or settings.supabase_anon_key
        _supabase_client = create_client(settings.supabase_url, key)
    return _supabase_client


def get_async_engine(database_url: Optional[str] = None) -> AsyncEngine:
    """Return a singleton SQLAlchemy async engine (or create one for a custom test URL)."""
    global _async_engine
    if database_url:
        return create_async_engine(database_url, pool_pre_ping=True)
    if _async_engine is None:
        _async_engine = create_async_engine(get_effective_database_url(), pool_pre_ping=True)
    return _async_engine


def get_session_factory(engine: Optional[AsyncEngine] = None) -> async_sessionmaker[AsyncSession]:
    """Return an async session factory."""
    global _session_factory
    if engine is not None:
        return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_async_engine(), expire_on_commit=False, class_=AsyncSession)
    return _session_factory


@asynccontextmanager
async def get_db_session(engine: Optional[AsyncEngine] = None) -> AsyncIterator[AsyncSession]:
    """Async context manager yielding a transactional database session."""
    factory = get_session_factory(engine)
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def init_db(engine: Optional[AsyncEngine] = None) -> None:
    """Create all tables if they do not exist and safely apply lightweight schema upgrades."""
    target_engine = engine or get_async_engine()
    async with target_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if target_engine.dialect.name == "sqlite":
            cols = (await conn.execute(text("PRAGMA table_info(communities)"))).fetchall()
            col_names = {c[1] for c in cols}
            if "community_code" not in col_names:
                await conn.execute(text("ALTER TABLE communities ADD COLUMN community_code VARCHAR(32)"))
                await conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_communities_community_code ON communities (community_code)"))
            hv_cols = (await conn.execute(text("PRAGMA table_info(hackathon_votes)"))).fetchall()
            hv_names = {c[1] for c in hv_cols}
            if hv_names and "voter_telegram_id" not in hv_names:
                await conn.execute(text("DROP TABLE IF EXISTS hackathon_votes"))
                await conn.run_sync(Base.metadata.create_all)


async def check_database_health() -> tuple[bool, str]:
    """Verify live database connectivity without leaking secrets."""
    engine = get_async_engine()
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True, f"Database connection verified ({engine.dialect.name})."
    except Exception as exc:
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return False, "Database connection failed."

import logging
from typing import Optional
from supabase import Client, create_client
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy import text

from config.settings import get_settings

logger = logging.getLogger(__name__)

_supabase_client: Optional[Client] = None
_async_engine: Optional[AsyncEngine] = None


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


def get_async_engine() -> Optional[AsyncEngine]:
    """Return a singleton SQLAlchemy async engine if DATABASE_URL is configured."""
    global _async_engine
    settings = get_settings()
    if not settings.database_url:
        return None
    if _async_engine is None:
        _async_engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    return _async_engine


async def check_database_health() -> tuple[bool, str]:
    """Verify live database connectivity without leaking secrets."""
    engine = get_async_engine()
    if engine is not None:
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True, "PostgreSQL connection verified."
        except Exception as exc:
            logger.warning("PostgreSQL health check failed: %s", type(exc).__name__)
            return False, "PostgreSQL connection failed."

    client = get_supabase_client()
    if client is not None:
        return True, "Supabase client initialized."

    return False, "Database credentials not configured in environment."

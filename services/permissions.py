from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import get_settings
from database.models.core import AdminUser, AuditLog, Permission, User


async def get_user_role_and_region(
    session: AsyncSession, telegram_user_id: int
) -> tuple[str, Optional[str]]:
    """Resolve effective role and assigned region using Telegram user ID only."""
    settings = get_settings()
    if telegram_user_id in settings.super_admin_ids:
        return "Super Admin", None

    admin = (
        await session.execute(
            select(AdminUser).where(
                AdminUser.telegram_user_id == telegram_user_id,
                AdminUser.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if admin:
        return admin.role_name, admin.assigned_region

    user = (
        await session.execute(
            select(User).where(
                User.telegram_user_id == telegram_user_id,
                User.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if user:
        return user.role, user.assigned_region

    return "Individual Member", None


async def is_admin_user(session: AsyncSession, telegram_user_id: int) -> bool:
    """Return True if the Telegram user ID holds any central or regional admin role."""
    role, _ = await get_user_role_and_region(session, telegram_user_id)
    return role in {"Super Admin", "Central Management", "Regional Coordinator"}


async def has_permission(
    session: AsyncSession, telegram_user_id: int, permission_key: str
) -> bool:
    """Server-side RBAC check enforced on every protected action."""
    role, _ = await get_user_role_and_region(session, telegram_user_id)
    if role == "Super Admin":
        return True

    perm = (
        await session.execute(
            select(Permission).where(
                Permission.role_name == role,
                Permission.permission_key == permission_key,
            )
        )
    ).scalar_one_or_none()
    return perm is not None


async def record_audit_log(
    session: AsyncSession,
    actor_telegram_id: int,
    action: str,
    target_type: str,
    target_id: str,
    details: str = "",
) -> AuditLog:
    """Persist an immutable audit log entry for administrative actions."""
    entry = AuditLog(
        actor_telegram_id=actor_telegram_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id),
        details=details,
    )
    session.add(entry)
    await session.flush()
    return entry

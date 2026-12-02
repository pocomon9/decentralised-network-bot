import logging
from typing import Optional

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import get_settings
from database.models.core import Announcement, Complaint, Notification, Opportunity, User
from services.permissions import has_permission, record_audit_log

logger = logging.getLogger(__name__)

RESTRICTED_AUDIENCES = {
    "CONFIRMED_LEADERS",
    "CAMPUS_MANAGEMENT",
    "MEDIA_TEAM",
    "TECHNICAL_TEAM",
    "REGIONAL_COORDINATORS",
}


async def create_opportunity(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    category: str,
    title: str,
    description: str,
    eligibility: str,
    registration_info: str,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    status: str = "REGISTRATION_OPEN",
) -> Opportunity:
    if not await has_permission(session, admin_telegram_id, "opportunity.manage"):
        raise PermissionError("Unauthorized: only authorized management may publish opportunities.")

    opp = Opportunity(
        category=category.strip(),
        title=title.strip(),
        description=description.strip(),
        eligibility=eligibility.strip(),
        registration_info=registration_info.strip(),
        start_date=start_date,
        end_date=end_date,
        status=status,
    )
    session.add(opp)
    await session.flush()
    await record_audit_log(
        session,
        actor_telegram_id=admin_telegram_id,
        action="CREATE_OPPORTUNITY",
        target_type="opportunity",
        target_id=opp.id,
        details=opp.title,
    )
    await session.commit()
    await session.refresh(opp)
    return opp


async def list_opportunities(session: AsyncSession, limit: int = 10) -> list[Opportunity]:
    rows = (
        await session.execute(
            select(Opportunity)
            .where(Opportunity.deleted_at.is_(None))
            .order_by(Opportunity.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return list(rows)


async def get_target_users(
    session: AsyncSession, target_audience: str, target_value: Optional[str] = None
) -> list[User]:
    """Filter target recipients strictly so restricted updates never go to ordinary members."""
    stmt = select(User).where(User.deleted_at.is_(None), User.notifications_enabled.is_(True))
    if target_audience == "CONFIRMED_LEADERS":
        stmt = stmt.where(User.role == "Campus Leader")
    elif target_audience == "CAMPUS_MANAGEMENT":
        stmt = stmt.where(User.role.in_(["Campus Leader", "Campus Management Team"]))
    elif target_audience == "MEDIA_TEAM":
        stmt = stmt.where(User.role == "Media Team")
    elif target_audience == "TECHNICAL_TEAM":
        stmt = stmt.where(User.role == "Technical Team")
    elif target_audience == "REGIONAL_COORDINATORS":
        stmt = stmt.where(User.role == "Regional Coordinator")
    elif target_audience == "REGION" and target_value:
        stmt = stmt.where(User.state == target_value)
    return list((await session.execute(stmt)).scalars().all())


async def send_targeted_announcement(
    session: AsyncSession,
    *,
    admin_telegram_id: int,
    title: str,
    body: str,
    target_audience: str = "ALL",
    target_value: Optional[str] = None,
    bot: Optional[Bot] = None,
) -> Announcement:
    if not await has_permission(session, admin_telegram_id, "announcement.send"):
        if not await has_permission(session, admin_telegram_id, "announcement.send.region"):
            raise PermissionError("Unauthorized: announcement broadcast requires admin permission.")

    recipients = await get_target_users(session, target_audience, target_value)
    sent_count = 0

    for user in recipients:
        notif = Notification(
            user_id=user.id,
            title=title.strip(),
            message=body.strip(),
            delivery_status="PENDING",
        )
        session.add(notif)
        if bot is not None:
            try:
                await bot.send_message(
                    chat_id=user.telegram_user_id,
                    text=f"📢 <b>{title}</b>\n\n{body}",
                    parse_mode="HTML",
                )
                notif.delivery_status = "DELIVERED"
                sent_count += 1
            except Exception:
                notif.delivery_status = "FAILED"
        else:
            notif.delivery_status = "QUEUED"
            sent_count += 1

    ann = Announcement(
        title=title.strip(),
        body=body.strip(),
        target_audience=target_audience,
        target_value=target_value,
        is_restricted=target_audience in RESTRICTED_AUDIENCES,
        sent_count=sent_count,
        created_by_telegram_id=admin_telegram_id,
    )
    session.add(ann)
    await record_audit_log(
        session,
        actor_telegram_id=admin_telegram_id,
        action="SEND_ANNOUNCEMENT",
        target_type="announcement",
        target_id=target_audience,
        details=f"{title} (sent: {sent_count})",
    )
    await session.commit()
    await session.refresh(ann)
    return ann


async def submit_safety_concern(
    session: AsyncSession,
    *,
    reporter_telegram_id: int,
    reporter_user_id: Optional[str],
    category: str,
    description: str,
) -> Complaint:
    """Record a confidential safety concern or misconduct report."""
    report = Complaint(
        reporter_user_id=reporter_user_id,
        reporter_telegram_id=reporter_telegram_id,
        category=category.strip(),
        description=description.strip(),
        is_confidential=True,
        status="OPEN",
    )
    session.add(report)
    await session.commit()
    await session.refresh(report)
    await notify_logtst_admin_bot(
        f"🛡️ <b>New Safety Concern Reported</b>\n"
        f"Category: {report.category}\n"
        f"Case ID: <code>{report.id[:8]}</code>\n"
        f"Review via /admin in Central Management."
    )
    return report


async def notify_logtst_admin_bot(message_text: str) -> None:
    """Send operational updates to @Logtst_bot (ADMIN_BOT_TOKEN) for Super Admins."""
    settings = get_settings()
    if not settings.admin_bot_token or not settings.super_admin_ids:
        return
    admin_bot = Bot(token=settings.admin_bot_token)
    try:
        for admin_id in settings.super_admin_ids:
            try:
                await admin_bot.send_message(chat_id=admin_id, text=message_text, parse_mode="HTML")
            except Exception as exc:
                logger.debug("Could not notify admin %s via Logtst_bot: %s", admin_id, type(exc).__name__)
    finally:
        await admin_bot.session.close()

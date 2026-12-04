import re
import secrets
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config.settings import get_settings
from database.models.core import (
    MemberConsent,
    MemberSkill,
    Referral,
    User,
)

COUNTRY_CODE_MAP = {
    "india": "IND",
    "switzerland": "SWI",
    "united states": "USA",
    "united kingdom": "GBR",
    "united arab emirates": "UAE",
    "south korea": "KOR",
    "south africa": "ZAF",
    "new zealand": "NZL",
}


def get_country_code(country: str) -> str:
    key = country.strip().lower()
    if key in COUNTRY_CODE_MAP:
        return COUNTRY_CODE_MAP[key]
    letters = re.sub(r"[^A-Z]", "", country.upper())
    return (letters[:3] or "GLB").ljust(3, "X")


def generate_referral_code() -> str:
    return f"DN{secrets.token_hex(4).upper()}"


def build_referral_link(referral_code: str) -> str:
    bot_username = get_settings().bot_username.lstrip("@")
    return f"https://t.me/{bot_username}?start={referral_code}"


async def get_user_by_telegram_id(session: AsyncSession, telegram_user_id: int) -> Optional[User]:
    return (
        await session.execute(
            select(User).where(User.telegram_user_id == telegram_user_id, User.deleted_at.is_(None))
        )
    ).scalar_one_or_none()


async def register_student(
    session: AsyncSession,
    *,
    telegram_user_id: int,
    telegram_username: Optional[str],
    full_name: str,
    age: Optional[int],
    college_id: Optional[str],
    college_name_raw: str,
    city: str,
    state: str,
    country: str,
    course: str,
    admission_year: Optional[int],
    graduation_year: Optional[int],
    academic_year: str,
    preferred_department: str,
    skills: list[str],
    email: Optional[str],
    referral_code_used: Optional[str] = None,
    consented: bool = True,
) -> User:
    """Register a new student with duplicate prevention, Member ID, consent, and immutable referral attribution."""
    existing = await get_user_by_telegram_id(session, telegram_user_id)
    if existing is not None:
        raise ValueError("A member profile already exists for this Telegram account.")

    # If a soft-deleted profile previously held this Telegram ID, archive its ID so re-registration works cleanly
    archived = (
        await session.execute(
            select(User).where(User.telegram_user_id == telegram_user_id, User.deleted_at.is_not(None))
        )
    ).scalar_one_or_none()
    if archived is not None:
        archived.telegram_user_id = -int(datetime.now(timezone.utc).timestamp() * 1000)
        await session.flush()

    if not consented:
        raise ValueError("Explicit consent is required before storing registration information.")

    cc = get_country_code(country)
    total_users = (await session.execute(select(func.count(User.id)))).scalar_one()
    member_id = f"DN-{cc}-{123001 + total_users:06d}"

    ref_code = generate_referral_code()
    while (await session.execute(select(User.id).where(User.referral_code == ref_code))).scalar_one_or_none():
        ref_code = generate_referral_code()

    referred_by_user: Optional[User] = None
    if referral_code_used:
        candidate = (
            await session.execute(
                select(User).where(User.referral_code == referral_code_used.strip().upper())
            )
        ).scalar_one_or_none()
        # Prevent self-referral at registration
        if candidate and candidate.telegram_user_id != telegram_user_id:
            referred_by_user = candidate

    user = User(
        telegram_user_id=telegram_user_id,
        telegram_username=telegram_username,
        member_id=member_id,
        referral_code=ref_code,
        referred_by_user_id=referred_by_user.id if referred_by_user else None,
        full_name=full_name.strip(),
        age=age,
        college_id=college_id,
        college_name_raw=college_name_raw.strip(),
        city=city.strip(),
        state=state.strip(),
        country=country.strip(),
        course=course.strip(),
        admission_year=admission_year,
        graduation_year=graduation_year,
        academic_year=academic_year.strip(),
        preferred_department=preferred_department.strip(),
        email=email.strip() if email else None,
        role="Individual Member",
    )
    session.add(user)
    await session.flush()

    session.add(
        MemberConsent(
            user_id=user.id,
            policy_version="v1.0",
            consented=True,
            consented_at=datetime.now(timezone.utc),
        )
    )

    for skill in dict.fromkeys(s.strip() for s in skills if s.strip()):
        session.add(MemberSkill(user_id=user.id, skill_name=skill[:128]))

    if referred_by_user is not None:
        session.add(
            Referral(
                referrer_user_id=referred_by_user.id,
                referred_user_id=user.id,
                referred_college_id=college_id,
                status="REGISTERED",
            )
        )

    await session.commit()
    await session.refresh(user)
    return user


async def update_permitted_profile(
    session: AsyncSession,
    telegram_user_id: int,
    *,
    course: Optional[str] = None,
    academic_year: Optional[str] = None,
    preferred_department: Optional[str] = None,
    notifications_enabled: Optional[bool] = None,
) -> User:
    """Update only permitted profile fields; referral attribution remains immutable."""
    user = await get_user_by_telegram_id(session, telegram_user_id)
    if user is None:
        raise ValueError("Member profile not found.")
    if course is not None:
        user.course = course.strip()
    if academic_year is not None:
        user.academic_year = academic_year.strip()
    if preferred_department is not None:
        user.preferred_department = preferred_department.strip()
    if notifications_enabled is not None:
        user.notifications_enabled = notifications_enabled
    await session.commit()
    await session.refresh(user)
    return user


async def get_user_skills(session: AsyncSession, user_id: str) -> list[str]:
    rows = (
        await session.execute(select(MemberSkill.skill_name).where(MemberSkill.user_id == user_id))
    ).scalars().all()
    return list(rows)

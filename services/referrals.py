from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.core import Referral, ReferralReview, User
from services.permissions import has_permission, record_audit_log
from services.registration import build_referral_link


async def detect_reciprocal_or_cycle(
    session: AsyncSession, referrer_user_id: str, referred_user_id: str
) -> tuple[bool, str]:
    """
    Detect:
    1. Reciprocal referral (A <-> B)
    2. Longer referral cycles (A -> B -> C -> A)
    Returns (is_suspicious, reason).
    """
    # Direct reciprocal: did referred_user_id already refer referrer_user_id?
    direct_reverse = (
        await session.execute(
            select(Referral).where(
                Referral.referrer_user_id == referred_user_id,
                Referral.referred_user_id == referrer_user_id,
            )
        )
    ).scalar_one_or_none()
    if direct_reverse is not None:
        return True, "Reciprocal referral detected (mutual referral pair excluded)."

    # BFS upward from referrer_user_id to see if referred_user_id is an ancestor
    visited = {referrer_user_id}
    frontier = [referrer_user_id]
    all_edges = (await session.execute(select(Referral.referrer_user_id, Referral.referred_user_id))).all()
    parents_map: dict[str, list[str]] = {}
    for parent_id, child_id in all_edges:
        parents_map.setdefault(child_id, []).append(parent_id)

    while frontier:
        current = frontier.pop(0)
        for parent in parents_map.get(current, []):
            if parent == referred_user_id:
                return True, "Referral cycle detected (circular referral ring flagged for review)."
            if parent not in visited:
                visited.add(parent)
                frontier.append(parent)

    return False, ""


async def mark_referral_pending_verification(
    session: AsyncSession, referred_user_id: str, college_id: str
) -> Optional[Referral]:
    """
    Called when a referred student completes their Campus Leader Nominee application.
    Runs reciprocal & cycle checks and moves status to PENDING_VERIFICATION or FLAGGED.
    """
    referral = (
        await session.execute(select(Referral).where(Referral.referred_user_id == referred_user_id))
    ).scalar_one_or_none()
    if referral is None:
        return None

    referral.referred_college_id = college_id

    # Check same college as referrer
    referrer = (
        await session.execute(select(User).where(User.id == referral.referrer_user_id))
    ).scalar_one_or_none()
    if referrer and referrer.college_id and referrer.college_id == college_id:
        referral.status = "REJECTED"
        referral.flag_reason = "Referred student belongs to the same college as the referrer."
        await session.commit()
        return referral

    suspicious, reason = await detect_reciprocal_or_cycle(
        session, referral.referrer_user_id, referral.referred_user_id
    )
    if suspicious:
        referral.status = "FLAGGED"
        referral.flag_reason = reason
    else:
        referral.status = "PENDING_VERIFICATION"

    await session.commit()
    await session.refresh(referral)
    return referral


async def review_referral(
    session: AsyncSession,
    *,
    referral_id: str,
    reviewer_telegram_id: int,
    decision: str,  # SUCCESSFUL | REJECTED | FLAGGED
    reason: str,
) -> Referral:
    """Admin review of a referral with mandatory reason and audit log."""
    if not await has_permission(session, reviewer_telegram_id, "referral.review"):
        if not await has_permission(session, reviewer_telegram_id, "referral.review.region"):
            raise PermissionError("Unauthorized: referral review requires authorized admin permissions.")

    if not reason.strip():
        raise ValueError("A recorded reason is mandatory for referral decisions.")

    referral = (await session.execute(select(Referral).where(Referral.id == referral_id))).scalar_one_or_none()
    if referral is None:
        raise ValueError("Referral record not found.")

    reviewer = (
        await session.execute(select(User).where(User.telegram_user_id == reviewer_telegram_id))
    ).scalar_one_or_none()

    # Enforce reciprocal exclusion even on approval unless explicitly overridden with clear audit
    if decision == "SUCCESSFUL":
        suspicious, cycle_reason = await detect_reciprocal_or_cycle(
            session, referral.referrer_user_id, referral.referred_user_id
        )
        if suspicious and "Reciprocal" in cycle_reason:
            raise ValueError(cycle_reason)

    referral.status = decision
    referral.flag_reason = reason.strip()
    referral.verified_by_user_id = reviewer.id if reviewer else None
    referral.verified_at = datetime.now(timezone.utc)

    if reviewer:
        session.add(
            ReferralReview(
                referral_id=referral.id,
                reviewer_user_id=reviewer.id,
                decision=decision,
                reason=reason.strip(),
            )
        )

    await record_audit_log(
        session,
        actor_telegram_id=reviewer_telegram_id,
        action=f"REFERRAL_{decision}",
        target_type="referral",
        target_id=referral.id,
        details=reason.strip(),
    )
    await session.commit()
    await session.refresh(referral)
    return referral


async def get_referral_dashboard(session: AsyncSession, user: User) -> dict:
    """Compute referral dashboard stats for a user, enforcing 3 distinct colleges rule."""
    rows = (
        await session.execute(select(Referral).where(Referral.referrer_user_id == user.id))
    ).scalars().all()

    successful = [r for r in rows if r.status == "SUCCESSFUL"]
    pending = [r for r in rows if r.status in {"REGISTERED", "APPLICATION_INCOMPLETE", "PENDING_VERIFICATION"}]
    rejected = [r for r in rows if r.status == "REJECTED"]
    flagged = [r for r in rows if r.status == "FLAGGED"]

    distinct_colleges = {
        r.referred_college_id
        for r in successful
        if r.referred_college_id and r.referred_college_id != user.college_id
    }
    eligible_count = len(distinct_colleges)
    remaining = max(0, 3 - eligible_count)

    return {
        "referral_code": user.referral_code,
        "referral_link": build_referral_link(user.referral_code),
        "total_invited": len(rows),
        "successful": len(successful),
        "pending": len(pending),
        "rejected": len(rejected),
        "flagged": len(flagged),
        "distinct_colleges": eligible_count,
        "remaining_required": remaining,
        "requirement_met": eligible_count >= 3,
    }

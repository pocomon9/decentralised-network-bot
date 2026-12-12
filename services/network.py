"""Your Network service: Community Unique IDs, 1-user-1-community membership, leader powers, updates & 15-day elimination."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.core import (
    College,
    Community,
    CommunityMembership,
    CommunityUpdate,
    Team,
    User,
)

ELIMINATION_AGE_DAYS = 15
ELIMINATION_MIN_MEMBERS = 30

LEADER_PERMISSIONS = ["post_updates", "approve_requests", "manage_roles"]
DEFAULT_ROLES = [
    "Community Leader",
    "Co-Leader",
    "Management Lead",
    "Media Lead",
    "Technical Lead",
    "Member",
]


def _parse_perms(raw: str) -> list[str]:
    try:
        val = json.loads(raw or "[]")
        return [str(x) for x in val] if isinstance(val, list) else []
    except Exception:
        return []


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def generate_unique_community_code(session: AsyncSession) -> str:
    """Generate a unique human-friendly Community ID like DN-COM-1042."""
    for _ in range(25):
        code = f"DN-COM-{1000 + secrets.randbelow(9000)}"
        exists = (
            await session.execute(select(Community.id).where(Community.community_code == code))
        ).scalar_one_or_none()
        if not exists:
            return code
    return f"DN-COM-{secrets.token_hex(3).upper()}"


async def backfill_community_codes_and_leaders(session: AsyncSession) -> int:
    """Ensure every existing community has a Unique ID and its creator has an APPROVED leader membership."""
    comms = (await session.execute(select(Community).where(Community.deleted_at.is_(None)))).scalars().all()
    changed = 0
    for c in comms:
        if not c.community_code:
            c.community_code = await generate_unique_community_code(session)
            changed += 1
        if c.status == "ELIMINATED":
            continue
        existing = (
            await session.execute(
                select(CommunityMembership).where(
                    CommunityMembership.community_id == c.id,
                    CommunityMembership.user_id == c.creator_user_id,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            # Only add if creator is not already an active member of another community
            other = await get_user_active_membership(session, c.creator_user_id)
            if other is None:
                session.add(
                    CommunityMembership(
                        community_id=c.id,
                        user_id=c.creator_user_id,
                        role_name="Community Leader",
                        permissions_json=json.dumps(LEADER_PERMISSIONS),
                        status="APPROVED",
                        joined_at=c.created_at or datetime.now(timezone.utc),
                    )
                )
                changed += 1
    if changed:
        await session.commit()
    return changed


async def get_user_active_membership(
    session: AsyncSession, user_id: str
) -> Optional[tuple[CommunityMembership, Community]]:
    """Return the user's single active (APPROVED) community membership + community, if any."""
    row = (
        await session.execute(
            select(CommunityMembership, Community)
            .join(Community, Community.id == CommunityMembership.community_id)
            .where(
                CommunityMembership.user_id == user_id,
                CommunityMembership.status == "APPROVED",
                Community.deleted_at.is_(None),
                Community.status != "ELIMINATED",
            )
        )
    ).first()
    return (row[0], row[1]) if row else None


async def get_user_pending_join_request(
    session: AsyncSession, user_id: str
) -> Optional[tuple[CommunityMembership, Community]]:
    """Return the user's latest PENDING join request + community, if any."""
    row = (
        await session.execute(
            select(CommunityMembership, Community)
            .join(Community, Community.id == CommunityMembership.community_id)
            .where(
                CommunityMembership.user_id == user_id,
                CommunityMembership.status == "PENDING",
                Community.deleted_at.is_(None),
                Community.status != "ELIMINATED",
            )
            .order_by(CommunityMembership.created_at.desc())
        )
    ).first()
    return (row[0], row[1]) if row else None


def is_community_leader_or_permitted(membership: Optional[CommunityMembership], community: Optional[Community], user_id: str, perm: str = "") -> bool:
    """Check if user is the community creator/leader or holds a specific leader-granted permission."""
    if not community:
        return False
    if community.creator_user_id == user_id:
        return True
    if not membership or membership.status != "APPROVED":
        return False
    if membership.role_name in {"Community Leader", "Leader"}:
        return True
    if perm and perm in _parse_perms(membership.permissions_json):
        return True
    return False


async def create_community_in_network(
    session: AsyncSession,
    *,
    user: User,
    college: College,
    name: str,
    description: str,
    platform: str,
    invite_link: str,
    social_member_count: int = 0,
    activities: str = "",
) -> Community:
    """Create a new community (anyone can create, multiple per campus allowed; 1 user = 1 active community)."""
    active = await get_user_active_membership(session, user.id)
    if active:
        raise ValueError(
            f"You are already a member of {active[1].name} ({active[1].community_code}). "
            "One user can only belong to one community at a time."
        )

    code = await generate_unique_community_code(session)
    comm = Community(
        community_code=code,
        college_id=college.id,
        creator_user_id=user.id,
        name=name.strip(),
        description=description.strip(),
        platform=platform.strip(),
        invite_link=invite_link.strip(),
        status="CONFIRMED",
        social_member_count=max(0, social_member_count),
        activities=activities.strip(),
    )
    session.add(comm)
    await session.flush()

    session.add(Team(community_id=comm.id, name=f"{comm.name} Organizing Team", verification_status="VERIFIED"))
    session.add(
        CommunityMembership(
            community_id=comm.id,
            user_id=user.id,
            role_name="Community Leader",
            permissions_json=json.dumps(LEADER_PERMISSIONS),
            status="APPROVED",
            joined_at=datetime.now(timezone.utc),
        )
    )
    await session.commit()
    await session.refresh(comm)
    return comm


async def request_join_community_by_code(
    session: AsyncSession,
    *,
    user: User,
    community_code: str,
) -> tuple[CommunityMembership, Community]:
    """Request to join a community using its Unique Community ID (1 user = 1 community rule)."""
    active = await get_user_active_membership(session, user.id)
    if active:
        raise ValueError(
            f"You are already in {active[1].name} ({active[1].community_code}). "
            "One user can only join one community."
        )

    code_clean = community_code.strip().upper()
    comm = (
        await session.execute(
            select(Community).where(
                func.upper(Community.community_code) == code_clean,
                Community.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not comm:
        raise ValueError(f"No community found with ID '{code_clean}'. Please check the Unique Community ID.")
    if comm.status == "ELIMINATED":
        raise ValueError("This community has been eliminated under the 15-day / 30-member guideline.")

    existing = (
        await session.execute(
            select(CommunityMembership).where(
                CommunityMembership.community_id == comm.id,
                CommunityMembership.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        if existing.status == "PENDING":
            raise ValueError(f"You already have a pending join request for {comm.name} ({comm.community_code}).")
        existing.status = "PENDING"
        existing.role_name = "Member"
        existing.permissions_json = "[]"
        await session.commit()
        await session.refresh(existing)
        return existing, comm

    membership = CommunityMembership(
        community_id=comm.id,
        user_id=user.id,
        role_name="Member",
        permissions_json="[]",
        status="PENDING",
    )
    session.add(membership)
    await session.commit()
    await session.refresh(membership)
    return membership, comm


async def review_join_request(
    session: AsyncSession,
    *,
    actor_user: Optional[User],
    membership_id: str,
    decision: str,
    is_super_admin: bool = False,
) -> tuple[CommunityMembership, Community, User]:
    """Approve or reject a pending community join request (leader or permitted member or super admin)."""
    mem = (
        await session.execute(select(CommunityMembership).where(CommunityMembership.id == membership_id))
    ).scalar_one_or_none()
    if not mem:
        raise ValueError("Join request not found.")
    comm = (await session.execute(select(Community).where(Community.id == mem.community_id))).scalar_one()
    target_user = (await session.execute(select(User).where(User.id == mem.user_id))).scalar_one()

    if not is_super_admin:
        if not actor_user:
            raise PermissionError("Unauthorized.")
        actor_mem_row = await get_user_active_membership(session, actor_user.id)
        actor_mem = actor_mem_row[0] if actor_mem_row and actor_mem_row[1].id == comm.id else None
        if not is_community_leader_or_permitted(actor_mem, comm, actor_user.id, "approve_requests"):
            raise PermissionError("Only the Community Leader or an authorized officer can approve/reject requests.")

    norm = decision.strip().upper()
    if norm not in {"APPROVED", "REJECTED"}:
        raise ValueError("Decision must be APPROVED or REJECTED.")

    if norm == "APPROVED":
        other_active = await get_user_active_membership(session, mem.user_id)
        if other_active and other_active[1].id != comm.id:
            raise ValueError(f"{target_user.full_name} already joined another community ({other_active[1].name}).")
        mem.status = "APPROVED"
        mem.joined_at = datetime.now(timezone.utc)
    else:
        mem.status = "REJECTED"

    mem.reviewed_by_user_id = actor_user.id if actor_user else None
    await session.commit()
    await session.refresh(mem)
    return mem, comm, target_user


async def assign_member_role_and_permissions(
    session: AsyncSession,
    *,
    actor_user: Optional[User],
    membership_id: str,
    role_name: str,
    permissions: list[str],
    is_super_admin: bool = False,
) -> CommunityMembership:
    """Assign role and permissions to an approved community member."""
    mem = (
        await session.execute(select(CommunityMembership).where(CommunityMembership.id == membership_id))
    ).scalar_one_or_none()
    if not mem:
        raise ValueError("Membership not found.")
    comm = (await session.execute(select(Community).where(Community.id == mem.community_id))).scalar_one()

    if not is_super_admin:
        if not actor_user:
            raise PermissionError("Unauthorized.")
        actor_mem_row = await get_user_active_membership(session, actor_user.id)
        actor_mem = actor_mem_row[0] if actor_mem_row and actor_mem_row[1].id == comm.id else None
        if not is_community_leader_or_permitted(actor_mem, comm, actor_user.id, "manage_roles"):
            raise PermissionError("Only the Community Leader or an authorized officer can assign roles.")

    valid_perms = [p for p in permissions if p in LEADER_PERMISSIONS]
    mem.role_name = role_name.strip() or "Member"
    mem.permissions_json = json.dumps(valid_perms)
    await session.commit()
    await session.refresh(mem)
    return mem


async def remove_or_leave_community(
    session: AsyncSession,
    *,
    membership_id: str,
    status: str = "DISMISSED",
) -> CommunityMembership:
    """Dismiss a member or let a member leave their community."""
    mem = (
        await session.execute(select(CommunityMembership).where(CommunityMembership.id == membership_id))
    ).scalar_one_or_none()
    if not mem:
        raise ValueError("Membership not found.")
    mem.status = status
    await session.commit()
    await session.refresh(mem)
    return mem


async def post_community_update(
    session: AsyncSession,
    *,
    actor_user: User,
    community_id: str,
    title: str,
    body: str,
    is_super_admin: bool = False,
) -> CommunityUpdate:
    """Post a latest update inside a community (leader or member with post_updates permission)."""
    comm = (await session.execute(select(Community).where(Community.id == community_id))).scalar_one_or_none()
    if not comm:
        raise ValueError("Community not found.")

    if not is_super_admin:
        actor_mem_row = await get_user_active_membership(session, actor_user.id)
        actor_mem = actor_mem_row[0] if actor_mem_row and actor_mem_row[1].id == comm.id else None
        if not is_community_leader_or_permitted(actor_mem, comm, actor_user.id, "post_updates"):
            raise PermissionError("Only the Community Leader or an authorized officer can post updates.")

    upd = CommunityUpdate(
        community_id=comm.id,
        author_user_id=actor_user.id,
        title=title.strip() or "Community Update",
        body=body.strip(),
    )
    session.add(upd)
    await session.commit()
    await session.refresh(upd)
    return upd


async def get_community_snapshot(session: AsyncSession, community_id: str) -> dict[str, Any]:
    """Return full details of a community: leader, members, pending requests, and latest updates."""
    comm = (await session.execute(select(Community).where(Community.id == community_id))).scalar_one()
    college = (await session.execute(select(College).where(College.id == comm.college_id))).scalar_one_or_none()
    leader = (await session.execute(select(User).where(User.id == comm.creator_user_id))).scalar_one_or_none()

    mem_rows = (
        await session.execute(
            select(CommunityMembership, User)
            .join(User, User.id == CommunityMembership.user_id)
            .where(CommunityMembership.community_id == comm.id)
            .order_by(CommunityMembership.created_at.asc())
        )
    ).all()

    members = []
    pending_requests = []
    for m, u in mem_rows:
        item = {
            "membership_id": m.id,
            "user_id": u.id,
            "telegram_user_id": u.telegram_user_id,
            "full_name": u.full_name,
            "member_id": u.member_id,
            "telegram_username": f"@{u.telegram_username}" if u.telegram_username else "-",
            "role_name": m.role_name,
            "permissions": _parse_perms(m.permissions_json),
            "status": m.status,
            "is_leader": u.id == comm.creator_user_id or m.role_name in {"Community Leader", "Leader"},
            "joined_at": m.joined_at.strftime("%Y-%m-%d") if m.joined_at else "",
        }
        if m.status == "APPROVED":
            members.append(item)
        elif m.status == "PENDING":
            pending_requests.append(item)

    upd_rows = (
        await session.execute(
            select(CommunityUpdate, User)
            .join(User, User.id == CommunityUpdate.author_user_id)
            .where(CommunityUpdate.community_id == comm.id)
            .order_by(CommunityUpdate.created_at.desc())
            .limit(10)
        )
    ).all()
    updates = [
        {
            "id": up.id,
            "title": up.title,
            "body": up.body,
            "author_name": au.full_name,
            "created_at": up.created_at.strftime("%Y-%m-%d %H:%M") if up.created_at else "",
        }
        for up, au in upd_rows
    ]

    age_days = max(0, (datetime.now(timezone.utc) - _ensure_utc(comm.created_at)).days) if comm.created_at else 0
    return {
        "id": comm.id,
        "community_code": comm.community_code or "",
        "name": comm.name,
        "description": comm.description,
        "platform": comm.platform,
        "invite_link": comm.invite_link,
        "status": comm.status,
        "college_name": college.official_name if college else "",
        "leader_name": leader.full_name if leader else "",
        "leader_user_id": comm.creator_user_id,
        "member_count": len(members),
        "age_days": age_days,
        "days_left": max(0, ELIMINATION_AGE_DAYS - age_days),
        "at_risk": comm.status != "ELIMINATED" and len(members) < ELIMINATION_MIN_MEMBERS,
        "members": members,
        "pending_requests": pending_requests,
        "updates": updates,
    }


async def eliminate_community_and_dismiss_members(
    session: AsyncSession, community: Community
) -> list[dict[str, Any]]:
    """Eliminate a single community and dismiss all its active/pending members so they can combine with another."""
    mem_rows = (
        await session.execute(
            select(CommunityMembership, User)
            .join(User, User.id == CommunityMembership.user_id)
            .where(
                CommunityMembership.community_id == community.id,
                CommunityMembership.status.in_(["APPROVED", "PENDING"]),
            )
        )
    ).all()

    dismissed: list[dict[str, Any]] = []
    for m, u in mem_rows:
        m.status = "DISMISSED"
        dismissed.append(
            {
                "user_id": u.id,
                "telegram_user_id": u.telegram_user_id,
                "full_name": u.full_name,
                "community_name": community.name,
                "community_code": community.community_code,
            }
        )
    community.status = "ELIMINATED"
    await session.commit()
    return dismissed


async def enforce_15_day_elimination_policy(
    session: AsyncSession, *, now: Optional[datetime] = None
) -> list[dict[str, Any]]:
    """Eliminate any community >= 15 days old with < 30 approved members and dismiss its users."""
    ref_now = _ensure_utc(now or datetime.now(timezone.utc))
    cutoff = ref_now - timedelta(days=ELIMINATION_AGE_DAYS)

    comms = (
        await session.execute(
            select(Community).where(
                Community.deleted_at.is_(None),
                Community.status != "ELIMINATED",
                Community.created_at <= cutoff,
            )
        )
    ).scalars().all()

    all_dismissed: list[dict[str, Any]] = []
    for comm in comms:
        cnt = (
            await session.execute(
                select(func.count(CommunityMembership.id)).where(
                    CommunityMembership.community_id == comm.id,
                    CommunityMembership.status == "APPROVED",
                )
            )
        ).scalar_one()
        if cnt < ELIMINATION_MIN_MEMBERS:
            dismissed = await eliminate_community_and_dismiss_members(session, comm)
            all_dismissed.extend(dismissed)

    return all_dismissed

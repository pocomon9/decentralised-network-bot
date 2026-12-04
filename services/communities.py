from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.core import (
    Application,
    Branch,
    College,
    Community,
    CommunityServiceApplication,
    Team,
    TeamMember,
    User,
)
from services.colleges import refresh_college_cache
from services.permissions import has_permission, record_audit_log
from services.referrals import mark_referral_pending_verification


async def submit_nominee_application(
    session: AsyncSession,
    *,
    user: User,
    college: College,
    motivation: str,
) -> Application:
    """Submit a Campus Leader Nominee application, preventing duplicates on confirmed/under-review colleges."""
    if college.branch_status == "BRANCH_CONFIRMED":
        raise ValueError("This college already has a confirmed branch. Duplicate applications are not allowed.")
    if college.branch_status == "NOMINEE_UNDER_REVIEW":
        raise ValueError("An application for this college is already under review.")

    existing = (
        await session.execute(
            select(Application).where(
                Application.user_id == user.id,
                Application.college_id == college.id,
                Application.status.in_(["SUBMITTED", "PENDING_REVIEW", "APPROVED"]),
            )
        )
    ).scalar_one_or_none()
    if existing:
        raise ValueError("You already have an active application for this college.")

    app = Application(
        user_id=user.id,
        college_id=college.id,
        status="PENDING_REVIEW",
        motivation=motivation.strip(),
    )
    session.add(app)
    college.branch_status = "NOMINEE_UNDER_REVIEW"
    await session.commit()
    await session.refresh(app)

    # Update referral attribution if this user was referred
    await mark_referral_pending_verification(session, user.id, college.id)
    return app


async def create_campus_community(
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
    logo_file_id: Optional[str] = None,
) -> Community:
    """Create an independent campus community pending central verification."""
    comm = Community(
        college_id=college.id,
        creator_user_id=user.id,
        name=name.strip(),
        description=description.strip(),
        platform=platform.strip(),
        invite_link=invite_link.strip(),
        logo_file_id=logo_file_id,
        status="PENDING_REVIEW",
        social_member_count=max(0, social_member_count),
        activities=activities.strip(),
    )
    session.add(comm)
    await session.flush()

    team = Team(community_id=comm.id, name=f"{comm.name} Organizing Team", verification_status="PENDING")
    session.add(team)

    # Link to latest pending application if exists
    app = (
        await session.execute(
            select(Application).where(
                Application.user_id == user.id,
                Application.college_id == college.id,
            ).order_by(Application.created_at.desc())
        )
    ).scalar_one_or_none()
    if app:
        app.community_id = comm.id

    await session.commit()
    await session.refresh(comm)
    return comm


async def approve_branch_and_community(
    session: AsyncSession,
    *,
    application_id: str,
    admin_telegram_id: int,
    reason: str = "Verified and approved by Central Management.",
) -> Branch:
    """Approve nominee application & confirm branch, enforcing one active confirmed branch per college."""
    if not await has_permission(session, admin_telegram_id, "community.approve"):
        raise PermissionError("Unauthorized: branch approval requires Central Management or Super Admin.")

    app = (await session.execute(select(Application).where(Application.id == application_id))).scalar_one_or_none()
    if app is None:
        raise ValueError("Application not found.")

    college = (await session.execute(select(College).where(College.id == app.college_id))).scalar_one()
    existing_branch = (
        await session.execute(
            select(Branch).where(
                Branch.college_id == college.id,
                Branch.is_active.is_(True),
                Branch.status == "CONFIRMED",
            )
        )
    ).scalar_one_or_none()
    if existing_branch:
        raise ValueError("This college already has an active confirmed branch.")

    if not app.community_id:
        raise ValueError("Community details must be submitted before branch confirmation.")

    comm = (await session.execute(select(Community).where(Community.id == app.community_id))).scalar_one()
    applicant = (await session.execute(select(User).where(User.id == app.user_id))).scalar_one()
    admin_user = (
        await session.execute(select(User).where(User.telegram_user_id == admin_telegram_id))
    ).scalar_one_or_none()

    app.status = "APPROVED"
    app.review_reason = reason
    app.reviewed_by_user_id = admin_user.id if admin_user else None
    app.reviewed_at = datetime.now(timezone.utc)

    comm.status = "CONFIRMED"
    college.branch_status = "BRANCH_CONFIRMED"
    applicant.role = "Campus Leader"

    branch = Branch(
        college_id=college.id,
        community_id=comm.id,
        leader_user_id=applicant.id,
        status="CONFIRMED",
        is_active=True,
        confirmed_at=datetime.now(timezone.utc),
    )
    session.add(branch)

    await record_audit_log(
        session,
        actor_telegram_id=admin_telegram_id,
        action="APPROVE_BRANCH",
        target_type="branch",
        target_id=college.id,
        details=f"Confirmed {comm.name} for {college.official_name}. {reason}",
    )
    await session.commit()
    await refresh_college_cache(session)
    await session.refresh(branch)
    return branch


async def add_team_member(
    session: AsyncSession,
    *,
    community: Community,
    actor_user: User,
    full_name: str,
    department_name: str,
    preferred_role: str,
    skills_summary: str,
    consent_recorded: bool = True,
) -> TeamMember:
    """Add a team member to a community with authorization and consent check."""
    if community.creator_user_id != actor_user.id and actor_user.role not in {"Super Admin", "Central Management"}:
        raise PermissionError("Unauthorized: you can only manage your own campus community team.")
    if not consent_recorded:
        raise ValueError("Member consent is required before adding team information.")

    team = (await session.execute(select(Team).where(Team.community_id == community.id))).scalar_one_or_none()
    if team is None:
        team = Team(community_id=community.id, name=f"{community.name} Team")
        session.add(team)
        await session.flush()

    member = TeamMember(
        team_id=team.id,
        full_name=full_name.strip(),
        department_name=department_name.strip(),
        preferred_role=preferred_role.strip(),
        skills_summary=skills_summary.strip(),
        consent_recorded=True,
    )
    session.add(member)
    await session.commit()
    await session.refresh(member)
    return member


async def list_public_communities(
    session: AsyncSession, location_filter: Optional[str] = None, limit: int = 10
) -> list[dict]:
    """Return public community profiles only — never expose private member records or contacts."""
    stmt = (
        select(Community, College)
        .join(College, Community.college_id == College.id)
        .where(Community.status == "CONFIRMED", Community.deleted_at.is_(None))
    )
    if location_filter:
        q = location_filter.strip().lower()
        stmt = stmt.where(
            func.lower(College.city).contains(q)
            | func.lower(College.state).contains(q)
            | func.lower(College.country).contains(q)
            | func.lower(Community.name).contains(q)
        )
    stmt = stmt.order_by(Community.created_at.desc()).limit(limit)
    rows = (await session.execute(stmt)).all()

    results = []
    for comm, college in rows:
        results.append({
            "id": comm.id,
            "name": comm.name,
            "college_name": college.official_name,
            "city": college.city,
            "state": college.state,
            "country": college.country,
            "description": comm.description,
            "platform": comm.platform,
            "status": comm.status,
            "member_count": comm.social_member_count if comm.show_member_count else None,
            "activities": comm.activities,
            "invite_link": comm.invite_link if comm.show_invite_link_publicly else None,
        })
    return results


async def apply_for_future_service(
    session: AsyncSession,
    *,
    community: Community,
    applicant: User,
    service_type: str,  # ADMIN_DASHBOARD | STUDENT_PORTAL
    notes: str = "",
) -> CommunityServiceApplication:
    """Record application for future Community Admin Dashboard or Student Portal."""
    if community.status != "CONFIRMED":
        raise ValueError("Your campus community must be confirmed before applying for this service.")
    app = CommunityServiceApplication(
        community_id=community.id,
        applicant_user_id=applicant.id,
        service_type=service_type,
        status="PENDING_REVIEW",
        notes=notes.strip(),
    )
    session.add(app)
    await session.commit()
    await session.refresh(app)
    return app

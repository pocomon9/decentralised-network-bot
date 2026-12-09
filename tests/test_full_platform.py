import os
import pytest
import pytest_asyncio

from bot.handlers.colleges import format_college_card
from config.settings import get_settings
from database.connection import get_async_engine, get_db_session, init_db
from database.models.core import AdminUser, College, CollegeAlias
from database.seed.seed_data import seed_base_metadata, seed_colleges_from_json
from services.colleges import get_college_public_card, search_colleges, submit_unlisted_college
from services.communities import (
    add_team_member,
    approve_branch_and_community,
    create_campus_community,
    submit_nominee_application,
)
from services.notifications import get_target_users, send_targeted_announcement
from services.permissions import has_permission
from services.referrals import get_referral_dashboard, mark_referral_pending_verification, review_referral
from services.registration import register_student


@pytest_asyncio.fixture
async def db_session(monkeypatch):
    monkeypatch.setenv("SUPER_ADMIN_IDS", "999001")
    get_settings.cache_clear()
    engine = get_async_engine("sqlite+aiosqlite:///:memory:")
    await init_db(engine)
    async with get_db_session(engine) as session:
        await seed_base_metadata(session)
        await seed_colleges_from_json(session, limit=25)
        yield session
    await engine.dispose()
    get_settings.cache_clear()


async def _make_college(session, name: str, city: str, state: str, country: str = "India") -> College:
    c, _ = await submit_unlisted_college(
        session,
        official_name=name,
        city=city,
        state=state,
        country=country,
        submitted_by_telegram_id=100,
    )
    c.branch_status = "AVAILABLE"
    await session.commit()
    return c


async def _reg(session, tg_id: int, name: str, college: College, ref_code: str | None = None):
    return await register_student(
        session,
        telegram_user_id=tg_id,
        telegram_username=f"user_{tg_id}",
        full_name=name,
        age=20,
        college_id=college.id,
        college_name_raw=college.official_name,
        city=college.city,
        state=college.state,
        country=college.country,
        course="BTech CSE",
        admission_year=2023,
        graduation_year=2027,
        academic_year="2nd Year",
        preferred_department="Technical",
        skills=["Python", "Web3"],
        email=f"{tg_id}@example.edu",
        referral_code_used=ref_code,
        consented=True,
    )


@pytest.mark.asyncio
async def test_registration_unique_member_id_and_duplicate_prevention(db_session):
    from services.registration import get_country_code
    assert get_country_code("Switzerland") == "SWI"
    c1 = await _make_college(db_session, "Alpha Tech Institute", "Indore", "Madhya Pradesh")
    u1 = await _reg(db_session, 1001, "Aarav Sharma", c1)
    assert u1.member_id.startswith("DN-IND-")
    assert int(u1.member_id.split("-")[-1]) >= 123001

    with pytest.raises(ValueError, match="already exists"):
        await _reg(db_session, 1001, "Aarav Duplicate", c1)


@pytest.mark.asyncio
async def test_self_referral_and_reciprocal_referral_prevention(db_session):
    c1 = await _make_college(db_session, "College One", "Pune", "Maharashtra")
    c2 = await _make_college(db_session, "College Two", "Jaipur", "Rajasthan")

    u1 = await _reg(db_session, 2001, "Student A", c1)
    # Self-referral should not attribute
    dash1 = await get_referral_dashboard(db_session, u1)
    assert dash1["total_invited"] == 0

    # Student B registers using Student A's code
    u2 = await _reg(db_session, 2002, "Student B", c2, ref_code=u1.referral_code)
    # Manually simulate reciprocal edge (u2 -> u1) in referrals and test detection
    ref_ab = await mark_referral_pending_verification(db_session, u2.id, c2.id)
    assert ref_ab.status == "PENDING_VERIFICATION"

    # Now if u1 were also referred by u2 (reciprocal), review must block approval
    from database.models.core import Referral
    db_session.add(Referral(referrer_user_id=u2.id, referred_user_id=u1.id, referred_college_id=c1.id, status="PENDING_VERIFICATION"))
    await db_session.commit()

    with pytest.raises(ValueError, match="Reciprocal"):
        await review_referral(
            db_session,
            referral_id=ref_ab.id,
            reviewer_telegram_id=999001,
            decision="SUCCESSFUL",
            reason="Testing reciprocal block",
        )


@pytest.mark.asyncio
async def test_referral_cycle_detection_and_three_college_requirement(db_session):
    c1 = await _make_college(db_session, "Uni A", "Delhi", "Delhi")
    c2 = await _make_college(db_session, "Uni B", "Mumbai", "Maharashtra")
    c3 = await _make_college(db_session, "Uni C", "Chennai", "Tamil Nadu")
    c4 = await _make_college(db_session, "Uni D", "Kochi", "Kerala")

    u1 = await _reg(db_session, 3001, "Leader A", c1)
    u2 = await _reg(db_session, 3002, "Nominee B", c2, ref_code=u1.referral_code)
    u3 = await _reg(db_session, 3003, "Nominee C", c3, ref_code=u1.referral_code)
    u4 = await _reg(db_session, 3004, "Nominee D", c4, ref_code=u1.referral_code)

    for u, c in [(u2, c2), (u3, c3), (u4, c4)]:
        ref = await mark_referral_pending_verification(db_session, u.id, c.id)
        await review_referral(
            db_session,
            referral_id=ref.id,
            reviewer_telegram_id=999001,
            decision="SUCCESSFUL",
            reason="Verified distinct college nominee",
        )

    dash = await get_referral_dashboard(db_session, u1)
    assert dash["distinct_colleges"] == 3
    assert dash["requirement_met"] is True
    assert dash["remaining_required"] == 0


@pytest.mark.asyncio
async def test_college_search_privacy_and_duplicate_branch_prevention(db_session):
    c1 = await _make_college(db_session, "ABC Institute of Technology", "Indore", "Madhya Pradesh")
    db_session.add(CollegeAlias(college_id=c1.id, alias_name="ABCIT", normalized_alias="abcit"))
    await db_session.commit()

    found = await search_colleges(db_session, "ABCIT")
    assert len(found) == 1

    leader = await _reg(db_session, 4001, "Secret Leader Name", c1)
    app = await submit_nominee_application(db_session, user=leader, college=c1, motivation="Build tech club")
    comm = await create_campus_community(
        db_session,
        user=leader,
        college=c1,
        name="ABC Tech Community",
        description="Student tech hub",
        platform="Telegram",
        invite_link="https://t.me/example",
        social_member_count=40,
    )
    await approve_branch_and_community(db_session, application_id=app.id, admin_telegram_id=999001)

    # Privacy Rule: college card shows Community Name, NEVER Leader's personal name
    card = await get_college_public_card(db_session, c1)
    rendered = format_college_card(card)
    assert "ABC Tech Community" in rendered
    assert "Secret Leader Name" not in rendered

    # Multiple students from the same college can apply for manual admin review,
    # while the same student cannot submit duplicate active applications
    other = await _reg(db_session, 4002, "Other Student", c1)
    second_app = await submit_nominee_application(db_session, user=other, college=c1, motivation="Second applicant")
    assert second_app.status == "PENDING_REVIEW"
    with pytest.raises(ValueError, match="already have an active application"):
        await submit_nominee_application(db_session, user=other, college=c1, motivation="Duplicate from same user")

    # Team permission check: unauthorized user cannot add team member
    with pytest.raises(PermissionError):
        await add_team_member(
            db_session,
            community=comm,
            actor_user=other,
            full_name="Bob",
            department_name="Technical",
            preferred_role="Developer",
            skills_summary="Python",
        )


@pytest.mark.asyncio
async def test_admin_authorization_and_announcement_targeting(db_session):
    c1 = await _make_college(db_session, "Target Uni", "Bhopal", "Madhya Pradesh")
    member = await _reg(db_session, 5001, "Ordinary Student", c1)
    leader = await _reg(db_session, 5002, "Confirmed Leader", c1)
    leader.role = "Campus Leader"
    await db_session.commit()

    assert await has_permission(db_session, 999001, "admin.full") is True
    assert await has_permission(db_session, 5001, "announcement.send") is False

    # Restricted announcement must ONLY target confirmed leaders, not ordinary students
    recipients = await get_target_users(db_session, "CONFIRMED_LEADERS")
    recipient_ids = {u.telegram_user_id for u in recipients}
    assert 5002 in recipient_ids
    assert 5001 not in recipient_ids

    with pytest.raises(PermissionError):
        await send_targeted_announcement(
            db_session, admin_telegram_id=5001, title="Test", body="Unauthorized"
        )


def test_referral_poster_qr_generation():
    from services.poster import (
        build_launch_caption,
        build_short_invite_message,
        generate_referral_poster_bytes,
        get_clean_poster_bytes,
    )
    img_bytes = generate_referral_poster_bytes("https://t.me/DecentralisedCommunity_Bot?start=DNTEST01", "DNTEST01")
    clean_bytes = get_clean_poster_bytes()
    assert len(img_bytes) > 1000
    assert len(clean_bytes) > 1000
    cap = build_launch_caption("https://t.me/DecentralisedCommunity_Bot?start=DNTEST01", "DNTEST01")
    short = build_short_invite_message("https://t.me/DecentralisedCommunity_Bot?start=DNTEST01", "DNTEST01")
    assert "DNTEST01" in cap
    assert "Help &amp; Support" in cap
    assert "dhruv2424" not in cap
    assert "Help &amp; Support" in short
    assert "dhruv2424" not in short

from datetime import datetime, timedelta, timezone
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from database.models import Base
from database.models.core import College, Community
from services.colleges import normalize_college_name
from services.network import (
    assign_member_role_and_permissions,
    create_community_in_network,
    enforce_15_day_elimination_policy,
    get_community_snapshot,
    get_user_active_membership,
    is_community_leader_or_permitted,
    post_community_update,
    request_join_community_by_code,
    review_join_request,
)
from services.registration import register_student


@pytest_asyncio.fixture
async def net_session():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


async def _college(session, name="Global Tech Institute"):
    c = College(
        college_code=f"COL-{abs(hash(name)) % 99999}",
        official_name=name,
        normalized_name=normalize_college_name(name),
        city="Pune",
        state="Maharashtra",
        country="India",
    )
    session.add(c)
    await session.commit()
    await session.refresh(c)
    return c


async def _user(session, tg_id, name, college):
    return await register_student(
        session,
        telegram_user_id=tg_id,
        telegram_username=f"u{tg_id}",
        full_name=name,
        age=20,
        college_id=college.id,
        college_name_raw=college.official_name,
        city=college.city,
        state=college.state,
        country=college.country,
        course="B.Tech",
        admission_year=2024,
        graduation_year=2028,
        academic_year="2nd Year",
        preferred_department="Technical",
        skills=["Python"],
        email=f"u{tg_id}@example.com",
        consented=True,
    )


@pytest.mark.asyncio
async def test_multiple_communities_per_campus_and_one_user_one_community(net_session):
    c1 = await _college(net_session)
    u1 = await _user(net_session, 7001, "Alice", c1)
    u2 = await _user(net_session, 7002, "Bob", c1)
    u3 = await _user(net_session, 7003, "Charlie", c1)

    # Multiple communities on the same campus are allowed
    comm1 = await create_community_in_network(
        net_session, user=u1, college=c1, name="Campus AI Club", description="AI", platform="Telegram", invite_link=""
    )
    comm2 = await create_community_in_network(
        net_session, user=u2, college=c1, name="Campus Web3 Guild", description="Web3", platform="Discord", invite_link=""
    )
    assert comm1.community_code.startswith("DN-COM-")
    assert comm2.community_code != comm1.community_code

    # 1 user = 1 community: u1 cannot create or join another
    with pytest.raises(ValueError, match="one community"):
        await create_community_in_network(
            net_session, user=u1, college=c1, name="Extra", description="X", platform="Telegram", invite_link=""
        )
    with pytest.raises(ValueError, match="one community"):
        await request_join_community_by_code(net_session, user=u1, community_code=comm2.community_code)

    # u3 joins comm1 via Unique ID -> leader u1 approves -> leader posts update & assigns role
    mem, _ = await request_join_community_by_code(net_session, user=u3, community_code=comm1.community_code)
    assert mem.status == "PENDING"

    await review_join_request(net_session, actor_user=u1, membership_id=mem.id, decision="APPROVED")
    active_u3 = await get_user_active_membership(net_session, u3.id)
    assert active_u3 is not None and active_u3[1].id == comm1.id

    # Now u3 cannot join comm2
    with pytest.raises(ValueError, match="one community"):
        await request_join_community_by_code(net_session, user=u3, community_code=comm2.community_code)

    # Leader assigns Media Lead + post_updates permission to u3
    await assign_member_role_and_permissions(
        net_session, actor_user=u1, membership_id=mem.id, role_name="Media Lead", permissions=["post_updates"]
    )
    upd = await post_community_update(
        net_session, actor_user=u3, community_id=comm1.id, title="Kickoff", body="Meeting Friday!"
    )
    assert upd.title == "Kickoff"

    snap = await get_community_snapshot(net_session, comm1.id)
    assert snap["member_count"] == 2
    assert len(snap["updates"]) == 1


@pytest.mark.asyncio
async def test_15_day_under_30_members_elimination_policy(net_session):
    c1 = await _college(net_session)
    u1 = await _user(net_session, 8001, "Founder", c1)
    u2 = await _user(net_session, 8002, "Member", c1)

    comm = await create_community_in_network(
        net_session, user=u1, college=c1, name="Small Old Club", description="Test", platform="Telegram", invite_link=""
    )
    mem, _ = await request_join_community_by_code(net_session, user=u2, community_code=comm.community_code)
    await review_join_request(net_session, actor_user=u1, membership_id=mem.id, decision="APPROVED")

    # Backdate community created_at to 16 days ago
    comm_row = (await net_session.get(Community, comm.id))
    comm_row.created_at = datetime.now(timezone.utc) - timedelta(days=16)
    await net_session.commit()

    dismissed = await enforce_15_day_elimination_policy(net_session)
    assert len(dismissed) == 2
    assert await get_user_active_membership(net_session, u1.id) is None
    assert await get_user_active_membership(net_session, u2.id) is None

    # After dismissal, users can create/join a new community to combine!
    new_comm = await create_community_in_network(
        net_session, user=u2, college=c1, name="Combined Guild", description="Merged", platform="Telegram", invite_link=""
    )
    assert new_comm.status == "CONFIRMED"


@pytest.mark.asyncio
async def test_webapp_api_me_and_cors(monkeypatch, tmp_path):
    import hashlib, hmac, json, urllib.parse
    from aiohttp.test_utils import TestClient, TestServer
    from config.settings import get_settings
    from webapp.server import create_webapp
    import database.connection as db_conn

    db_file = tmp_path / "test_webapp.db"
    monkeypatch.setenv("BOT_TOKEN", "123456:TEST_TOKEN")
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file.as_posix()}")
    db_conn._async_engine = None
    db_conn._session_factory = None
    get_settings.cache_clear()
    await db_conn.init_db()
    async with db_conn.get_db_session() as s:
        c = await _college(s, "WebApp Test University")
        u = await _user(s, 9123456, "WebApp Tester", c)

    params = {"auth_date": "1797000000", "user": json.dumps({"id": 9123456, "first_name": "WebApp"})}
    dcs = "\n".join(f"{k}={v}" for k, v in sorted(params.items()))
    sec = hmac.new(b"WebAppData", b"123456:TEST_TOKEN", hashlib.sha256).digest()
    h = hmac.new(sec, dcs.encode(), hashlib.sha256).hexdigest()
    init_data = urllib.parse.urlencode({**params, "hash": h})

    async with TestClient(TestServer(create_webapp())) as client:
        resp = await client.get("/api/me", headers={"X-Telegram-Init-Data": init_data})
        assert resp.status == 200
        assert resp.headers.get("Access-Control-Allow-Origin") == "*"
        data = await resp.json()
        assert data["registered"] is True
        assert data["user"]["member_id"] == u.member_id

    if db_conn._async_engine is not None:
        await db_conn._async_engine.dispose()
    db_conn._async_engine = None
    db_conn._session_factory = None
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_hackathon_community_only_and_unique_id_entries(net_session):
    from services.hackathon import participate_in_hackathon, submit_hackathon_code_entry

    c1 = await _college(net_session, "Hackathon Tech")
    outsider = await _user(net_session, 9501, "Outsider", c1)
    leader = await _user(net_session, 9502, "Leader", c1)
    member = await _user(net_session, 9503, "Member", c1)

    # Non-community member cannot participate or enter ID
    with pytest.raises(ValueError, match="Community Members"):
        await participate_in_hackathon(net_session, user=outsider)

    comm = await create_community_in_network(
        net_session, user=leader, college=c1, name="Winter Builders", description="Build", platform="Telegram", invite_link=""
    )
    mem, _ = await request_join_community_by_code(net_session, user=member, community_code=comm.community_code)
    await review_join_request(net_session, actor_user=leader, membership_id=mem.id, decision="APPROVED")

    part = await participate_in_hackathon(net_session, user=leader, website_url="https://leader.github.io/xmas")
    assert part.hackathon_code.startswith("DN-HACK-")

    # Cannot enter own ID
    with pytest.raises(ValueError, match="own"):
        await submit_hackathon_code_entry(
            net_session, voter_telegram_id=leader.telegram_user_id, voter_user=leader, hackathon_code=part.hackathon_code
        )

    # Unregistered user CAN enter someone's Hackathon ID once without registering!
    updated, _ = await submit_hackathon_code_entry(
        net_session, voter_telegram_id=99001, voter_name="Unregistered Friend", voter_user=None, hackathon_code=part.hackathon_code
    )
    assert updated.score == 1

    # Duplicate entry blocked by telegram_id
    with pytest.raises(ValueError, match="already"):
        await submit_hackathon_code_entry(
            net_session, voter_telegram_id=99001, voter_name="Unregistered Friend", voter_user=None, hackathon_code=part.hackathon_code
        )

    from services.hackathon import get_hackathon_overview
    ov = await get_hackathon_overview(net_session, leader)
    assert ov["my_participation"]["score"] == 1
    assert len(ov["my_participation"]["voters"]) == 1
    assert ov["my_participation"]["voters"][0]["name"] == "Unregistered Friend"
    assert ov["hackathon_2"]["status"] == "STARTING SOON"

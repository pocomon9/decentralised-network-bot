"""Student WebApp aiohttp server (runs alongside bot.main inside the active runner)."""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.parse
from pathlib import Path
from typing import Any, Optional

from aiohttp import web
from sqlalchemy import select

from config.settings import get_settings
from database.connection import get_db_session, init_db
from database.models.core import College, Complaint, EventRegistration, Opportunity, User
from services.colleges import search_colleges
from services.hackathon import (
    get_hackathon_overview,
    participate_in_hackathon,
    submit_hackathon_code_entry,
)
from services.network import (
    DEFAULT_ROLES,
    LEADER_PERMISSIONS,
    assign_member_role_and_permissions,
    create_community_in_network,
    get_community_snapshot,
    get_user_active_membership,
    get_user_pending_join_request,
    is_community_leader_or_permitted,
    post_community_update,
    remove_or_leave_community,
    request_join_community_by_code,
    review_join_request,
)
from services.poster import generate_referral_poster_bytes
from services.referrals import get_referral_dashboard
from services.registration import get_user_by_telegram_id, register_student

WEBAPP_HTML = Path(__file__).resolve().parent / "app.html"


def verify_telegram_init_data(init_data: str, bot_token: str) -> Optional[dict[str, Any]]:
    """Verify Telegram Mini App initData HMAC-SHA256 signature and return parsed user dict."""
    if not init_data or not bot_token:
        return None
    parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    received_hash = parsed.pop("hash", None)
    if not received_hash:
        return None
    data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    calc_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc_hash, received_hash):
        return None
    try:
        return json.loads(parsed.get("user", "{}"))
    except Exception:
        return None


async def _resolve_tg_id(request: web.Request) -> Optional[int]:
    init_data = request.headers.get("X-Telegram-Init-Data") or request.query.get("initData", "")
    settings = get_settings()
    if init_data and settings.bot_token:
        u = verify_telegram_init_data(init_data, settings.bot_token)
        if u and u.get("id"):
            return int(u["id"])
    # Local/dev fallback only on localhost
    if request.remote in {"127.0.0.1", "::1"} and request.query.get("tg_id", "").isdigit():
        return int(request.query["tg_id"])
    return None


@web.middleware
async def cors_middleware(request: web.Request, handler):
    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        try:
            resp = await handler(request)
        except web.HTTPException as exc:
            resp = exc
        except Exception as exc:
            resp = web.json_response({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, status=500)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Telegram-Init-Data"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    return resp


async def handle_app_page(request: web.Request) -> web.Response:
    html = WEBAPP_HTML.read_text(encoding="utf-8")
    return web.Response(text=html, content_type="text/html")


async def handle_health(_: web.Request) -> web.Response:
    return web.json_response({"ok": True})


async def handle_me(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"registered": False, "auth_error": True}, status=401)

    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        if not user:
            return web.json_response({"registered": False})

        dash = await get_referral_dashboard(session, user)
        active = await get_user_active_membership(session, user.id)
        pending = None if active else await get_user_pending_join_request(session, user.id)
        snap = await get_community_snapshot(session, active[1].id) if active else None

        college = (
            await session.execute(select(College).where(College.id == user.college_id))
        ).scalar_one_or_none()
        opps = (
            await session.execute(
                select(Opportunity).where(Opportunity.deleted_at.is_(None)).order_by(Opportunity.created_at.desc()).limit(15)
            )
        ).scalars().all()

        role_info = {
            "is_leader": False,
            "can_post": False,
            "can_approve": False,
            "can_roles": False,
            "my_role": "",
        }
        if active:
            mem, comm = active
            role_info = {
                "is_leader": is_community_leader_or_permitted(mem, comm, user.id),
                "can_post": is_community_leader_or_permitted(mem, comm, user.id, "post_updates"),
                "can_approve": is_community_leader_or_permitted(mem, comm, user.id, "approve_requests"),
                "can_roles": is_community_leader_or_permitted(mem, comm, user.id, "manage_roles"),
                "my_role": mem.role_name,
            }

        return web.json_response(
            {
                "registered": True,
                "user": {
                    "id": user.id,
                    "member_id": user.member_id,
                    "full_name": user.full_name,
                    "college": college.official_name if college else user.college_name_raw,
                    "location": f"{user.city}, {user.state}, {user.country}",
                    "course": user.course,
                    "department": user.preferred_department,
                    "role": user.role,
                    "referral_code": dash["referral_code"],
                    "referral_link": dash["referral_link"],
                    "ref_colleges": dash["distinct_colleges"],
                    "ref_total": dash.get("total_invited", 0),
                },
                "network": snap,
                "permissions": role_info,
                "pending_request": (
                    {"community_name": pending[1].name, "community_code": pending[1].community_code}
                    if pending
                    else None
                ),
                "roles_catalog": DEFAULT_ROLES,
                "perms_catalog": LEADER_PERMISSIONS,
                "hackathon": await get_hackathon_overview(session, user),
                "opportunities": [
                    {
                        "id": o.id,
                        "category": o.category,
                        "title": o.title,
                        "description": o.description,
                        "status": o.status,
                        "registration_info": o.registration_info,
                    }
                    for o in opps
                ],
            }
        )


async def handle_network_join(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        if not user:
            return web.json_response({"ok": False, "error": "Register via bot first."}, status=400)
        try:
            _, comm = await request_join_community_by_code(session, user=user, community_code=body.get("community_code", ""))
            return web.json_response({"ok": True, "message": f"Join request sent to {comm.name} ({comm.community_code})."})
        except ValueError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)


async def handle_network_create(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        if not user:
            return web.json_response({"ok": False, "error": "Register via bot first."}, status=400)
        college = (
            await session.execute(select(College).where(College.id == user.college_id))
        ).scalar_one_or_none()
        if not college:
            college = (await session.execute(select(College).limit(1))).scalar_one()
        try:
            comm = await create_community_in_network(
                session,
                user=user,
                college=college,
                name=body.get("name", ""),
                description=body.get("description", ""),
                platform=body.get("platform", "Telegram"),
                invite_link=body.get("invite_link", ""),
                activities=body.get("activities", ""),
            )
            return web.json_response({"ok": True, "community_code": comm.community_code, "message": f"Created {comm.name} ({comm.community_code})!"})
        except ValueError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)


async def handle_network_update(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        active = await get_user_active_membership(session, user.id) if user else None
        if not active:
            return web.json_response({"ok": False, "error": "Not in a community."}, status=400)
        try:
            await post_community_update(
                session,
                actor_user=user,
                community_id=active[1].id,
                title=body.get("title", ""),
                body=body.get("body", ""),
            )
            return web.json_response({"ok": True, "message": "Update posted!"})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=403)


async def handle_network_request(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        actor = await get_user_by_telegram_id(session, tg_id)
        try:
            _, comm, _ = await review_join_request(
                session,
                actor_user=actor,
                membership_id=body.get("membership_id", ""),
                decision=body.get("decision", ""),
            )
            return web.json_response({"ok": True, "message": f"Request updated in {comm.name}."})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)


async def handle_network_role(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        actor = await get_user_by_telegram_id(session, tg_id)
        try:
            await assign_member_role_and_permissions(
                session,
                actor_user=actor,
                membership_id=body.get("membership_id", ""),
                role_name=body.get("role_name", "Member"),
                permissions=body.get("permissions", []),
            )
            return web.json_response({"ok": True, "message": "Role & permissions updated!"})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)


async def handle_network_leave(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        active = await get_user_active_membership(session, user.id) if user else None
        if not active:
            return web.json_response({"ok": False, "error": "Not in a community."}, status=400)
        if active[1].creator_user_id == user.id:
            return web.json_response({"ok": False, "error": "Leader cannot leave directly."}, status=400)
        await remove_or_leave_community(session, membership_id=active[0].id, status="DISMISSED")
        return web.json_response({"ok": True, "message": "Left community."})


async def handle_colleges(request: web.Request) -> web.Response:
    q = request.query.get("q", "").strip()
    async with get_db_session() as session:
        rows = await search_colleges(session, q, limit=25) if q else []
        return web.json_response(
            {
                "colleges": [
                    {
                        "id": c.id,
                        "name": c.official_name,
                        "city": c.city,
                        "state": c.state,
                        "country": c.country,
                        "status": c.branch_status,
                    }
                    for c in rows
                ]
            }
        )


async def handle_register(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Open inside Telegram Mini App to register."}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        existing = await get_user_by_telegram_id(session, tg_id)
        if existing:
            return web.json_response({"ok": True, "member_id": existing.member_id})
        in_college = bool(body.get("in_college", True))
        college = None
        if in_college and body.get("college_id"):
            college = (await session.execute(select(College).where(College.id == body["college_id"]))).scalar_one_or_none()
        if in_college and not college:
            return web.json_response({"ok": False, "error": "Please select a valid college from search (or choose Not in College)."}, status=400)
        try:
            skills = [s.strip() for s in str(body.get("skills", "General")).split(",") if s.strip()]
            grad_yr = int(body["graduation_year"]) if str(body.get("graduation_year", "")).isdigit() else None
            user = await register_student(
                session,
                telegram_user_id=tg_id,
                telegram_username=body.get("telegram_username") or None,
                full_name=str(body.get("full_name", "")).strip(),
                age=int(body["age"]) if str(body.get("age", "")).isdigit() else None,
                college_id=college.id if college else None,
                college_name_raw=college.official_name if college else "Independent / Alumni",
                city=college.city if college else (str(body.get("city", "")).strip() or "Global"),
                state=college.state if college else (str(body.get("city", "")).strip() or "Global"),
                country=college.country if college else (str(body.get("country", "")).strip() or "India"),
                course=str(body.get("course", "")).strip() or "Independent",
                admission_year=None,
                graduation_year=grad_yr,
                academic_year=str(body.get("academic_year", "")).strip() or (f"Graduated {grad_yr}" if grad_yr else "Independent"),
                preferred_department=str(body.get("department", "")).strip() or "Campus Management",
                skills=skills or ["Leadership"],
                email=str(body.get("email", "")).strip() or None,
                referral_code_used=str(body.get("referral_code", "")).strip().upper() or None,
                consented=True,
            )
            return web.json_response({"ok": True, "member_id": user.member_id, "message": f"Welcome! Member ID: {user.member_id}"})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)


async def handle_profile_update(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        if not user:
            return web.json_response({"ok": False, "error": "Not registered."}, status=404)
        if body.get("course"):
            user.course = str(body["course"]).strip()
        if body.get("academic_year"):
            user.academic_year = str(body["academic_year"]).strip()
        if body.get("department"):
            user.preferred_department = str(body["department"]).strip()
        await session.commit()
        return web.json_response({"ok": True, "message": "Profile updated."})


async def handle_opportunity_register(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    opp_id = body.get("opportunity_id", "")
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        if not user:
            return web.json_response({"ok": False, "error": "Not registered."}, status=404)
        exists = (
            await session.execute(
                select(EventRegistration).where(
                    EventRegistration.opportunity_id == opp_id,
                    EventRegistration.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if exists:
            return web.json_response({"ok": True, "message": "Already registered for this opportunity."})
        session.add(EventRegistration(opportunity_id=opp_id, user_id=user.id, status="REGISTERED"))
        await session.commit()
        return web.json_response({"ok": True, "message": "Registered successfully!"})


async def handle_safety_report(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        session.add(
            Complaint(
                reporter_user_id=user.id if user else None,
                reporter_telegram_id=tg_id,
                category=str(body.get("category", "Safety Concern")).strip(),
                description=str(body.get("description", "")).strip(),
                is_confidential=True,
                status="OPEN",
            )
        )
        await session.commit()
        return web.json_response({"ok": True, "message": "Confidential safety report submitted."})


async def handle_referral_poster(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        if not user:
            return web.json_response({"ok": False, "error": "Not registered."}, status=404)
        dash = await get_referral_dashboard(session, user)
    img = generate_referral_poster_bytes(dash["referral_link"], dash["referral_code"])
    return web.Response(
        body=img,
        content_type="image/jpeg",
        headers={"Content-Disposition": f'attachment; filename="decentralised_qr_{dash["referral_code"]}.jpg"'},
    )


async def handle_hackathon_participate(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        if not user:
            return web.json_response({"ok": False, "error": "Register first."}, status=404)
        try:
            part = await participate_in_hackathon(
                session, user=user, website_url=str(body.get("website_url", "")).strip()
            )
            return web.json_response(
                {
                    "ok": True,
                    "hackathon_code": part.hackathon_code,
                    "message": f"Hackathon ID ready: {part.hackathon_code}",
                }
            )
        except ValueError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)


async def handle_hackathon_enter(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    async with get_db_session() as session:
        voter = await get_user_by_telegram_id(session, tg_id)
        try:
            part, owner = await submit_hackathon_code_entry(
                session,
                voter_telegram_id=tg_id,
                voter_name=voter.full_name if voter else "Telegram User",
                voter_user=voter,
                hackathon_code=str(body.get("hackathon_code", "")),
            )
            return web.json_response(
                {"ok": True, "message": f"Entered {part.hackathon_code} ({owner.full_name})!"}
            )
        except ValueError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)


async def handle_network_dismiss(request: web.Request) -> web.Response:
    tg_id = await _resolve_tg_id(request)
    if not tg_id:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    body = await request.json()
    mem_id = body.get("membership_id", "")
    async with get_db_session() as session:
        actor = await get_user_by_telegram_id(session, tg_id)
        active = await get_user_active_membership(session, actor.id) if actor else None
        if not active or not is_community_leader_or_permitted(active[0], active[1], actor.id, "manage_roles"):
            return web.json_response({"ok": False, "error": "Only the Community Leader or authorized officer can remove members."}, status=403)
        await remove_or_leave_community(session, membership_id=mem_id, status="DISMISSED")
        return web.json_response({"ok": True, "message": "Member removed from community."})


def create_webapp() -> web.Application:
    app = web.Application(middlewares=[cors_middleware])
    app.router.add_get("/", handle_app_page)
    app.router.add_get("/app", handle_app_page)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/api/me", handle_me)
    app.router.add_post("/api/register", handle_register)
    app.router.add_post("/api/profile/update", handle_profile_update)
    app.router.add_post("/api/opportunities/register", handle_opportunity_register)
    app.router.add_post("/api/safety/report", handle_safety_report)
    app.router.add_get("/api/referral-poster", handle_referral_poster)
    app.router.add_post("/api/hackathon/participate", handle_hackathon_participate)
    app.router.add_post("/api/hackathon/enter", handle_hackathon_enter)
    app.router.add_post("/api/network/join", handle_network_join)
    app.router.add_post("/api/network/create", handle_network_create)
    app.router.add_post("/api/network/update", handle_network_update)
    app.router.add_post("/api/network/request", handle_network_request)
    app.router.add_post("/api/network/role", handle_network_role)
    app.router.add_post("/api/network/dismiss", handle_network_dismiss)
    app.router.add_post("/api/network/leave", handle_network_leave)
    app.router.add_get("/api/colleges", handle_colleges)
    return app


async def start_webapp_background(host: str = "0.0.0.0", port: int = 8080) -> web.AppRunner:
    await init_db()
    runner = web.AppRunner(create_webapp())
    await runner.setup()
    site = web.TCPSite(runner, host, port)
    await site.start()
    return runner


if __name__ == "__main__":
    web.run_app(create_webapp(), host="0.0.0.0", port=8080)

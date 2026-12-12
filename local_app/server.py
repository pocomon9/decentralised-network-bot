"""
Local-only Management App for Decentralised Network (127.0.0.1:4444).
Never exposed publicly; lets the owner view/edit colleges, members, applications,
referrals, communities, opportunities, and sync data to the private GitHub repo.
"""
import asyncio
import json
import sys
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from sqlalchemy import func, select
from config.settings import get_settings
from database.connection import get_db_session, init_db
from database.models.core import (
    Application,
    AuditLog,
    Branch,
    College,
    Community,
    CommunityMembership,
    Complaint,
    MemberSkill,
    Opportunity,
    Referral,
    User,
)
from services.colleges import normalize_college_name, refresh_college_cache
from services.communities import approve_branch_and_community
from services.github_sync import GitHubDataSync
from services.hackathon import get_hackathon_overview
from services.network import (
    eliminate_community_and_dismiss_members,
    enforce_15_day_elimination_policy,
    review_join_request,
)
from services.notifications import create_opportunity, notify_logtst_admin_bot, send_targeted_announcement
from services.permissions import record_audit_log
from services.referrals import review_referral
from services.registration import register_student

HTML_PATH = Path(__file__).parent / "index.html"
HOST = "127.0.0.1"
PORT = 4444


def _fmt_dt(dt) -> str:
    if not dt:
        return "-"
    try:
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(dt)


async def fetch_overview() -> dict:
    await init_db()
    async with get_db_session() as session:
        stats = {
            "users": (await session.execute(select(func.count(User.id)).where(User.deleted_at.is_(None)))).scalar_one(),
            "colleges": (await session.execute(select(func.count(College.id)).where(College.deleted_at.is_(None)))).scalar_one(),
            "branches": (await session.execute(select(func.count(Branch.id)).where(Branch.is_active.is_(True)))).scalar_one(),
            "applications": (await session.execute(select(func.count(Application.id)))).scalar_one(),
            "referrals": (await session.execute(select(func.count(Referral.id)))).scalar_one(),
            "communities": (await session.execute(select(func.count(Community.id)).where(Community.deleted_at.is_(None)))).scalar_one(),
            "safety_open": (await session.execute(select(func.count(Complaint.id)).where(Complaint.status == "OPEN"))).scalar_one(),
        }

        all_users = (
            await session.execute(
                select(User).where(User.deleted_at.is_(None)).order_by(User.created_at.desc()).limit(250)
            )
        ).scalars().all()
        user_map = {u.id: u for u in all_users}

        all_skills = (await session.execute(select(MemberSkill))).scalars().all()
        skills_map: dict[str, list[str]] = {}
        for sk in all_skills:
            skills_map.setdefault(sk.user_id, []).append(sk.skill_name)

        all_refs = (await session.execute(select(Referral))).scalars().all()
        ref_stats: dict[str, dict] = {}
        for r in all_refs:
            st = ref_stats.setdefault(r.referrer_user_id, {"total": 0, "successful": 0, "pending": 0, "colleges": set()})
            st["total"] += 1
            if r.status == "SUCCESSFUL":
                st["successful"] += 1
                ref_user = user_map.get(r.referrer_user_id)
                if r.referred_college_id and (not ref_user or r.referred_college_id != ref_user.college_id):
                    st["colleges"].add(r.referred_college_id)
            elif r.status in {"REGISTERED", "APPLICATION_INCOMPLETE", "PENDING_VERIFICATION"}:
                st["pending"] += 1

        users = [
            {
                "id": u.id,
                "member_id": u.member_id,
                "full_name": u.full_name,
                "age": u.age,
                "email": u.email or "-",
                "telegram_user_id": u.telegram_user_id,
                "telegram_username": f"@{u.telegram_username}" if u.telegram_username else "-",
                "college": u.college_name_raw,
                "location": f"{u.city}, {u.state}, {u.country}",
                "course": f"{u.course} ({u.academic_year})".strip(),
                "department": u.preferred_department,
                "skills": ", ".join(skills_map.get(u.id, [])) or "-",
                "referral_code": u.referral_code,
                "referred_by": (
                    f"{user_map[u.referred_by_user_id].full_name} ({user_map[u.referred_by_user_id].member_id})"
                    if u.referred_by_user_id and u.referred_by_user_id in user_map
                    else "-"
                ),
                "ref_total": ref_stats.get(u.id, {}).get("total", 0),
                "ref_successful": ref_stats.get(u.id, {}).get("successful", 0),
                "ref_pending": ref_stats.get(u.id, {}).get("pending", 0),
                "ref_colleges": len(ref_stats.get(u.id, {}).get("colleges", set())),
                "role": u.role,
                "created_at": _fmt_dt(u.created_at),
            }
            for u in all_users
        ]

        colleges_rows = (
            await session.execute(
                select(College).where(College.deleted_at.is_(None)).order_by(College.created_at.desc()).limit(150)
            )
        ).scalars().all()
        college_map = {c.id: c for c in colleges_rows}

        colleges = [
            {
                "id": c.id,
                "college_code": c.college_code,
                "official_name": c.official_name,
                "city": c.city,
                "state": c.state,
                "country": c.country,
                "branch_status": c.branch_status,
            }
            for c in colleges_rows
        ]

        comms_rows = (
            await session.execute(
                select(Community).where(Community.deleted_at.is_(None)).order_by(Community.created_at.desc()).limit(150)
            )
        ).scalars().all()
        comm_map = {cm.id: cm for cm in comms_rows}

        mem_counts_rows = (
            await session.execute(
                select(CommunityMembership.community_id, func.count(CommunityMembership.id))
                .where(CommunityMembership.status == "APPROVED")
                .group_by(CommunityMembership.community_id)
            )
        ).all()
        active_mem_map = {cid: cnt for cid, cnt in mem_counts_rows}

        communities = []
        now_utc = datetime.now(timezone.utc)
        for cm in comms_rows:
            c_at = cm.created_at.replace(tzinfo=timezone.utc) if cm.created_at and cm.created_at.tzinfo is None else cm.created_at
            age_days = max(0, (now_utc - c_at).days) if c_at else 0
            act_cnt = active_mem_map.get(cm.id, 0)
            communities.append(
                {
                    "id": cm.id,
                    "community_code": cm.community_code or "-",
                    "name": cm.name,
                    "platform": cm.platform,
                    "invite_link": cm.invite_link,
                    "status": cm.status,
                    "member_count": act_cnt,
                    "age_days": age_days,
                    "at_risk": cm.status != "ELIMINATED" and act_cnt < 30,
                    "created_at": _fmt_dt(cm.created_at),
                }
            )

        apps_rows = (
            await session.execute(select(Application).order_by(Application.created_at.desc()).limit(100))
        ).scalars().all()

        # Fetch any missing users/colleges/communities referenced by applications
        apps = []
        for a in apps_rows:
            u = user_map.get(a.user_id) or (await session.execute(select(User).where(User.id == a.user_id))).scalar_one_or_none()
            col = college_map.get(a.college_id) or (await session.execute(select(College).where(College.id == a.college_id))).scalar_one_or_none()
            cm = (comm_map.get(a.community_id) if a.community_id else None) or (
                (await session.execute(select(Community).where(Community.id == a.community_id))).scalar_one_or_none()
                if a.community_id
                else None
            )
            apps.append({
                "id": a.id,
                "status": a.status,
                "motivation": a.motivation,
                "review_reason": a.review_reason or "",
                "created_at": _fmt_dt(a.created_at),
                "member_id": u.member_id if u else "-",
                "applicant_name": u.full_name if u else "-",
                "applicant_email": (u.email or "-") if u else "-",
                "applicant_telegram": (
                    f"{u.telegram_user_id} (@{u.telegram_username})" if (u and u.telegram_username)
                    else (str(u.telegram_user_id) if u else "-")
                ),
                "college_name": col.official_name if col else "-",
                "college_location": f"{col.city}, {col.state}, {col.country}" if col else "-",
                "community_name": cm.name if cm else "Not submitted yet",
                "community_platform": cm.platform if cm else "-",
                "community_link": cm.invite_link if cm else "",
                "ref_total": ref_stats.get(a.user_id, {}).get("total", 0),
                "ref_successful": ref_stats.get(a.user_id, {}).get("successful", 0),
                "ref_colleges": len(ref_stats.get(a.user_id, {}).get("colleges", set())),
            })

        refs_rows = (
            await session.execute(select(Referral).order_by(Referral.created_at.desc()).limit(100))
        ).scalars().all()
        refs = []
        for r in refs_rows:
            u1 = user_map.get(r.referrer_user_id) or (await session.execute(select(User).where(User.id == r.referrer_user_id))).scalar_one_or_none()
            u2 = user_map.get(r.referred_user_id) or (await session.execute(select(User).where(User.id == r.referred_user_id))).scalar_one_or_none()
            col = (
                college_map.get(r.referred_college_id)
                or (await session.execute(select(College).where(College.id == r.referred_college_id))).scalar_one_or_none()
                if r.referred_college_id else None
            )
            refs.append({
                "id": r.id,
                "referrer": f"{u1.full_name} ({u1.member_id})" if u1 else r.referrer_user_id[:8],
                "referred": f"{u2.full_name} ({u2.member_id})" if u2 else r.referred_user_id[:8],
                "college": col.official_name if col else "-",
                "status": r.status,
                "flag_reason": r.flag_reason or "-",
                "created_at": _fmt_dt(r.created_at),
            })

        opps = [
            {
                "id": o.id, "category": o.category, "title": o.title,
                "status": o.status, "description": o.description,
                "eligibility": o.eligibility, "registration_info": o.registration_info,
                "start_date": o.start_date or "-", "end_date": o.end_date or "-",
            }
            for o in (await session.execute(select(Opportunity).where(Opportunity.deleted_at.is_(None)).order_by(Opportunity.created_at.desc()).limit(50))).scalars().all()
        ]
        reports = [
            {
                "id": rp.id, "category": rp.category, "description": rp.description,
                "status": rp.status, "resolution_notes": rp.resolution_notes or "",
                "created_at": _fmt_dt(rp.created_at),
            }
            for rp in (await session.execute(select(Complaint).order_by(Complaint.created_at.desc()).limit(50))).scalars().all()
        ]
        audit_logs = [
            {
                "time": _fmt_dt(lg.created_at), "actor": lg.actor_telegram_id,
                "action": lg.action, "target": f"{lg.target_type}:{lg.target_id[:8]}",
                "details": lg.details,
            }
            for lg in (await session.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(50))).scalars().all()
        ]

    return {
        "stats": stats,
        "users": users,
        "colleges": colleges,
        "communities": communities,
        "applications": apps,
        "referrals": refs,
        "opportunities": opps,
        "safety_reports": reports,
        "audit_logs": audit_logs,
        "hackathon": await get_hackathon_overview(session),
    }


async def handle_mutation(action: str, payload: dict) -> dict:
    settings = get_settings()
    admin_id = settings.super_admin_ids[0] if settings.super_admin_ids else 1
    async with get_db_session() as session:
        if action == "add_college":
            name = payload["official_name"].strip()
            count = (await session.execute(select(func.count(College.id)))).scalar_one()
            c = College(
                college_code=f"COL-LOC-{count + 1:05d}",
                official_name=name,
                normalized_name=normalize_college_name(name),
                city=payload["city"].strip(),
                state=payload["state"].strip(),
                country=payload["country"].strip(),
                branch_status=payload.get("branch_status", "AVAILABLE"),
            )
            session.add(c)
            await session.commit()
            await refresh_college_cache(session)
            return {"ok": True, "message": f"Added {name}"}

        if action == "update_college_status":
            c = (await session.execute(select(College).where(College.id == payload["id"]))).scalar_one()
            c.branch_status = payload["branch_status"]
            if c.branch_status in {"AVAILABLE", "RECRUITMENT_REOPENED", "INACTIVE"}:
                active_branches = (
                    await session.execute(
                        select(Branch).where(Branch.college_id == c.id, Branch.is_active.is_(True))
                    )
                ).scalars().all()
                for b in active_branches:
                    b.is_active = False
                    b.status = "INACTIVE"
                    b.ended_at = datetime.now(timezone.utc)
            await session.commit()
            await refresh_college_cache(session)
            return {"ok": True, "message": "College status updated"}

        if action == "run_15day_elimination":
            dismissed = await enforce_15_day_elimination_policy(session)
            return {"ok": True, "message": f"15-day check complete: {len(dismissed)} member(s) dismissed from <30-member communities."}

        if action == "eliminate_community":
            cm = (await session.execute(select(Community).where(Community.id == payload["id"]))).scalar_one()
            dismissed = await eliminate_community_and_dismiss_members(session, cm)
            return {"ok": True, "message": f"Eliminated {cm.name} and dismissed {len(dismissed)} member(s)."}

        if action == "review_community_request":
            _, cm, _ = await review_join_request(
                session,
                actor_user=None,
                membership_id=payload["membership_id"],
                decision=payload["decision"],
                is_super_admin=True,
            )
            return {"ok": True, "message": f"Updated join request in {cm.name}."}

        if action == "approve_application":
            await approve_branch_and_community(
                session, application_id=payload["id"], admin_telegram_id=admin_id
            )
            return {"ok": True, "message": "Application approved & branch confirmed"}

        if action == "reject_application":
            app = (await session.execute(select(Application).where(Application.id == payload["id"]))).scalar_one()
            reason = (payload.get("reason") or "Rejected by Central Management.").strip()
            app.status = "REJECTED"
            app.review_reason = reason
            app.reviewed_at = datetime.now(timezone.utc)
            col = (await session.execute(select(College).where(College.id == app.college_id))).scalar_one_or_none()
            if col:
                col.branch_status = "AVAILABLE"
            active_branches = (
                await session.execute(
                    select(Branch).where(Branch.college_id == app.college_id, Branch.is_active.is_(True))
                )
            ).scalars().all()
            for b in active_branches:
                b.is_active = False
                b.status = "INACTIVE"
                b.ended_at = datetime.now(timezone.utc)
            if app.community_id:
                cm = (await session.execute(select(Community).where(Community.id == app.community_id))).scalar_one_or_none()
                if cm:
                    cm.status = "REJECTED"
            await record_audit_log(session, admin_id, "REJECT_APPLICATION", "application", app.id, reason)
            await session.commit()
            await refresh_college_cache(session)
            return {"ok": True, "message": "Application rejected and college reopened."}

        if action == "delete_application":
            app = (await session.execute(select(Application).where(Application.id == payload["id"]))).scalar_one()
            await session.delete(app)
            await record_audit_log(session, admin_id, "DELETE_APPLICATION", "application", payload["id"], "Deleted from console")
            await session.commit()
            return {"ok": True, "message": "Application removed."}

        if action == "add_member":
            u = await register_student(
                session,
                telegram_user_id=int(payload["telegram_user_id"]),
                telegram_username=payload.get("telegram_username") or None,
                full_name=payload["full_name"],
                age=int(payload["age"]) if payload.get("age") else None,
                college_id=None,
                college_name_raw=payload["college"],
                city=payload.get("city", "-"),
                state=payload.get("state", "-"),
                country=payload.get("country", "India"),
                course=payload.get("course", "BTech"),
                admission_year=None,
                graduation_year=None,
                academic_year=payload.get("academic_year", "1st Year"),
                preferred_department=payload.get("department", "Campus Management"),
                skills=[s.strip() for s in payload.get("skills", "").split(",") if s.strip()] or ["General"],
                email=payload.get("email") or None,
                consented=True,
            )
            return {"ok": True, "message": f"Added member {u.member_id}"}

        if action == "update_member_role":
            u = (await session.execute(select(User).where(User.id == payload["id"]))).scalar_one()
            old_role = u.role
            u.role = payload["role"]
            await record_audit_log(
                session, admin_id, "UPDATE_MEMBER_ROLE", "user", u.id, f"{old_role} -> {u.role}"
            )
            await session.commit()
            return {"ok": True, "message": f"Updated {u.full_name} to {u.role}"}

        if action == "remove_member":
            u = (await session.execute(select(User).where(User.id == payload["id"]))).scalar_one()
            u.deleted_at = datetime.now(timezone.utc)
            u.is_active = False
            u.telegram_user_id = -int(datetime.now(timezone.utc).timestamp() * 1000)
            # Deactivate any active branch led by this member and reopen the college
            led_branches = (
                await session.execute(select(Branch).where(Branch.leader_user_id == u.id, Branch.is_active.is_(True)))
            ).scalars().all()
            for b in led_branches:
                b.is_active = False
                b.status = "INACTIVE"
                b.ended_at = datetime.now(timezone.utc)
                col = (await session.execute(select(College).where(College.id == b.college_id))).scalar_one_or_none()
                if col:
                    col.branch_status = "AVAILABLE"
            await record_audit_log(
                session, admin_id, "REMOVE_MEMBER", "user", u.id, f"Removed {u.member_id} ({u.full_name})"
            )
            await session.commit()
            await refresh_college_cache(session)
            return {"ok": True, "message": f"Removed {u.full_name}"}

        if action == "review_referral":
            await review_referral(
                session,
                referral_id=payload["id"],
                reviewer_telegram_id=admin_id,
                decision=payload["decision"],
                reason=payload.get("reason", "Reviewed in Local Admin App"),
            )
            return {"ok": True, "message": f"Referral marked {payload['decision']}"}

        if action == "sync_github":
            sync = GitHubDataSync()
            if not sync.is_configured:
                return {"ok": False, "message": "Set GITHUB_TOKEN and GITHUB_DATA_REPO in .env first."}
            overview = await fetch_overview()
            ok = await sync.put_json_file(
                "data/network_snapshot.json", overview, "chore(local-admin): sync Decentralised Network snapshot"
            )
            return {"ok": ok, "message": "Synced to private GitHub repo!" if ok else "GitHub sync failed."}

        if action == "ping_logtst":
            await notify_logtst_admin_bot(payload.get("message", "Local Admin App heartbeat OK."))
            return {"ok": True, "message": "Update sent to @Logtst_bot"}

        if action == "update_community_status":
            cm = (await session.execute(select(Community).where(Community.id == payload["id"]))).scalar_one()
            cm.status = payload["status"]
            await record_audit_log(session, admin_id, "UPDATE_COMMUNITY_STATUS", "community", cm.id, cm.status)
            await session.commit()
            return {"ok": True, "message": f"Community {cm.name} -> {cm.status}"}

        if action == "create_opportunity":
            opp = await create_opportunity(
                session,
                admin_telegram_id=admin_id,
                category=payload["category"],
                title=payload["title"],
                description=payload["description"],
                eligibility=payload.get("eligibility", "All registered members"),
                registration_info=payload.get("registration_info", "Check bot announcements"),
                start_date=payload.get("start_date") or None,
                end_date=payload.get("end_date") or None,
                status=payload.get("status", "REGISTRATION_OPEN"),
            )
            return {"ok": True, "message": f"Published opportunity: {opp.title}"}

        if action == "update_opportunity_status":
            opp = (await session.execute(select(Opportunity).where(Opportunity.id == payload["id"]))).scalar_one()
            opp.status = payload["status"]
            await record_audit_log(session, admin_id, "UPDATE_OPPORTUNITY_STATUS", "opportunity", opp.id, opp.status)
            await session.commit()
            return {"ok": True, "message": f"Opportunity {opp.title} -> {opp.status}"}

        if action == "send_announcement":
            main_bot = Bot(token=settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
            try:
                ann = await send_targeted_announcement(
                    session,
                    admin_telegram_id=admin_id,
                    title=payload["title"],
                    body=payload["body"],
                    target_audience=payload.get("target_audience", "ALL"),
                    bot=main_bot,
                )
            finally:
                await main_bot.session.close()
            return {"ok": True, "message": f"Announcement delivered to {ann.sent_count} member(s)!"}

        if action == "update_safety_status":
            rp = (await session.execute(select(Complaint).where(Complaint.id == payload["id"]))).scalar_one()
            rp.status = payload["status"]
            if payload.get("notes"):
                rp.resolution_notes = payload["notes"]
            await record_audit_log(session, admin_id, "UPDATE_SAFETY_REPORT", "complaint", rp.id, rp.status)
            await session.commit()
            return {"ok": True, "message": f"Safety report -> {rp.status}"}

        if action == "delete_college":
            c = (await session.execute(select(College).where(College.id == payload["id"]))).scalar_one()
            c.deleted_at = datetime.now(timezone.utc)
            await record_audit_log(session, admin_id, "DELETE_COLLEGE", "college", c.id, c.official_name)
            await session.commit()
            await refresh_college_cache(session)
            return {"ok": True, "message": f"Removed college {c.official_name}"}

    return {"ok": False, "message": "Unknown action"}


class LocalAdminHandler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, data: dict) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/overview":
            data = asyncio.run(fetch_overview())
            self._send_json(200, data)
            return
        if path in ("/", "/index.html"):
            html = HTML_PATH.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return
        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/action":
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            try:
                res = asyncio.run(handle_mutation(body.get("action", ""), body.get("payload", {})))
                self._send_json(200, res)
            except Exception as exc:
                self._send_json(400, {"ok": False, "message": str(exc)})
            return
        self._send_json(404, {"error": "Not found"})


def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), LocalAdminHandler)
    print(f"Decentralised Network Local Admin App running on http://{HOST}:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()

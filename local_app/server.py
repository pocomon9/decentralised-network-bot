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

from sqlalchemy import func, select
from config.settings import get_settings
from database.connection import get_db_session, init_db
from database.models.core import (
    Application,
    Branch,
    College,
    Community,
    Complaint,
    MemberSkill,
    Opportunity,
    Referral,
    User,
)
from services.colleges import normalize_college_name, refresh_college_cache
from services.communities import approve_branch_and_community
from services.github_sync import GitHubDataSync
from services.notifications import notify_logtst_admin_bot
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

        communities = [
            {
                "id": cm.id,
                "name": cm.name,
                "platform": cm.platform,
                "invite_link": cm.invite_link,
                "status": cm.status,
                "member_count": cm.social_member_count,
                "created_at": _fmt_dt(cm.created_at),
            }
            for cm in comms_rows
        ]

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
            }
            for o in (await session.execute(select(Opportunity).order_by(Opportunity.created_at.desc()).limit(50))).scalars().all()
        ]
        reports = [
            {
                "id": rp.id, "category": rp.category, "description": rp.description,
                "status": rp.status, "created_at": _fmt_dt(rp.created_at),
            }
            for rp in (await session.execute(select(Complaint).order_by(Complaint.created_at.desc()).limit(50))).scalars().all()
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
            await session.commit()
            await refresh_college_cache(session)
            return {"ok": True, "message": "College status updated"}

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
            if col and col.branch_status == "NOMINEE_UNDER_REVIEW":
                col.branch_status = "AVAILABLE"
            if app.community_id:
                cm = (await session.execute(select(Community).where(Community.id == app.community_id))).scalar_one_or_none()
                if cm:
                    cm.status = "REJECTED"
            await record_audit_log(session, admin_id, "REJECT_APPLICATION", "application", app.id, reason)
            await session.commit()
            return {"ok": True, "message": "Application rejected and college reopened."}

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
            await record_audit_log(
                session, admin_id, "REMOVE_MEMBER", "user", u.id, f"Removed {u.member_id} ({u.full_name})"
            )
            await session.commit()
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

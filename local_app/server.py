"""
Local-only Management App for Decentralised Network (127.0.0.1:4444).
Never exposed publicly; lets the owner view/edit colleges, members, applications,
referrals, communities, opportunities, and sync data to the private GitHub repo.
"""
import asyncio
import json
import os
import sys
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
    Opportunity,
    Referral,
    User,
)
from services.colleges import normalize_college_name
from services.communities import approve_branch_and_community
from services.github_sync import GitHubDataSync
from services.notifications import notify_logtst_admin_bot
from services.referrals import review_referral

HTML_PATH = Path(__file__).parent / "index.html"
HOST = "127.0.0.1"
PORT = 4444


async def fetch_overview() -> dict:
    await init_db()
    async with get_db_session() as session:
        stats = {
            "users": (await session.execute(select(func.count(User.id)))).scalar_one(),
            "colleges": (await session.execute(select(func.count(College.id)))).scalar_one(),
            "branches": (await session.execute(select(func.count(Branch.id)).where(Branch.is_active.is_(True)))).scalar_one(),
            "applications": (await session.execute(select(func.count(Application.id)))).scalar_one(),
            "referrals": (await session.execute(select(func.count(Referral.id)))).scalar_one(),
            "communities": (await session.execute(select(func.count(Community.id)))).scalar_one(),
            "safety_open": (await session.execute(select(func.count(Complaint.id)).where(Complaint.status == "OPEN"))).scalar_one(),
        }
        users = [
            {
                "id": u.id, "member_id": u.member_id, "full_name": u.full_name,
                "college": u.college_name_raw, "city": u.city, "state": u.state,
                "country": u.country, "role": u.role, "telegram_user_id": u.telegram_user_id,
            }
            for u in (await session.execute(select(User).order_by(User.created_at.desc()).limit(100))).scalars().all()
        ]
        colleges = [
            {
                "id": c.id, "college_code": c.college_code, "official_name": c.official_name,
                "city": c.city, "state": c.state, "country": c.country, "branch_status": c.branch_status,
            }
            for c in (await session.execute(select(College).order_by(College.created_at.desc()).limit(100))).scalars().all()
        ]
        apps = [
            {
                "id": a.id, "user_id": a.user_id, "college_id": a.college_id,
                "community_id": a.community_id, "status": a.status, "motivation": a.motivation,
            }
            for a in (await session.execute(select(Application).order_by(Application.created_at.desc()).limit(100))).scalars().all()
        ]
        refs = [
            {
                "id": r.id, "referrer_user_id": r.referrer_user_id,
                "referred_user_id": r.referred_user_id, "status": r.status, "flag_reason": r.flag_reason,
            }
            for r in (await session.execute(select(Referral).order_by(Referral.created_at.desc()).limit(100))).scalars().all()
        ]
        opps = [
            {
                "id": o.id, "category": o.category, "title": o.title,
                "status": o.status, "description": o.description,
            }
            for o in (await session.execute(select(Opportunity).order_by(Opportunity.created_at.desc()).limit(50))).scalars().all()
        ]
        reports = [
            {
                "id": rp.id, "category": rp.category, "description": rp.description, "status": rp.status,
            }
            for rp in (await session.execute(select(Complaint).order_by(Complaint.created_at.desc()).limit(50))).scalars().all()
        ]
    return {
        "stats": stats,
        "users": users,
        "colleges": colleges,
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
            return {"ok": True, "message": f"Added {name}"}

        if action == "update_college_status":
            c = (await session.execute(select(College).where(College.id == payload["id"]))).scalar_one()
            c.branch_status = payload["branch_status"]
            await session.commit()
            return {"ok": True, "message": "College status updated"}

        if action == "approve_application":
            await approve_branch_and_community(
                session, application_id=payload["id"], admin_telegram_id=admin_id
            )
            return {"ok": True, "message": "Application approved & branch confirmed"}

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

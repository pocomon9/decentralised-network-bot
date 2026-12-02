import json
import re
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.core import (
    College,
    CollegeAlias,
    Department,
    Permission,
    PolicyVersion,
    Role,
    Skill,
)

WORLD_COLLEGES_FILE = Path(__file__).parent / "world_colleges.json"

ROLES = [
    ("Super Admin", "Full system access, top-level permissions, and central admin management."),
    ("Central Management", "Manage applications, verify communities, confirm leadership, publish announcements."),
    ("Regional Coordinator", "Manage assigned region and review regional applications where authorized."),
    ("Campus Leader", "Manage own affiliated campus community, team, and local updates."),
    ("Campus Management Team", "Authorized local operations and event coordination."),
    ("Media Team", "Authorized promotion, content, and community publicity."),
    ("Technical Team", "Authorized technical projects and resources."),
    ("Individual Member", "Personal profile, referrals, and public network opportunities."),
]

ROLE_PERMISSIONS = {
    "Super Admin": [
        "admin.full", "admin.roles.manage", "admin.audit.view",
        "college.manage", "community.approve", "leader.approve",
        "referral.review", "announcement.send", "opportunity.manage",
        "policy.manage", "safety.manage",
    ],
    "Central Management": [
        "admin.dashboard", "admin.audit.view", "college.manage",
        "community.approve", "leader.approve", "referral.review",
        "announcement.send", "opportunity.manage", "policy.manage",
        "safety.manage",
    ],
    "Regional Coordinator": [
        "admin.dashboard", "college.manage.region", "community.review.region",
        "referral.review.region", "announcement.send.region", "safety.review.region",
    ],
    "Campus Leader": [
        "community.manage.own", "team.manage.own", "service.apply.own",
    ],
    "Campus Management Team": ["community.view.own", "team.view.own"],
    "Media Team": ["community.view.own", "team.view.own"],
    "Technical Team": ["community.view.own", "team.view.own"],
    "Individual Member": ["profile.own", "referral.own", "safety.report"],
}

DEPARTMENTS = [
    ("Campus Management", "Team coordination, campus operations, event organization, member coordination, leadership assistance."),
    ("Media & Promotion", "Social media, content writing, graphic design, video editing, marketing, PR, community growth."),
    ("Technical", "Web3, blockchain, web/app dev, Python, Java, C++, JS, AI/ML, cybersecurity, UI/UX."),
]

SKILLS_BY_DEPT = {
    "Campus Management": [
        "Operations", "Campus Management", "Team Coordination",
        "Event Management", "Community Building", "Leadership Support",
    ],
    "Media & Promotion": [
        "Social Media", "Content Writing", "Graphic Design",
        "Video Editing", "Marketing", "Public Relations", "Community Growth",
    ],
    "Technical": [
        "Web3", "Blockchain", "Web Development", "App Development",
        "Python", "Java", "C++", "JavaScript", "AI/ML",
        "Cybersecurity", "UI/UX", "Other Programming Languages",
    ],
}

POLICIES = [
    ("about", "About Decentralised Network",
     "Decentralised Network is an inter-college student network connecting independent student communities across colleges, universities, cities, and countries.\n\nPhilosophy: Independent Communities. Shared Opportunities."),
    ("structure", "Network Structure",
     "Each college may host one active officially affiliated community. Local leaders manage local activities independently while Central Management maintains network standards, affiliation, and global opportunities."),
    ("general_member", "General Member Guidelines",
     "Provide accurate information, respect all members, follow assigned responsibilities, avoid spam/impersonation/harassment, protect private information, and obtain consent before collecting or sharing data."),
    ("campus_leader", "Campus Leader Guidelines",
     "Campus Leaders must establish an independent campus community, organize a team, complete the 3-college referral requirement, collect student data with consent, coordinate local activities, and protect member safety."),
    ("campus_management", "Campus Management Guidelines",
     "Campus Management teams coordinate operations, events, and member onboarding fairly, respecting member privacy and community rules."),
    ("media_promotion", "Media & Promotion Guidelines",
     "Media teams must represent the community and Decentralised Network accurately without misrepresenting partnerships or making unauthorized official claims."),
    ("technical_team", "Technical Team Guidelines",
     "Technical teams collaborate on open-source, hackathons, Web3, AI/ML, and security initiatives while upholding responsible engineering and data privacy."),
    ("community_creation", "Community Creation Guidelines",
     "Communities may operate on WhatsApp, Telegram, or Discord with their own name, logo, and rules, subject to central verification of college association and authenticity."),
    ("data_collection", "Student Data Collection Guidelines",
     "Never collect student data without explaining what is collected, why, who accesses it, and how to request correction or deletion. Never expose private emails, phone numbers, or member lists."),
    ("referral_rules", "Referral Rules",
     "Nominees need 3 verified referrals from 3 distinct colleges (excluding their own). Self-referrals, duplicate accounts, reciprocal referrals (A<->B), and referral rings/cycles are excluded."),
    ("community_management", "Community Management Guidelines",
     "One active confirmed branch per college. Communities must not misrepresent partnerships. Serious violations may trigger an affiliation review."),
    ("code_of_conduct", "Code of Conduct",
     "Prohibited: harassment, bullying, exploitation, fraud, scams, impersonation, referral manipulation, unauthorized data collection, disclosing confidential info, spam, and false leadership claims."),
    ("privacy_policy", "Privacy Policy",
     "We collect only necessary registration, academic, and community data with explicit consent. Private contact info is never shown in public college or community directories."),
    ("disciplinary_policy", "Disciplinary Policy",
     "Reports are reviewed fairly with evidence and an opportunity to respond. Actions range from warnings and role removal to suspension or termination of affiliation."),
    ("appeal_process", "Appeal Process",
     "Members or leaders may submit an appeal or reconsideration request to Central Management with supporting context."),
    ("safety_protection", "Member Safety, Protection & Leader Responsibility",
     "Every member deserves a safe, respectful community. Leaders must take all safety reports seriously, protect confidentiality, prevent retaliation, and escalate serious incidents to Central Management. Emergency Disclaimer: This bot is not an emergency service — in immediate danger, contact local emergency services first."),
    ("faq", "Frequently Asked Questions",
     "Q: How long does branch review take?\nA: Estimated 3-7 days (not a guaranteed deadline).\n\nQ: How do we apply for a Community Admin Dashboard or Student Portal?\nA: After your branch is confirmed, contact the Network Manager at https://t.me/dhruv2424."),
]


def normalize_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


async def seed_base_metadata(session: AsyncSession) -> None:
    """Idempotently seed roles, permissions, departments, skills, and policies."""
    existing_roles = {r.name for r in (await session.execute(select(Role))).scalars().all()}
    for name, desc in ROLES:
        if name not in existing_roles:
            session.add(Role(name=name, description=desc))

    existing_perms = {
        (p.role_name, p.permission_key)
        for p in (await session.execute(select(Permission))).scalars().all()
    }
    for role_name, keys in ROLE_PERMISSIONS.items():
        for key in keys:
            if (role_name, key) not in existing_perms:
                session.add(Permission(role_name=role_name, permission_key=key))

    existing_depts = {d.name for d in (await session.execute(select(Department))).scalars().all()}
    for name, desc in DEPARTMENTS:
        if name not in existing_depts:
            session.add(Department(name=name, description=desc))

    existing_skills = {s.name for s in (await session.execute(select(Skill))).scalars().all()}
    for dept, skills in SKILLS_BY_DEPT.items():
        for s in skills:
            if s not in existing_skills:
                session.add(Skill(name=s, category=dept))

    existing_policies = {p.section_key for p in (await session.execute(select(PolicyVersion))).scalars().all()}
    for key, title, content in POLICIES:
        if key not in existing_policies:
            session.add(PolicyVersion(section_key=key, version="1.0", title=title, content=content, is_active=True))

    await session.commit()


async def seed_colleges_from_json(session: AsyncSession, limit: Optional[int] = None) -> int:
    """Idempotently seed colleges from world_colleges.json."""
    if not WORLD_COLLEGES_FILE.exists():
        return 0

    existing_count = len((await session.execute(select(College.id).limit(1))).all())
    if existing_count > 0:
        return 0

    with open(WORLD_COLLEGES_FILE, "r", encoding="utf-8") as f:
        records = json.load(f)

    if limit is not None:
        records = records[:limit]

    added = 0
    for idx, rec in enumerate(records, start=1):
        cc = re.sub(r"[^A-Z]", "", rec["country"].upper())[:3] or "GLB"
        college = College(
            college_code=f"COL-{cc}-{idx:05d}",
            official_name=rec["official_name"][:255],
            normalized_name=normalize_text(rec["official_name"])[:255],
            city=rec["city"][:128],
            state=rec["state"][:128],
            country=rec["country"][:128],
            institution_type=rec.get("institution_type", "University/College")[:64],
            verification_status="VERIFIED",
            branch_status="AVAILABLE",
        )
        session.add(college)
        await session.flush()
        for alias in rec.get("aliases", []):
            session.add(
                CollegeAlias(
                    college_id=college.id,
                    alias_name=alias[:255],
                    normalized_alias=normalize_text(alias)[:255],
                )
            )
        added += 1

    await session.commit()
    return added

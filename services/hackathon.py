"""Current Hackathon service: Community-only Christmas/New Year Giftcard Networking Challenge."""

from __future__ import annotations

import secrets
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.core import Community, HackathonParticipant, HackathonVote, User
from services.network import get_user_active_membership

HACKATHON_TITLE = "Christmas & New Year Giftcard Networking Hackathon"
HACKATHON_1_DEADLINE = "January 10, 2027"
HACKATHON_2_TITLE = "Open-Source Weekend Fest"
HACKATHON_2_STATUS = "STARTING SOON"

HACKATHON_1_GUIDELINES_TEXT = (
    "📋 <b>Hackathon 1 — Official Guidelines</b>\n\n"
    "🛠 <b>1. What to Make (AI &amp; Vibe Coding Allowed!):</b>\n"
    "• Build a festive <b>Christmas &amp; New Year Greeting / Giftcard Website</b> (HTML/CSS/JS, React, or any stack).\n"
    "• <b>Vibe Coding &amp; AI Tools Allowed:</b> Use ChatGPT, Gemini, Claude, Cursor, Bolt, or v0 to design your site fast!\n"
    "• Host it free anywhere (GitHub Pages, Vercel, Netlify, etc.).\n\n"
    "🧩 <b>2. What Must Be on Your Website:</b>\n"
    "• Your <b>Unique Event ID</b> (e.g. <code>BL-EVT-1042</code>) displayed clearly.\n"
    "• A button/link to <code>https://t.me/DecentralisedCommunity_Bot?start=hakathon1</code>.\n\n"
    "📣 <b>3. What to Tell People:</b>\n"
    "• Share your Giftcard link with friends, classmates &amp; groups.\n"
    "• Tell them: <i>\"Open my Giftcard, tap the Baylight Bot link, click <b>Enter Someone's Hackathon ID</b>, and submit my ID!\"</i>\n\n"
    "⚖️ <b>4. Rules &amp; Judging:</b>\n"
    "• <b>To Participate:</b> You must be an active Community Member in <b>Your Network</b>.\n"
    "• <b>To Enter an ID:</b> Anyone on Telegram can enter 1 ID (no registration needed).\n"
    "• <b>Winners Decided:</b> <b>January 10, 2027</b> (Top Communities &amp; Top Individual Connectors)."
)

HACKATHON_REWARDS_TEXT = (
    "🏆 <b>Current Hackathon Rewards &amp; Perks — It's All About Connections!</b>\n\n"
    "🌐 <b>TRACK 1: Top Communities (Highest Combined Connections)</b>\n"
    "🥇 <b>#1 Winning Community:</b>\n"
    "• Community Bounty Prize Pool + Official Partner Spotlight across Baylight\n"
    "• <b>Sponsored Campus Event Support</b> &amp; Brand Collaborations\n"
    "• Priority Startup Incubation &amp; Inter-Campus Featured Status\n"
    "🏅 <b>Top 10 Communities:</b> Verified Chapter Spotlight &amp; Event Grants\n\n"
    "👤 <b>TRACK 2: Top Individual Builders (Highest Personal Connections)</b>\n"
    "🥇 <b>Grand Network Champion (1st Place):</b>\n"
    "• Bounty Prize Pool + Official Winner Certificate\n"
    "• Verified <b>Hackathon Champion</b> Badge on Member Pass\n"
    "• <b>Priority Access to Top Paid Roles</b> &amp; Featured Global Spotlight\n"
    "• Direct Fast-Track to Regional Coordinator / Central Leadership\n\n"
    "🔥 <b>Top 10 Connectors:</b>\n"
    "• <b>Priority Access to Top Paid Tech Roles</b>, Sponsorships &amp; Bounties\n"
    "• Exclusive Startup &amp; Web3/AI Incubation Mentorship\n"
    "• Official Recognition Certificates for LinkedIn &amp; Resume\n\n"
    "🚀 <b>Top 100 Builders:</b>\n"
    "• Early Priority Access to Paid Tech Roles &amp; Internships\n"
    "• Verified <b>Top 100 Builder</b> Badge + Exclusive Bounty Board Access\n"
    "• Official Certificate of Merit\n\n"
    "🌟 <b>Top 1,000 Builders:</b>\n"
    "• Verified <b>Baylight Contributor</b> Digital Credential\n"
    "• Early-Bird Invites to Paid Micro-Bounties, Workshops &amp; Hiring Drops\n\n"
    "💡 <i>Remember: It's all about connections! Early &amp; active community members build stronger "
    "Network Reputation — and your connections unlock better opportunities, paid roles, and leadership.</i>"
)


async def generate_unique_hackathon_code(session: AsyncSession) -> str:
    for _ in range(25):
        code = f"BL-EVT-{1000 + secrets.randbelow(9000)}"
        exists = (
            await session.execute(
                select(HackathonParticipant.id).where(HackathonParticipant.hackathon_code == code)
            )
        ).scalar_one_or_none()
        if not exists:
            return code
    return f"BL-EVT-{secrets.token_hex(3).upper()}"


async def migrate_legacy_hackathon_codes(session: AsyncSession) -> int:
    """Convert any existing DN-HACK-* codes to BL-EVT-* so no legacy code keeps 'HACK'."""
    rows = (
        await session.execute(
            select(HackathonParticipant).where(HackathonParticipant.hackathon_code.like("DN-HACK-%"))
        )
    ).scalars().all()
    changed = 0
    for part in rows:
        suffix = part.hackathon_code.replace("DN-HACK-", "", 1)
        candidate = f"BL-EVT-{suffix}"
        taken = (
            await session.execute(
                select(HackathonParticipant.id).where(HackathonParticipant.hackathon_code == candidate)
            )
        ).scalar_one_or_none()
        part.hackathon_code = await generate_unique_hackathon_code(session) if taken else candidate
        changed += 1
    if changed:
        await session.commit()
    return changed


async def get_hackathon_participant(
    session: AsyncSession, user_id: str
) -> Optional[HackathonParticipant]:
    return (
        await session.execute(
            select(HackathonParticipant).where(HackathonParticipant.user_id == user_id)
        )
    ).scalar_one_or_none()


async def participate_in_hackathon(
    session: AsyncSession,
    *,
    user: User,
    website_url: str = "",
) -> HackathonParticipant:
    """Register or update a community member's Hackathon participation & giftcard website URL."""
    active = await get_user_active_membership(session, user.id)
    if not active:
        raise ValueError(
            "Only active Community Members can participate in the Hackathon! "
            "Join or create a community in Your Network first."
        )
    _, comm = active
    part = await get_hackathon_participant(session, user.id)
    clean_url = website_url.strip()
    if clean_url and not clean_url.startswith(("http://", "https://")):
        clean_url = "https://" + clean_url

    if part:
        if clean_url:
            part.website_url = clean_url
            await session.commit()
            await session.refresh(part)
        return part

    code = await generate_unique_hackathon_code(session)
    part = HackathonParticipant(
        user_id=user.id,
        community_id=comm.id,
        hackathon_code=code,
        website_url=clean_url,
        score=0,
    )
    session.add(part)
    await session.commit()
    await session.refresh(part)
    return part


async def submit_hackathon_code_entry(
    session: AsyncSession,
    *,
    voter_telegram_id: int,
    voter_name: str = "Telegram User",
    voter_user: Optional[User] = None,
    hackathon_code: str,
) -> tuple[HackathonParticipant, User]:
    """Allow any user (registered or unregistered) to enter someone else's Unique Hackathon ID once."""
    code_clean = hackathon_code.strip().upper()
    part = (
        await session.execute(
            select(HackathonParticipant).where(func.upper(HackathonParticipant.hackathon_code) == code_clean)
        )
    ).scalar_one_or_none()
    if not part:
        raise ValueError(f"No Hackathon participant found with ID '{code_clean}'.")
    if voter_user and part.user_id == voter_user.id:
        raise ValueError("You cannot enter your own Unique Hackathon ID!")
    owner = (await session.execute(select(User).where(User.id == part.user_id))).scalar_one()
    if owner.telegram_user_id == voter_telegram_id:
        raise ValueError("You cannot enter your own Unique Hackathon ID!")

    existing_vote = (
        await session.execute(select(HackathonVote).where(HackathonVote.voter_telegram_id == voter_telegram_id))
    ).scalar_one_or_none()
    if existing_vote:
        raise ValueError("You have already submitted a Hackathon ID entry!")

    session.add(
        HackathonVote(
            voter_telegram_id=voter_telegram_id,
            voter_name=(voter_user.full_name if voter_user else voter_name) or "Telegram User",
            voter_user_id=voter_user.id if voter_user else None,
            participant_id=part.id,
        )
    )
    part.score += 1
    await session.commit()
    await session.refresh(part)
    return part, owner


async def get_hackathon_overview(session: AsyncSession, user: Optional[User] = None) -> dict[str, Any]:
    """Return hackathon participation status, leaderboard, and community eligibility."""
    is_member = False
    my_part = None
    has_voted = False
    my_voters: list[dict[str, str]] = []
    if user:
        is_member = (await get_user_active_membership(session, user.id)) is not None
        my_part = await get_hackathon_participant(session, user.id)
        has_voted = (
            await session.execute(select(HackathonVote.id).where(HackathonVote.voter_user_id == user.id))
        ).scalar_one_or_none() is not None
        if my_part:
            v_rows = (
                await session.execute(
                    select(HackathonVote, User)
                    .outerjoin(User, User.id == HackathonVote.voter_user_id)
                    .where(HackathonVote.participant_id == my_part.id)
                    .order_by(HackathonVote.created_at.desc())
                )
            ).all()
            my_voters = [
                {
                    "name": vu.full_name if vu else hv.voter_name,
                    "member_id": vu.member_id if vu else f"TG-{hv.voter_telegram_id}",
                    "entered_at": hv.created_at.strftime("%Y-%m-%d %H:%M") if hv.created_at else "",
                }
                for hv, vu in v_rows
            ]

    rows = (
        await session.execute(
            select(HackathonParticipant, User, Community)
            .join(User, User.id == HackathonParticipant.user_id)
            .join(Community, Community.id == HackathonParticipant.community_id)
            .order_by(HackathonParticipant.score.desc(), HackathonParticipant.created_at.asc())
            .limit(15)
        )
    ).all()

    leaderboard = [
        {
            "id": p.id,
            "hackathon_code": p.hackathon_code,
            "name": u.full_name,
            "community_name": c.name,
            "website_url": p.website_url,
            "score": p.score,
        }
        for p, u, c in rows
    ]

    comm_rows = (
        await session.execute(
            select(Community.name, Community.community_code, func.sum(HackathonParticipant.score).label("total_score"))
            .join(Community, Community.id == HackathonParticipant.community_id)
            .group_by(Community.id, Community.name, Community.community_code)
            .order_by(func.sum(HackathonParticipant.score).desc())
            .limit(10)
        )
    ).all()
    community_leaderboard = [
        {"name": cname, "community_code": ccode or "", "score": int(cscore or 0)}
        for cname, ccode, cscore in comm_rows
    ]

    return {
        "title": HACKATHON_TITLE,
        "winner_date": HACKATHON_1_DEADLINE,
        "hackathon_2": {
            "title": HACKATHON_2_TITLE,
            "status": HACKATHON_2_STATUS,
            "description": "Contribute PRs to Baylight's upcoming open-source repo or partner student repos to earn verified Contributor badges and paid bounty eligibility.",
            "repo_url": "",
        },
        "is_community_member": is_member,
        "has_voted": has_voted,
        "my_participation": (
            {
                "hackathon_code": my_part.hackathon_code,
                "website_url": my_part.website_url,
                "score": my_part.score,
                "voters": my_voters,
            }
            if my_part
            else None
        ),
        "leaderboard": leaderboard,
        "community_leaderboard": community_leaderboard,
    }

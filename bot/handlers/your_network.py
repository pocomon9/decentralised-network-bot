"""Your Network handler: Join by Community Unique ID, Create Community, Member/Leader views, Updates, Requests & Roles."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)
from sqlalchemy import select

from bot.keyboards.main_menu import build_back_to_menu_keyboard
from bot.states.forms import NetworkStates
from config.settings import get_settings
from database.connection import get_db_session
from database.models.core import College, Community, CommunityMembership, User
from services.network import (
    DEFAULT_ROLES,
    ELIMINATION_AGE_DAYS,
    ELIMINATION_MIN_MEMBERS,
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
from services.registration import get_user_by_telegram_id

router = Router(name="your_network_router")


def _webapp_button_row() -> list[InlineKeyboardButton]:
    url = (get_settings().webapp_url or "").strip()
    if url.startswith("https://"):
        return [InlineKeyboardButton(text="Open Your Network WebApp", web_app=WebAppInfo(url=url))]
    return []


@router.callback_query(F.data.in_({"menu:your_network", "menu:campus_leadership"}))
async def cb_your_network(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            if callback.message:
                await callback.message.edit_text(
                    "Please complete <b>Join Network</b> registration first to access <b>Your Network</b>.",
                    reply_markup=build_back_to_menu_keyboard(),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        active = await get_user_active_membership(session, user.id)
        pending = None if active else await get_user_pending_join_request(session, user.id)
        snap = await get_community_snapshot(session, active[1].id) if active else None

    if not active:
        pending_line = ""
        if pending:
            _, p_comm = pending
            pending_line = (
                f"\n⏳ <b>Pending Request:</b> Waiting for leader approval to join "
                f"<b>{p_comm.name}</b> (<code>{p_comm.community_code}</code>).\n"
            )

        text = (
            "🌐 <b>Your Network</b>\n\n"
            "Rules:\n"
            "• <b>1 User = 1 Community:</b> You can belong to one community at a time.\n"
            "• <b>Open Creation:</b> Anyone can create a community (multiple communities per campus allowed).\n"
            f"• <b>15-Day Rule:</b> Communities ≥ {ELIMINATION_AGE_DAYS} days old with &lt; {ELIMINATION_MIN_MEMBERS} members "
            "are eliminated and members must combine with another community.\n"
            f"{pending_line}\n"
            "Choose an option below:"
        )
        rows = [
            [InlineKeyboardButton(text="Join Community (Enter Unique ID)", callback_data="yn:join_start")],
            [InlineKeyboardButton(text="Create Community", callback_data="yn:create_start")],
        ]
        wa_row = _webapp_button_row()
        if wa_row:
            rows.append(wa_row)
        rows.append([InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")])
        if callback.message:
            await callback.message.edit_text(
                text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML"
            )
        await callback.answer()
        return

    mem, comm = active
    is_leader = is_community_leader_or_permitted(mem, comm, user.id)
    can_post = is_community_leader_or_permitted(mem, comm, user.id, "post_updates")
    can_approve = is_community_leader_or_permitted(mem, comm, user.id, "approve_requests")
    can_roles = is_community_leader_or_permitted(mem, comm, user.id, "manage_roles")

    latest = snap["updates"][0] if snap["updates"] else None
    latest_text = (
        f"\n📢 <b>Latest Update:</b> <b>{latest['title']}</b>\n{latest['body'][:220]}\n"
        f"<i>— {latest['author_name']} ({latest['created_at']})</i>\n"
        if latest
        else "\n📢 <b>Latest Update:</b> No updates posted yet.\n"
    )
    risk_line = (
        f"⚠️ <i>15-Day Guideline: {snap['member_count']}/{ELIMINATION_MIN_MEMBERS} members "
        f"({snap['days_left']} days left to reach {ELIMINATION_MIN_MEMBERS})</i>\n"
        if snap["at_risk"]
        else f"✅ <i>Verified Growth: {snap['member_count']} members</i>\n"
    )

    text = (
        f"🌐 <b>Your Network — {snap['name']}</b>\n"
        f"🆔 <b>Unique Community ID:</b> <code>{snap['community_code']}</code>\n"
        f"👑 <b>Leader:</b> {snap['leader_name']}\n"
        f"🏷 <b>Your Role:</b> {mem.role_name}\n"
        f"🏫 <b>Campus:</b> {snap['college_name']}\n"
        f"👥 <b>Members:</b> {snap['member_count']} • ⏳ Age: {snap['age_days']}d\n"
        f"{risk_line}"
        f"{latest_text}"
    )

    rows = [
        [
            InlineKeyboardButton(text=f"Members & Leader ({snap['member_count']})", callback_data="yn:members"),
            InlineKeyboardButton(text=f"Latest Updates ({len(snap['updates'])})", callback_data="yn:updates"),
        ]
    ]
    leader_row = []
    if can_post:
        leader_row.append(InlineKeyboardButton(text="Post Update", callback_data="yn:post_update"))
    if can_approve:
        leader_row.append(
            InlineKeyboardButton(
                text=f"Join Requests ({len(snap['pending_requests'])})",
                callback_data="yn:requests",
            )
        )
    if leader_row:
        rows.append(leader_row)
    if can_roles or is_leader:
        rows.append([InlineKeyboardButton(text="Assign Roles & Permissions", callback_data="yn:roles")])
    wa_row = _webapp_button_row()
    if wa_row:
        rows.append(wa_row)
    if not is_leader:
        rows.append([InlineKeyboardButton(text="Leave Community", callback_data="yn:leave")])
    rows.append([InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")])

    if callback.message:
        await callback.message.edit_text(
            text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data == "yn:join_start")
async def cb_join_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(NetworkStates.waiting_join_code)
    if callback.message:
        await callback.message.edit_text(
            "🔑 <b>Join a Community</b>\n\n"
            "Enter the <b>Unique Community ID</b> (example: <code>DN-COM-1042</code>) shared by the community leader:",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Back to Your Network", callback_data="menu:your_network")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(NetworkStates.waiting_join_code)
async def msg_join_code(message: Message, state: FSMContext) -> None:
    code = (message.text or "").strip().upper()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, message.from_user.id)
        if not user:
            await state.clear()
            await message.answer("Please register first via Join Network.", reply_markup=build_back_to_menu_keyboard())
            return
        try:
            _, comm = await request_join_community_by_code(session, user=user, community_code=code)
            leader = (await session.execute(select(User).where(User.id == comm.creator_user_id))).scalar_one_or_none()
        except ValueError as exc:
            await message.answer(
                f"❌ {exc}\n\nTry entering a valid Unique Community ID:",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[[InlineKeyboardButton(text="Back to Your Network", callback_data="menu:your_network")]]
                ),
            )
            return

    await state.clear()
    await message.answer(
        f"✅ <b>Join Request Sent!</b>\n\n"
        f"Community: <b>{comm.name}</b> (<code>{comm.community_code}</code>)\n"
        "Please wait for the Community Leader to approve your request. Once accepted, you'll unlock full community access!",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Open Your Network", callback_data="menu:your_network")]]
        ),
        parse_mode="HTML",
    )
    if leader:
        try:
            await message.bot.send_message(
                leader.telegram_user_id,
                f"📥 <b>New Join Request</b> for <b>{comm.name}</b> (<code>{comm.community_code}</code>)\n"
                f"Applicant: <b>{user.full_name}</b> (<code>{user.member_id}</code>)\n\n"
                "Open <b>Your Network → Join Requests</b> to accept or reject.",
                parse_mode="HTML",
            )
        except Exception:
            pass


@router.callback_query(F.data == "yn:create_start")
async def cb_create_start(callback: CallbackQuery, state: FSMContext) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            await callback.answer("Please register first via Join Network.", show_alert=True)
            return
        active = await get_user_active_membership(session, user.id)
        if active:
            await callback.answer(
                f"You already belong to {active[1].name}. 1 user = 1 community.", show_alert=True
            )
            return

    await state.set_state(NetworkStates.create_name)
    if callback.message:
        await callback.message.edit_text(
            "🚀 <b>Create Your Community</b>\n\n"
            "Anyone can form a community (even multiple communities on the same campus).\n"
            f"Remember: communities must reach <b>{ELIMINATION_MIN_MEMBERS}+ members within {ELIMINATION_AGE_DAYS} days</b>.\n\n"
            "Enter your <b>Community Name</b>:",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="menu:your_network")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(NetworkStates.create_name)
async def msg_create_name(message: Message, state: FSMContext) -> None:
    await state.update_data(create_name=(message.text or "").strip())
    await state.set_state(NetworkStates.create_desc)
    await message.answer("Enter a short <b>Community Description</b>:", parse_mode="HTML")


@router.message(NetworkStates.create_desc)
async def msg_create_desc(message: Message, state: FSMContext) -> None:
    await state.update_data(create_desc=(message.text or "").strip())
    await state.set_state(NetworkStates.create_platform)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Telegram", callback_data="yn_plat:Telegram"),
                InlineKeyboardButton(text="WhatsApp", callback_data="yn_plat:WhatsApp"),
                InlineKeyboardButton(text="Discord", callback_data="yn_plat:Discord"),
            ]
        ]
    )
    await message.answer("Select your primary <b>Community Platform</b>:", reply_markup=kb, parse_mode="HTML")


@router.callback_query(NetworkStates.create_platform, F.data.startswith("yn_plat:"))
async def cb_create_platform(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(create_platform=callback.data.split(":", 1)[1])
    await state.set_state(NetworkStates.create_link)
    if callback.message:
        await callback.message.edit_text("Paste your <b>Community Group Invite Link</b> (or type <code>none</code>):", parse_mode="HTML")
    await callback.answer()


@router.message(NetworkStates.create_link)
async def msg_create_link(message: Message, state: FSMContext) -> None:
    link = (message.text or "").strip()
    if link.lower() == "none":
        link = ""
    await state.update_data(create_link=link)
    await state.set_state(NetworkStates.create_activities)
    await message.answer("List planned <b>Activities / Focus</b> (e.g. Hackathons, Web3, AI/ML):", parse_mode="HTML")


@router.message(NetworkStates.create_activities)
async def msg_create_finish(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    activities = (message.text or "").strip()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, message.from_user.id)
        if not user:
            await state.clear()
            await message.answer("Please register first.", reply_markup=build_back_to_menu_keyboard())
            return
        college = None
        if user.college_id:
            college = (await session.execute(select(College).where(College.id == user.college_id))).scalar_one_or_none()
        if not college:
            college = (await session.execute(select(College).limit(1))).scalar_one()
        try:
            comm = await create_community_in_network(
                session,
                user=user,
                college=college,
                name=data["create_name"],
                description=data["create_desc"],
                platform=data["create_platform"],
                invite_link=data["create_link"],
                activities=activities,
            )
        except ValueError as exc:
            await state.clear()
            await message.answer(f"❌ {exc}", reply_markup=build_back_to_menu_keyboard())
            return

    await state.clear()
    await message.answer(
        f"🎉 <b>Community Created!</b>\n\n"
        f"Name: <b>{comm.name}</b>\n"
        f"Unique Community ID: <code>{comm.community_code}</code>\n\n"
        "Share this Unique Community ID with students so they can join via <b>Your Network → Join Community</b>!",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Open Your Network", callback_data="menu:your_network")]]
        ),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "yn:members")
async def cb_members(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        active = await get_user_active_membership(session, user.id) if user else None
        if not active:
            await callback.answer("Join a community first.", show_alert=True)
            return
        snap = await get_community_snapshot(session, active[1].id)

    lines = [f"👥 <b>{snap['name']} — Members ({snap['member_count']})</b>\n"]
    for m in snap["members"][:35]:
        badge = "👑 " if m["is_leader"] else "• "
        perms = f" [{', '.join(m['permissions'])}]" if m["permissions"] and not m["is_leader"] else ""
        lines.append(f"{badge}<b>{m['full_name']}</b> — <i>{m['role_name']}</i>{perms}")
    if len(snap["members"]) > 35:
        lines.append(f"\n<i>...and {len(snap['members']) - 35} more (open WebApp to view all).</i>")

    if callback.message:
        await callback.message.edit_text(
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Back to Your Network", callback_data="menu:your_network")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "yn:updates")
async def cb_updates(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        active = await get_user_active_membership(session, user.id) if user else None
        if not active:
            await callback.answer("Join a community first.", show_alert=True)
            return
        snap = await get_community_snapshot(session, active[1].id)

    if not snap["updates"]:
        text = f"📢 <b>{snap['name']} — Latest Updates</b>\n\nNo updates posted yet."
    else:
        chunks = [f"📢 <b>{snap['name']} — Latest Updates</b>\n"]
        for u in snap["updates"][:6]:
            chunks.append(f"<b>{u['title']}</b> ({u['created_at']})\n{u['body']}\n<i>— {u['author_name']}</i>\n")
        text = "\n".join(chunks)

    if callback.message:
        await callback.message.edit_text(
            text,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Back to Your Network", callback_data="menu:your_network")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "yn:post_update")
async def cb_post_update(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(NetworkStates.update_title)
    if callback.message:
        await callback.message.edit_text(
            "📢 <b>Post Latest Update</b>\n\nEnter a short <b>Update Title</b>:",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="menu:your_network")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(NetworkStates.update_title)
async def msg_update_title(message: Message, state: FSMContext) -> None:
    await state.update_data(update_title=(message.text or "").strip())
    await state.set_state(NetworkStates.update_body)
    await message.answer("Enter the <b>Update Message</b> to share with your community:", parse_mode="HTML")


@router.message(NetworkStates.update_body)
async def msg_update_body(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    body = (message.text or "").strip()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, message.from_user.id)
        active = await get_user_active_membership(session, user.id) if user else None
        if not active:
            await state.clear()
            await message.answer("No active community found.", reply_markup=build_back_to_menu_keyboard())
            return
        try:
            await post_community_update(
                session,
                actor_user=user,
                community_id=active[1].id,
                title=data["update_title"],
                body=body,
            )
            snap = await get_community_snapshot(session, active[1].id)
        except Exception as exc:
            await state.clear()
            await message.answer(f"❌ {exc}", reply_markup=build_back_to_menu_keyboard())
            return

    await state.clear()
    await message.answer(
        f"✅ Update posted to <b>{snap['name']}</b>!",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Back to Your Network", callback_data="menu:your_network")]]
        ),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "yn:requests")
async def cb_requests(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        active = await get_user_active_membership(session, user.id) if user else None
        if not active:
            await callback.answer("Join or create a community first.", show_alert=True)
            return
        snap = await get_community_snapshot(session, active[1].id)

    reqs = snap["pending_requests"]
    if not reqs:
        if callback.message:
            await callback.message.edit_text(
                "No pending join requests right now.",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[[InlineKeyboardButton(text="Back to Your Network", callback_data="menu:your_network")]]
                ),
            )
        await callback.answer()
        return

    rows = []
    lines = [f"📥 <b>Pending Join Requests ({len(reqs)})</b>\n"]
    for r in reqs[:8]:
        lines.append(f"• <b>{r['full_name']}</b> (<code>{r['member_id']}</code>, {r['telegram_username']})")
        rows.append([
            InlineKeyboardButton(text=f"Accept {r['full_name'][:14]}", callback_data=f"yn_req:APPROVED:{r['membership_id']}"),
            InlineKeyboardButton(text="Reject", callback_data=f"yn_req:REJECTED:{r['membership_id']}"),
        ])
    rows.append([InlineKeyboardButton(text="Back to Your Network", callback_data="menu:your_network")])
    if callback.message:
        await callback.message.edit_text(
            "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data.startswith("yn_req:"))
async def cb_review_req(callback: CallbackQuery) -> None:
    _, decision, mem_id = callback.data.split(":", 2)
    async with get_db_session() as session:
        actor = await get_user_by_telegram_id(session, callback.from_user.id)
        try:
            _, comm, target_user = await review_join_request(
                session, actor_user=actor, membership_id=mem_id, decision=decision
            )
        except Exception as exc:
            await callback.answer(str(exc), show_alert=True)
            return

    try:
        msg_txt = (
            f"🎉 <b>Welcome to {comm.name}!</b> Your join request was accepted. Open <b>Your Network</b> to view members & updates."
            if decision == "APPROVED"
            else f"Your join request to <b>{comm.name}</b> was declined."
        )
        await callback.bot.send_message(target_user.telegram_user_id, msg_txt, parse_mode="HTML")
    except Exception:
        pass
    await callback.answer(f"Request {decision}!")
    await cb_requests(callback)


@router.callback_query(F.data == "yn:roles")
async def cb_roles(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        active = await get_user_active_membership(session, user.id) if user else None
        if not active:
            await callback.answer("Not in a community.", show_alert=True)
            return
        snap = await get_community_snapshot(session, active[1].id)

    rows = []
    for m in snap["members"][:12]:
        if m["user_id"] == snap["leader_user_id"]:
            continue
        rows.append([
            InlineKeyboardButton(
                text=f"{m['full_name'][:20]} ({m['role_name']})",
                callback_data=f"yn_rolepick:{m['membership_id']}",
            )
        ])
    rows.append([InlineKeyboardButton(text="Back to Your Network", callback_data="menu:your_network")])
    text = (
        "🛡 <b>Assign Roles & Permissions</b>\n\nSelect a member to assign a role or grant leader permissions:"
        if len(rows) > 1
        else "No other members in your community yet. Share your Unique ID so members can join!"
    )
    if callback.message:
        await callback.message.edit_text(
            text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML"
        )
    await callback.answer()


@router.callback_query(F.data.startswith("yn_rolepick:"))
async def cb_rolepick(callback: CallbackQuery) -> None:
    mem_id = callback.data.split(":", 1)[1]
    rows = [
        [
            InlineKeyboardButton(text="Co-Leader (All Perms)", callback_data=f"yn_roleset:{mem_id}:Co-Leader:all"),
            InlineKeyboardButton(text="Management Lead (Approve+Post)", callback_data=f"yn_roleset:{mem_id}:Management Lead:mod"),
        ],
        [
            InlineKeyboardButton(text="Media Lead (Post Updates)", callback_data=f"yn_roleset:{mem_id}:Media Lead:post"),
            InlineKeyboardButton(text="Technical Lead (Post Updates)", callback_data=f"yn_roleset:{mem_id}:Technical Lead:post"),
        ],
        [
            InlineKeyboardButton(text="Member (View Only)", callback_data=f"yn_roleset:{mem_id}:Member:none"),
            InlineKeyboardButton(text="Dismiss Member", callback_data=f"yn_roledismiss:{mem_id}"),
        ],
        [InlineKeyboardButton(text="Back", callback_data="yn:roles")],
    ]
    if callback.message:
        await callback.message.edit_text(
            "Choose role & permissions for this member:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("yn_roleset:"))
async def cb_roleset(callback: CallbackQuery) -> None:
    _, mem_id, role_name, perm_preset = callback.data.split(":", 3)
    perms_map = {
        "all": LEADER_PERMISSIONS,
        "mod": ["post_updates", "approve_requests"],
        "post": ["post_updates"],
        "none": [],
    }
    async with get_db_session() as session:
        actor = await get_user_by_telegram_id(session, callback.from_user.id)
        try:
            await assign_member_role_and_permissions(
                session,
                actor_user=actor,
                membership_id=mem_id,
                role_name=role_name,
                permissions=perms_map.get(perm_preset, []),
            )
        except Exception as exc:
            await callback.answer(str(exc), show_alert=True)
            return
    await callback.answer(f"Assigned {role_name}!")
    await cb_roles(callback)


@router.callback_query(F.data.startswith("yn_roledismiss:"))
async def cb_roledismiss(callback: CallbackQuery) -> None:
    mem_id = callback.data.split(":", 1)[1]
    async with get_db_session() as session:
        await remove_or_leave_community(session, membership_id=mem_id, status="DISMISSED")
    await callback.answer("Member dismissed.")
    await cb_roles(callback)


@router.callback_query(F.data == "yn:leave")
async def cb_leave(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        active = await get_user_active_membership(session, user.id) if user else None
        if not active:
            await callback.answer("You are not in a community.", show_alert=True)
            return
        mem, comm = active
        if comm.creator_user_id == user.id:
            await callback.answer("Leaders cannot leave without transferring leadership.", show_alert=True)
            return
        await remove_or_leave_community(session, membership_id=mem.id, status="DISMISSED")
    await callback.answer("You have left the community.")
    if callback.message:
        await callback.message.edit_text(
            "You left the community. You can now join or create a new community in <b>Your Network</b>.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Open Your Network", callback_data="menu:your_network")]]
            ),
            parse_mode="HTML",
        )

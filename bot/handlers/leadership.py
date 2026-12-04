import urllib.parse
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from bot.keyboards.main_menu import build_back_to_menu_keyboard
from bot.states.forms import NomineeStates, TeamMemberStates
from config.settings import get_settings
from database.connection import get_db_session
from database.models.core import Application, College, Community, Team, TeamMember
from services.communities import (
    add_team_member,
    apply_for_future_service,
    create_campus_community,
    list_public_communities,
    submit_nominee_application,
)
from services.poster import (
    build_launch_caption,
    build_short_invite_message,
    build_whatsapp_share_url,
    generate_referral_poster_bytes,
    get_clean_poster_bytes,
)
from services.referrals import get_referral_dashboard
from services.registration import get_user_by_telegram_id

router = Router(name="leadership_router")


@router.callback_query(F.data == "menu:campus_leadership")
async def cb_campus_leadership(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            if callback.message:
                await callback.message.edit_text(
                    "Please complete <b>Join Network</b> student registration before applying for Campus Leadership.",
                    reply_markup=build_back_to_menu_keyboard(),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        apps = (
            await session.execute(select(Application).where(Application.user_id == user.id))
        ).scalars().all()
        dash = await get_referral_dashboard(session, user)

    status_line = f"Latest Application Status: <b>{apps[-1].status}</b>\n" if apps else ""
    text = (
        "<b>Campus Leader Nominee Program</b>\n\n"
        "Requirements:\n"
        "1. Complete student registration.\n"
        "2. Confirm your college has no existing confirmed branch.\n"
        "3. Refer 3 students from 3 different colleges (excluding your own) who each apply as nominees.\n"
        "4. Establish your independent campus community & organizing team.\n"
        "5. Submit your branch for central verification.\n\n"
        "<i>Estimated review period: 3–7 days (not a guaranteed deadline).</i>\n\n"
        f"{status_line}"
        f"Eligible Referrals: <b>{dash['distinct_colleges']} / 3</b>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Check College & Apply", callback_data="menu:find_college")],
            [InlineKeyboardButton(text="My Referrals", callback_data="menu:my_referrals")],
            [InlineKeyboardButton(text="My Community", callback_data="menu:my_community")],
            [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
        ]
    )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("lead:apply:"))
async def cb_apply_nominee(callback: CallbackQuery, state: FSMContext) -> None:
    college_id = callback.data.split(":", 2)[2]
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            await callback.answer("Please register first via Join Network.", show_alert=True)
            return
        college = (await session.execute(select(College).where(College.id == college_id))).scalar_one_or_none()
        if not college or college.branch_status in {"BRANCH_CONFIRMED", "NOMINEE_UNDER_REVIEW"}:
            await callback.answer("This college is not currently available for a new nominee application.", show_alert=True)
            return

    await state.update_data(nominee_college_id=college_id)
    await state.set_state(NomineeStates.motivation)
    if callback.message:
        await callback.message.edit_text(
            f"Applying for <b>{college.official_name}</b>.\n\n"
            "Briefly describe your vision and why you want to establish an independent campus community:",
            reply_markup=build_back_to_menu_keyboard(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(NomineeStates.motivation)
async def msg_nominee_motivation(message: Message, state: FSMContext) -> None:
    motivation = (message.text or "").strip()
    data = await state.get_data()
    college_id = data["nominee_college_id"]
    try:
        async with get_db_session() as session:
            user = await get_user_by_telegram_id(session, message.from_user.id)
            college = (await session.execute(select(College).where(College.id == college_id))).scalar_one()
            await submit_nominee_application(session, user=user, college=college, motivation=motivation)
    except ValueError as exc:
        await state.clear()
        await message.answer(str(exc), reply_markup=build_back_to_menu_keyboard())
        return

    await state.set_state(NomineeStates.community_name)
    await message.answer(
        "Nominee application submitted (Status: <b>Pending Review</b>).\n"
        "Estimated review period: 3–7 days.\n\n"
        "Now let's register your <b>Campus Community</b>. Enter your proposed <b>Community Name</b>:",
        parse_mode="HTML",
    )


@router.message(NomineeStates.community_name)
async def msg_comm_name(message: Message, state: FSMContext) -> None:
    await state.update_data(community_name=(message.text or "").strip())
    await state.set_state(NomineeStates.community_desc)
    await message.answer("Enter a short <b>Community Description</b>:", parse_mode="HTML")


@router.message(NomineeStates.community_desc)
async def msg_comm_desc(message: Message, state: FSMContext) -> None:
    await state.update_data(community_desc=(message.text or "").strip())
    await state.set_state(NomineeStates.platform)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="WhatsApp", callback_data="plat:WhatsApp")],
            [InlineKeyboardButton(text="Telegram", callback_data="plat:Telegram")],
            [InlineKeyboardButton(text="Discord", callback_data="plat:Discord")],
        ]
    )
    await message.answer("Select your community's primary <b>Platform</b>:", reply_markup=kb, parse_mode="HTML")


@router.callback_query(NomineeStates.platform, F.data.startswith("plat:"))
async def cb_comm_platform(callback: CallbackQuery, state: FSMContext) -> None:
    plat = callback.data.split(":", 1)[1]
    await state.update_data(platform=plat)
    await state.set_state(NomineeStates.invite_link)
    if callback.message:
        await callback.message.edit_text(f"Enter your <b>{plat} Invitation Link</b>:", parse_mode="HTML")
    await callback.answer()


@router.message(NomineeStates.invite_link)
async def msg_comm_link(message: Message, state: FSMContext) -> None:
    await state.update_data(invite_link=(message.text or "").strip())
    await state.set_state(NomineeStates.member_count)
    await message.answer("Enter current number of social members in your group (number, e.g. 25):", parse_mode="HTML")


@router.message(NomineeStates.member_count)
async def msg_comm_count(message: Message, state: FSMContext) -> None:
    txt = (message.text or "").strip()
    count = int(txt) if txt.isdigit() else 0
    await state.update_data(member_count=count)
    await state.set_state(NomineeStates.activities)
    await message.answer("Enter planned campus activities & objectives:", parse_mode="HTML")


@router.message(NomineeStates.activities)
async def msg_comm_activities(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    activities = (message.text or "").strip()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, message.from_user.id)
        college = (await session.execute(select(College).where(College.id == data["nominee_college_id"]))).scalar_one()
        comm = await create_campus_community(
            session,
            user=user,
            college=college,
            name=data["community_name"],
            description=data["community_desc"],
            platform=data["platform"],
            invite_link=data["invite_link"],
            social_member_count=data["member_count"],
            activities=activities,
        )
    await state.clear()
    await message.answer(
        f"Community <b>{comm.name}</b> submitted for verification!\n"
        "Next: invite 3 students from 3 different colleges via <b>My Referrals</b> and build your team in <b>My Community</b>.",
        reply_markup=build_back_to_menu_keyboard(),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "menu:my_referrals")
async def cb_my_referrals(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            if callback.message:
                await callback.message.edit_text(
                    "Register via <b>Join Network</b> to receive your personal referral code and link.",
                    reply_markup=build_back_to_menu_keyboard(),
                    parse_mode="HTML",
                )
            await callback.answer()
            return
        dash = await get_referral_dashboard(session, user)

    share_text = urllib.parse.quote(
        f"Join Decentralised Network and build your campus community! {dash['referral_link']}"
    )
    text = (
        "<b>My Referrals Dashboard</b>\n\n"
        f"• <b>Referral Code:</b> <code>{dash['referral_code']}</code>\n"
        f"• <b>Referral Link:</b> {dash['referral_link']}\n\n"
        f"• <b>Total Invited:</b> {dash['total_invited']}\n"
        f"• <b>Successful:</b> {dash['successful']}\n"
        f"• <b>Pending:</b> {dash['pending']}\n"
        f"• <b>Rejected:</b> {dash['rejected']}\n"
        f"• <b>Flagged:</b> {dash['flagged']}\n"
        f"• <b>Eligible Colleges:</b> {dash['distinct_colleges']} / 3\n"
        f"• <b>Remaining Required:</b> {dash['remaining_required']}\n\n"
        "<i>Requirement: 3 verified nominees from 3 different colleges (excluding your own). "
        "Reciprocal referrals and cycles are excluded.</i>"
    )
    wa_url = build_whatsapp_share_url(dash["referral_link"], dash["referral_code"])
    tg_url = f"https://t.me/share/url?url={urllib.parse.quote(dash['referral_link'])}&text={share_text}"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Get Shareable Poster + QR", callback_data="ref:poster")],
            [InlineKeyboardButton(text="Get Shareable Poster Only", callback_data="ref:poster_only")],
            [InlineKeyboardButton(text="Get Short Invite Message", callback_data="ref:shortmsg")],
            [
                InlineKeyboardButton(text="Share on WhatsApp", url=wa_url),
                InlineKeyboardButton(text="Share on Telegram", url=tg_url),
            ],
            [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
        ]
    )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
    await callback.answer()


@router.callback_query(F.data == "ref:poster")
async def cb_ref_poster(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            await callback.answer("Register first via Join Network.", show_alert=True)
            return
        dash = await get_referral_dashboard(session, user)

    await callback.answer("Generating your personalized referral poster + QR...")
    poster_bytes = generate_referral_poster_bytes(dash["referral_link"], dash["referral_code"])
    caption = build_launch_caption(dash["referral_link"], dash["referral_code"])
    tg_url = f"https://t.me/share/url?url={urllib.parse.quote(dash['referral_link'])}&text={urllib.parse.quote('Join Decentralised Network! ' + dash['referral_link'])}"
    wa_url = build_whatsapp_share_url(dash["referral_link"], dash["referral_code"])
    wa_text = build_short_invite_message(dash["referral_link"], dash["referral_code"])
    if callback.message:
        await callback.message.answer_photo(
            photo=BufferedInputFile(poster_bytes, filename=f"decentralised_network_qr_{dash['referral_code']}.jpg"),
            caption=caption,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Share on Telegram", url=tg_url)]]
            ),
            parse_mode="HTML",
        )
        await callback.message.answer(
            f"<b>WhatsApp Message (forward the poster above + tap below):</b>\n\n<pre>{wa_text}</pre>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Share Message on WhatsApp", url=wa_url)]]
            ),
            parse_mode="HTML",
        )


@router.callback_query(F.data == "ref:poster_only")
async def cb_ref_poster_only(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            await callback.answer("Register first via Join Network.", show_alert=True)
            return
        dash = await get_referral_dashboard(session, user)

    await callback.answer("Sending shareable poster...")
    poster_bytes = get_clean_poster_bytes()
    caption = build_launch_caption(dash["referral_link"], dash["referral_code"])
    tg_url = f"https://t.me/share/url?url={urllib.parse.quote(dash['referral_link'])}&text={urllib.parse.quote('Join Decentralised Network! ' + dash['referral_link'])}"
    wa_url = build_whatsapp_share_url(dash["referral_link"], dash["referral_code"])
    wa_text = build_short_invite_message(dash["referral_link"], dash["referral_code"])
    if callback.message and poster_bytes:
        await callback.message.answer_photo(
            photo=BufferedInputFile(poster_bytes, filename=f"decentralised_network_{dash['referral_code']}.jpg"),
            caption=caption,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Share on Telegram", url=tg_url)]]
            ),
            parse_mode="HTML",
        )
        await callback.message.answer(
            f"<b>WhatsApp Message (forward the poster above + tap below):</b>\n\n<pre>{wa_text}</pre>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Share Message on WhatsApp", url=wa_url)]]
            ),
            parse_mode="HTML",
        )


@router.callback_query(F.data == "ref:shortmsg")
async def cb_ref_shortmsg(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            await callback.answer("Register first via Join Network.", show_alert=True)
            return
        dash = await get_referral_dashboard(session, user)

    msg_text = build_short_invite_message(dash["referral_link"], dash["referral_code"])
    wa_url = build_whatsapp_share_url(dash["referral_link"], dash["referral_code"])
    if callback.message:
        await callback.message.answer(
            msg_text,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Share on WhatsApp", url=wa_url)]]
            ),
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
    await callback.answer("Ready to share!")


@router.callback_query(F.data == "menu:explore_communities")
async def cb_explore_communities(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        comms = await list_public_communities(session, limit=10)

    if not comms:
        text = "<b>Explore Communities</b>\n\nNo confirmed campus communities are listed yet."
    else:
        lines = ["<b>Affiliated Campus Communities</b>\n"]
        for c in comms:
            count_str = f" | Members: {c['member_count']}" if c["member_count"] is not None else ""
            lines.append(
                f"• <b>{c['name']}</b> ({c['platform']}{count_str})\n"
                f"  {c['college_name']} — {c['city']}, {c['state']}, {c['country']}"
            )
        text = "\n".join(lines)

    if callback.message:
        await callback.message.edit_text(text, reply_markup=build_back_to_menu_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "menu:my_community")
async def cb_my_community(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            if callback.message:
                await callback.message.edit_text(
                    "Please register first via <b>Join Network</b>.",
                    reply_markup=build_back_to_menu_keyboard(),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        comm = (
            await session.execute(
                select(Community).where(Community.creator_user_id == user.id, Community.deleted_at.is_(None))
            )
        ).scalar_one_or_none()
        if not comm and user.college_id:
            comm = (
                await session.execute(
                    select(Community).where(Community.college_id == user.college_id, Community.status == "CONFIRMED")
                )
            ).scalar_one_or_none()

        if not comm:
            if callback.message:
                await callback.message.edit_text(
                    "You are not yet linked to a campus community. Apply via <b>Campus Leadership</b> or check <b>Find My College</b>.",
                    reply_markup=build_back_to_menu_keyboard(),
                    parse_mode="HTML",
                )
            await callback.answer()
            return

        team = (await session.execute(select(Team).where(Team.community_id == comm.id))).scalar_one_or_none()
        members = (
            await session.execute(select(TeamMember).where(TeamMember.team_id == team.id))
        ).scalars().all() if team else []

    is_leader = comm.creator_user_id == user.id
    text = (
        f"<b>My Community: {comm.name}</b>\n\n"
        f"• <b>Platform:</b> {comm.platform}\n"
        f"• <b>Status:</b> {comm.status}\n"
        f"• <b>Your Department:</b> {user.preferred_department}\n"
        f"• <b>Your Role:</b> {user.role}\n"
        f"• <b>Registered Team Members:</b> {len(members)}\n"
    )
    rows = []
    if is_leader:
        rows.append([InlineKeyboardButton(text="Add Team Member", callback_data=f"team:add:{comm.id}")])
        rows.append([InlineKeyboardButton(text="Apply: Community Admin Dashboard", callback_data=f"svc:ADMIN_DASHBOARD:{comm.id}")])
        rows.append([InlineKeyboardButton(text="Apply: Student Portal", callback_data=f"svc:STUDENT_PORTAL:{comm.id}")])
    rows.append([InlineKeyboardButton(text="Contact Network Manager", url=get_settings().network_manager_url)])
    rows.append([InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")])

    if callback.message:
        await callback.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("svc:"))
async def cb_apply_future_service(callback: CallbackQuery) -> None:
    _, service_type, comm_id = callback.data.split(":", 2)
    manager_url = get_settings().network_manager_url
    try:
        async with get_db_session() as session:
            user = await get_user_by_telegram_id(session, callback.from_user.id)
            comm = (await session.execute(select(Community).where(Community.id == comm_id))).scalar_one()
            await apply_for_future_service(session, community=comm, applicant=user, service_type=service_type)
    except ValueError as exc:
        if callback.message:
            await callback.message.edit_text(
                f"{exc}\n\n"
                "Once your campus community has been established and its member information has been collected "
                "with appropriate consent, you can apply for your own Community Admin Dashboard and Student Portal.\n"
                f"To apply or discuss setup, contact the Network Manager:\n{manager_url}",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [InlineKeyboardButton(text="Contact Network Manager", url=manager_url)],
                        [InlineKeyboardButton(text="Back", callback_data="menu:my_community")],
                    ]
                ),
            )
        await callback.answer()
        return

    if callback.message:
        await callback.message.edit_text(
            f"Your <b>{service_type.replace('_', ' ').title()}</b> application has been recorded for central review.\n\n"
            "Note: This service is subject to application, approval, and setup.\n"
            f"Contact Network Manager: {manager_url}",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Contact Network Manager", url=manager_url)],
                    [InlineKeyboardButton(text="Back", callback_data="menu:my_community")],
                ]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("team:add:"))
async def cb_team_add_start(callback: CallbackQuery, state: FSMContext) -> None:
    comm_id = callback.data.split(":", 2)[2]
    await state.update_data(team_comm_id=comm_id)
    await state.set_state(TeamMemberStates.full_name)
    if callback.message:
        await callback.message.edit_text("Enter the team member's <b>Full Name</b>:", parse_mode="HTML")
    await callback.answer()


@router.message(TeamMemberStates.full_name)
async def msg_team_name(message: Message, state: FSMContext) -> None:
    await state.update_data(tm_name=(message.text or "").strip())
    await state.set_state(TeamMemberStates.department)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Campus Management", callback_data="tmdept:Campus Management")],
            [InlineKeyboardButton(text="Media & Promotion", callback_data="tmdept:Media & Promotion")],
            [InlineKeyboardButton(text="Technical", callback_data="tmdept:Technical")],
        ]
    )
    await message.answer("Select their <b>Department</b>:", reply_markup=kb, parse_mode="HTML")


@router.callback_query(TeamMemberStates.department, F.data.startswith("tmdept:"))
async def cb_team_dept(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(tm_dept=callback.data.split(":", 1)[1])
    await state.set_state(TeamMemberStates.preferred_role)
    if callback.message:
        await callback.message.edit_text("Enter their <b>Preferred Role</b> (e.g. Event Coordinator, Web3 Lead):", parse_mode="HTML")
    await callback.answer()


@router.message(TeamMemberStates.preferred_role)
async def msg_team_role(message: Message, state: FSMContext) -> None:
    await state.update_data(tm_role=(message.text or "").strip())
    await state.set_state(TeamMemberStates.skills)
    await message.answer("Enter their <b>Skills</b> (comma-separated):", parse_mode="HTML")


@router.message(TeamMemberStates.skills)
async def msg_team_skills(message: Message, state: FSMContext) -> None:
    await state.update_data(tm_skills=(message.text or "").strip())
    await state.set_state(TeamMemberStates.consent)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Confirm Member Consent Recorded", callback_data="tm:consent_yes")],
            [InlineKeyboardButton(text="Cancel", callback_data="menu:my_community")],
        ]
    )
    await message.answer("Confirm that this member has consented to their information being recorded:", reply_markup=kb)


@router.callback_query(TeamMemberStates.consent, F.data == "tm:consent_yes")
async def cb_team_save(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        comm = (await session.execute(select(Community).where(Community.id == data["team_comm_id"]))).scalar_one()
        await add_team_member(
            session,
            community=comm,
            actor_user=user,
            full_name=data["tm_name"],
            department_name=data["tm_dept"],
            preferred_role=data["tm_role"],
            skills_summary=data["tm_skills"],
            consent_recorded=True,
        )
    if callback.message:
        await callback.message.edit_text(
            f"Team member <b>{data['tm_name']}</b> added to <b>{data['tm_dept']}</b>.",
            reply_markup=build_back_to_menu_keyboard(),
            parse_mode="HTML",
        )
    await callback.answer()

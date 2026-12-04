from aiogram import Bot, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import func, select

from bot.states.forms import AdminStates
from config.settings import get_settings
from database.connection import get_db_session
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
from services.communities import approve_branch_and_community
from services.notifications import create_opportunity, send_targeted_announcement
from services.permissions import is_admin_user, record_audit_log
from services.referrals import review_referral

router = Router(name="admin_router")

AUDIENCES = [
    ("All Registered Members", "ALL"),
    ("Confirmed Campus Leaders", "CONFIRMED_LEADERS"),
    ("Campus Management Teams", "CAMPUS_MANAGEMENT"),
    ("Media Teams", "MEDIA_TEAM"),
    ("Technical Teams", "TECHNICAL_TEAM"),
    ("Regional Coordinators", "REGIONAL_COORDINATORS"),
]


def admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Dashboard Stats", callback_data="adm:stats"),
                InlineKeyboardButton(text="Applications", callback_data="adm:apps"),
            ],
            [
                InlineKeyboardButton(text="Referral Reviews", callback_data="adm:refs"),
                InlineKeyboardButton(text="Safety Reports", callback_data="adm:safety"),
            ],
            [
                InlineKeyboardButton(text="Send Announcement", callback_data="adm:announce"),
                InlineKeyboardButton(text="Create Opportunity", callback_data="adm:opp"),
            ],
        ]
    )


async def _deny_if_not_admin(target: Message | CallbackQuery) -> bool:
    uid = target.from_user.id
    async with get_db_session() as session:
        allowed = await is_admin_user(session, uid)
    if not allowed:
        if isinstance(target, CallbackQuery):
            await target.answer("Unauthorized: Central Management access required.", show_alert=True)
        else:
            await target.answer("Unauthorized: Central Management access required.")
        return True
    return False


@router.message(Command("admin"))
async def cmd_admin(message: Message) -> None:
    if await _deny_if_not_admin(message):
        return
    await message.answer(
        "<b>Decentralised Network — Central Admin Panel</b>\n\nSelect a management module:",
        reply_markup=admin_menu_kb(),
        parse_mode="HTML",
    )


@router.message(Command("stats"))
@router.callback_query(F.data == "adm:stats")
async def cmd_or_cb_stats(target: Message | CallbackQuery) -> None:
    if await _deny_if_not_admin(target):
        return
    async with get_db_session() as session:
        users_cnt = (await session.execute(select(func.count(User.id)))).scalar_one()
        colleges_cnt = (await session.execute(select(func.count(College.id)))).scalar_one()
        branches_cnt = (
            await session.execute(select(func.count(Branch.id)).where(Branch.is_active.is_(True)))
        ).scalar_one()
        pending_apps = (
            await session.execute(select(func.count(Application.id)).where(Application.status == "PENDING_REVIEW"))
        ).scalar_one()
        comms_cnt = (
            await session.execute(select(func.count(Community.id)).where(Community.status == "CONFIRMED"))
        ).scalar_one()
        succ_refs = (
            await session.execute(select(func.count(Referral.id)).where(Referral.status == "SUCCESSFUL"))
        ).scalar_one()

    text = (
        "<b>Network Dashboard</b>\n\n"
        f"• <b>Total Students:</b> {users_cnt}\n"
        f"• <b>Total Colleges:</b> {colleges_cnt}\n"
        f"• <b>Confirmed Branches:</b> {branches_cnt}\n"
        f"• <b>Pending Applications:</b> {pending_apps}\n"
        f"• <b>Active Communities:</b> {comms_cnt}\n"
        f"• <b>Successful Referrals:</b> {succ_refs}"
    )
    if isinstance(target, CallbackQuery):
        if target.message:
            await target.message.edit_text(text, reply_markup=admin_menu_kb(), parse_mode="HTML")
        await target.answer()
    else:
        await target.answer(text, reply_markup=admin_menu_kb(), parse_mode="HTML")


@router.message(Command("applications"))
@router.callback_query(F.data == "adm:apps")
async def cmd_or_cb_apps(target: Message | CallbackQuery) -> None:
    if await _deny_if_not_admin(target):
        return
    async with get_db_session() as session:
        apps = (
            await session.execute(
                select(Application).where(Application.status == "PENDING_REVIEW").limit(5)
            )
        ).scalars().all()

    if not apps:
        msg = "No pending nominee/branch applications."
        if isinstance(target, CallbackQuery):
            if target.message:
                await target.message.edit_text(msg, reply_markup=admin_menu_kb())
            await target.answer()
        else:
            await target.answer(msg, reply_markup=admin_menu_kb())
        return

    rows = []
    for a in apps:
        rows.append([
            InlineKeyboardButton(text=f"Approve {a.id[:8]}", callback_data=f"adm:app_ok:{a.id}"),
            InlineKeyboardButton(text=f"Reject {a.id[:8]}", callback_data=f"adm:app_no:{a.id}"),
        ])
    rows.append([InlineKeyboardButton(text="Back to Admin Panel", callback_data="adm:stats")])
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    text = f"<b>Pending Applications ({len(apps)})</b>\nSelect an action:"
    if isinstance(target, CallbackQuery):
        if target.message:
            await target.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
        await target.answer()
    else:
        await target.answer(text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data.startswith("adm:app_ok:"))
async def cb_approve_app(callback: CallbackQuery) -> None:
    if await _deny_if_not_admin(callback):
        return
    app_id = callback.data.split(":", 2)[2]
    try:
        async with get_db_session() as session:
            branch = await approve_branch_and_community(
                session, application_id=app_id, admin_telegram_id=callback.from_user.id
            )
        await callback.answer(f"Branch confirmed! ({branch.id[:8]})", show_alert=True)
    except Exception as exc:
        await callback.answer(str(exc)[:180], show_alert=True)
    await cmd_or_cb_apps(callback)


@router.callback_query(F.data.startswith("adm:app_no:"))
async def cb_reject_app(callback: CallbackQuery) -> None:
    if await _deny_if_not_admin(callback):
        return
    app_id = callback.data.split(":", 2)[2]
    async with get_db_session() as session:
        app = (await session.execute(select(Application).where(Application.id == app_id))).scalar_one_or_none()
        if app:
            app.status = "REJECTED"
            app.review_reason = "Rejected by Central Management."
            await record_audit_log(
                session, callback.from_user.id, "REJECT_APPLICATION", "application", app.id, app.review_reason
            )
            await session.commit()
    await callback.answer("Application rejected.", show_alert=True)
    await cmd_or_cb_apps(callback)


@router.message(Command("referrals"))
@router.callback_query(F.data == "adm:refs")
async def cmd_or_cb_refs(target: Message | CallbackQuery) -> None:
    if await _deny_if_not_admin(target):
        return
    async with get_db_session() as session:
        refs = (
            await session.execute(
                select(Referral)
                .where(Referral.status.in_(["PENDING_VERIFICATION", "FLAGGED"]))
                .limit(5)
            )
        ).scalars().all()

    if not refs:
        msg = "No referrals awaiting verification or review."
        if isinstance(target, CallbackQuery):
            if target.message:
                await target.message.edit_text(msg, reply_markup=admin_menu_kb())
            await target.answer()
        else:
            await target.answer(msg, reply_markup=admin_menu_kb())
        return

    rows = []
    for r in refs:
        rows.append([
            InlineKeyboardButton(text=f"Verify {r.id[:8]} ({r.status})", callback_data=f"adm:ref_ok:{r.id}"),
            InlineKeyboardButton(text=f"Reject {r.id[:8]}", callback_data=f"adm:ref_no:{r.id}"),
        ])
    rows.append([InlineKeyboardButton(text="Back", callback_data="adm:stats")])
    kb = InlineKeyboardMarkup(inline_keyboard=rows)
    if isinstance(target, CallbackQuery):
        if target.message:
            await target.message.edit_text("<b>Referral Verification Queue</b>", reply_markup=kb, parse_mode="HTML")
        await target.answer()
    else:
        await target.answer("<b>Referral Verification Queue</b>", reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data.startswith("adm:ref_ok:"))
async def cb_ref_ok(callback: CallbackQuery) -> None:
    if await _deny_if_not_admin(callback):
        return
    ref_id = callback.data.split(":", 2)[2]
    try:
        async with get_db_session() as session:
            await review_referral(
                session,
                referral_id=ref_id,
                reviewer_telegram_id=callback.from_user.id,
                decision="SUCCESSFUL",
                reason="Verified by Central Management.",
            )
        await callback.answer("Referral verified as Successful.", show_alert=True)
    except Exception as exc:
        await callback.answer(str(exc)[:180], show_alert=True)
    await cmd_or_cb_refs(callback)


@router.callback_query(F.data.startswith("adm:ref_no:"))
async def cb_ref_no(callback: CallbackQuery) -> None:
    if await _deny_if_not_admin(callback):
        return
    ref_id = callback.data.split(":", 2)[2]
    async with get_db_session() as session:
        await review_referral(
            session,
            referral_id=ref_id,
            reviewer_telegram_id=callback.from_user.id,
            decision="REJECTED",
            reason="Rejected after manual review.",
        )
    await callback.answer("Referral rejected.", show_alert=True)
    await cmd_or_cb_refs(callback)


@router.message(Command("safety"))
@router.callback_query(F.data == "adm:safety")
async def cmd_or_cb_safety(target: Message | CallbackQuery) -> None:
    if await _deny_if_not_admin(target):
        return
    async with get_db_session() as session:
        reports = (
            await session.execute(select(Complaint).where(Complaint.status == "OPEN").limit(5))
        ).scalars().all()
    if not reports:
        text = "No open safety concern reports."
    else:
        lines = ["<b>Open Safety Reports (Confidential)</b>\n"]
        for r in reports:
            lines.append(f"• <code>{r.id[:8]}</code> [{r.category}]: {r.description[:120]}")
        text = "\n".join(lines)
    if isinstance(target, CallbackQuery):
        if target.message:
            await target.message.edit_text(text, reply_markup=admin_menu_kb(), parse_mode="HTML")
        await target.answer()
    else:
        await target.answer(text, reply_markup=admin_menu_kb(), parse_mode="HTML")


@router.message(Command("announcements"))
@router.callback_query(F.data == "adm:announce")
async def cb_announce_start(target: Message | CallbackQuery, state: FSMContext) -> None:
    if await _deny_if_not_admin(target):
        return
    await state.set_state(AdminStates.broadcast_audience)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=label, callback_data=f"admaud:{code}")]
            for label, code in AUDIENCES
        ]
    )
    if isinstance(target, CallbackQuery):
        if target.message:
            await target.message.edit_text("Select <b>Target Audience</b>:", reply_markup=kb, parse_mode="HTML")
        await target.answer()
    else:
        await target.answer("Select <b>Target Audience</b>:", reply_markup=kb, parse_mode="HTML")


@router.callback_query(AdminStates.broadcast_audience, F.data.startswith("admaud:"))
async def cb_announce_aud(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(ann_audience=callback.data.split(":", 1)[1])
    await state.set_state(AdminStates.broadcast_title)
    if callback.message:
        await callback.message.edit_text("Enter <b>Announcement Title</b>:", parse_mode="HTML")
    await callback.answer()


@router.message(AdminStates.broadcast_title)
async def msg_announce_title(message: Message, state: FSMContext) -> None:
    await state.update_data(ann_title=(message.text or "").strip())
    await state.set_state(AdminStates.broadcast_body)
    await message.answer("Enter <b>Announcement Message Body</b>:", parse_mode="HTML")


@router.message(AdminStates.broadcast_body)
async def msg_announce_body(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    settings = get_settings()
    main_bot = Bot(token=settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        async with get_db_session() as session:
            ann = await send_targeted_announcement(
                session,
                admin_telegram_id=message.from_user.id,
                title=data["ann_title"],
                body=(message.text or "").strip(),
                target_audience=data["ann_audience"],
                bot=main_bot,
            )
    finally:
        await main_bot.session.close()
    await message.answer(
        f"Announcement <b>{ann.title}</b> delivered via @{settings.bot_username} to {ann.sent_count} recipient(s).",
        reply_markup=admin_menu_kb(),
        parse_mode="HTML",
    )


@router.message(Command("opportunities"))
@router.callback_query(F.data == "adm:opp")
async def cb_opp_start(target: Message | CallbackQuery, state: FSMContext) -> None:
    if await _deny_if_not_admin(target):
        return
    await state.set_state(AdminStates.opp_category)
    msg = "Enter <b>Opportunity Category</b> (e.g. Built in Public Hackathon, Workshop, Startup Collaboration):"
    if isinstance(target, CallbackQuery):
        if target.message:
            await target.message.edit_text(msg, parse_mode="HTML")
        await target.answer()
    else:
        await target.answer(msg, parse_mode="HTML")


@router.message(AdminStates.opp_category)
async def msg_opp_cat(message: Message, state: FSMContext) -> None:
    await state.update_data(opp_cat=(message.text or "").strip())
    await state.set_state(AdminStates.opp_title)
    await message.answer("Enter <b>Opportunity Title</b>:", parse_mode="HTML")


@router.message(AdminStates.opp_title)
async def msg_opp_title(message: Message, state: FSMContext) -> None:
    await state.update_data(opp_title=(message.text or "").strip())
    await state.set_state(AdminStates.opp_desc)
    await message.answer("Enter <b>Description & Registration Details</b>:", parse_mode="HTML")


@router.message(AdminStates.opp_desc)
async def msg_opp_desc(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    async with get_db_session() as session:
        opp = await create_opportunity(
            session,
            admin_telegram_id=message.from_user.id,
            category=data["opp_cat"],
            title=data["opp_title"],
            description=(message.text or "").strip(),
            eligibility="All registered members",
            registration_info="Check official announcement or contact Network Manager",
        )
    await message.answer(
        f"Opportunity <b>{opp.title}</b> published!",
        reply_markup=admin_menu_kb(),
        parse_mode="HTML",
    )

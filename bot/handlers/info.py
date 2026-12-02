from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from bot.keyboards.main_menu import build_back_to_menu_keyboard
from bot.states.forms import SafetyReportStates
from config.settings import get_settings
from database.connection import get_db_session
from database.models.core import PolicyVersion
from services.notifications import list_opportunities, submit_safety_concern
from services.registration import get_user_by_telegram_id

router = Router(name="info_router")

SAFETY_CATEGORIES = [
    "Bullying",
    "Harassment",
    "Exploitation",
    "Threats / Intimidation",
    "Discrimination",
    "Abuse of Leadership Authority",
    "Misuse of Personal Information",
    "Other Conduct",
]


@router.callback_query(F.data == "menu:opportunities")
async def cb_opportunities(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        opps = await list_opportunities(session, limit=10)

    if not opps:
        text = (
            "<b>Opportunities & Events</b>\n\n"
            "No official opportunities have been published yet. Check back soon or keep notifications enabled in My Profile."
        )
    else:
        lines = ["<b>Official Opportunities</b>\n"]
        for o in opps:
            dates = f" | {o.start_date} -> {o.end_date}" if o.start_date else ""
            lines.append(
                f"• <b>{o.title}</b> [{o.category}] — <i>{o.status}</i>{dates}\n"
                f"  {o.description}\n  Eligibility: {o.eligibility}\n  Info: {o.registration_info}"
            )
        text = "\n\n".join(lines)

    if callback.message:
        await callback.message.edit_text(text, reply_markup=build_back_to_menu_keyboard(), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "menu:guidelines")
async def cb_guidelines(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        policies = (
            await session.execute(select(PolicyVersion).where(PolicyVersion.is_active.is_(True)))
        ).scalars().all()

    rows = [
        [InlineKeyboardButton(text=p.title[:42], callback_data=f"pol:{p.section_key}")]
        for p in policies[:14]
    ]
    rows.append([InlineKeyboardButton(text="Report a Safety Concern", callback_data="safety:start")])
    rows.append([InlineKeyboardButton(text="Contact Central Management", url=get_settings().network_manager_url)])
    rows.append([InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")])

    if callback.message:
        await callback.message.edit_text(
            "<b>Official Guidelines, Policies & Safety</b>\n\nSelect a section to read:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("pol:"))
async def cb_view_policy(callback: CallbackQuery) -> None:
    key = callback.data.split(":", 1)[1]
    async with get_db_session() as session:
        pol = (
            await session.execute(
                select(PolicyVersion).where(PolicyVersion.section_key == key, PolicyVersion.is_active.is_(True))
            )
        ).scalar_one_or_none()
    if not pol:
        await callback.answer("Policy section not found.", show_alert=True)
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Back to Guidelines", callback_data="menu:guidelines")],
            [InlineKeyboardButton(text="Main Menu", callback_data="menu:home")],
        ]
    )
    if callback.message:
        await callback.message.edit_text(
            f"<b>{pol.title}</b> (v{pol.version})\n\n{pol.content}",
            reply_markup=kb,
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "safety:start")
async def cb_safety_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(SafetyReportStates.category)
    rows = [
        [InlineKeyboardButton(text=cat, callback_data=f"safcat:{cat}")]
        for cat in SAFETY_CATEGORIES
    ]
    rows.append([InlineKeyboardButton(text="Cancel", callback_data="menu:guidelines")])
    if callback.message:
        await callback.message.edit_text(
            "<b>Report a Safety Concern</b>\n\n"
            "<i>Emergency Disclaimer: This bot is NOT an emergency response service. "
            "If anyone is in immediate danger, contact local emergency services first.</i>\n\n"
            "Confidentiality will be protected as far as reasonably possible, though absolute anonymity cannot always be guaranteed.\n\n"
            "Select the category of concern:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(SafetyReportStates.category, F.data.startswith("safcat:"))
async def cb_safety_category(callback: CallbackQuery, state: FSMContext) -> None:
    cat = callback.data.split(":", 1)[1]
    await state.update_data(safety_category=cat)
    await state.set_state(SafetyReportStates.description)
    if callback.message:
        await callback.message.edit_text(
            f"Category: <b>{cat}</b>\n\nPlease describe the incident and any relevant details:",
            reply_markup=build_back_to_menu_keyboard(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(SafetyReportStates.description)
async def msg_safety_desc(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, message.from_user.id)
        report = await submit_safety_concern(
            session,
            reporter_telegram_id=message.from_user.id,
            reporter_user_id=user.id if user else None,
            category=data["safety_category"],
            description=(message.text or "").strip(),
        )
    await message.answer(
        f"Your confidential report (Case ID: <code>{report.id[:8]}</code>) has been securely recorded for Central Management review.\n"
        "Retaliation against reporters is strictly prohibited.",
        reply_markup=build_back_to_menu_keyboard(),
        parse_mode="HTML",
    )

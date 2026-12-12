"""Current Hackathon handler (/hakathon, /hakathon1, /hakathon2, menu:hackathon)."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.keyboards.main_menu import build_back_to_menu_keyboard
from bot.states.forms import HackathonStates
from config.settings import get_settings
from database.connection import get_db_session
from services.hackathon import (
    HACKATHON_1_DEADLINE,
    HACKATHON_1_GUIDELINES_TEXT,
    HACKATHON_2_STATUS,
    HACKATHON_2_TITLE,
    HACKATHON_REWARDS_TEXT,
    HACKATHON_TITLE,
    get_hackathon_overview,
    participate_in_hackathon,
    submit_hackathon_code_entry,
)
from services.registration import get_user_by_telegram_id

router = Router(name="hackathon_router")


def _render_hackathon2_menu() -> tuple[str, InlineKeyboardMarkup]:
    text = (
        f"💻 <b>Hackathon 2: {HACKATHON_2_TITLE}</b>\n"
        f"Status: <b>{HACKATHON_2_STATUS}</b>\n\n"
        "Students contribute PRs to Baylight's upcoming open-source repo or partner student repos, "
        "earning verified <b>Contributor Badges</b> and <b>Paid Bounty Eligibility</b>.\n\n"
        "🔗 <b>Public Repo:</b> Coming Soon\n\n"
        "<i>Stay tuned in Your Network &amp; Opportunities for the official kickoff date!</i>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Back to Current Hackathons", callback_data="menu:hackathon")],
            [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
        ]
    )
    return text, kb


async def _render_hackathon_hub(tg_id: int) -> tuple[str, InlineKeyboardMarkup]:
    text = (
        "🏆 <b>Current Hackathons</b>\n\n"
        f"1️⃣ <b>{HACKATHON_TITLE}</b> (<b>LIVE</b>)\n"
        f"• Winner Announced: <b>{HACKATHON_1_DEADLINE}</b>\n"
        "• Command: /hakathon1\n\n"
        f"2️⃣ <b>{HACKATHON_2_TITLE}</b> (<b>{HACKATHON_2_STATUS}</b>)\n"
        "• Contribute PRs to earn verified Contributor badges &amp; paid bounty eligibility.\n"
        "• Command: /hakathon2\n\n"
        "Select a hackathon below:"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Hackathon 1: Giftcard Networking (LIVE)", callback_data="hack:1")],
            [InlineKeyboardButton(text="Hackathon 2: Open-Source Weekend (Soon)", callback_data="hack:2")],
            [InlineKeyboardButton(text="Hackathon Rewards", callback_data="hack:rewards")],
            [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
        ]
    )
    return text, kb


async def _render_hackathon1_menu(tg_id: int) -> tuple[str, InlineKeyboardMarkup]:
    settings = get_settings()
    direct_link = f"https://t.me/{settings.bot_username}?start=hakathon1"
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        ov = await get_hackathon_overview(session, user) if user else {"is_community_member": False, "my_participation": None}

    if not user:
        text = (
            f"🎄 <b>Hackathon 1: {HACKATHON_TITLE}</b>\n"
            f"📅 <b>Winner Decided:</b> {HACKATHON_1_DEADLINE}\n"
            f"🔗 <b>Direct Link:</b> <code>{direct_link}</code>\n\n"
            "• You can <b>Enter Someone's Hackathon ID</b> &amp; view <b>Hackathon Rewards</b> right now without registering!\n"
            "• To <b>Participate</b> and get your own Unique Hackathon ID, register via <b>Join Network</b> and join a community in <b>Your Network</b>."
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Enter Someone's Hackathon ID", callback_data="hack:enter_id")],
                [
                    InlineKeyboardButton(text="Hackathon Guidelines", callback_data="hack:guidelines"),
                    InlineKeyboardButton(text="Hackathon Rewards", callback_data="hack:rewards"),
                ],
                [InlineKeyboardButton(text="Join Network (To Participate)", callback_data="menu:join_network")],
                [InlineKeyboardButton(text="Back to Hackathons", callback_data="menu:hackathon")],
            ]
        )
        return text, kb

    if not ov["is_community_member"]:
        text = (
            f"🎄 <b>Hackathon 1: {HACKATHON_TITLE}</b>\n"
            f"📅 <b>Winner Decided:</b> {HACKATHON_1_DEADLINE}\n\n"
            "• Anyone registered can <b>Enter Someone's Hackathon ID</b> right now.\n"
            "• To <b>Participate</b> and get your own Unique Event ID, join or create a community in <b>Your Network</b> first!\n"
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Enter Someone's Hackathon ID", callback_data="hack:enter_id")],
                [
                    InlineKeyboardButton(text="Hackathon Guidelines", callback_data="hack:guidelines"),
                    InlineKeyboardButton(text="Hackathon Rewards", callback_data="hack:rewards"),
                ],
                [InlineKeyboardButton(text="Open Your Network (To Participate)", callback_data="menu:your_network")],
                [InlineKeyboardButton(text="Back to Hackathons", callback_data="menu:hackathon")],
            ]
        )
        return text, kb

    my_p = ov["my_participation"]
    my_line = (
        f"\n🆔 <b>Your Unique Hackathon ID:</b> <code>{my_p['hackathon_code']}</code>\n"
        f"👥 <b>People Who Entered Your ID:</b> <b>{my_p['score']}</b>\n"
        f"🌐 <b>Your Giftcard Site:</b> {my_p['website_url'] or '<i>Not submitted yet</i>'}\n"
        f"🔗 <b>Direct Link for Your Website:</b>\n<code>{direct_link}</code>\n"
        if my_p
        else f"\n🔗 <b>Direct Link for Participants:</b> <code>{direct_link}</code>\n"
        "<i>Tap <b>Participate in Hackathon</b> below to get your Unique Hackathon ID!</i>\n"
    )

    text = (
        f"🎄 <b>Hackathon 1: {HACKATHON_TITLE}</b>\n"
        f"📅 <b>Winner Announcement:</b> {HACKATHON_1_DEADLINE}\n\n"
        "<b>Rules &amp; How It Works:</b>\n"
        "1. Build a Christmas / New Year Giftcard website (on GitHub Pages or anywhere).\n"
        "2. Share it with everyone as a festive giftcard.\n"
        f"3. Put your <b>Unique Hackathon ID</b> &amp; direct link (<code>{direct_link}</code>) on your site so visitors enter your ID here!\n"
        f"{my_line}"
    )
    rows = [
        [InlineKeyboardButton(text="Enter Someone's Hackathon ID", callback_data="hack:enter_id")],
        [InlineKeyboardButton(text="Participate / Update Giftcard URL", callback_data="hack:participate")],
    ]
    if my_p:
        rows.append([InlineKeyboardButton(text=f"My Entries ({my_p['score']} people)", callback_data="hack:my_voters")])
    rows.append(
        [
            InlineKeyboardButton(text="Hackathon Guidelines", callback_data="hack:guidelines"),
            InlineKeyboardButton(text="Hackathon Rewards", callback_data="hack:rewards"),
        ]
    )
    rows.append([InlineKeyboardButton(text="Back to Current Hackathons", callback_data="menu:hackathon")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("hakathon", "hackathon"))
async def cmd_hackathon(message: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = await _render_hackathon_hub(message.from_user.id)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.message(Command("hakathon1", "hackathon1"))
async def cmd_hackathon1(message: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = await _render_hackathon1_menu(message.from_user.id)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.message(Command("hakathon2", "hackathon2"))
async def cmd_hackathon2(message: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = _render_hackathon2_menu()
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "menu:hackathon")
async def cb_hackathon_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    text, kb = await _render_hackathon_hub(callback.from_user.id)
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "hack:1")
async def cb_hackathon1(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    text, kb = await _render_hackathon1_menu(callback.from_user.id)
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "hack:2")
async def cb_hackathon2(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    text, kb = _render_hackathon2_menu()
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "hack:my_voters")
async def cb_hackathon_my_voters(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        ov = await get_hackathon_overview(session, user) if user else {}
    my_p = ov.get("my_participation")
    if not my_p:
        await callback.answer("Participate in Hackathon 1 first!", show_alert=True)
        return
    voters = my_p.get("voters") or []
    lines = [
        f"👥 <b>People Who Entered Your ID (<code>{my_p['hackathon_code']}</code>)</b>",
        f"Total Count: <b>{my_p['score']}</b>\n",
    ]
    if not voters:
        lines.append("No one has entered your Hackathon ID yet. Share your Giftcard website!")
    else:
        for idx, v in enumerate(voters[:30], start=1):
            lines.append(f"{idx}. <b>{v['name']}</b> (<code>{v['member_id']}</code>) — {v['entered_at']}")
    if callback.message:
        await callback.message.edit_text(
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Back to Hackathon 1", callback_data="hack:1")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "hack:guidelines")
async def cb_hackathon_guidelines(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            HACKATHON_1_GUIDELINES_TEXT,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Back to Hackathon 1", callback_data="hack:1")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "hack:rewards")
async def cb_hackathon_rewards(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            HACKATHON_REWARDS_TEXT,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Back to Current Hackathons", callback_data="menu:hackathon")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "hack:enter_id")
async def cb_hack_enter_id(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(HackathonStates.waiting_entry_code)
    if callback.message:
        await callback.message.edit_text(
            "🔑 <b>Enter Unique Hackathon ID</b>\n\n"
            "Enter the Unique Event ID shown on the friend's Christmas/New Year Giftcard website (e.g. <code>BL-EVT-1042</code>):",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="hack:1")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(HackathonStates.waiting_entry_code)
async def msg_hack_enter_id(message: Message, state: FSMContext) -> None:
    code = (message.text or "").strip().upper()
    async with get_db_session() as session:
        voter = await get_user_by_telegram_id(session, message.from_user.id)
        try:
            part, owner = await submit_hackathon_code_entry(
                session,
                voter_telegram_id=message.from_user.id,
                voter_name=message.from_user.full_name or "Telegram User",
                voter_user=voter,
                hackathon_code=code,
            )
        except ValueError as exc:
            await message.answer(
                f"❌ {exc}",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[[InlineKeyboardButton(text="Back to Hackathon 1", callback_data="hack:1")]]
                ),
            )
            return

    await state.clear()
    await message.answer(
        f"✅ <b>Hackathon ID Recorded!</b>\n\n"
        f"You supported <b>{owner.full_name}</b> (<code>{part.hackathon_code}</code>)!\n"
        "Now tap <b>Participate</b> to get your own Unique Hackathon ID and compete for rewards!",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Open Hackathon 1", callback_data="hack:1")]]
        ),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "hack:participate")
async def cb_hack_participate(callback: CallbackQuery, state: FSMContext) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            await callback.answer("Register first via Join Network.", show_alert=True)
            return
        try:
            part = await participate_in_hackathon(session, user=user)
        except ValueError as exc:
            await callback.answer(str(exc), show_alert=True)
            return

    await state.set_state(HackathonStates.waiting_website_url)
    settings = get_settings()
    direct_link = f"https://t.me/{settings.bot_username}?start=hakathon1"
    if callback.message:
        await callback.message.edit_text(
            f"🚀 <b>You're In Hackathon 1!</b>\n\n"
            f"🆔 <b>Your Unique Hackathon ID:</b> <code>{part.hackathon_code}</code>\n"
            f"👥 <b>People Who Entered Your ID:</b> {part.score}\n"
            f"🔗 <b>Direct Link for Your Website:</b>\n<code>{direct_link}</code>\n\n"
            "<b>Next Step:</b>\n"
            "1. Create a Christmas / New Year Giftcard website (on GitHub Pages or anywhere).\n"
            "2. Put your Unique ID &amp; the direct link above on your giftcard site.\n"
            "3. Reply below with your <b>Giftcard Website URL</b> to save it:",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Back to Hackathon 1", callback_data="hack:1")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(HackathonStates.waiting_website_url)
async def msg_hack_website(message: Message, state: FSMContext) -> None:
    url = (message.text or "").strip()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, message.from_user.id)
        if not user:
            await state.clear()
            return
        try:
            part = await participate_in_hackathon(session, user=user, website_url=url)
        except ValueError as exc:
            await state.clear()
            await message.answer(f"❌ {exc}", reply_markup=build_back_to_menu_keyboard())
            return
    await state.clear()
    await message.answer(
        f"✅ <b>Giftcard Website Saved!</b>\n\n"
        f"ID: <code>{part.hackathon_code}</code>\n"
        f"URL: {part.website_url}",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Open Hackathon 1", callback_data="hack:1")]]
        ),
        parse_mode="HTML",
    )

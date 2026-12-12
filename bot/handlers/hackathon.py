"""Current Hackathon handler (/hakathon, /hackathon, menu:hackathon)."""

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
    HACKATHON_REWARDS_TEXT,
    HACKATHON_TITLE,
    get_hackathon_overview,
    participate_in_hackathon,
    submit_hackathon_code_entry,
)
from services.registration import get_user_by_telegram_id

router = Router(name="hackathon_router")


async def _render_hackathon_menu(tg_id: int) -> tuple[str, InlineKeyboardMarkup]:
    settings = get_settings()
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, tg_id)
        if not user:
            return (
                "<b>Current Hackathon</b>\n\nPlease register via <b>Join Network</b> first, then join a community in <b>Your Network</b>.",
                build_back_to_menu_keyboard(),
            )
        ov = await get_hackathon_overview(session, user)

    if not ov["is_community_member"]:
        text = (
            f"🎯 <b>{HACKATHON_TITLE}</b>\n\n"
            "🔒 <b>Community Members Only:</b>\n"
            "To enter a Hackathon ID or participate in this Hackathon, you must first join or create a community in <b>Your Network</b>!\n\n"
            "<i>This helps our student communities grow together.</i>"
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Open Your Network", callback_data="menu:your_network")],
                [InlineKeyboardButton(text="Hackathon Rewards", callback_data="hack:rewards")],
                [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
            ]
        )
        return text, kb

    my_p = ov["my_participation"]
    my_line = (
        f"\n🆔 <b>Your Unique Hackathon ID:</b> <code>{my_p['hackathon_code']}</code>\n"
        f"🌐 <b>Giftcard Site:</b> {my_p['website_url'] or '<i>Not submitted yet</i>'}\n"
        f"⭐ <b>Your Connections Score:</b> <b>{my_p['score']}</b>\n"
        f"🔗 <b>Share Bot Link:</b> https://t.me/{settings.bot_username}?start=hakathon\n"
        if my_p
        else "\n<i>Tap <b>Participate in Hackathon</b> below to get your Unique Hackathon ID!</i>\n"
    )

    text = (
        f"🎄 <b>{HACKATHON_TITLE}</b>\n\n"
        "<b>How It Works:</b>\n"
        "1. Build a Christmas / New Year Giftcard website (on GitHub Pages or anywhere).\n"
        "2. Share your festive giftcard with friends &amp; students.\n"
        "3. Convince visitors to open this bot (<code>/hakathon</code>) and enter <b>your Unique Hackathon ID</b>!\n"
        f"{my_line}"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Enter Someone's Hackathon ID", callback_data="hack:enter_id")],
            [InlineKeyboardButton(text="Participate in Hackathon", callback_data="hack:participate")],
            [InlineKeyboardButton(text="Hackathon Rewards", callback_data="hack:rewards")],
            [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
        ]
    )
    return text, kb


@router.message(Command("hakathon", "hackathon"))
async def cmd_hackathon(message: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = await _render_hackathon_menu(message.from_user.id)
    await message.answer(text, reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "menu:hackathon")
async def cb_hackathon_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    text, kb = await _render_hackathon_menu(callback.from_user.id)
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "hack:rewards")
async def cb_hackathon_rewards(callback: CallbackQuery) -> None:
    if callback.message:
        await callback.message.edit_text(
            HACKATHON_REWARDS_TEXT,
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Back to Hackathon", callback_data="menu:hackathon")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "hack:enter_id")
async def cb_hack_enter_id(callback: CallbackQuery, state: FSMContext) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        ov = await get_hackathon_overview(session, user) if user else {"is_community_member": False}
    if not ov["is_community_member"]:
        await callback.answer("Join a community in Your Network first!", show_alert=True)
        return
    await state.set_state(HackathonStates.waiting_entry_code)
    if callback.message:
        await callback.message.edit_text(
            "🔑 <b>Enter Unique Hackathon ID</b>\n\n"
            "Enter the Unique Hackathon ID shown on the friend's Christmas/New Year Giftcard website (e.g. <code>DN-HACK-1042</code>):",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="menu:hackathon")]]
            ),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(HackathonStates.waiting_entry_code)
async def msg_hack_enter_id(message: Message, state: FSMContext) -> None:
    code = (message.text or "").strip().upper()
    async with get_db_session() as session:
        voter = await get_user_by_telegram_id(session, message.from_user.id)
        if not voter:
            await state.clear()
            await message.answer("Register first via Join Network.", reply_markup=build_back_to_menu_keyboard())
            return
        try:
            part, owner = await submit_hackathon_code_entry(session, voter_user=voter, hackathon_code=code)
        except ValueError as exc:
            await message.answer(
                f"❌ {exc}",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[[InlineKeyboardButton(text="Back to Hackathon", callback_data="menu:hackathon")]]
                ),
            )
            return

    await state.clear()
    await message.answer(
        f"✅ <b>Hackathon ID Recorded!</b>\n\n"
        f"You supported <b>{owner.full_name}</b> (<code>{part.hackathon_code}</code>)!\n"
        "Now tap <b>Participate in Hackathon</b> to get your own Unique Hackathon ID and compete for rewards!",
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text="Open Current Hackathon", callback_data="menu:hackathon")]]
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
    if callback.message:
        await callback.message.edit_text(
            f"🚀 <b>You're In the Hackathon!</b>\n\n"
            f"🆔 <b>Your Unique Hackathon ID:</b> <code>{part.hackathon_code}</code>\n"
            f"⭐ <b>Current Score:</b> {part.score}\n\n"
            "<b>Next Step:</b>\n"
            "1. Create a Christmas / New Year Giftcard website (on GitHub Pages or anywhere).\n"
            f"2. Put your Unique ID (<code>{part.hackathon_code}</code>) &amp; bot link "
            f"(<code>https://t.me/{settings.bot_username}?start=hakathon</code>) on your giftcard site.\n"
            "3. Reply below with your <b>Giftcard Website URL</b> to register your link (or tap Back if you'll add it later):",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[[InlineKeyboardButton(text="Back to Hackathon", callback_data="menu:hackathon")]]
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
            inline_keyboard=[[InlineKeyboardButton(text="Open Current Hackathon", callback_data="menu:hackathon")]]
        ),
        parse_mode="HTML",
    )

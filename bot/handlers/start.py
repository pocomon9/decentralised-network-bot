from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.filters.command import CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.keyboards.main_menu import build_back_to_menu_keyboard, build_main_menu_keyboard
from config.settings import get_settings

router = Router(name="start_router")

WELCOME_TEXT = (
    "🌐 <b>Welcome to Baylight — Decentralised Network!</b>\n\n"
    "Build the <b>biggest connection with the biggest decentralised network</b> of independent communities.\n"
    "Open for college students, graduates &amp; builders — create your own community, collaborate across campuses &amp; cities, "
    "and unlock <b>earning opportunities</b>, hackathons, bounties, startups, and leadership roles.\n\n"
    "<i>Independent Communities. Shared Opportunities.</i>\n"
    "<i>Your campus. Your community. One connected network.</i>"
)


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, state: FSMContext) -> None:
    """Handle /start (including referral & /start hakathon1 / hakathon2 deep links) and display Main Menu."""
    if command.args:
        arg = command.args.strip().lower()
        if arg in {"hakathon", "hackathon", "hakathon1", "hackathon1"}:
            from bot.handlers.hackathon import _render_hackathon1_menu
            text, kb = await _render_hackathon1_menu(message.from_user.id)
            await message.answer(text, reply_markup=kb, parse_mode="HTML")
            return
        if arg in {"hakathon2", "hackathon2"}:
            from bot.handlers.hackathon import _render_hackathon2_menu
            text, kb = await _render_hackathon2_menu()
            await message.answer(text, reply_markup=kb, parse_mode="HTML")
            return
        await state.update_data(referral_code_used=command.args.strip().upper())

    await message.answer(
        WELCOME_TEXT,
        reply_markup=build_main_menu_keyboard(),
        parse_mode="HTML",
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    """Handle /help with clear guidance."""
    text = (
        "<b>Decentralised Network — Help &amp; Support</b>\n\n"
        "Use /start at any time to return to the main menu.\n"
        "For any query, open <b>Help &amp; Support</b> from the Main Menu or use "
        "<b>Guidelines &amp; Policies → Report a Safety Concern</b>.\n\n"
        "<i>Note: This bot is not an emergency response service. If anyone is in immediate danger, "
        "contact local emergency services first.</i>"
    )
    await message.answer(
        text,
        reply_markup=build_back_to_menu_keyboard(),
        parse_mode="HTML",
        disable_web_page_preview=True,
    )


@router.callback_query(F.data == "menu:home")
async def cb_home(callback: CallbackQuery, state: FSMContext) -> None:
    """Return to the main menu cleanly."""
    current = await state.get_data()
    ref_code = current.get("referral_code_used")
    await state.clear()
    if ref_code:
        await state.update_data(referral_code_used=ref_code)

    if callback.message:
        await callback.message.edit_text(
            WELCOME_TEXT,
            reply_markup=build_main_menu_keyboard(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "menu:help_support")
async def cb_help_support(callback: CallbackQuery) -> None:
    """Show Help & Support details."""
    text = (
        "<b>Help &amp; Support</b>\n\n"
        "Select any option from the Main Menu to navigate Decentralised Network.\n"
        "For any query, you can also submit an unlisted college, review Guidelines &amp; Policies, "
        "or report a concern confidentially.\n\n"
        "<i>Emergency Disclaimer: This bot is not an emergency service. In immediate danger, "
        "contact your local emergency authorities first.</i>"
    )
    if callback.message:
        await callback.message.edit_text(
            text,
            reply_markup=build_back_to_menu_keyboard(),
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
    await callback.answer()

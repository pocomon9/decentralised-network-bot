from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from bot.keyboards.main_menu import build_back_to_menu_keyboard, build_main_menu_keyboard
from config.settings import get_settings

router = Router(name="start_router")

WELCOME_TEXT = (
    "🌐 <b>Welcome to Decentralised Network!</b>\n\n"
    "A connected network of independent student communities.\n"
    "Connect beyond your campus, build your own student community, collaborate with students "
    "from different colleges and explore opportunities in technology, innovation, startups and leadership.\n\n"
    "<i>Independent Communities. Shared Opportunities.</i>\n"
    "<i>Your campus. Your community. One connected network.</i>"
)

PHASE_NOTICE = {
    "menu:join_network": "Student Registration (Phase 2) is scheduled next. Your onboarding flow will be enabled here.",
    "menu:campus_leadership": "Campus Leadership Nominee System (Phase 3) is scheduled next.",
    "menu:find_college": "Find My College (Phase 3) will let you search by Country -> State -> College.",
    "menu:explore_communities": "Community Directory (Phase 5) is scheduled in an upcoming phase.",
    "menu:my_referrals": "Referral Dashboard (Phase 4) is scheduled in an upcoming phase.",
    "menu:my_community": "My Community Management (Phase 5) is scheduled in an upcoming phase.",
    "menu:opportunities": "Opportunities & Hackathons (Phase 8) is scheduled in an upcoming phase.",
    "menu:guidelines": "Guidelines & Policies (Phase 6) is scheduled in an upcoming phase.",
    "menu:my_profile": "My Profile (Phase 2) is scheduled next.",
}


@router.message(CommandStart())
async def cmd_start(message: Message) -> None:
    """Handle /start and display the Decentralised Network welcome screen and main menu."""
    await message.answer(
        WELCOME_TEXT,
        reply_markup=build_main_menu_keyboard(),
        parse_mode="HTML",
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    """Handle /help with clear guidance and Network Manager contact."""
    settings = get_settings()
    text = (
        "<b>Decentralised Network — Help & Support</b>\n\n"
        "Use /start at any time to return to the main menu.\n"
        f"For official community setup or unlisted college assistance, contact the Network Manager:\n"
        f"{settings.network_manager_url}\n\n"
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
async def cb_home(callback: CallbackQuery) -> None:
    """Return to the main menu."""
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
    settings = get_settings()
    text = (
        "<b>Help & Support</b>\n\n"
        "Select any option from the Main Menu to navigate Decentralised Network.\n"
        f"Network Manager: {settings.network_manager_url}\n\n"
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


@router.callback_query(F.data.in_(set(PHASE_NOTICE.keys())))
async def cb_upcoming_phase_notice(callback: CallbackQuery) -> None:
    """Provide honest status for modules scheduled in upcoming phases."""
    notice = PHASE_NOTICE.get(callback.data or "", "This module is scheduled in an upcoming phase.")
    if callback.message:
        await callback.message.edit_text(
            f"<b>Module Status</b>\n\n{notice}",
            reply_markup=build_back_to_menu_keyboard(),
            parse_mode="HTML",
        )
    await callback.answer()

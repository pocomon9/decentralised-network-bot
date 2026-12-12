from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config.settings import get_settings

MAIN_MENU_ITEMS = [
    ("Join Network", "menu:join_network"),
    ("Your Network", "menu:your_network"),
    ("Find My College", "menu:find_college"),
    ("My Referrals", "menu:my_referrals"),
    ("My Community", "menu:my_community"),
    ("Opportunities", "menu:opportunities"),
    ("Guidelines & Policies", "menu:guidelines"),
    ("My Profile", "menu:my_profile"),
    ("Help & Support", "menu:help_support"),
]


def build_main_menu_keyboard() -> InlineKeyboardMarkup:
    """Build the clean, two-column inline keyboard for the Decentralised Network main menu."""
    builder = InlineKeyboardBuilder()
    for label, callback_data in MAIN_MENU_ITEMS:
        builder.button(text=label, callback_data=callback_data)
    builder.adjust(2)
    webapp_url = (get_settings().webapp_url or "").strip()
    if webapp_url.startswith("https://"):
        builder.row(
            InlineKeyboardButton(
                text="Open Your Network WebApp",
                web_app=WebAppInfo(url=webapp_url),
            )
        )
    return builder.as_markup()


def build_back_to_menu_keyboard() -> InlineKeyboardMarkup:
    """Build a simple Back to Main Menu inline keyboard."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")]
        ]
    )

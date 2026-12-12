import pytest

from bot.handlers.start import WELCOME_TEXT
from bot.keyboards.main_menu import MAIN_MENU_ITEMS, build_back_to_menu_keyboard, build_main_menu_keyboard
from bot.main import create_dispatcher
from config.settings import Settings


def test_settings_parses_super_admin_ids():
    settings = Settings(SUPER_ADMIN_IDS="111111, 222222, invalid, 333333")
    assert settings.super_admin_ids == [111111, 222222, 333333]


def test_welcome_text_contains_required_branding():
    assert "Baylight" in WELCOME_TEXT
    assert "Decentralised Network" in WELCOME_TEXT
    assert "Independent Communities. Shared Opportunities." in WELCOME_TEXT
    assert "Your campus. Your community. One connected network." in WELCOME_TEXT


def test_main_menu_keyboard_has_all_required_buttons():
    markup = build_main_menu_keyboard()
    labels = [btn.text for row in markup.inline_keyboard for btn in row]
    expected = [
        "Join Network",
        "Your Network",
        "Current Hackathon",
        "My Referrals",
        "My Community",
        "Opportunities",
        "Guidelines & Policies",
        "My Profile",
        "Help & Support",
        "Open Your Network WebApp",
    ]
    assert labels == expected
    assert len(MAIN_MENU_ITEMS) == 9


def test_back_to_menu_keyboard():
    markup = build_back_to_menu_keyboard()
    assert len(markup.inline_keyboard) == 1
    assert markup.inline_keyboard[0][0].callback_data == "menu:home"


def test_dispatcher_registers_start_router():
    dp = create_dispatcher()
    router_names = [r.name for r in dp.sub_routers]
    assert "start_router" in router_names
    assert "admin_router" not in router_names

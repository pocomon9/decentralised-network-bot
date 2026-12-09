from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.keyboards.main_menu import build_back_to_menu_keyboard
from bot.states.forms import CollegeSearchStates
from config.settings import get_settings
from database.connection import get_db_session
from database.models.core import College
from services.colleges import (
    get_college_public_card,
    list_cities_by_state,
    list_colleges_by_city,
    list_countries,
    list_states_by_country,
    search_colleges,
    submit_unlisted_college,
)
from sqlalchemy import select

router = Router(name="colleges_router")


def format_college_card(card: dict) -> str:
    """
    CRITICAL DISPLAY RULE:
    Display Community Name (never the Campus Leader's personal name or contact details).
    """
    community_line = f"<b>Community:</b> {card['community_name']}\n" if card.get("community_name") else ""
    return (
        f"<b>{card['official_name']}</b>\n"
        f"{community_line}"
        f"<b>Location:</b> {card['city']}, {card['state']}, {card['country']}\n"
        f"<b>Status:</b> {card['status_label']}"
    )


@router.callback_query(F.data == "menu:find_college")
async def cb_find_college(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Browse: Country -> State -> City -> College", callback_data="col:browse_countries:0")],
            [InlineKeyboardButton(text="Search by Name / City / Alias", callback_data="col:search_prompt")],
            [InlineKeyboardButton(text="Submit Unlisted College", callback_data="col:unlisted_start")],
            [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
        ]
    )
    if callback.message:
        await callback.message.edit_text(
            "<b>Find My College</b>\n\n"
            "Browse the global college directory by Country -> State -> City -> College, or search directly.",
            reply_markup=kb,
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("col:browse_countries:"))
async def cb_browse_countries(callback: CallbackQuery, state: FSMContext) -> None:
    page = int(callback.data.split(":")[-1])
    async with get_db_session() as session:
        countries = await list_countries(session)
    await state.update_data(browse_countries=countries)

    per_page = 12
    start = page * per_page
    chunk = list(enumerate(countries[start : start + per_page], start=start))
    rows = []
    for idx in range(0, len(chunk), 2):
        row = [
            InlineKeyboardButton(text=name, callback_data=f"col:cidx:{i}:0")
            for i, name in chunk[idx : idx + 2]
        ]
        rows.append(row)

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"col:browse_countries:{page - 1}"))
    if start + per_page < len(countries):
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"col:browse_countries:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="Back", callback_data="menu:find_college")])

    if callback.message:
        await callback.message.edit_text(
            f"<b>Select Country</b> ({len(countries)} countries available):",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("col:cidx:"))
async def cb_country_states(callback: CallbackQuery, state: FSMContext) -> None:
    _, _, cidx_str, page_str = callback.data.split(":", 3)
    cidx, page = int(cidx_str), int(page_str)
    data = await state.get_data()
    countries = data.get("browse_countries")
    if not countries:
        async with get_db_session() as session:
            countries = await list_countries(session)
    country = countries[cidx]

    async with get_db_session() as session:
        states = await list_states_by_country(session, country)
    await state.update_data(browse_country=country, browse_cidx=cidx, browse_states=states)

    per_page = 12
    start = page * per_page
    chunk = list(enumerate(states[start : start + per_page], start=start))
    rows = [[InlineKeyboardButton(text=s, callback_data=f"col:sidx:{i}:0")] for i, s in chunk]

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"col:cidx:{cidx}:{page - 1}"))
    if start + per_page < len(states):
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"col:cidx:{cidx}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="Back to Countries", callback_data="col:browse_countries:0")])

    if callback.message:
        await callback.message.edit_text(
            f"<b>{country} — Select State / Region</b> ({len(states)}):",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("col:sidx:"))
async def cb_state_cities(callback: CallbackQuery, state: FSMContext) -> None:
    _, _, sidx_str, page_str = callback.data.split(":", 3)
    sidx, page = int(sidx_str), int(page_str)
    data = await state.get_data()
    country = data.get("browse_country", "India")
    cidx = data.get("browse_cidx", 0)
    states = data.get("browse_states", [])
    if not states:
        async with get_db_session() as session:
            states = await list_states_by_country(session, country)
    state_name = states[sidx]

    async with get_db_session() as session:
        cities = await list_cities_by_state(session, country, state_name)
    await state.update_data(browse_state=state_name, browse_sidx=sidx, browse_cities=cities)

    per_page = 12
    start = page * per_page
    chunk = list(enumerate(cities[start : start + per_page], start=start))
    rows = []
    for idx in range(0, len(chunk), 2):
        rows.append([
            InlineKeyboardButton(text=ct, callback_data=f"col:ctidx:{i}:0")
            for i, ct in chunk[idx : idx + 2]
        ])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"col:sidx:{sidx}:{page - 1}"))
    if start + per_page < len(cities):
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"col:sidx:{sidx}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="Back to States", callback_data=f"col:cidx:{cidx}:0")])

    if callback.message:
        await callback.message.edit_text(
            f"<b>{state_name}, {country} — Select City</b> ({len(cities)} cities):",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("col:ctidx:"))
async def cb_city_colleges(callback: CallbackQuery, state: FSMContext) -> None:
    _, _, ctidx_str, page_str = callback.data.split(":", 3)
    ctidx, page = int(ctidx_str), int(page_str)
    data = await state.get_data()
    country = data.get("browse_country", "India")
    state_name = data.get("browse_state", "")
    sidx = data.get("browse_sidx", 0)
    cities = data.get("browse_cities", [])
    if not cities:
        async with get_db_session() as session:
            cities = await list_cities_by_state(session, country, state_name)
    city = cities[ctidx]

    per_page = 8
    async with get_db_session() as session:
        items, total = await list_colleges_by_city(
            session, country, state_name, city, offset=page * per_page, limit=per_page
        )

    rows = [
        [InlineKeyboardButton(text=c.official_name[:45], callback_data=f"col:view:{c.id}")]
        for c in items
    ]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"col:ctidx:{ctidx}:{page - 1}"))
    if (page + 1) * per_page < total:
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"col:ctidx:{ctidx}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="College Not Listed? Submit Here", callback_data="col:unlisted_start")])
    rows.append([InlineKeyboardButton(text="Help & Support", callback_data="menu:help_support")])
    rows.append([InlineKeyboardButton(text="Back to Cities", callback_data=f"col:sidx:{sidx}:0")])

    if callback.message:
        await callback.message.edit_text(
            f"<b>{city}, {state_name}, {country}</b> ({total} colleges):",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data.startswith("col:view:"))
async def cb_view_college(callback: CallbackQuery) -> None:
    college_id = callback.data.split(":", 2)[2]
    async with get_db_session() as session:
        college = (await session.execute(select(College).where(College.id == college_id))).scalar_one_or_none()
        if not college:
            await callback.answer("College not found.", show_alert=True)
            return
        card = await get_college_public_card(session, college)

    buttons = []
    if card["status_code"] in {"AVAILABLE", "RECRUITMENT_REOPENED", "NOMINEE_UNDER_REVIEW", "BRANCH_CONFIRMED"}:
        buttons.append([InlineKeyboardButton(text="Apply as Campus Leader Nominee", callback_data=f"lead:apply:{college.id}")])
    buttons.append([InlineKeyboardButton(text="Back to Search", callback_data="menu:find_college")])
    buttons.append([InlineKeyboardButton(text="Main Menu", callback_data="menu:home")])

    if callback.message:
        await callback.message.edit_text(
            format_college_card(card),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(F.data == "col:search_prompt")
async def cb_search_prompt(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CollegeSearchStates.waiting_query)
    if callback.message:
        await callback.message.edit_text(
            "Send the <b>college name, city, state, or abbreviation</b> to search:",
            reply_markup=build_back_to_menu_keyboard(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(CollegeSearchStates.waiting_query)
async def msg_college_search(message: Message, state: FSMContext) -> None:
    q = (message.text or "").strip()
    await state.clear()
    async with get_db_session() as session:
        results = await search_colleges(session, q, limit=8)

    if not results:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="Submit Unlisted College", callback_data="col:unlisted_start")],
                [InlineKeyboardButton(text="Contact Network Manager", url=get_settings().network_manager_url)],
                [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
            ]
        )
        await message.answer(
            "No matching college found in the directory.\n\n"
            "You can submit your college for central verification or contact the Network Manager.",
            reply_markup=kb,
        )
        return

    rows = [[InlineKeyboardButton(text=f"{c.official_name[:40]} ({c.city})", callback_data=f"col:view:{c.id}")] for c in results]
    rows.append([InlineKeyboardButton(text="Back to Search", callback_data="menu:find_college")])
    await message.answer(
        f"Found {len(results)} matching college(s):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data == "col:unlisted_start")
async def cb_unlisted_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CollegeSearchStates.unlisted_name)
    if callback.message:
        await callback.message.edit_text(
            "Enter the <b>Official College / University Name</b> to submit for central verification:",
            reply_markup=build_back_to_menu_keyboard(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(CollegeSearchStates.unlisted_name)
async def msg_unlisted_name(message: Message, state: FSMContext) -> None:
    await state.update_data(unlisted_name=(message.text or "").strip())
    await state.set_state(CollegeSearchStates.unlisted_city)
    await message.answer("Enter the <b>City</b>:", parse_mode="HTML")


@router.message(CollegeSearchStates.unlisted_city)
async def msg_unlisted_city(message: Message, state: FSMContext) -> None:
    await state.update_data(unlisted_city=(message.text or "").strip())
    await state.set_state(CollegeSearchStates.unlisted_state)
    await message.answer("Enter the <b>State / Province</b>:", parse_mode="HTML")


@router.message(CollegeSearchStates.unlisted_state)
async def msg_unlisted_state(message: Message, state: FSMContext) -> None:
    await state.update_data(unlisted_state=(message.text or "").strip())
    await state.set_state(CollegeSearchStates.unlisted_country)
    await message.answer("Enter the <b>Country</b>:", parse_mode="HTML")


@router.message(CollegeSearchStates.unlisted_country)
async def msg_unlisted_country(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    async with get_db_session() as session:
        college, created = await submit_unlisted_college(
            session,
            official_name=data["unlisted_name"],
            city=data["unlisted_city"],
            state=data["unlisted_state"],
            country=(message.text or "").strip(),
            submitted_by_telegram_id=message.from_user.id,
        )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Contact Network Manager", url=get_settings().network_manager_url)],
            [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
        ]
    )
    msg = (
        f"Submitted <b>{college.official_name}</b> for central verification (Code: <code>{college.college_code}</code>)."
        if created
        else f"<b>{college.official_name}</b> is already in our directory (Status: {college.branch_status})."
    )
    await message.answer(msg, reply_markup=kb, parse_mode="HTML")

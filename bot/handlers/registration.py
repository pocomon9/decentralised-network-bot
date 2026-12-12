from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from bot.keyboards.main_menu import build_back_to_menu_keyboard, build_main_menu_keyboard
from bot.states.forms import ProfileEditStates, RegistrationStates
from config.settings import get_settings
from database.connection import get_db_session
from database.models.core import College
from services.colleges import (
    list_cities_by_state,
    list_colleges_by_city,
    list_countries,
    list_states_by_country,
    search_colleges,
)
from services.registration import (
    build_referral_link,
    get_user_by_telegram_id,
    get_user_skills,
    register_student,
    update_permitted_profile,
)

router = Router(name="registration_router")

DEPARTMENTS = ["Campus Management", "Media & Promotion", "Technical"]
COURSES = ["BTech / BE", "BCA / BSc CS", "MCA / MTech", "BBA / MBA", "BA / BCom", "Other"]
ACADEMIC_YEARS = ["1st Year", "2nd Year", "3rd Year", "4th Year", "Postgrad"]
COMMON_SKILLS = [
    "Python", "Web Development", "AI/ML", "Web3 / Blockchain",
    "Cybersecurity", "UI/UX", "Graphic Design", "Content Writing",
    "Event Management", "Social Media", "Marketing", "Operations",
]

CONSENT_TEXT = (
    "<b>Student Registration — Data Collection & Consent</b>\n\n"
    "<b>What we collect:</b> Name, age, college, location, course/years, "
    "skills, preferred department, email, and Telegram ID/username.\n"
    "<b>Why:</b> To verify campus affiliation, coordinate communities, track referrals fairly, and share opportunities.\n"
    "<b>Who can access:</b> Only authorized Central Management and your confirmed Campus Leader (within your own community).\n"
    "<b>Your rights:</b> You can update your profile or request correction/deletion anytime via My Profile.\n\n"
    "Do you consent to this data collection and Privacy Policy (v1.0)?"
)


def cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")]]
    )


async def _render_country_picker(callback: CallbackQuery, state: FSMContext, page: int = 0) -> None:
    async with get_db_session() as session:
        countries = await list_countries(session)
    await state.update_data(reg_countries=countries)
    await state.set_state(RegistrationStates.country)

    per_page = 12
    start = page * per_page
    chunk = list(enumerate(countries[start : start + per_page], start=start))
    rows = []
    for idx in range(0, len(chunk), 2):
        rows.append([InlineKeyboardButton(text=name, callback_data=f"regc:{i}:0") for i, name in chunk[idx : idx + 2]])

    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"regcp:{page - 1}"))
    if start + per_page < len(countries):
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"regcp:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")])

    if callback.message:
        await callback.message.edit_text(
            "Step 3/9: Select your <b>Country</b>:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )


@router.callback_query(F.data == "reg:cancel")
async def cb_reg_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    if callback.message:
        await callback.message.edit_text(
            "Registration cancelled. Returning to Main Menu.",
            reply_markup=build_main_menu_keyboard(),
        )
    await callback.answer()


@router.callback_query(F.data == "menu:join_network")
async def cb_join_network(callback: CallbackQuery, state: FSMContext) -> None:
    async with get_db_session() as session:
        existing = await get_user_by_telegram_id(session, callback.from_user.id)
    if existing:
        link = build_referral_link(existing.referral_code)
        if callback.message:
            await callback.message.edit_text(
                f"You are already registered!\n\n"
                f"<b>Member ID:</b> <code>{existing.member_id}</code>\n"
                f"<b>Referral Code:</b> <code>{existing.referral_code}</code>\n"
                f"<b>Referral Link:</b> {link}",
                reply_markup=build_back_to_menu_keyboard(),
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
        await callback.answer()
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="I Agree & Consent", callback_data="reg:consent_yes")],
            [InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")],
        ]
    )
    await state.set_state(RegistrationStates.consent)
    if callback.message:
        await callback.message.edit_text(CONSENT_TEXT, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(RegistrationStates.consent, F.data == "reg:consent_yes")
async def cb_consent_yes(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(consented=True, selected_skills=[])
    await state.set_state(RegistrationStates.full_name)
    if callback.message:
        await callback.message.edit_text(
            "Step 1/9: Enter your <b>Full Name</b>:",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(RegistrationStates.full_name)
async def msg_full_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if len(name) < 2:
        await message.answer("Please enter a valid full name (at least 2 characters).", reply_markup=cancel_kb())
        return
    await state.update_data(full_name=name)
    await state.set_state(RegistrationStates.age)
    await message.answer("Step 2/9: Enter your <b>Age</b> (number, e.g. 20):", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.age)
async def msg_age(message: Message, state: FSMContext) -> None:
    txt = (message.text or "").strip()
    if not txt.isdigit() or not (14 <= int(txt) <= 80):
        await message.answer("Please enter a valid age between 14 and 80.", reply_markup=cancel_kb())
        return
    await state.update_data(age=int(txt))
    await state.set_state(RegistrationStates.in_college)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Yes, I am in College", callback_data="reg:in_college:yes")],
            [InlineKeyboardButton(text="No, Graduated / Working / Other", callback_data="reg:in_college:no")],
            [InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")],
        ]
    )
    await message.answer(
        "Step 3/9: <b>Are you currently in college?</b>",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.callback_query(RegistrationStates.in_college, F.data == "reg:in_college:yes")
async def cb_in_college_yes(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(in_college=True)
    async with get_db_session() as session:
        countries = await list_countries(session)
    await state.update_data(reg_countries=countries)
    await state.set_state(RegistrationStates.country)

    rows = []
    chunk = list(enumerate(countries[:12]))
    for idx in range(0, len(chunk), 2):
        rows.append([InlineKeyboardButton(text=name, callback_data=f"regc:{i}:0") for i, name in chunk[idx : idx + 2]])
    if len(countries) > 12:
        rows.append([InlineKeyboardButton(text="Next", callback_data="regcp:1")])
    rows.append([InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")])

    if callback.message:
        await callback.message.edit_text(
            "Step 3/9: Select your <b>Country</b>:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(RegistrationStates.in_college, F.data == "reg:in_college:no")
async def cb_in_college_no(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(in_college=False, college_id=None, college_name_raw="Independent / Alumni")
    await state.set_state(RegistrationStates.non_college_city)
    if callback.message:
        await callback.message.edit_text(
            "Enter your <b>City &amp; Country</b> (e.g. <code>Mumbai, India</code>):",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(RegistrationStates.non_college_city)
async def msg_non_college_city(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    city = parts[0] if parts else "Global"
    country = parts[-1] if len(parts) > 1 else "India"
    await state.update_data(city=city, state=city, country=country)
    await state.set_state(RegistrationStates.graduation_year)
    await message.answer(
        "Enter your <b>Graduation Completion Year</b> (e.g. <code>2024</code>, or type <code>0</code> if not applicable):",
        reply_markup=cancel_kb(),
        parse_mode="HTML",
    )


@router.message(RegistrationStates.graduation_year)
async def msg_non_college_grad_year(message: Message, state: FSMContext) -> None:
    txt = (message.text or "").strip()
    grad_year = int(txt) if txt.isdigit() and 1970 <= int(txt) <= 2035 else None
    await state.update_data(graduation_year=grad_year, admission_year=None, academic_year=f"Graduated {grad_year}" if grad_year else "Independent")
    await state.set_state(RegistrationStates.course)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=c, callback_data=f"regcrs:{c}")] for c in COURSES]
        + [[InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")]]
    )
    await message.answer("Step 4/9: Select your <b>Course / Field</b> (or choose Other to type your own):", reply_markup=kb, parse_mode="HTML")


@router.callback_query(
    StateFilter(RegistrationStates.country, RegistrationStates.state),
    F.data.startswith("regcp:"),
)
async def cb_reg_country_page(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    page = int(callback.data.split(":", 1)[1])
    await _render_country_picker(callback, state, page=page)


@router.callback_query(
    StateFilter(RegistrationStates.country, RegistrationStates.state, RegistrationStates.city),
    F.data.startswith("regc:"),
)
async def cb_reg_country_select(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    _, cidx_str, page_str = callback.data.split(":", 2)
    cidx, page = int(cidx_str), int(page_str)
    data = await state.get_data()
    countries = data.get("reg_countries", [])
    country = countries[cidx]

    async with get_db_session() as session:
        states = await list_states_by_country(session, country)
    await state.update_data(country=country, reg_cidx=cidx, reg_states=states)
    await state.set_state(RegistrationStates.state)

    per_page = 12
    start = page * per_page
    chunk = list(enumerate(states[start : start + per_page], start=start))
    rows = [[InlineKeyboardButton(text=s, callback_data=f"regs:{i}:0")] for i, s in chunk]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"regc:{cidx}:{page - 1}"))
    if start + per_page < len(states):
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"regc:{cidx}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="Back to Countries", callback_data="regcp:0")])

    if callback.message:
        await callback.message.edit_text(
            f"<b>{country}</b> — Select your <b>State / Province</b>:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )


@router.callback_query(
    StateFilter(RegistrationStates.state, RegistrationStates.city, RegistrationStates.college),
    F.data.startswith("regs:"),
)
async def cb_reg_state_select(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    _, sidx_str, page_str = callback.data.split(":", 2)
    sidx, page = int(sidx_str), int(page_str)
    data = await state.get_data()
    country = data["country"]
    cidx = data["reg_cidx"]
    states = data.get("reg_states", [])
    state_name = states[sidx]

    async with get_db_session() as session:
        cities = await list_cities_by_state(session, country, state_name)
    await state.update_data(state=state_name, reg_sidx=sidx, reg_cities=cities)
    await state.set_state(RegistrationStates.city)

    per_page = 12
    start = page * per_page
    chunk = list(enumerate(cities[start : start + per_page], start=start))
    rows = []
    for idx in range(0, len(chunk), 2):
        rows.append([InlineKeyboardButton(text=ct, callback_data=f"regct:{i}:0") for i, ct in chunk[idx : idx + 2]])
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"regs:{sidx}:{page - 1}"))
    if start + per_page < len(cities):
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"regs:{sidx}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="Back to States", callback_data=f"regc:{cidx}:0")])

    if callback.message:
        await callback.message.edit_text(
            f"<b>{state_name}, {country}</b> — Select your <b>City</b>:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )


@router.callback_query(
    StateFilter(RegistrationStates.city, RegistrationStates.college),
    F.data.startswith("regct:"),
)
async def cb_reg_city_select(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    _, ctidx_str, page_str = callback.data.split(":", 2)
    ctidx, page = int(ctidx_str), int(page_str)
    data = await state.get_data()
    country, state_name = data["country"], data["state"]
    sidx = data["reg_sidx"]
    cities = data.get("reg_cities", [])
    city = cities[ctidx]

    per_page = 8
    async with get_db_session() as session:
        items, total = await list_colleges_by_city(session, country, state_name, city, offset=page * per_page, limit=per_page)
    await state.update_data(city=city, reg_ctidx=ctidx)
    await state.set_state(RegistrationStates.college)

    rows = [[InlineKeyboardButton(text=c.official_name[:45], callback_data=f"regcol:{c.id}")] for c in items]
    nav = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="Prev", callback_data=f"regct:{ctidx}:{page - 1}"))
    if (page + 1) * per_page < total:
        nav.append(InlineKeyboardButton(text="Next", callback_data=f"regct:{ctidx}:{page + 1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="College Not Listed (Enter Name)", callback_data="regcol_manual")])
    rows.append([InlineKeyboardButton(text="Help & Support", callback_data="menu:help_support")])
    rows.append([InlineKeyboardButton(text="Back to Cities", callback_data=f"regs:{sidx}:0")])

    if callback.message:
        await callback.message.edit_text(
            f"<b>{city}, {state_name}</b> — Select your <b>College</b> ({total} listed):",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )


@router.callback_query(RegistrationStates.college, F.data.startswith("regs:"))
async def cb_back_to_cities_from_college(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(RegistrationStates.state)
    await cb_reg_state_select(callback, state)


@router.callback_query(RegistrationStates.college, F.data.startswith("regcol:"))
async def cb_reg_college_picked(callback: CallbackQuery, state: FSMContext) -> None:
    college_id = callback.data.split(":", 1)[1]
    async with get_db_session() as session:
        col = (await session.execute(select(College).where(College.id == college_id))).scalar_one_or_none()
    if not col:
        await callback.answer("College not found.", show_alert=True)
        return
    await state.update_data(college_id=col.id, college_name_raw=col.official_name)
    await _prompt_course_picker(callback, state)
    await callback.answer()


@router.callback_query(RegistrationStates.college, F.data == "regcol_manual")
async def cb_reg_college_manual(callback: CallbackQuery, state: FSMContext) -> None:
    if callback.message:
        await callback.message.edit_text(
            "Type your <b>College / University Name</b>:",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(RegistrationStates.college)
async def msg_reg_college_manual(message: Message, state: FSMContext) -> None:
    college_raw = (message.text or "").strip()
    if len(college_raw) < 3:
        await message.answer("Please enter your full college/university name.", reply_markup=cancel_kb())
        return
    async with get_db_session() as session:
        matches = await search_colleges(session, college_raw, limit=1)
        college_id = matches[0].id if matches else None
    await state.update_data(college_name_raw=college_raw, college_id=college_id)
    await state.set_state(RegistrationStates.course)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=c, callback_data=f"regcrs:{c}")] for c in COURSES]
        + [[InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")]]
    )
    await message.answer("Step 4/9: Select your <b>Course / Program</b>:", reply_markup=kb, parse_mode="HTML")


async def _prompt_course_picker(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(RegistrationStates.course)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=c, callback_data=f"regcrs:{c}")] for c in COURSES]
        + [[InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")]]
    )
    if callback.message:
        await callback.message.edit_text(
            "Step 4/9: Select your <b>Course / Program</b>:",
            reply_markup=kb,
            parse_mode="HTML",
        )


@router.callback_query(RegistrationStates.course, F.data.startswith("regcrs:"))
async def cb_reg_course(callback: CallbackQuery, state: FSMContext) -> None:
    course = callback.data.split(":", 1)[1]
    if course.lower().startswith("other"):
        await state.set_state(RegistrationStates.custom_course)
        if callback.message:
            await callback.message.edit_text(
                "Type your <b>Course / Program Name</b>:",
                reply_markup=cancel_kb(),
                parse_mode="HTML",
            )
        await callback.answer()
        return

    await _after_course_selected(callback.message, state, course, edit=True)
    await callback.answer()


@router.message(RegistrationStates.custom_course)
async def msg_reg_custom_course(message: Message, state: FSMContext) -> None:
    course = (message.text or "").strip()
    if len(course) < 2:
        await message.answer("Please enter a valid course name.", reply_markup=cancel_kb())
        return
    await _after_course_selected(message, state, course, edit=False)


async def _after_course_selected(msg: Message | None, state: FSMContext, course: str, *, edit: bool) -> None:
    await state.update_data(course=course)
    data = await state.get_data()
    if data.get("in_college") is False:
        await state.set_state(RegistrationStates.department)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text=d, callback_data=f"regdept:{d}")] for d in DEPARTMENTS]
            + [[InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")]]
        )
        if msg:
            fn = msg.edit_text if edit else msg.answer
            await fn("Step 6/9: Choose your <b>Preferred Department</b>:", reply_markup=kb, parse_mode="HTML")
        return

    await state.set_state(RegistrationStates.academic_year)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=y, callback_data=f"regyr:{y}")] for y in ACADEMIC_YEARS]
        + [[InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")]]
    )
    if msg:
        fn = msg.edit_text if edit else msg.answer
        await fn("Step 5/9: Select your <b>Academic Year</b>:", reply_markup=kb, parse_mode="HTML")


@router.callback_query(RegistrationStates.academic_year, F.data.startswith("regyr:"))
async def cb_reg_year(callback: CallbackQuery, state: FSMContext) -> None:
    yr = callback.data.split(":", 1)[1]
    await state.update_data(academic_year=yr, admission_year=None, graduation_year=None)
    await state.set_state(RegistrationStates.department)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=d, callback_data=f"regdept:{d}")] for d in DEPARTMENTS]
        + [[InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")]]
    )
    if callback.message:
        await callback.message.edit_text(
            "Step 6/9: Choose your <b>Preferred Department</b>:",
            reply_markup=kb,
            parse_mode="HTML",
        )
    await callback.answer()


@router.callback_query(RegistrationStates.department, F.data.startswith("regdept:"))
async def cb_reg_dept(callback: CallbackQuery, state: FSMContext) -> None:
    dept = callback.data.split(":", 1)[1]
    await state.update_data(preferred_department=dept, selected_skills=[])
    await state.set_state(RegistrationStates.skills)
    await _render_skills_picker(callback, state)
    await callback.answer()


async def _render_skills_picker(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    chosen = set(data.get("selected_skills", []))
    rows = []
    for idx in range(0, len(COMMON_SKILLS), 2):
        row = []
        for s_idx, s in enumerate(COMMON_SKILLS[idx : idx + 2], start=idx):
            mark = "✓ " if s in chosen else ""
            row.append(InlineKeyboardButton(text=f"{mark}{s}", callback_data=f"regsk:{s_idx}"))
        rows.append(row)
    rows.append([InlineKeyboardButton(text=f"Done ({len(chosen)} selected)", callback_data="regsk_done")])
    rows.append([InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")])
    if callback.message:
        await callback.message.edit_text(
            "Step 7/9: Tap to select one or more <b>Skills & Interests</b>, then tap <b>Done</b>:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
            parse_mode="HTML",
        )


@router.callback_query(RegistrationStates.skills, F.data.startswith("regsk:"))
async def cb_toggle_skill(callback: CallbackQuery, state: FSMContext) -> None:
    s_idx = int(callback.data.split(":", 1)[1])
    skill = COMMON_SKILLS[s_idx]
    data = await state.get_data()
    chosen = list(data.get("selected_skills", []))
    if skill in chosen:
        chosen.remove(skill)
    else:
        chosen.append(skill)
    await state.update_data(selected_skills=chosen)
    await _render_skills_picker(callback, state)
    await callback.answer()


@router.callback_query(RegistrationStates.skills, F.data == "regsk_done")
async def cb_skills_done(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    skills = data.get("selected_skills") or ["General"]
    await state.update_data(skills=skills)
    await state.set_state(RegistrationStates.email)
    if callback.message:
        await callback.message.edit_text(
            "Step 8/9: Enter your <b>Email Address</b> (for official verification & updates):",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


def _build_confirm_summary(data: dict) -> tuple[str, InlineKeyboardMarkup]:
    ref_display = data.get("referral_code_used") or "None"
    summary = (
        "<b>Step 10/10: Confirm Your Registration</b>\n\n"
        f"• <b>Name:</b> {data['full_name']}\n"
        f"• <b>Age:</b> {data['age']}\n"
        f"• <b>Location:</b> {data['city']}, {data['state']}, {data['country']}\n"
        f"• <b>College:</b> {data['college_name_raw']}\n"
        f"• <b>Course:</b> {data['course']} ({data['academic_year']})\n"
        f"• <b>Department:</b> {data['preferred_department']}\n"
        f"• <b>Skills:</b> {', '.join(data['skills'])}\n"
        f"• <b>Email:</b> {data['email']}\n"
        f"• <b>Referral Code:</b> {ref_display}\n"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Confirm & Submit", callback_data="reg:confirm")],
            [InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")],
        ]
    )
    return summary, kb


@router.message(RegistrationStates.email)
async def msg_email(message: Message, state: FSMContext) -> None:
    email = (message.text or "").strip()
    if "@" not in email or "." not in email:
        await message.answer("Please enter a valid email address.", reply_markup=cancel_kb())
        return
    await state.update_data(email=email)
    data = await state.get_data()
    pre_ref = data.get("referral_code_used")
    if pre_ref:
        summary, kb = _build_confirm_summary(data)
        await state.set_state(RegistrationStates.confirm)
        await message.answer(summary, reply_markup=kb, parse_mode="HTML")
        return

    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Skip (No Referral Code)", callback_data="regref:skip")],
            [InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")],
        ]
    )
    await state.set_state(RegistrationStates.referral_code)
    await message.answer(
        "Step 9/10 (Optional): If someone referred you, enter their <b>Referral Code</b> (e.g. <code>DN12AB34CD</code>), or tap <b>Skip</b>:",
        reply_markup=kb,
        parse_mode="HTML",
    )


@router.callback_query(RegistrationStates.referral_code, F.data == "regref:skip")
async def cb_ref_skip(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(referral_code_used=None)
    data = await state.get_data()
    summary, kb = _build_confirm_summary(data)
    await state.set_state(RegistrationStates.confirm)
    if callback.message:
        await callback.message.edit_text(summary, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.message(RegistrationStates.referral_code)
async def msg_ref_code(message: Message, state: FSMContext) -> None:
    code = (message.text or "").strip().upper()
    await state.update_data(referral_code_used=code if code else None)
    data = await state.get_data()
    summary, kb = _build_confirm_summary(data)
    await state.set_state(RegistrationStates.confirm)
    await message.answer(summary, reply_markup=kb, parse_mode="HTML")


@router.callback_query(RegistrationStates.confirm, F.data == "reg:confirm")
async def cb_reg_confirm(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    try:
        async with get_db_session() as session:
            user = await register_student(
                session,
                telegram_user_id=callback.from_user.id,
                telegram_username=callback.from_user.username,
                full_name=data["full_name"],
                age=data.get("age"),
                college_id=data.get("college_id"),
                college_name_raw=data["college_name_raw"],
                city=data["city"],
                state=data["state"],
                country=data["country"],
                course=data["course"],
                admission_year=data.get("admission_year"),
                graduation_year=data.get("graduation_year"),
                academic_year=data.get("academic_year", ""),
                preferred_department=data.get("preferred_department", "Campus Management"),
                skills=data.get("skills", []),
                email=data.get("email"),
                referral_code_used=data.get("referral_code_used"),
                consented=True,
            )
    except ValueError as exc:
        if callback.message:
            await callback.message.edit_text(str(exc), reply_markup=build_back_to_menu_keyboard())
        await state.clear()
        await callback.answer()
        return
    except Exception:
        await callback.answer("Registration could not be completed. Please try again.", show_alert=True)
        return

    await state.clear()
    link = build_referral_link(user.referral_code)
    if callback.message:
        await callback.message.edit_text(
            "<b>Welcome to Decentralised Network!</b>\n\n"
            f"• <b>Member ID:</b> <code>{user.member_id}</code>\n"
            f"• <b>Referral Code:</b> <code>{user.referral_code}</code>\n"
            f"• <b>Referral Link:</b> {link}\n\n"
            "You can now check colleges, apply for Campus Leadership, or view your profile.",
            reply_markup=build_main_menu_keyboard(),
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
    await callback.answer("Registration complete!")


@router.callback_query(F.data == "menu:my_profile")
async def cb_my_profile(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if not user:
            if callback.message:
                await callback.message.edit_text(
                    "You are not registered yet. Select <b>Join Network</b> to create your profile.",
                    reply_markup=build_back_to_menu_keyboard(),
                    parse_mode="HTML",
                )
            await callback.answer()
            return
        skills = await get_user_skills(session, user.id)

    link = build_referral_link(user.referral_code)
    notif_label = "Enabled" if user.notifications_enabled else "Muted"
    text = (
        "<b>My Profile</b>\n\n"
        f"• <b>Member ID:</b> <code>{user.member_id}</code>\n"
        f"• <b>Name:</b> {user.full_name}\n"
        f"• <b>Role:</b> {user.role}\n"
        f"• <b>College:</b> {user.college_name_raw}\n"
        f"• <b>Location:</b> {user.city}, {user.state}, {user.country}\n"
        f"• <b>Course:</b> {user.course} ({user.academic_year})\n"
        f"• <b>Department:</b> {user.preferred_department}\n"
        f"• <b>Skills:</b> {', '.join(skills) or 'None'}\n"
        f"• <b>Referral Code:</b> <code>{user.referral_code}</code>\n"
        f"• <b>Referral Link:</b> {link}\n"
        f"• <b>Notifications:</b> {notif_label}\n"
        f"• <b>Consent:</b> Recorded (v1.0)"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Toggle Notifications", callback_data="profile:toggle_notif")],
            [InlineKeyboardButton(text="Update Course", callback_data="profile:edit_course")],
            [InlineKeyboardButton(text="Back to Main Menu", callback_data="menu:home")],
        ]
    )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)
    await callback.answer()


@router.callback_query(F.data == "profile:toggle_notif")
async def cb_toggle_notif(callback: CallbackQuery) -> None:
    async with get_db_session() as session:
        user = await get_user_by_telegram_id(session, callback.from_user.id)
        if user:
            await update_permitted_profile(
                session, callback.from_user.id, notifications_enabled=not user.notifications_enabled
            )
    await cb_my_profile(callback)


@router.callback_query(F.data == "profile:edit_course")
async def cb_edit_course(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ProfileEditStates.course)
    if callback.message:
        await callback.message.edit_text("Enter your updated <b>Course / Program</b>:", reply_markup=cancel_kb(), parse_mode="HTML")
    await callback.answer()


@router.message(ProfileEditStates.course)
async def msg_edit_course(message: Message, state: FSMContext) -> None:
    course = (message.text or "").strip()
    async with get_db_session() as session:
        await update_permitted_profile(session, message.from_user.id, course=course)
    await state.clear()
    await message.answer("Course updated successfully.", reply_markup=build_back_to_menu_keyboard())

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.keyboards.main_menu import build_back_to_menu_keyboard, build_main_menu_keyboard
from bot.states.forms import ProfileEditStates, RegistrationStates
from database.connection import get_db_session
from services.colleges import search_colleges
from services.registration import (
    build_referral_link,
    get_user_by_telegram_id,
    get_user_skills,
    register_student,
    update_permitted_profile,
)

router = Router(name="registration_router")

DEPARTMENTS = ["Campus Management", "Media & Promotion", "Technical"]

CONSENT_TEXT = (
    "<b>Student Registration — Data Collection & Consent</b>\n\n"
    "<b>What we collect:</b> Name, age (for eligibility), college, location, academic course/years, "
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
    await state.update_data(consented=True)
    await state.set_state(RegistrationStates.full_name)
    if callback.message:
        await callback.message.edit_text(
            "Step 1/11: Please enter your <b>Full Name</b>:",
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
    await message.answer("Step 2/11: Enter your <b>Age</b> (number, e.g. 20):", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.age)
async def msg_age(message: Message, state: FSMContext) -> None:
    txt = (message.text or "").strip()
    if not txt.isdigit() or not (14 <= int(txt) <= 80):
        await message.answer("Please enter a valid age between 14 and 80.", reply_markup=cancel_kb())
        return
    await state.update_data(age=int(txt))
    await state.set_state(RegistrationStates.country)
    await message.answer("Step 3/11: Enter your <b>Country</b> (e.g. India):", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.country)
async def msg_country(message: Message, state: FSMContext) -> None:
    country = (message.text or "").strip()
    if len(country) < 2:
        await message.answer("Please enter a valid country name.", reply_markup=cancel_kb())
        return
    await state.update_data(country=country)
    await state.set_state(RegistrationStates.state)
    await message.answer("Step 4/11: Enter your <b>State / Province</b>:", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.state)
async def msg_state(message: Message, state: FSMContext) -> None:
    st = (message.text or "").strip()
    if len(st) < 2:
        await message.answer("Please enter a valid state/province.", reply_markup=cancel_kb())
        return
    await state.update_data(state=st)
    await state.set_state(RegistrationStates.city)
    await message.answer("Step 5/11: Enter your <b>City</b>:", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.city)
async def msg_city(message: Message, state: FSMContext) -> None:
    city = (message.text or "").strip()
    if len(city) < 2:
        await message.answer("Please enter a valid city.", reply_markup=cancel_kb())
        return
    await state.update_data(city=city)
    await state.set_state(RegistrationStates.college)
    await message.answer("Step 6/11: Enter your <b>College or University Name</b>:", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.college)
async def msg_college(message: Message, state: FSMContext) -> None:
    college_raw = (message.text or "").strip()
    if len(college_raw) < 3:
        await message.answer("Please enter your full college/university name.", reply_markup=cancel_kb())
        return
    async with get_db_session() as session:
        matches = await search_colleges(session, college_raw, limit=1)
        college_id = matches[0].id if matches else None
    await state.update_data(college_name_raw=college_raw, college_id=college_id)
    await state.set_state(RegistrationStates.course)
    await message.answer("Step 7/11: Enter your <b>Course / Program</b> (e.g. BTech CSE, BCA, MBA):", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.course)
async def msg_course(message: Message, state: FSMContext) -> None:
    course = (message.text or "").strip()
    await state.update_data(course=course)
    await state.set_state(RegistrationStates.admission_year)
    await message.answer("Step 8/11: Enter your <b>Admission Year</b> (e.g. 2024):", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.admission_year)
async def msg_admission_year(message: Message, state: FSMContext) -> None:
    txt = (message.text or "").strip()
    if not txt.isdigit() or not (2000 <= int(txt) <= 2035):
        await message.answer("Please enter a valid 4-digit admission year.", reply_markup=cancel_kb())
        return
    await state.update_data(admission_year=int(txt))
    await state.set_state(RegistrationStates.graduation_year)
    await message.answer("Step 9/11: Enter your <b>Expected Graduation Year</b> (e.g. 2028):", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.graduation_year)
async def msg_graduation_year(message: Message, state: FSMContext) -> None:
    txt = (message.text or "").strip()
    if not txt.isdigit() or not (2020 <= int(txt) <= 2040):
        await message.answer("Please enter a valid 4-digit graduation year.", reply_markup=cancel_kb())
        return
    await state.update_data(graduation_year=int(txt))
    await state.set_state(RegistrationStates.academic_year)
    await message.answer("Enter your <b>Current Academic Year</b> (e.g. 1st Year, 2nd Year, Final Year):", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.academic_year)
async def msg_academic_year(message: Message, state: FSMContext) -> None:
    await state.update_data(academic_year=(message.text or "").strip())
    await state.set_state(RegistrationStates.department)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=d, callback_data=f"regdept:{d}")] for d in DEPARTMENTS
        ] + [[InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")]]
    )
    await message.answer("Step 10/11: Choose your <b>Preferred Department</b>:", reply_markup=kb, parse_mode="HTML")


@router.callback_query(RegistrationStates.department, F.data.startswith("regdept:"))
async def cb_reg_dept(callback: CallbackQuery, state: FSMContext) -> None:
    dept = callback.data.split(":", 1)[1]
    await state.update_data(preferred_department=dept)
    await state.set_state(RegistrationStates.skills)
    if callback.message:
        await callback.message.edit_text(
            "Step 11/11: Enter your <b>Skills & Interests</b> separated by commas\n"
            "(e.g. Python, Web3, Event Management, Graphic Design):",
            reply_markup=cancel_kb(),
            parse_mode="HTML",
        )
    await callback.answer()


@router.message(RegistrationStates.skills)
async def msg_skills(message: Message, state: FSMContext) -> None:
    skills = [s.strip() for s in (message.text or "").split(",") if s.strip()]
    if not skills:
        skills = ["General"]
    await state.update_data(skills=skills)
    await state.set_state(RegistrationStates.email)
    await message.answer("Enter your <b>Email Address</b> (for official verification & updates):", reply_markup=cancel_kb(), parse_mode="HTML")


@router.message(RegistrationStates.email)
async def msg_email(message: Message, state: FSMContext) -> None:
    email = (message.text or "").strip()
    if "@" not in email or "." not in email:
        await message.answer("Please enter a valid email address.", reply_markup=cancel_kb())
        return
    await state.update_data(email=email)
    data = await state.get_data()
    summary = (
        "<b>Confirm Your Registration</b>\n\n"
        f"• <b>Name:</b> {data['full_name']}\n"
        f"• <b>Age:</b> {data['age']}\n"
        f"• <b>Location:</b> {data['city']}, {data['state']}, {data['country']}\n"
        f"• <b>College:</b> {data['college_name_raw']}\n"
        f"• <b>Course:</b> {data['course']} ({data['academic_year']})\n"
        f"• <b>Department:</b> {data['preferred_department']}\n"
        f"• <b>Skills:</b> {', '.join(data['skills'])}\n"
        f"• <b>Email:</b> {email}\n"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Confirm & Submit", callback_data="reg:confirm")],
            [InlineKeyboardButton(text="Cancel", callback_data="reg:cancel")],
        ]
    )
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

    await state.clear()
    link = build_referral_link(user.referral_code)
    if callback.message:
        await callback.message.edit_text(
            "<b>Welcome to Decentralised Network!</b>\n\n"
            f"• <b>Member ID:</b> <code>{user.member_id}</code>\n"
            f"• <b>Referral Code:</b> <code>{user.referral_code}</code>\n"
            f"• <b>Referral Link:</b> {link}\n\n"
            "You can now explore colleges, apply for Campus Leadership, or view your profile.",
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

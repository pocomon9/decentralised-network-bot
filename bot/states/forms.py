from aiogram.fsm.state import State, StatesGroup


class RegistrationStates(StatesGroup):
    consent = State()
    full_name = State()
    age = State()
    in_college = State()
    non_college_city = State()
    country = State()
    state = State()
    city = State()
    college = State()
    course = State()
    custom_course = State()
    admission_year = State()
    graduation_year = State()
    academic_year = State()
    department = State()
    skills = State()
    email = State()
    referral_code = State()
    confirm = State()


class CollegeSearchStates(StatesGroup):
    waiting_query = State()
    unlisted_name = State()
    unlisted_city = State()
    unlisted_state = State()
    unlisted_country = State()


class NomineeStates(StatesGroup):
    motivation = State()
    community_name = State()
    community_desc = State()
    platform = State()
    invite_link = State()
    member_count = State()
    activities = State()
    confirm = State()


class TeamMemberStates(StatesGroup):
    full_name = State()
    department = State()
    preferred_role = State()
    skills = State()
    consent = State()


class SafetyReportStates(StatesGroup):
    category = State()
    description = State()
    confirm = State()


class ProfileEditStates(StatesGroup):
    course = State()
    academic_year = State()
    department = State()


class NetworkStates(StatesGroup):
    waiting_join_code = State()
    create_name = State()
    create_desc = State()
    create_platform = State()
    create_link = State()
    create_activities = State()
    update_title = State()
    update_body = State()
    custom_role_name = State()


class HackathonStates(StatesGroup):
    waiting_entry_code = State()
    waiting_website_url = State()


class AdminStates(StatesGroup):
    broadcast_audience = State()
    broadcast_title = State()
    broadcast_body = State()
    opp_category = State()
    opp_title = State()
    opp_desc = State()
    opp_eligibility = State()
    opp_reg = State()
    opp_dates = State()
    decision_reason = State()
    add_college_info = State()

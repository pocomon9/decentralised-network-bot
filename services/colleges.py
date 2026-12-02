import re
from typing import Optional

from sqlalchemy import distinct, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models.core import Branch, College, CollegeAlias, Community

STATUS_LABELS = {
    "NOT_LISTED": "Not Listed",
    "AVAILABLE": "Available",
    "NOMINEE_UNDER_REVIEW": "Nominee Under Review",
    "BRANCH_CONFIRMED": "Branch Confirmed",
    "INACTIVE": "Inactive",
    "RECRUITMENT_REOPENED": "Recruitment Reopened",
}

# In-memory hierarchy cache for instant Country -> State -> City -> College browsing
_COLLEGE_TREE_CACHE: dict[str, dict[str, dict[str, list[College]]]] = {}


async def refresh_college_cache(session: AsyncSession) -> int:
    """Load all non-deleted colleges into an in-memory Country -> State -> City tree."""
    global _COLLEGE_TREE_CACHE
    rows = (
        await session.execute(
            select(College)
            .where(College.deleted_at.is_(None))
            .order_by(College.country.asc(), College.state.asc(), College.city.asc(), College.official_name.asc())
        )
    ).scalars().all()
    tree: dict[str, dict[str, dict[str, list[College]]]] = {}
    for c in rows:
        tree.setdefault(c.country, {}).setdefault(c.state, {}).setdefault(c.city, []).append(c)
    _COLLEGE_TREE_CACHE = tree
    return len(rows)


def get_cached_countries() -> list[str]:
    return sorted(_COLLEGE_TREE_CACHE.keys())


def get_cached_states(country: str) -> list[str]:
    return sorted(_COLLEGE_TREE_CACHE.get(country, {}).keys())


def get_cached_cities(country: str, state: str) -> list[str]:
    return sorted(_COLLEGE_TREE_CACHE.get(country, {}).get(state, {}).keys())


def get_cached_colleges(country: str, state: str, city: str, offset: int = 0, limit: int = 10) -> tuple[list[College], int]:
    items = _COLLEGE_TREE_CACHE.get(country, {}).get(state, {}).get(city, [])
    return items[offset : offset + limit], len(items)


def normalize_college_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()


async def list_countries(session: AsyncSession) -> list[str]:
    if _COLLEGE_TREE_CACHE:
        return get_cached_countries()
    rows = (
        await session.execute(
            select(distinct(College.country))
            .where(College.deleted_at.is_(None))
            .order_by(College.country.asc())
        )
    ).scalars().all()
    return list(rows)


async def list_states_by_country(session: AsyncSession, country: str) -> list[str]:
    if _COLLEGE_TREE_CACHE and country in _COLLEGE_TREE_CACHE:
        return get_cached_states(country)
    rows = (
        await session.execute(
            select(distinct(College.state))
            .where(
                College.deleted_at.is_(None),
                func.lower(College.country) == country.strip().lower(),
            )
            .order_by(College.state.asc())
        )
    ).scalars().all()
    return list(rows)


async def list_cities_by_state(session: AsyncSession, country: str, state: str) -> list[str]:
    if _COLLEGE_TREE_CACHE and state in _COLLEGE_TREE_CACHE.get(country, {}):
        return get_cached_cities(country, state)
    rows = (
        await session.execute(
            select(distinct(College.city))
            .where(
                College.deleted_at.is_(None),
                func.lower(College.country) == country.strip().lower(),
                func.lower(College.state) == state.strip().lower(),
            )
            .order_by(College.city.asc())
        )
    ).scalars().all()
    return list(rows)


async def list_colleges_by_city(
    session: AsyncSession, country: str, state: str, city: str, offset: int = 0, limit: int = 10
) -> tuple[list[College], int]:
    if _COLLEGE_TREE_CACHE and city in _COLLEGE_TREE_CACHE.get(country, {}).get(state, {}):
        return get_cached_colleges(country, state, city, offset=offset, limit=limit)
    base_where = (
        College.deleted_at.is_(None),
        func.lower(College.country) == country.strip().lower(),
        func.lower(College.state) == state.strip().lower(),
        func.lower(College.city) == city.strip().lower(),
    )
    total = (await session.execute(select(func.count(College.id)).where(*base_where))).scalar_one()
    items = (
        await session.execute(
            select(College)
            .where(*base_where)
            .order_by(College.official_name.asc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def list_colleges_by_state(
    session: AsyncSession, country: str, state: str, offset: int = 0, limit: int = 10
) -> tuple[list[College], int]:
    base_where = (
        College.deleted_at.is_(None),
        func.lower(College.country) == country.strip().lower(),
        func.lower(College.state) == state.strip().lower(),
    )
    total = (await session.execute(select(func.count(College.id)).where(*base_where))).scalar_one()
    items = (
        await session.execute(
            select(College)
            .where(*base_where)
            .order_by(College.official_name.asc())
            .offset(offset)
            .limit(limit)
        )
    ).scalars().all()
    return list(items), total


async def search_colleges(
    session: AsyncSession, query_text: str, limit: int = 10
) -> list[College]:
    """Search colleges by name, alias, city, state, or country."""
    q = query_text.strip().lower()
    norm_q = normalize_college_name(query_text)
    alias_college_ids = (
        select(CollegeAlias.college_id)
        .where(CollegeAlias.normalized_alias.contains(norm_q))
    )
    stmt = (
        select(College)
        .where(
            College.deleted_at.is_(None),
            or_(
                College.normalized_name.contains(norm_q),
                func.lower(College.official_name).contains(q),
                func.lower(College.city).contains(q),
                func.lower(College.state).contains(q),
                func.lower(College.country).contains(q),
                College.id.in_(alias_college_ids),
            ),
        )
        .order_by(College.official_name.asc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


async def get_college_public_card(session: AsyncSession, college: College) -> dict:
    """
    CRITICAL DISPLAY RULE:
    Show COMMUNITY NAME in college search results, NEVER the campus leader's personal name or contact info.
    """
    community_name: Optional[str] = None
    active_branch = (
        await session.execute(
            select(Branch).where(
                Branch.college_id == college.id,
                Branch.is_active.is_(True),
                Branch.status == "CONFIRMED",
            )
        )
    ).scalar_one_or_none()

    if active_branch:
        comm = (
            await session.execute(select(Community).where(Community.id == active_branch.community_id))
        ).scalar_one_or_none()
        if comm:
            community_name = comm.name

    return {
        "id": college.id,
        "college_code": college.college_code,
        "official_name": college.official_name,
        "community_name": community_name,
        "city": college.city,
        "state": college.state,
        "country": college.country,
        "status_code": college.branch_status,
        "status_label": STATUS_LABELS.get(college.branch_status, college.branch_status),
    }


async def submit_unlisted_college(
    session: AsyncSession,
    *,
    official_name: str,
    city: str,
    state: str,
    country: str,
    submitted_by_telegram_id: int,
    institution_type: str = "University/College",
) -> tuple[College, bool]:
    """Submit a new college for central verification with duplicate detection."""
    norm = normalize_college_name(official_name)
    existing = (
        await session.execute(
            select(College).where(
                College.normalized_name == norm,
                func.lower(College.country) == country.strip().lower(),
                College.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if existing:
        return existing, False

    count = (await session.execute(select(func.count(College.id)))).scalar_one()
    cc = re.sub(r"[^A-Z]", "", country.upper())[:3] or "GLB"
    college = College(
        college_code=f"COL-{cc}-{count + 1:05d}",
        official_name=official_name.strip(),
        normalized_name=norm,
        city=city.strip(),
        state=state.strip(),
        country=country.strip(),
        institution_type=institution_type,
        verification_status="PENDING",
        branch_status="NOT_LISTED",
        submitted_by_telegram_id=submitted_by_telegram_id,
    )
    session.add(college)
    await session.commit()
    await session.refresh(college)
    return college, True

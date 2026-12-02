from aiogram import Bot, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import func, select

from config.settings import get_settings
from database.connection import get_db_session
from database.models.core import Application, Branch, College, Complaint, User
from services.notifications import send_targeted_announcement
from services.permissions import is_admin_user

logtst_router = Router(name="logtst_router")


class LogtstStates(StatesGroup):
    waiting_broadcast = State()


def logtst_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Network Stats", callback_data="logtst:stats")],
            [InlineKeyboardButton(text="Send Update to Main Bot Users", callback_data="logtst:broadcast")],
            [InlineKeyboardButton(text="Open Safety Reports", callback_data="logtst:safety")],
        ]
    )


async def _is_authorized_logtst(user_id: int) -> bool:
    settings = get_settings()
    if not settings.super_admin_ids:
        # If SUPER_ADMIN_IDS is not yet configured, allow initial setup check and show ID
        return True
    async with get_db_session() as session:
        return await is_admin_user(session, user_id)


@logtst_router.message(CommandStart())
async def logtst_start(message: Message) -> None:
    uid = message.from_user.id
    settings = get_settings()
    note = ""
    if not settings.super_admin_ids:
        note = (
            f"\n\n<i>Setup tip: Add <code>SUPER_ADMIN_IDS={uid}</code> to <code>.env</code> "
            f"to lock admin access to your Telegram ID.</i>"
        )
    await message.answer(
        f"<b>Decentralised Network — @Logtst_bot Admin Terminal</b>\n\n"
        f"Your Telegram ID: <code>{uid}</code>\n"
        f"Bridge target: <code>@{settings.bot_username}</code>"
        f"{note}",
        reply_markup=logtst_kb(),
        parse_mode="HTML",
    )


@logtst_router.callback_query(F.data == "logtst:stats")
async def logtst_stats(callback: CallbackQuery) -> None:
    if not await _is_authorized_logtst(callback.from_user.id):
        await callback.answer("Unauthorized.", show_alert=True)
        return
    async with get_db_session() as session:
        users_cnt = (await session.execute(select(func.count(User.id)))).scalar_one()
        colleges_cnt = (await session.execute(select(func.count(College.id)))).scalar_one()
        branches_cnt = (await session.execute(select(func.count(Branch.id)).where(Branch.is_active.is_(True)))).scalar_one()
        apps_cnt = (await session.execute(select(func.count(Application.id)).where(Application.status == "PENDING_REVIEW"))).scalar_one()
        safety_cnt = (await session.execute(select(func.count(Complaint.id)).where(Complaint.status == "OPEN"))).scalar_one()

    text = (
        "<b>Live Network Overview</b>\n\n"
        f"• Registered Students: <b>{users_cnt}</b>\n"
        f"• Global Colleges: <b>{colleges_cnt}</b>\n"
        f"• Confirmed Branches: <b>{branches_cnt}</b>\n"
        f"• Pending Applications: <b>{apps_cnt}</b>\n"
        f"• Open Safety Reports: <b>{safety_cnt}</b>"
    )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=logtst_kb(), parse_mode="HTML")
    await callback.answer()


@logtst_router.callback_query(F.data == "logtst:safety")
async def logtst_safety(callback: CallbackQuery) -> None:
    if not await _is_authorized_logtst(callback.from_user.id):
        await callback.answer("Unauthorized.", show_alert=True)
        return
    async with get_db_session() as session:
        reports = (await session.execute(select(Complaint).where(Complaint.status == "OPEN").limit(5))).scalars().all()
    if not reports:
        text = "No open safety reports."
    else:
        text = "<b>Open Safety Reports</b>\n\n" + "\n".join(
            f"• <code>{r.id[:8]}</code> [{r.category}]: {r.description[:120]}" for r in reports
        )
    if callback.message:
        await callback.message.edit_text(text, reply_markup=logtst_kb(), parse_mode="HTML")
    await callback.answer()


@logtst_router.callback_query(F.data == "logtst:broadcast")
async def logtst_broadcast_prompt(callback: CallbackQuery, state: FSMContext) -> None:
    if not await _is_authorized_logtst(callback.from_user.id):
        await callback.answer("Unauthorized.", show_alert=True)
        return
    await state.set_state(LogtstStates.waiting_broadcast)
    if callback.message:
        await callback.message.edit_text(
            "Send the <b>update message</b> you want to broadcast to all registered users of the main bot:",
            parse_mode="HTML",
        )
    await callback.answer()


@logtst_router.message(LogtstStates.waiting_broadcast)
async def logtst_broadcast_send(message: Message, state: FSMContext) -> None:
    if not await _is_authorized_logtst(message.from_user.id):
        await state.clear()
        return
    body = (message.text or "").strip()
    await state.clear()
    settings = get_settings()
    main_bot = Bot(token=settings.bot_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    try:
        async with get_db_session() as session:
            ann = await send_targeted_announcement(
                session,
                admin_telegram_id=message.from_user.id,
                title="Decentralised Network Update",
                body=body,
                target_audience="ALL",
                bot=main_bot,
            )
        await message.answer(
            f"Update delivered via @{settings.bot_username} to <b>{ann.sent_count}</b> member(s).",
            reply_markup=logtst_kb(),
            parse_mode="HTML",
        )
    except PermissionError as exc:
        await message.answer(str(exc), reply_markup=logtst_kb())
    finally:
        await main_bot.session.close()

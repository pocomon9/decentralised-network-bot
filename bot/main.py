import asyncio
import logging
import socket
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from bot.handlers.admin import router as admin_router
from bot.handlers.colleges import router as colleges_router
from bot.handlers.hackathon import router as hackathon_router
from bot.handlers.info import router as info_router
from bot.handlers.leadership import router as leadership_router
from bot.handlers.logtst_bridge import logtst_router
from bot.handlers.registration import router as registration_router
from bot.handlers.start import router as start_router
from bot.handlers.your_network import router as your_network_router
from config.settings import get_settings
from database.connection import check_database_health, get_db_session, init_db
from database.seed.seed_data import seed_base_metadata, seed_colleges_from_json
from services.colleges import refresh_college_cache
from services.hackathon import migrate_legacy_hackathon_codes
from services.network import backfill_community_codes_and_leaders, enforce_15_day_elimination_policy

# Force IPv4 DNS resolution on Windows to avoid IPv6 Telegram API timeout hangs
_orig_getaddrinfo = socket.getaddrinfo


def _getaddrinfo_ipv4(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


if sys.platform.startswith("win"):
    socket.getaddrinfo = _getaddrinfo_ipv4


def create_dispatcher() -> Dispatcher:
    """Create and configure the Aiogram Dispatcher for the public student bot (NO admin commands)."""
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(start_router)
    dp.include_router(registration_router)
    dp.include_router(colleges_router)
    dp.include_router(hackathon_router)
    dp.include_router(your_network_router)
    dp.include_router(leadership_router)
    dp.include_router(info_router)
    return dp


async def bootstrap_database() -> None:
    """Initialize tables and idempotently seed roles, policies, and global colleges."""
    await init_db()
    async with get_db_session() as session:
        await seed_base_metadata(session)
        added = await seed_colleges_from_json(session)
        total = await refresh_college_cache(session)
        await backfill_community_codes_and_leaders(session)
        await migrate_legacy_hackathon_codes(session)
        dismissed = await enforce_15_day_elimination_policy(session)
        logging.getLogger("decentralised_network").info(
            "College cache warmed (%d colleges; newly seeded: %d; eliminated_dismissed: %d).",
            total,
            added,
            len(dismissed),
        )


async def run_polling() -> None:
    """Start the bot in long-polling mode."""
    settings = get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger("decentralised_network")

    if not settings.bot_token:
        raise RuntimeError("BOT_TOKEN is not set. Copy .env.example to .env and set BOT_TOKEN.")

    await bootstrap_database()
    db_ok, db_msg = await check_database_health()
    logger.info("Database check: %s (%s)", "OK" if db_ok else "NOT READY", db_msg)

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = create_dispatcher()

    tasks = []
    await bot.delete_webhook(drop_pending_updates=False)
    await bot.set_my_commands(
        [
            BotCommand(command="start", description="Open Baylight Main Menu"),
            BotCommand(command="hakathon", description="View Current Hackathons"),
            BotCommand(command="hakathon1", description="Hackathon 1: Giftcard Networking"),
            BotCommand(command="hakathon2", description="Hackathon 2: Open-Source Weekend Fest"),
            BotCommand(command="help", description="Help & Support"),
        ]
    )
    tasks.append(dp.start_polling(bot))

    admin_bot = None
    if settings.admin_bot_token:
        admin_bot = Bot(
            token=settings.admin_bot_token,
            default=DefaultBotProperties(parse_mode=ParseMode.HTML),
        )
        admin_dp = Dispatcher(storage=MemoryStorage())
        admin_dp.include_router(logtst_router)
        admin_dp.include_router(admin_router)
        await admin_bot.delete_webhook(drop_pending_updates=False)
        tasks.append(admin_dp.start_polling(admin_bot))
        logger.info("Starting @Logtst_bot Admin Terminal in polling mode...")

    logger.info("Starting Decentralised Network bot in polling mode...")
    try:
        await asyncio.gather(*tasks)
    finally:
        await bot.session.close()
        if admin_bot is not None:
            await admin_bot.session.close()


if __name__ == "__main__":
    asyncio.run(run_polling())

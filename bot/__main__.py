"""Run the bot: python -m bot"""

from __future__ import annotations

import asyncio
import contextlib
import logging

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault
from aiohttp import web

from .app import build_dispatcher, scheduler_loop
from .config import Settings
from .db import Database
from .payments.stripe_provider import StripeGateway, build_webhook_app
from .services import Services

log = logging.getLogger("bot")

USER_COMMANDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="profile", description="Мой профиль и доступ"),
    BotCommand(command="help", description="Информация о курсе"),
    BotCommand(command="paysupport", description="Помощь с оплатой"),
]
ADMIN_COMMANDS = USER_COMMANDS + [
    BotCommand(command="admin", description="Статистика и управление"),
    BotCommand(command="find", description="Найти покупательницу"),
    BotCommand(command="broadcast", description="Рассылка"),
]


def warn_if_test_payments(settings: Settings) -> bool:
    """Test mode gives access without money. Make it loud, so nobody runs a real bot like that."""
    if settings.payment_provider != "test":
        return False
    for _ in range(3):
        log.warning(
            "PAYMENT_PROVIDER=test: purchases are FAKE, access is given for free with the test button. "
            "Only for a test stand - switch to stars or stripe before real users come."
        )
    return True


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings()
    warn_if_test_payments(settings)

    db = Database(settings.database_path)
    await db.connect()
    bot = Bot(settings.bot_token.get_secret_value(), default=DefaultBotProperties(parse_mode=ParseMode.HTML))

    gateway = None
    if settings.payment_provider == "stripe":
        gateway = StripeGateway(
            settings.stripe_secret_key.get_secret_value(), settings.stripe_webhook_secret.get_secret_value()
        )
    services = Services(settings, db, bot, stripe_gateway=gateway)
    dp = build_dispatcher(services)

    try:
        await services.channel_link()
    except Exception:
        log.exception("could not create the channel invite link - is the bot an admin of CHANNEL_ID with 'invite users' right?")

    await bot.set_my_commands(USER_COMMANDS, scope=BotCommandScopeDefault())
    for admin_id in settings.admin_ids:
        with contextlib.suppress(Exception):
            await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=admin_id))

    runner = None
    if gateway is not None:
        runner = web.AppRunner(build_webhook_app(services, settings.webhook_path))
        await runner.setup()
        await web.TCPSite(runner, settings.webhook_host, settings.webhook_port).start()
        log.info("stripe webhook listening on %s:%s%s", settings.webhook_host, settings.webhook_port, settings.webhook_path)

    scheduler = asyncio.create_task(scheduler_loop(services, settings.scheduler_interval_seconds))
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        scheduler.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await scheduler
        if runner is not None:
            await runner.cleanup()
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())

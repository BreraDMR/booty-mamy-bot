"""Wiring: dispatcher with routers, middleware, error reporting and the background scheduler."""

from __future__ import annotations

import asyncio
import html
import logging
import re

from aiogram import Dispatcher
from aiogram.types import ErrorEvent

from . import texts
from .handlers import admin, channel, common, purchase
from .services import Services

log = logging.getLogger(__name__)
TOKEN_RE = re.compile(r"\d{5,}:[A-Za-z0-9_-]{20,}")


def scrub(text: str, token: str) -> str:
    """Error texts can carry Bot API URLs, and those URLs carry the token. Cut it out."""
    return TOKEN_RE.sub("<token>", text.replace(token, "<token>"))


def build_dispatcher(services: Services) -> Dispatcher:
    dp = Dispatcher()
    dp["services"] = services

    middleware = common.UserMiddleware()
    dp.message.outer_middleware(middleware)
    dp.callback_query.outer_middleware(middleware)

    # Order matters: payments first (a payment must never be eaten by an admin's broadcast draft),
    # then admin (its filters let only admins in), the catch-all last
    menu, fallback = common.build_routers()
    dp.include_router(purchase.build_router(services.settings.payment_provider))
    dp.include_router(admin.build_router(services.settings.admin_ids))
    dp.include_router(channel.build_router(services.settings.channel_id))
    dp.include_router(menu)
    dp.include_router(fallback)

    @dp.errors()
    async def on_error(event: ErrorEvent) -> bool:
        log.exception("update %s failed", event.update.update_id, exc_info=event.exception)
        # Short report for the admin chat: exception type and message only, no tokens or update dumps
        token = services.settings.bot_token.get_secret_value()
        details = scrub(f"{type(event.exception).__name__}: {event.exception}", token)[:500]
        report = texts.ADMIN_ERROR.format(error=html.escape(details))
        if services.settings.log_chat_id:
            await services.safe_send(services.settings.log_chat_id, report)
        user = None
        if event.update.message:
            user = event.update.message.from_user
        elif event.update.callback_query:
            user = event.update.callback_query.from_user
        if user is not None:
            await services.safe_send(user.id, services.t(texts.ERROR_GENERIC))
        return True

    return dp


async def scheduler_loop(services: Services, interval: int) -> None:
    """Reminders, removals and the daily backup. Runs inside the bot process (TZ p.37)."""
    while True:
        try:
            stats = await services.run_tick()
            if any(stats.values()):
                log.info("scheduler tick: %s", stats)
            backup = await services.daily_backup()
            if backup:
                log.info("database backup saved to %s", backup)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("scheduler tick failed")
        await asyncio.sleep(interval)

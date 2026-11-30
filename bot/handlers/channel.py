"""Join requests to the private channel: paid -> in, everyone else -> declined (TZ p.16)."""

from __future__ import annotations

import logging

from aiogram import Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ChatJoinRequest

from .. import keyboards, texts
from ..services import Services

log = logging.getLogger(__name__)


def build_router(channel_id: int) -> Router:
    router = Router(name="channel")

    @router.chat_join_request()
    async def on_join_request(request: ChatJoinRequest, services: Services):
        if request.chat.id != channel_id:
            return
        user_id = request.from_user.id
        if await services.has_access(user_id):
            await request.approve()
            log.info("join request from %s approved", user_id)
            return
        await request.decline()
        log.info("join request from %s declined, no active access", user_id)
        # The bot may write to someone who just sent a join request, even if she never opened the bot
        try:
            await services.bot.send_message(
                request.user_chat_id, services.t(texts.JOIN_DECLINED), reply_markup=keyboards.join_declined()
            )
        except TelegramAPIError as exc:
            log.info("could not explain the decline to %s: %s", user_id, exc)

    return router

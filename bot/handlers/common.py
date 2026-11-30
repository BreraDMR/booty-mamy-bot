"""Menu screens: /start, buy, profile, info, referral, /cancel, unknown input."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, TelegramObject

from .. import keyboards, texts
from ..db import User
from ..domain import days_left, parse_referrer
from ..services import Services

log = logging.getLogger(__name__)


class UserMiddleware(BaseMiddleware):
    """Keeps the users table fresh and hands the row to handlers as `db_user`.

    /start ref_<id> is parsed right here, because this is where the row gets created
    and the inviter can only be written on creation.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        services: Services = data["services"]
        if tg_user is not None and not tg_user.is_bot:
            referrer = None
            if isinstance(event, Message) and event.text and event.text.startswith("/start"):
                parts = event.text.split(maxsplit=1)
                referrer = parse_referrer(parts[1] if len(parts) > 1 else None, tg_user.id)
            user, created = await services.register_user(tg_user.id, tg_user.first_name, tg_user.username, referrer)
            data["db_user"] = user
            data["user_created"] = created
        return await handler(event, data)


async def edit_or_send(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None) -> None:
    """In-flow navigation edits the same message; if that's impossible, send a new one."""
    message = callback.message
    if isinstance(message, Message) and message.text is not None:
        try:
            await message.edit_text(text, reply_markup=markup)
            return
        except TelegramBadRequest as exc:
            if "message is not modified" in exc.message:
                return
            log.info("edit failed, sending a new message: %s", exc.message)
    await callback.bot.send_message(callback.from_user.id, text, reply_markup=markup)


# --- screen builders --------------------------------------------------------------------------

def welcome_text(services: Services) -> str:
    return services.t(texts.WELCOME)


def buy_text(services: Services) -> str:
    s = services.settings
    currency = "CZK" if s.payment_provider == "stripe" else "XTR"
    return texts.BUY_COURSE.format(price=services.money(s.base_price, currency))


async def profile_screen(services: Services, user: User) -> tuple[str, InlineKeyboardMarkup]:
    now = services.clock()
    support = services.settings.support_username
    if user.access.is_active(now):
        text = texts.PROFILE_ACTIVE.format(
            start=services.date(user.access_start),
            end=services.date(user.access_end),
            days_left=services.days(days_left(user.access_end, now, services.tz)),
        )
        return text, keyboards.profile_active(await services.channel_link(), support)
    text = texts.PROFILE_INACTIVE
    if user.access_end is not None:
        text += texts.PROFILE_ENDED_LINE.format(end=services.date(user.access_end))
    return text, keyboards.profile_inactive(support)


def info_screen(services: Services) -> tuple[str, InlineKeyboardMarkup]:
    s = services.settings
    return services.t(texts.INFO, days=services.days(s.access_days)), keyboards.info(
        s.support_username, s.privacy_policy_url
    )


# --- commands and menu buttons -------------------------------------------------------------------

async def cmd_start(message: Message, command: CommandObject, state: FSMContext, services: Services, db_user: User):
    await state.clear()
    payload = command.args or ""
    if payload == "paid":
        # Back from the Stripe page. Access is granted by the webhook, not by this link.
        if db_user.access.is_active(services.clock()):
            text, markup = await profile_screen(services, db_user)
            await message.answer(text, reply_markup=markup)
        else:
            await message.answer(texts.PAYMENT_WAITING, reply_markup=keyboards.main_menu())
        return
    if payload == "paycancel":
        await message.answer(services.t(texts.PAYMENT_FAILED), reply_markup=keyboards.retry_payment())
        return
    await message.answer(welcome_text(services), reply_markup=keyboards.main_menu())


async def show_buy(message: Message, services: Services):
    await message.answer(buy_text(services), reply_markup=keyboards.buy())


async def show_profile(message: Message, services: Services, db_user: User):
    text, markup = await profile_screen(services, db_user)
    await message.answer(text, reply_markup=markup)


async def show_info(message: Message, services: Services):
    text, markup = info_screen(services)
    await message.answer(text, reply_markup=markup)


async def cmd_paysupport(message: Message, services: Services):
    await message.answer(services.t(texts.PAYSUPPORT), reply_markup=keyboards.main_menu())


async def cmd_cancel(message: Message, state: FSMContext):
    had_state = await state.get_state() is not None
    await state.clear()
    await message.answer(texts.CANCELLED if had_state else texts.NOTHING_TO_CANCEL, reply_markup=keyboards.main_menu())


# --- inline navigation ----------------------------------------------------------------------------

async def cb_home(callback: CallbackQuery, services: Services):
    await callback.answer()
    await edit_or_send(callback, welcome_text(services), None)


async def cb_buy_open(callback: CallbackQuery, services: Services):
    await callback.answer()
    await edit_or_send(callback, buy_text(services), keyboards.buy())


async def cb_profile(callback: CallbackQuery, services: Services, db_user: User):
    await callback.answer()
    text, markup = await profile_screen(services, db_user)
    await edit_or_send(callback, text, markup)


async def cb_referral(callback: CallbackQuery, services: Services):
    await callback.answer()
    text, markup = await services.referral_text(callback.from_user.id)
    await edit_or_send(callback, text, markup)


# --- the very last resort -------------------------------------------------------------------------

async def unknown_input(message: Message, services: Services):
    await message.answer(services.t(texts.UNKNOWN_INPUT), reply_markup=keyboards.main_menu())


async def unknown_callback(callback: CallbackQuery, services: Services, db_user: User):
    # A button from a very old message. Say so and show the current profile instead of silence.
    await callback.answer(texts.STALE_BUTTON)
    text, markup = await profile_screen(services, db_user)
    await callback.bot.send_message(callback.from_user.id, text, reply_markup=markup)


def build_routers() -> tuple[Router, Router]:
    """Fresh routers every time (aiogram routers can't be attached to two dispatchers)."""
    router = Router(name="common")
    router.message.filter(F.chat.type == "private")
    router.message.register(cmd_start, CommandStart())
    router.message.register(show_buy, Command("buy"))
    router.message.register(show_buy, F.text == texts.BTN_BUY)
    router.message.register(show_profile, Command("profile"))
    router.message.register(show_profile, F.text == texts.BTN_PROFILE)
    router.message.register(show_info, Command("help"))
    router.message.register(show_info, F.text == texts.BTN_INFO)
    router.message.register(cmd_paysupport, Command("paysupport"))
    router.message.register(cmd_cancel, Command("cancel"))
    router.callback_query.register(cb_home, F.data == keyboards.CB_HOME)
    router.callback_query.register(cb_buy_open, F.data == keyboards.CB_BUY_OPEN)
    router.callback_query.register(cb_profile, F.data == keyboards.CB_PROFILE)
    router.callback_query.register(cb_referral, F.data == keyboards.CB_REFERRAL)

    # The catch-all goes into the dispatcher last
    fallback = Router(name="fallback")
    fallback.message.filter(F.chat.type == "private")
    fallback.message.register(unknown_input)
    fallback.callback_query.register(unknown_callback)
    return router, fallback

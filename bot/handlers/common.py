"""Menu screens: /start, buy, profile, info, referral, /cancel, unknown input."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
    ReplyKeyboardMarkup,
    TelegramObject,
)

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


@dataclass
class Screen:
    """One bot screen: text (or photo caption), buttons and maybe a picture.

    photo is an asset file name from bot/assets ("welcome.jpg").
    """

    text: str
    markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None
    photo: str | None = None


async def send_screen(bot, services: Services | None, chat_id: int, screen: Screen) -> None:
    if screen.photo is not None and services is not None:
        try:
            sent = await bot.send_photo(
                chat_id, services.photo_input(screen.photo), caption=screen.text, reply_markup=screen.markup
            )
            services.remember_photo(screen.photo, sent)
            return
        except TelegramBadRequest as exc:
            # A picture is a nice-to-have, the text is what matters
            log.warning("could not send a photo screen, sending text: %s", exc.message)
    await bot.send_message(chat_id, screen.text, reply_markup=screen.markup)


async def show_screen(callback: CallbackQuery, screen: Screen, services: Services | None = None) -> None:
    """In-flow navigation edits the same message; if that's impossible, send a new one.

    Photo message -> photo screen: swap the picture and caption (edit_media).
    Photo message -> text screen: keep the picture, change the caption (edit_caption).
    Text message -> text screen: edit_text. Text -> photo can't be done by editing, so it's a new message.
    """
    message = callback.message
    if isinstance(message, Message):
        try:
            if message.photo:
                if screen.photo is not None and services is not None:
                    media = InputMediaPhoto(media=services.photo_input(screen.photo), caption=screen.text)
                    edited = await message.edit_media(media, reply_markup=screen.markup)
                    services.remember_photo(screen.photo, edited)
                else:
                    await message.edit_caption(caption=screen.text, reply_markup=screen.markup)
                return
            if message.text is not None and screen.photo is None:
                await message.edit_text(screen.text, reply_markup=screen.markup)
                return
        except TelegramBadRequest as exc:
            if "message is not modified" in exc.message:
                return
            log.info("edit failed, sending a new message: %s", exc.message)
    await send_screen(callback.bot, services, callback.from_user.id, screen)


async def edit_or_send(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None) -> None:
    """Text-only screens (admin tools, warnings)."""
    await show_screen(callback, Screen(text, markup))


# --- screen builders --------------------------------------------------------------------------

WELCOME_PHOTO = "welcome.jpg"
BUY_PHOTO = "buy.jpg"


def welcome_screen(services: Services, markup=None) -> Screen:
    return Screen(services.t(texts.WELCOME), markup, WELCOME_PHOTO)


async def buy_screen(services: Services, user: User) -> Screen:
    """First purchase: her text with 990 Kč. Paid before: the renewal, 550 Kč for 30 days."""
    s = services.settings
    offer = await services.offer_for(user)
    if offer.renewal:
        text = texts.RENEW_COURSE.format(days=services.days(offer.days), price=services.money(offer.amount, s.currency))
    else:
        text = texts.BUY_COURSE.format(price=services.money(s.base_price, s.currency))
    return Screen(text, keyboards.buy(), BUY_PHOTO)


async def profile_screen(services: Services, user: User) -> Screen:
    """The profile is a text message with emoji and buttons (owner's answers p.9, variant a)."""
    now = services.clock()
    support = services.settings.support_username
    if user.access.is_active(now):
        left = services.days(days_left(user.access_end, now, services.tz))
        text = texts.PROFILE_ACTIVE.format(
            start=services.date(user.access_start), end=services.date(user.access_end), days_left=left
        )
        return Screen(text, keyboards.profile_active(await services.channel_link(), support))
    text = texts.PROFILE_INACTIVE
    if user.access_end is not None:
        text += texts.PROFILE_ENDED_LINE.format(end=services.date(user.access_end))
    renewal = (await services.offer_for(user)).renewal
    return Screen(text, keyboards.profile_inactive(support, renewal))


def info_screen(services: Services) -> tuple[str, InlineKeyboardMarkup]:
    s = services.settings
    text = services.t(
        texts.INFO,
        days=services.days(s.access_days),
        renewal_days=services.days(s.renewal_days),
        renewal_price=services.money(s.renewal_price, s.currency),
    )
    return text, keyboards.info(s.support_username, s.privacy_policy_url)


# --- commands and menu buttons -------------------------------------------------------------------

async def cmd_start(message: Message, command: CommandObject, state: FSMContext, services: Services, db_user: User):
    await state.clear()
    payload = command.args or ""
    if payload == "paid":
        # Back from the Stripe page. Access is granted by the webhook, not by this link.
        if db_user.access.is_active(services.clock()):
            await send_screen(message.bot, services, message.chat.id, await profile_screen(services, db_user))
        else:
            await message.answer(texts.PAYMENT_WAITING, reply_markup=keyboards.main_menu())
        return
    if payload == "paycancel":
        await message.answer(services.t(texts.PAYMENT_FAILED), reply_markup=keyboards.retry_payment())
        return
    await send_screen(message.bot, services, message.chat.id, welcome_screen(services, keyboards.main_menu()))


async def show_buy(message: Message, services: Services, db_user: User):
    await send_screen(message.bot, services, message.chat.id, await buy_screen(services, db_user))


async def show_profile(message: Message, services: Services, db_user: User):
    await send_screen(message.bot, services, message.chat.id, await profile_screen(services, db_user))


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
    await show_screen(callback, welcome_screen(services), services)


async def cb_buy_open(callback: CallbackQuery, services: Services, db_user: User):
    await callback.answer()
    await show_screen(callback, await buy_screen(services, db_user), services)


async def cb_profile(callback: CallbackQuery, services: Services, db_user: User):
    await callback.answer()
    await show_screen(callback, await profile_screen(services, db_user), services)


async def cb_referral(callback: CallbackQuery, services: Services):
    await callback.answer()
    text, markup = await services.referral_text(callback.from_user.id)
    await show_screen(callback, Screen(text, markup), services)


# --- the very last resort -------------------------------------------------------------------------

async def unknown_input(message: Message, services: Services):
    await message.answer(services.t(texts.UNKNOWN_INPUT), reply_markup=keyboards.main_menu())


async def unknown_callback(callback: CallbackQuery, services: Services, db_user: User):
    # A button from a very old message. Say so and show the current profile instead of silence.
    await callback.answer(texts.STALE_BUTTON)
    await send_screen(callback.bot, services, callback.from_user.id, await profile_screen(services, db_user))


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

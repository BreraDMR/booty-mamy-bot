"""Owner's tools inside the bot (TZ p.30-33). Only ADMIN_IDS ever reach these handlers.

Everyone else falls through to the "unknown input" answer, so the commands aren't even
revealed to regular users.
"""

from __future__ import annotations

import html
from datetime import datetime, timedelta

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from .. import keyboards, texts
from ..db import User
from ..domain import end_of_local_day
from ..services import Services
from .common import edit_or_send

QUICK_DAYS = (7, 30, 37)


class Broadcast(StatesGroup):
    waiting_message = State()
    confirm = State()


def build_router(admin_ids: list[int]) -> Router:
    router = Router(name="admin")
    is_admin = F.from_user.id.in_(set(admin_ids))
    router.message.filter(F.chat.type == "private", is_admin)
    router.callback_query.filter(is_admin)

    # --- stats ------------------------------------------------------------------------------

    async def home_text(services: Services, period: str) -> str:
        now = services.clock()
        since = None if period == "all" else now - timedelta(days=int(period))
        count, revenue = await services.db.payment_stats(since)
        revenue_text = ", ".join(services.money(total, cur) for cur, total in revenue.items()) or texts.ADMIN_NO_REVENUE
        active = await services.db.active_users(now)
        horizon = now + timedelta(days=services.settings.remind_days_before)
        expiring = [u for u in active if u.access_end <= horizon]
        rows = [
            texts.ADMIN_EXPIRING_ROW.format(who=services.who(u, u.id), end=services.date(u.access_end))
            for u in expiring[:30]
        ] or [texts.ADMIN_EXPIRING_NONE]
        return texts.ADMIN_HOME.format(
            period_name=texts.ADMIN_PERIOD_NAMES[period],
            count=count,
            revenue=revenue_text,
            active=len(active),
            remind_days=services.days(services.settings.remind_days_before),
            expiring_count=len(expiring),
            expiring="\n".join(rows) + "\n",
        )

    @router.message(Command("admin"))
    async def cmd_admin(message: Message, services: Services):
        await message.answer(await home_text(services, "30"), reply_markup=keyboards.admin_home("30"))

    @router.callback_query(F.data.startswith("adm:stats:"))
    async def cb_stats(callback: CallbackQuery, services: Services):
        period = callback.data.split(":")[2]
        if period not in texts.ADMIN_PERIOD_NAMES:
            await callback.answer()
            return
        await callback.answer()
        await edit_or_send(callback, await home_text(services, period), keyboards.admin_home(period))

    # --- find / grant / setend / revoke ---------------------------------------------------------

    async def user_card(services: Services, user: User) -> str:
        now = services.clock()
        referrer = await services.db.get_user(user.referrer_id) if user.referrer_id else None
        return texts.ADMIN_USER_CARD.format(
            name=html.escape(user.first_name or "без имени"),
            username=f"@{html.escape(user.username)}" if user.username else "",
            user_id=user.id,
            status=texts.ADMIN_STATUS_ACTIVE if user.access.is_active(now) else texts.ADMIN_STATUS_INACTIVE,
            start=services.date(user.access_start),
            end=services.date(user.access_end),
            payments=await services.db.count_paid_payments(user.id),
            referrer=services.who(referrer, user.referrer_id) if user.referrer_id else "—",
        )

    async def resolve(services: Services, query: str) -> User | None:
        query = query.strip()
        if query.lstrip("-").isdigit():
            return await services.db.get_user(int(query))
        return await services.db.find_user_by_username(query)

    @router.message(Command("find"))
    async def cmd_find(message: Message, command: CommandObject, services: Services):
        if not command.args:
            await message.answer(texts.ADMIN_USAGE_FIND)
            return
        user = await resolve(services, command.args)
        if user is None:
            await message.answer(texts.ADMIN_NOT_FOUND.format(query=html.escape(command.args.strip())))
            return
        await message.answer(await user_card(services, user), reply_markup=keyboards.admin_user(user.id, QUICK_DAYS))

    @router.message(Command("grant"))
    async def cmd_grant(message: Message, command: CommandObject, services: Services):
        parts = (command.args or "").split()
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit() or int(parts[1]) <= 0:
            await message.answer(texts.ADMIN_USAGE_GRANT)
            return
        user_id, days = int(parts[0]), int(parts[1])
        access = await services.grant_days(user_id, days)
        await message.answer(texts.ADMIN_GRANTED.format(user_id=user_id, end=services.date(access.end)))

    @router.callback_query(F.data.startswith("adm:add:"))
    async def cb_add_days(callback: CallbackQuery, services: Services):
        _, _, raw_id, raw_days = callback.data.split(":")
        user_id, days = int(raw_id), int(raw_days)
        access = await services.grant_days(user_id, days)
        await callback.answer(f"+{days}")
        user = await services.db.get_user(user_id)
        await edit_or_send(callback, await user_card(services, user), keyboards.admin_user(user_id, QUICK_DAYS))
        await callback.bot.send_message(
            callback.from_user.id, texts.ADMIN_GRANTED.format(user_id=user_id, end=services.date(access.end))
        )

    @router.message(Command("setend"))
    async def cmd_setend(message: Message, command: CommandObject, services: Services):
        parts = (command.args or "").split()
        try:
            user_id = int(parts[0])
            day = datetime.strptime(parts[1], "%d.%m.%Y").date()
        except (IndexError, ValueError):
            await message.answer(texts.ADMIN_USAGE_SETEND)
            return
        access = await services.set_end(user_id, end_of_local_day(day, services.tz))
        await message.answer(texts.ADMIN_GRANTED.format(user_id=user_id, end=services.date(access.end)))

    @router.message(Command("revoke"))
    async def cmd_revoke(message: Message, command: CommandObject, services: Services):
        raw = (command.args or "").strip()
        if not raw.isdigit():
            await message.answer(texts.ADMIN_USAGE_REVOKE)
            return
        user_id = int(raw)
        await message.answer(
            texts.ADMIN_REVOKE_CONFIRM.format(user_id=user_id), reply_markup=keyboards.admin_revoke_confirm(user_id)
        )

    @router.callback_query(F.data.startswith("adm:revoke:"))
    async def cb_revoke(callback: CallbackQuery):
        user_id = int(callback.data.split(":")[2])
        await callback.answer()
        await edit_or_send(
            callback, texts.ADMIN_REVOKE_CONFIRM.format(user_id=user_id), keyboards.admin_revoke_confirm(user_id)
        )

    @router.callback_query(F.data.startswith("adm:revoke_ok:"))
    async def cb_revoke_ok(callback: CallbackQuery, services: Services):
        user_id = int(callback.data.split(":")[2])
        await callback.answer()
        await services.revoke(user_id)
        await edit_or_send(callback, texts.ADMIN_REVOKED.format(user_id=user_id), None)

    @router.callback_query(F.data == "adm:cancel")
    async def cb_cancel(callback: CallbackQuery):
        await callback.answer()
        await edit_or_send(callback, texts.ADMIN_CANCELLED, None)

    # --- broadcast: audience -> message -> preview -> confirm -----------------------------------

    @router.message(Command("broadcast"))
    async def cmd_broadcast(message: Message, state: FSMContext):
        await state.clear()
        await message.answer(texts.ADMIN_BROADCAST_CHOOSE, reply_markup=keyboards.admin_broadcast_audience())

    @router.callback_query(F.data == "adm:bc")
    async def cb_broadcast(callback: CallbackQuery, state: FSMContext):
        await state.clear()
        await callback.answer()
        await callback.bot.send_message(
            callback.from_user.id, texts.ADMIN_BROADCAST_CHOOSE, reply_markup=keyboards.admin_broadcast_audience()
        )

    @router.callback_query(F.data == "adm:bc:cancel")
    async def cb_broadcast_cancel(callback: CallbackQuery, state: FSMContext):
        await state.clear()
        await callback.answer()
        await edit_or_send(callback, texts.ADMIN_CANCELLED, None)

    @router.callback_query(F.data.in_({f"adm:bc:{k}" for k in texts.ADMIN_BROADCAST_AUDIENCE}))
    async def cb_audience(callback: CallbackQuery, state: FSMContext, services: Services):
        audience = callback.data.split(":")[2]
        count = len(await services.db.audience(audience, services.clock()))
        await callback.answer()
        if count == 0:
            await edit_or_send(callback, texts.ADMIN_BROADCAST_EMPTY, keyboards.admin_broadcast_audience())
            return
        await state.set_state(Broadcast.waiting_message)
        await state.update_data(audience=audience)
        await edit_or_send(
            callback,
            texts.ADMIN_BROADCAST_ASK_TEXT.format(audience=texts.ADMIN_BROADCAST_AUDIENCE[audience], count=count),
            None,
        )

    @router.message(StateFilter(Broadcast.waiting_message), ~F.text.startswith("/"))
    async def got_broadcast_message(message: Message, state: FSMContext, services: Services):
        data = await state.get_data()
        audience = data["audience"]
        count = len(await services.db.audience(audience, services.clock()))
        await state.update_data(message_id=message.message_id, chat_id=message.chat.id)
        await state.set_state(Broadcast.confirm)
        # Show exactly what people will get, then ask
        await message.bot.copy_message(message.chat.id, message.chat.id, message.message_id)
        await message.answer(
            texts.ADMIN_BROADCAST_PREVIEW.format(count=count, audience=texts.ADMIN_BROADCAST_AUDIENCE[audience]),
            reply_markup=keyboards.admin_broadcast_confirm(),
        )

    @router.callback_query(F.data == "adm:bc:send", StateFilter(Broadcast.confirm))
    async def cb_broadcast_send(callback: CallbackQuery, state: FSMContext, services: Services):
        data = await state.get_data()
        # Clear first: a second tap on "Отправить" finds no state and does nothing
        await state.clear()
        await callback.answer()
        await edit_or_send(
            callback, texts.ADMIN_BROADCAST_SENDING.format(audience=texts.ADMIN_BROADCAST_AUDIENCE[data["audience"]]), None
        )
        sent, failed = await services.broadcast(data["chat_id"], data["message_id"], data["audience"])
        await callback.bot.send_message(callback.from_user.id, texts.ADMIN_BROADCAST_DONE.format(sent=sent, failed=failed))

    @router.callback_query(F.data == "adm:bc:send")
    async def cb_broadcast_send_stale(callback: CallbackQuery):
        await callback.answer(texts.STALE_BUTTON)

    return router

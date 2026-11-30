"""Buying: "Перейти к оплате" -> Stars invoice or Stripe link -> confirmation -> access."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, Message, PreCheckoutQuery

from .. import keyboards, texts
from ..db import User
from ..domain import extend_access
from ..services import Services
from .common import Screen, show_screen

log = logging.getLogger(__name__)


async def cb_go_to_payment(callback: CallbackQuery, services: Services, db_user: User):
    now = services.clock()
    if db_user.access.is_active(now):
        # TZ p.8: warn first that buying again extends the current access
        await callback.answer()
        offer = await services.offer_for(db_user)
        new_end = extend_access(db_user.access, now, offer.days).end
        text = texts.ALREADY_ACTIVE.format(
            end=services.date(db_user.access_end),
            new_end=services.date(new_end),
            days=services.days(offer.days),
            price=services.money(offer.amount, services.settings.currency),
        )
        # On the buy cover this keeps the picture and swaps the caption
        await show_screen(callback, Screen(text, keyboards.already_active()), services)
        return
    await _checkout(callback, services, db_user)


async def cb_confirm(callback: CallbackQuery, services: Services, db_user: User):
    await _checkout(callback, services, db_user)


async def _checkout(callback: CallbackQuery, services: Services, user: User) -> None:
    await callback.answer()
    try:
        await services.start_checkout(user)
    except Exception:
        log.exception("could not start checkout for %s", user.id)
        await callback.bot.send_message(
            user.id, services.t(texts.PAYMENT_START_ERROR), reply_markup=keyboards.retry_payment()
        )


async def on_pre_checkout(query: PreCheckoutQuery, services: Services):
    # Telegram gives us 10 seconds here, so only a quick database check, no delivery
    ok = await services.check_pre_checkout(
        query.from_user.id, query.invoice_payload, query.currency, query.total_amount
    )
    if ok:
        await query.answer(ok=True)
    else:
        await query.answer(ok=False, error_message=texts.PRECHECKOUT_STALE)


async def on_successful_payment(message: Message, services: Services):
    payment = message.successful_payment
    payload = payment.invoice_payload
    await services.apply_payment(
        provider="stars",
        payment_id=payment.telegram_payment_charge_id,
        order_id=payload[4:] if payload.startswith("ord:") else None,
        user_id=message.from_user.id,
        amount=payment.total_amount,
        currency=payment.currency,
    )


async def cb_test_pay(callback: CallbackQuery, services: Services):
    order_id = callback.data.removeprefix(keyboards.CB_TEST_PAY_PREFIX)
    if not await services.pay_test_order(order_id, callback.from_user.id):
        await callback.answer(texts.STALE_BUTTON)
        return
    await callback.answer()
    # Take the button away so nobody keeps tapping it. Not a big deal if Telegram refuses.
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramBadRequest:
            pass


def build_router(payment_provider: str) -> Router:
    router = Router(name="purchase")
    router.callback_query.register(cb_go_to_payment, F.data == keyboards.CB_BUY_PAY)
    router.callback_query.register(cb_confirm, F.data == keyboards.CB_BUY_CONFIRM)
    if payment_provider == "test":
        # In stars/stripe mode this handler doesn't exist at all, crafted callbacks hit the fallback
        router.callback_query.register(cb_test_pay, F.data.startswith(keyboards.CB_TEST_PAY_PREFIX))
    router.pre_checkout_query.register(on_pre_checkout)
    router.message.register(on_successful_payment, F.successful_payment)
    return router

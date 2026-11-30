"""PAYMENT_PROVIDER=test: the same order path as real payments, with a button instead of an invoice."""

from __future__ import annotations

import logging
import uuid

from aiogram.methods import AnswerCallbackQuery, EditMessageReplyMarkup, SendInvoice, SendMessage

from bot import texts
from bot.__main__ import warn_if_test_payments

from .conftest import ADMIN_ID, Harness, make_settings
from .fake_session import INVITE_LINK
from .test_flows import BUYER, CLIENT_SUCCESS, STRANGER, button, button_texts, last_message


def pay_button(h: Harness, chat_id: int):
    msg = [c for c in h.session.of(SendMessage) if c.chat_id == chat_id and c.text.startswith("🧪")][-1]
    return msg, button(msg.reply_markup, "💳 Оплатить (тест)")


async def test_test_checkout_goes_through_the_order_and_gives_access_once(fake_pay):
    h = fake_pay
    await h.send_text(BUYER, "/start")
    await h.send_text(BUYER, "Купить курс")
    assert last_message(h, BUYER).text.endswith("💵 990 Kc")

    await h.press(BUYER, "buy:pay")
    assert not h.session.of(SendInvoice), "no real invoice in test mode"
    msg, btn = pay_button(h, BUYER)
    assert msg.text.startswith("🧪 Тестовый режим: деньги не списываются")
    assert "<b>990 Kc</b>" in msg.text
    assert not (await h.db.get_user(BUYER)).access.is_active(h.clock()), "no access before the tap"

    # The order was made on the server before the button appeared
    order_id = btn.callback_data.removeprefix("test:pay:")
    order = await h.db.get_order(order_id)
    assert (order.provider, order.amount, order.currency, order.status) == ("test", 990, "CZK", "created")

    await h.press(BUYER, btn.callback_data)
    user = await h.db.get_user(BUYER)
    assert h.services.date(user.access_end) == "30.12.2026"
    success = [c for c in h.session.of(SendMessage) if c.chat_id == BUYER][-1]
    assert success.text == CLIENT_SUCCESS.format(end="30.12.2026")
    assert button(success.reply_markup, "Перейти в телеграм-канал").url == INVITE_LINK
    assert any("Новая оплата" in t and "990 Kc (Тест)" in t for t in h.session.texts_to(ADMIN_ID))
    assert h.session.of(EditMessageReplyMarkup), "the test button is taken away after paying"
    assert (await h.db.get_order(order_id)).status == "paid"

    async with h.db.conn.execute("SELECT provider, provider_payment_id, amount FROM payments") as cur:
        rows = [tuple(r) for r in await cur.fetchall()]
    assert len(rows) == 1 and rows[0][0] == "test" and rows[0][2] == 990
    assert rows[0][1].startswith("test-")
    uuid.UUID(rows[0][1].removeprefix("test-"))

    # A second tap on the same button: no second payment, no extra days, no second success message
    await h.press(BUYER, btn.callback_data)
    assert h.services.date((await h.db.get_user(BUYER)).access_end) == "30.12.2026"
    successes = [c for c in h.session.of(SendMessage) if c.chat_id == BUYER and c.text.startswith("🥳")]
    assert len(successes) == 1

    await h.join_request(BUYER)
    assert any(type(c).__name__ == "ApproveChatJoinRequest" for c in h.session.calls)


async def test_double_tap_at_the_same_time_pays_once(fake_pay):
    import asyncio

    h = fake_pay
    await h.send_text(BUYER, "/start")
    await h.press(BUYER, "buy:pay")
    _, btn = pay_button(h, BUYER)
    await asyncio.gather(h.press(BUYER, btn.callback_data), h.press(BUYER, btn.callback_data))
    assert h.services.date((await h.db.get_user(BUYER)).access_end) == "30.12.2026"
    assert len([c for c in h.session.of(SendMessage) if c.chat_id == BUYER and c.text.startswith("🥳")]) == 1


async def test_referral_discount_works_in_test_mode(fake_pay):
    h = fake_pay
    inviter, friend = 700, 701
    await h.send_text(inviter, "/start")
    await h.press(inviter, "buy:pay")
    await h.press(inviter, pay_button(h, inviter)[1].callback_data)
    end_before = (await h.db.get_user(inviter)).access_end

    await h.send_text(friend, "/start ref_700")
    await h.press(friend, "buy:pay")
    msg, btn = pay_button(h, friend)
    assert "<b>891 Kc</b> вместо 990 Kc, скидка 10%" in msg.text
    await h.press(friend, btn.callback_data)
    assert (await h.db.get_user(friend)).access.is_active(h.clock())
    assert ((await h.db.get_user(inviter)).access_end - end_before).days == 7


async def test_someone_elses_test_order_does_nothing(fake_pay):
    h = fake_pay
    await h.send_text(BUYER, "/start")
    await h.press(BUYER, "buy:pay")
    _, btn = pay_button(h, BUYER)
    await h.send_text(STRANGER, "/start")
    await h.press(STRANGER, btn.callback_data)
    assert h.session.of(AnswerCallbackQuery)[-1].text == texts.STALE_BUTTON
    assert not (await h.db.get_user(STRANGER)).access.is_active(h.clock())
    assert not (await h.db.get_user(BUYER)).access.is_active(h.clock())


async def test_no_test_button_in_real_modes(stars, stripe_bot):
    for h in (stars, stripe_bot):
        await h.send_text(BUYER, "/start")
        await h.press(BUYER, "buy:pay")
        assert not any("🧪" in t for t in h.session.texts_to(BUYER))
        # Even a crafted callback for a real order of this very user grants nothing
        order = await h.services.create_order(await h.db.get_user(BUYER))
        await h.press(BUYER, f"test:pay:{order.id}")
        assert h.session.of(AnswerCallbackQuery)[-1].text == texts.STALE_BUTTON
        assert not (await h.db.get_user(BUYER)).access.is_active(h.clock())
        assert await h.services.pay_test_order(order.id, BUYER) is False


def test_test_mode_is_loud_in_the_logs(caplog):
    with caplog.at_level(logging.WARNING):
        assert warn_if_test_payments(make_settings("test")) is True
    assert "PAYMENT_PROVIDER=test" in caplog.text and "FAKE" in caplog.text
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        assert warn_if_test_payments(make_settings("stars")) is False
    assert caplog.text == ""


def test_default_provider_is_not_test(monkeypatch):
    monkeypatch.delenv("PAYMENT_PROVIDER", raising=False)
    from bot.config import Settings

    assert Settings.model_fields["payment_provider"].default == "stripe"

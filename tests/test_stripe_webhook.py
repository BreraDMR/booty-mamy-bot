"""Stripe webhook: real signature verification, idempotency, failed payments."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from types import SimpleNamespace

from aiogram.methods import SendMessage
from aiohttp.test_utils import TestClient, TestServer

from bot.payments.stripe_provider import build_webhook_app

from .conftest import STRIPE_WEBHOOK_SECRET, Harness

PATH = "/stripe/webhook"


def sign(payload: str, secret: str = STRIPE_WEBHOOK_SECRET, timestamp: int | None = None) -> str:
    ts = timestamp or int(time.time())
    digest = hmac.new(secret.encode(), f"{ts}.{payload}".encode(), hashlib.sha256).hexdigest()
    return f"t={ts},v1={digest}"


def session_completed(order_id: str, user_id: int, amount_halere: int, session_id: str,
                      kind: str = "checkout.session.completed", payment_status: str = "paid") -> dict:
    return {
        "id": f"evt_{session_id}_{kind}",
        "object": "event",
        "type": kind,
        "data": {"object": {
            "id": session_id,
            "object": "checkout.session",
            "amount_total": amount_halere,
            "currency": "czk",
            "payment_status": payment_status,
            "client_reference_id": order_id,
            "metadata": {"source": "booty-mamy-bot", "order_id": order_id, "user_id": str(user_id)},
        }},
    }


async def post_event(h: Harness, event: dict, signature: str | None = "auto") -> tuple[int, str]:
    payload = json.dumps(event)
    headers = {"Content-Type": "application/json"}
    if signature == "auto":
        headers["Stripe-Signature"] = sign(payload)
    elif signature is not None:
        headers["Stripe-Signature"] = signature
    async with TestClient(TestServer(build_webhook_app(h.services, PATH))) as client:
        resp = await client.post(PATH, data=payload, headers=headers)
        return resp.status, await resp.text()


async def _order(h: Harness, user_id: int):
    await h.send_text(user_id, "/start")
    await h.press(user_id, "buy:pay")
    return h.stripe.sessions[-1]


async def test_valid_signature_grants_access(stripe_bot):
    h = stripe_bot
    checkout = await _order(h, 900)
    assert checkout["amount_czk"] == 990
    assert checkout["success_url"] == "https://t.me/booty_mamy_test_bot?start=paid"
    assert not (await h.db.get_user(900)).access.is_active(h.clock()), "the link alone gives nothing"

    status, _ = await post_event(h, session_completed(checkout["order_id"], 900, 99000, "cs_test_1"))
    assert status == 200
    user = await h.db.get_user(900)
    assert user.access.is_active(h.clock())
    assert h.services.date(user.access_end) == "30.12.2026"
    assert any(t.startswith("🥳") for t in h.session.texts_to(900))


async def test_bad_signature_is_rejected_and_grants_nothing(stripe_bot):
    h = stripe_bot
    checkout = await _order(h, 901)
    event = session_completed(checkout["order_id"], 901, 99000, "cs_test_2")
    payload = json.dumps(event)

    for sig in [sign(payload, secret="whsec_wrong"), "t=1,v1=deadbeef", None,
                sign(payload, timestamp=int(time.time()) - 3600)]:
        status, _ = await post_event(h, event, signature=sig)
        assert status == 400, sig
    assert not (await h.db.get_user(901)).access.is_active(h.clock())


async def test_redelivered_event_is_applied_once(stripe_bot):
    h = stripe_bot
    checkout = await _order(h, 902)
    event = session_completed(checkout["order_id"], 902, 99000, "cs_test_3")
    assert (await post_event(h, event))[0] == 200
    assert (await post_event(h, event))[0] == 200
    # async_payment_succeeded for the same session must not add days either
    again = session_completed(checkout["order_id"], 902, 99000, "cs_test_3", kind="checkout.session.async_payment_succeeded")
    assert (await post_event(h, again))[0] == 200
    user = await h.db.get_user(902)
    assert h.services.date(user.access_end) == "30.12.2026"
    assert await h.db.count_paid_payments(902) == 1


async def test_unpaid_completed_session_waits_for_async_success(stripe_bot):
    h = stripe_bot
    checkout = await _order(h, 903)
    await post_event(h, session_completed(checkout["order_id"], 903, 99000, "cs_test_4", payment_status="unpaid"))
    assert not (await h.db.get_user(903)).access.is_active(h.clock())
    await post_event(h, session_completed(checkout["order_id"], 903, 99000, "cs_test_4",
                                          kind="checkout.session.async_payment_succeeded"))
    assert (await h.db.get_user(903)).access.is_active(h.clock())


async def test_expired_session_tells_user_payment_failed(stripe_bot):
    h = stripe_bot
    checkout = await _order(h, 904)
    h.session.clear()
    await post_event(h, session_completed(checkout["order_id"], 904, 99000, "cs_test_5",
                                          kind="checkout.session.expired", payment_status="unpaid"))
    msgs = [c for c in h.session.of(SendMessage) if c.chat_id == 904]
    assert len(msgs) == 1 and msgs[0].text.startswith("Оплата не прошла")
    assert not (await h.db.get_user(904)).access.is_active(h.clock())


async def test_wrong_amount_is_not_applied(stripe_bot):
    h = stripe_bot
    checkout = await _order(h, 905)
    await post_event(h, session_completed(checkout["order_id"], 905, 100, "cs_test_6"))
    assert not (await h.db.get_user(905)).access.is_active(h.clock())


async def test_privacy_policy_is_404_until_the_controller_is_set(stripe_bot):
    async with TestClient(TestServer(build_webhook_app(stripe_bot.services, PATH))) as client:
        resp = await client.get("/privacy")
    assert resp.status == 404


async def test_privacy_policy_page_is_filled_from_settings(stripe_bot):
    s = stripe_bot.services.settings
    s.privacy_controller_name = "Jana <Testová>"
    s.privacy_controller_id = "12345678"
    s.privacy_controller_address = "Testovací 1, Praha"
    s.privacy_controller_email = "jana@example.com"
    async with TestClient(TestServer(build_webhook_app(stripe_bot.services, PATH))) as client:
        resp = await client.get("/privacy")
        page = await resp.text()
    assert resp.status == 200 and resp.content_type == "text/html"
    assert "Jana &lt;Testová&gt;" in page and "IČO 12345678" in page and "mailto:jana@example.com" in page
    assert "https://t.me/support_test" in page
    assert "{controller_" not in page and "{support}" not in page


async def test_sessions_of_other_shops_on_the_same_account_are_ignored(stripe_bot):
    # The owner's Stripe also has GetCourse: its sessions come here, even with a user_id in metadata
    h = stripe_bot
    for kind in ("checkout.session.completed", "checkout.session.expired"):
        event = session_completed("gc-123", 501, 99000, f"cs_getcourse_{kind}", kind=kind)
        event["data"]["object"]["metadata"] = {"user_id": "501", "order_id": "gc-123"}
        h.session.clear()
        status, _ = await post_event(h, event)
        assert status == 200
        assert not h.session.of(SendMessage), "no messages to anyone, admins included"
    assert not (await h.db.get_user(501) or SimpleNamespace(access_end=None)).access_end

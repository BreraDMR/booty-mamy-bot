"""Stripe Checkout in CZK + the webhook that confirms payments."""

from __future__ import annotations

import asyncio
import html
import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING

import stripe
from aiohttp import web

if TYPE_CHECKING:
    from ..services import Services

log = logging.getLogger(__name__)

SERVICES_KEY = web.AppKey("services", object)


# Marks the Checkout Sessions this bot created, so sessions of other shops on the same account are skipped
SOURCE = "booty-mamy-bot"


class StripeGateway:
    def __init__(self, secret_key: str, webhook_secret: str):
        self.secret_key = secret_key
        self.webhook_secret = webhook_secret

    async def create_checkout(
        self, *, order_id: str, user_id: int, amount_czk: int, product_name: str, success_url: str, cancel_url: str
    ) -> str:
        """Create a one-off Checkout Session and return its payment page URL."""
        meta = {"source": SOURCE, "order_id": order_id, "user_id": str(user_id)}
        session = await asyncio.to_thread(
            stripe.checkout.Session.create,
            api_key=self.secret_key,
            mode="payment",
            line_items=[
                {
                    "price_data": {
                        "currency": "czk",
                        "unit_amount": amount_czk * 100,  # Stripe wants halere
                        "product_data": {"name": product_name},
                    },
                    "quantity": 1,
                }
            ],
            client_reference_id=order_id,
            metadata=meta,
            payment_intent_data={"metadata": meta},
            success_url=success_url,
            cancel_url=cancel_url,
            locale="auto",
            idempotency_key=f"checkout-{order_id}",
        )
        return session.url

    def verify(self, payload: bytes, signature: str | None) -> dict:
        """Check the Stripe-Signature header and return the event as a plain dict.

        Raises stripe.SignatureVerificationError (or ValueError) on a bad signature/body.
        """
        if not signature:
            raise stripe.SignatureVerificationError("missing Stripe-Signature header", signature)
        text = payload.decode("utf-8")
        stripe.WebhookSignature.verify_header(text, signature, self.webhook_secret, tolerance=300)
        return json.loads(text)


async def handle_event(services: "Services", event: dict) -> str:
    """React to one verified Stripe event. Returns what we did, handy for logs and tests."""
    kind = event.get("type")
    session = (event.get("data") or {}).get("object") or {}
    meta = session.get("metadata") or {}
    if meta.get("source") != SOURCE:
        # The owner's Stripe account also sells through other shops (GetCourse etc.) and their
        # sessions come to this webhook too. Not ours -> not a word to anyone.
        return "not_ours"
    order_id = meta.get("order_id") or session.get("client_reference_id")
    try:
        user_id = int(meta.get("user_id", ""))
    except ValueError:
        log.warning("stripe event %s without user_id, ignored", event.get("id"))
        return "ignored"

    if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        if session.get("payment_status") != "paid":
            return "waiting"  # bank transfer etc. - async_payment_succeeded comes later
        result = await services.apply_payment(
            provider="stripe",
            payment_id=session["id"],  # one session = one payment, so this is our idempotency key
            order_id=order_id,
            user_id=user_id,
            amount=int(session.get("amount_total") or 0) // 100,
            currency=str(session.get("currency") or "").upper(),
        )
        return "applied" if result else "duplicate_or_rejected"

    if kind in ("checkout.session.expired", "checkout.session.async_payment_failed"):
        await services.payment_failed(order_id, user_id)
        return "failed"
    return "ignored"


async def webhook_view(request: web.Request) -> web.Response:
    services: Services = request.app[SERVICES_KEY]
    gateway = services.stripe
    payload = await request.read()
    try:
        event = gateway.verify(payload, request.headers.get("Stripe-Signature"))
    except (stripe.SignatureVerificationError, ValueError, UnicodeDecodeError):
        log.warning("stripe webhook with a bad signature rejected")
        return web.Response(status=400, text="bad signature")
    outcome = await handle_event(services, event)
    log.info("stripe event %s %s -> %s", event.get("type"), event.get("id"), outcome)
    return web.Response(text="ok")


async def health_view(_: web.Request) -> web.Response:
    return web.Response(text="ok")


PRIVACY_PAGE = Path(__file__).resolve().parent.parent / "assets" / "privacy.html"


async def privacy_view(request: web.Request) -> web.Response:
    # The privacy policy lives on the same HTTPS domain as the webhook, so there's nothing else to host.
    # The owner's details come from .env (they never go to git). Without them there's no page at all,
    # better a 404 than a policy with blanks in it.
    s = request.app[SERVICES_KEY].settings
    values = {
        "controller_name": s.privacy_controller_name,
        "controller_id": s.privacy_controller_id,
        "controller_address": s.privacy_controller_address,
        "controller_email": s.privacy_controller_email,
    }
    if not all(values.values()):
        raise web.HTTPNotFound(text="privacy policy is not configured")
    values["support"] = s.support_username
    page = PRIVACY_PAGE.read_text(encoding="utf-8")
    for key, value in values.items():
        # Plain replace, not .format(): the page has CSS braces
        page = page.replace("{" + key + "}", html.escape(value))
    return web.Response(text=page, content_type="text/html", charset="utf-8")


def build_webhook_app(services: "Services", path: str) -> web.Application:
    app = web.Application()
    app[SERVICES_KEY] = services
    app.router.add_post(path, webhook_view)
    app.router.add_get("/health", health_view)
    app.router.add_get("/privacy", privacy_view)
    return app

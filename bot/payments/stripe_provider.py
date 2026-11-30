"""Stripe Checkout in CZK + the webhook that confirms payments."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import TYPE_CHECKING

import stripe
from aiohttp import web

if TYPE_CHECKING:
    from ..services import Services

log = logging.getLogger(__name__)

SERVICES_KEY = web.AppKey("services", object)


class StripeGateway:
    def __init__(self, secret_key: str, webhook_secret: str):
        self.secret_key = secret_key
        self.webhook_secret = webhook_secret

    async def create_checkout(
        self, *, order_id: str, user_id: int, amount_czk: int, product_name: str, success_url: str, cancel_url: str
    ) -> str:
        """Create a one-off Checkout Session and return its payment page URL."""
        meta = {"order_id": order_id, "user_id": str(user_id)}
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


def build_webhook_app(services: "Services", path: str) -> web.Application:
    app = web.Application()
    app[SERVICES_KEY] = services
    app.router.add_post(path, webhook_view)
    app.router.add_get("/health", health_view)
    return app

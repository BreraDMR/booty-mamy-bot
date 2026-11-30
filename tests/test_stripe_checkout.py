"""The real stripe SDK call for Checkout, with Stripe's HTTP layer swapped for a recorder (no network)."""

from __future__ import annotations

import json
from urllib.parse import parse_qs

import pytest
import stripe

from bot.payments.stripe_provider import StripeGateway


class RecordingHTTPClient(stripe.HTTPClient):
    name = "recording"

    def __init__(self):
        super().__init__()
        self.requests: list[dict] = []

    def request(self, method, url, headers, post_data=None, *, _usage=None):
        self.requests.append({"method": method, "url": url, "headers": dict(headers or {}), "body": post_data})
        body = {"id": "cs_test_rec", "object": "checkout.session", "url": "https://checkout.stripe.com/c/pay/cs_test_rec"}
        return json.dumps(body), 200, {}

    async def request_async(self, method, url, headers, post_data=None, *, _usage=None):  # pragma: no cover
        raise NotImplementedError

    def close(self):
        pass

    async def close_async(self):  # pragma: no cover
        pass


@pytest.fixture
def recorder(monkeypatch):
    client = RecordingHTTPClient()
    monkeypatch.setattr(stripe, "default_http_client", client)
    return client


async def test_checkout_session_request_is_czk_with_idempotency_key(recorder):
    gateway = StripeGateway("sk_test_dummy", "whsec_x")
    url = await gateway.create_checkout(
        order_id="abc123", user_id=501, amount_czk=891, product_name="Курс Booty Mamy",
        success_url="https://t.me/bot?start=paid", cancel_url="https://t.me/bot?start=paycancel",
    )
    assert url == "https://checkout.stripe.com/c/pay/cs_test_rec"
    req = recorder.requests[0]
    assert req["method"] == "post" and req["url"].endswith("/v1/checkout/sessions")
    assert req["headers"]["Idempotency-Key"] == "checkout-abc123"
    assert req["headers"]["Authorization"] == "Bearer sk_test_dummy"
    form = parse_qs(req["body"])
    assert form["mode"] == ["payment"]
    assert form["line_items[0][price_data][currency]"] == ["czk"]
    assert form["line_items[0][price_data][unit_amount]"] == ["89100"]
    assert form["metadata[order_id]"] == ["abc123"] and form["metadata[user_id]"] == ["501"]
    assert form["metadata[source]"] == ["booty-mamy-bot"]
    assert form["client_reference_id"] == ["abc123"]

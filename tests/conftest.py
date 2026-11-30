from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone

import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.types import (
    CallbackQuery,
    Chat,
    ChatJoinRequest,
    Message,
    PhotoSize,
    PreCheckoutQuery,
    SuccessfulPayment,
    Update,
    User,
)

from bot.app import build_dispatcher
from bot.config import Settings
from bot.db import Database
from bot.payments.stripe_provider import StripeGateway
from bot.services import Services

from .fake_session import FakeSession

ADMIN_ID = 1
CHANNEL_ID = -1001234567890
STRIPE_WEBHOOK_SECRET = "whsec_test_secret"
UTC = timezone.utc


class Clock:
    """Time we can move by hand."""

    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def shift(self, **kwargs) -> None:
        self.now = self.now + timedelta(**kwargs)


class FakeStripeGateway(StripeGateway):
    """Real signature check, fake session creation (no network)."""

    def __init__(self):
        super().__init__("sk_test_dummy", STRIPE_WEBHOOK_SECRET)
        self.sessions: list[dict] = []

    async def create_checkout(self, **kwargs) -> str:
        self.sessions.append(kwargs)
        return f"https://checkout.stripe.test/c/pay_{kwargs['order_id']}"


def make_settings(provider: str = "stars", **overrides) -> Settings:
    base = dict(
        bot_token="123456:TEST-token-not-real",
        channel_id=CHANNEL_ID,
        admin_ids=[ADMIN_ID],
        payment_provider=provider,
        stars_price=500,
        renewal_stars_price=280,
        support_username="support_test",
        instagram_username="insta_test",
        database_path=":memory:",
    )
    if provider == "stripe":
        base.update(stripe_secret_key="sk_test_dummy", stripe_webhook_secret=STRIPE_WEBHOOK_SECRET)
    base.update(overrides)
    return Settings(_env_file=None, **base)


class Harness:
    """Bot + dispatcher + fake Telegram, with helpers that build incoming updates."""

    def __init__(self, settings: Settings, clock: Clock):
        self.settings = settings
        self.clock = clock
        self.session = FakeSession()
        self.bot = Bot(settings.bot_token.get_secret_value(), session=self.session,
                       default=DefaultBotProperties(parse_mode="HTML"))
        self.db = Database(":memory:")
        self.stripe = FakeStripeGateway() if settings.payment_provider == "stripe" else None
        self.services = Services(settings, self.db, self.bot, clock=clock, stripe_gateway=self.stripe)
        self.dp = build_dispatcher(self.services)
        self._update_ids = itertools.count(1)
        self._message_ids = itertools.count(1)
        self._profiles: dict[int, dict] = {}  # last name/username each test user "had"

    async def start(self):
        await self.db.connect()

    async def stop(self):
        await self.db.close()

    # --- update builders ---------------------------------------------------------------------

    def user(self, user_id: int, **kwargs) -> User:
        # Telegram sends the current name/username with every update, so keep them between calls
        profile = self._profiles.setdefault(user_id, {"first_name": "Анна", "username": None})
        profile.update(kwargs)
        return User(id=user_id, is_bot=False, **profile)

    def _date(self) -> datetime:
        return self.clock()

    async def feed(self, **update_fields) -> None:
        update = Update(update_id=next(self._update_ids), **update_fields)
        await self.dp.feed_update(self.bot, update)

    async def send_text(self, user_id: int, text: str, **user_kwargs) -> None:
        msg = Message(
            message_id=next(self._message_ids), date=self._date(),
            chat=Chat(id=user_id, type="private"), from_user=self.user(user_id, **user_kwargs), text=text,
        )
        await self.feed(message=msg)

    async def press(self, user_id: int, data: str, message_text: str = "screen", photo: bool = False) -> None:
        """Tap an inline button. photo=True: the button sits under a picture (caption instead of text)."""
        msg = Message(
            message_id=next(self._message_ids), date=self._date(),
            chat=Chat(id=user_id, type="private"),
            text=None if photo else message_text,
            caption=message_text if photo else None,
            photo=[PhotoSize(file_id="old-photo", file_unique_id="old", width=1080, height=1080)] if photo else None,
        )
        query = CallbackQuery(id=f"cq{next(self._update_ids)}", from_user=self.user(user_id),
                              chat_instance="ci", data=data, message=msg)
        await self.feed(callback_query=query)

    async def pre_checkout(self, user_id: int, payload: str, total: int, currency: str = "XTR") -> None:
        query = PreCheckoutQuery(id=f"pcq{next(self._update_ids)}", from_user=self.user(user_id),
                                 currency=currency, total_amount=total, invoice_payload=payload)
        await self.feed(pre_checkout_query=query)

    async def stars_paid(self, user_id: int, payload: str, total: int, charge_id: str) -> None:
        msg = Message(
            message_id=next(self._message_ids), date=self._date(),
            chat=Chat(id=user_id, type="private"), from_user=self.user(user_id),
            successful_payment=SuccessfulPayment(
                currency="XTR", total_amount=total, invoice_payload=payload,
                telegram_payment_charge_id=charge_id, provider_payment_charge_id="",
            ),
        )
        await self.feed(message=msg)

    async def join_request(self, user_id: int, chat_id: int = CHANNEL_ID) -> None:
        req = ChatJoinRequest(
            chat=Chat(id=chat_id, type="channel", title="Booty Mamy"), from_user=self.user(user_id),
            user_chat_id=user_id, date=self._date(),
        )
        await self.feed(chat_join_request=req)


@pytest.fixture
def clock() -> Clock:
    # 23.11.2026 10:00 Prague, like the mock-up: 23.11 -> 30.12
    return Clock(datetime(2026, 11, 23, 9, 0, tzinfo=UTC))


@pytest.fixture
async def stars(clock):
    h = Harness(make_settings("stars"), clock)
    await h.start()
    yield h
    await h.stop()


@pytest.fixture
async def stripe_bot(clock):
    h = Harness(make_settings("stripe"), clock)
    await h.start()
    yield h
    await h.stop()


@pytest.fixture
async def fake_pay(clock):
    h = Harness(make_settings("test"), clock)
    await h.start()
    yield h
    await h.stop()

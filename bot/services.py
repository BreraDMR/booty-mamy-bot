"""The bot's actual work: payments -> access, channel membership, reminders, admin actions.

Handlers, the Stripe webhook and the scheduler all call into this, so every path that
grants or removes access goes through the same code.
"""

from __future__ import annotations

import asyncio
import html
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Callable
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramRetryAfter,
)
from aiogram.types import FSInputFile, InlineKeyboardMarkup, InputFile, LabeledPrice, Message

from . import branding, keyboards, texts
from .config import Settings
from .db import Database, Order, User, to_db
from .domain import (
    Access,
    Offer,
    choose_offer,
    days_left,
    extend_access,
    format_date,
    plural,
    referral_link,
    reminder_due,
    should_reward_referrer,
    utcnow,
)

if TYPE_CHECKING:
    from .payments.stripe_provider import StripeGateway

log = logging.getLogger(__name__)

INVITE_LINK_KEY = "channel_invite_link:{channel_id}"
CURRENCY = {"stars": "XTR", "stripe": "CZK", "test": "CZK"}
PROVIDER_NAMES = {"stars": "Stars", "stripe": "Stripe", "test": "Тест"}
# Test payment ids are derived from the order id, so a double tap can't pay one order twice
TEST_PAYMENT_NAMESPACE = uuid.UUID("6f1d3c52-8a51-4d1e-9c55-5b0a7f3e2d11")


@dataclass
class PaymentResult:
    user_id: int
    access: Access
    referrer_rewarded: int | None


class Services:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        bot: Bot,
        clock: Callable[[], datetime] = utcnow,
        stripe_gateway: "StripeGateway | None" = None,
    ):
        self.settings = settings
        self.db = db
        self.bot = bot
        self.clock = clock
        self.stripe = stripe_gateway
        self.tz = ZoneInfo(settings.timezone)
        self._bot_username: str | None = None
        self._channel_link: str | None = None
        self._photo_ids: dict[str, str] = {}  # asset name -> Telegram file_id, so each file is uploaded once

    # --- small helpers ------------------------------------------------------------------------

    def date(self, moment: datetime | None) -> str:
        return format_date(moment, self.tz) if moment else "—"

    def days(self, n: int) -> str:
        return plural(n, texts.DAY_FORMS)

    def money(self, amount: int, currency: str) -> str:
        if currency == "XTR":
            return texts.PRICE_STARS.format(amount=amount)
        return texts.PRICE_CZK.format(amount=amount)

    def t(self, template: str, **kwargs) -> str:
        """Format a text with the contacts filled in."""
        return template.format(
            support=self.settings.support_username, instagram=self.settings.instagram_username, **kwargs
        )

    # --- pictures -----------------------------------------------------------------------------

    def photo_input(self, photo: str) -> InputFile | str:
        """A brand asset (by file name), uploaded the first time and sent by file_id after that."""
        return self._photo_ids.get(photo) or FSInputFile(branding.ASSETS / photo)

    def remember_photo(self, photo: str, message: Message | bool | None) -> None:
        if isinstance(message, Message) and message.photo:
            self._photo_ids[photo] = message.photo[-1].file_id

    async def bot_username(self) -> str:
        if self._bot_username is None:
            me = await self.bot.me()
            self._bot_username = me.username or ""
        return self._bot_username

    async def channel_link(self) -> str:
        """Invite link that only creates join requests, so the bot decides who gets in (TZ p.16).

        Made once and kept in the database: an old link in someone's chat keeps working,
        and forwarding it is useless because every request is checked.
        """
        if self._channel_link:
            return self._channel_link
        key = INVITE_LINK_KEY.format(channel_id=self.settings.channel_id)
        link = await self.db.get_setting(key)
        if not link:
            invite = await self.bot.create_chat_invite_link(
                chat_id=self.settings.channel_id, name="Booty Mamy bot", creates_join_request=True
            )
            link = invite.invite_link
            await self.db.set_setting(key, link)
        self._channel_link = link
        return link

    async def safe_send(self, chat_id: int, text: str, reply_markup: InlineKeyboardMarkup | None = None) -> bool:
        """Send a message we can live without (notifications). A blocked bot is not a crash."""
        try:
            await self.bot.send_message(chat_id, text, reply_markup=reply_markup)
            return True
        except TelegramForbiddenError:
            log.info("user %s blocked the bot, message skipped", chat_id)
        except TelegramBadRequest as exc:
            log.warning("could not message %s: %s", chat_id, exc.message)
        return False

    async def notify_admins(self, text: str) -> None:
        for admin_id in self.settings.admin_ids:
            await self.safe_send(admin_id, text)

    def who(self, user: User | None, user_id: int) -> str:
        if user is None:
            return f"<code>{user_id}</code>"
        name = html.escape(user.first_name or "без имени")
        username = f" @{html.escape(user.username)}" if user.username else ""
        return f"{name}{username} (<code>{user_id}</code>)"

    # --- users --------------------------------------------------------------------------------

    async def register_user(
        self, user_id: int, first_name: str | None, username: str | None, referrer_id: int | None = None
    ) -> tuple[User, bool]:
        # Only a real user of the bot can invite. A made-up id in the link is ignored.
        if referrer_id is not None and await self.db.get_user(referrer_id) is None:
            referrer_id = None
        return await self.db.upsert_user(user_id, first_name, username, self.clock(), referrer_id)

    # --- buying -------------------------------------------------------------------------------

    async def offer_for(self, user: User) -> Offer:
        """Price (in the provider's unit) and days for this person right now."""
        s = self.settings
        return choose_offer(
            base_price=s.base_price,
            first_days=s.access_days,
            renewal_price=s.renewal_price,
            renewal_days=s.renewal_days,
            discount_percent=s.referral_discount_percent,
            referrer_id=user.referrer_id,
            paid_payments=await self.db.count_paid_payments(user.id),
        )

    async def create_order(self, user: User) -> Order:
        # Amount, days and product are decided here on the server, never taken from a button
        offer = await self.offer_for(user)
        provider = self.settings.payment_provider
        return await self.db.create_order(
            order_id=secrets.token_hex(8),
            user_id=user.id,
            provider=provider,
            amount=offer.amount,
            currency=CURRENCY[provider],
            discounted=offer.discounted,
            now=self.clock(),
            days=offer.days,
        )

    def order_days(self, order: Order | None) -> int:
        # Orders from before renewals existed have no days stored - they were all first purchases
        return order.days if order is not None and order.days else self.settings.access_days

    async def send_stars_invoice(self, chat_id: int, order: Order) -> None:
        days = self.days(self.order_days(order))
        description = (
            texts.INVOICE_DESCRIPTION_DISCOUNT.format(days=days, percent=self.settings.referral_discount_percent)
            if order.discounted
            else texts.INVOICE_DESCRIPTION.format(days=days)
        )
        await self.bot.send_invoice(
            chat_id=chat_id,
            title=texts.INVOICE_TITLE,
            description=description,
            payload=f"ord:{order.id}",
            currency="XTR",
            prices=[LabeledPrice(label=texts.INVOICE_LABEL.format(days=days), amount=order.amount)],
        )

    async def send_stripe_checkout(self, chat_id: int, order: Order) -> None:
        assert self.stripe is not None, "Stripe gateway is not configured"
        username = await self.bot_username()
        url = await self.stripe.create_checkout(
            order_id=order.id,
            user_id=order.user_id,
            amount_czk=order.amount,
            product_name=texts.STRIPE_PRODUCT_NAME.format(days=self.days(self.order_days(order))),
            success_url=f"https://t.me/{username}?start=paid",
            cancel_url=f"https://t.me/{username}?start=paycancel",
        )
        price = self.money(order.amount, order.currency)
        if order.discounted:
            text = texts.STRIPE_CHECKOUT_DISCOUNT.format(
                price=price,
                old_price=self.money(self.settings.price_czk, "CZK"),
                percent=self.settings.referral_discount_percent,
            )
        else:
            text = texts.STRIPE_CHECKOUT.format(price=price, days=self.days(self.order_days(order)))
        await self.bot.send_message(chat_id, text, reply_markup=keyboards.pay_link(url, price))

    async def send_test_checkout(self, chat_id: int, order: Order) -> None:
        """PAYMENT_PROVIDER=test: same order as a real one, but a button instead of an invoice."""
        discount = ""
        if order.discounted:
            discount = texts.TEST_CHECKOUT_DISCOUNT.format(
                old_price=self.money(self.settings.base_price, order.currency),
                percent=self.settings.referral_discount_percent,
            )
        text = texts.TEST_CHECKOUT.format(
            price=self.money(order.amount, order.currency), discount=discount, days=self.days(self.order_days(order))
        )
        await self.bot.send_message(chat_id, text, reply_markup=keyboards.test_pay(order.id))

    async def start_checkout(self, user: User) -> None:
        order = await self.create_order(user)
        if order.provider == "stars":
            await self.send_stars_invoice(user.id, order)
        elif order.provider == "test":
            await self.send_test_checkout(user.id, order)
        else:
            await self.send_stripe_checkout(user.id, order)

    async def pay_test_order(self, order_id: str, user_id: int) -> bool:
        """The "Оплатить (тест)" button. Goes through apply_payment like a real confirmation.

        Returns False for anything that isn't this user's own test order, so the caller
        can show the stale-button toast. Never does anything outside PAYMENT_PROVIDER=test.
        """
        if self.settings.payment_provider != "test":
            return False
        order = await self.db.get_order(order_id)
        if order is None or order.provider != "test" or order.user_id != user_id:
            return False
        if order.status == "paid":
            return True  # second tap on the same button, access is already there
        payment_id = f"test-{uuid.uuid5(TEST_PAYMENT_NAMESPACE, order.id)}"
        await self.apply_payment("test", payment_id, order.id, user_id, order.amount, order.currency)
        return True

    async def check_pre_checkout(self, user_id: int, payload: str, currency: str, total: int) -> bool:
        """Stars: Telegram asks "can I charge?" - only for our own unpaid order with the right price."""
        if not payload.startswith("ord:"):
            return False
        order = await self.db.get_order(payload[4:])
        return (
            order is not None
            and order.user_id == user_id
            and order.status == "created"
            and order.currency == currency
            and order.amount == total
        )

    async def payment_failed(self, order_id: str | None, user_id: int) -> None:
        """Stripe session expired or failed (TZ p.24). Stay quiet if the order got paid some other way."""
        order = await self.db.get_order(order_id) if order_id else None
        if order is not None and order.status == "paid":
            return
        await self.safe_send(user_id, self.t(texts.PAYMENT_FAILED), keyboards.retry_payment())

    async def apply_payment(
        self, provider: str, payment_id: str, order_id: str | None, user_id: int, amount: int, currency: str
    ) -> PaymentResult | None:
        """The one place where a confirmed payment turns into access (TZ p.23).

        Safe to call twice with the same payment id: the second call does nothing.
        """
        now = self.clock()
        order = await self.db.get_order(order_id) if order_id else None
        is_new = await self.db.record_payment(
            provider, payment_id, order_id, user_id, amount, currency, bool(order and order.discounted), now
        )
        if not is_new:
            log.info("payment %s %s already processed, skipping", provider, payment_id)
            return None

        problem = None
        if order is None:
            problem = "заказ не найден"
        elif order.user_id != user_id:
            problem = "заказ другого пользователя"
        elif order.amount != amount or order.currency != currency:
            problem = f"сумма {amount} {currency}, ждали {order.amount} {order.currency}"
        elif order.status == "paid":
            problem = "заказ уже оплачен"
        if problem:
            log.warning("payment %s %s rejected: %s", provider, payment_id, problem)
            await self.notify_admins(
                texts.ADMIN_PAYMENT_MISMATCH.format(provider=provider, payment_id=html.escape(payment_id), reason=problem)
            )
            return None

        paid_before = await self.db.count_paid_payments(user_id)
        user = await self.db.ensure_user(user_id, now)
        days = self.order_days(order)
        access = extend_access(user.access, now, days)
        await self.db.set_access(user_id, access)
        await self.db.mark_payment_applied(payment_id)
        await self.db.mark_order_paid(order.id, now)

        rewarded = await self._reward_referrer(user, paid_before, now)

        link = await self.channel_link()
        await self.safe_send(
            user_id,
            texts.PAYMENT_SUCCESS.format(period=self.days(days), end=self.date(access.end)),
            keyboards.go_to_channel(link),
        )
        await self.notify_admins(
            texts.ADMIN_NEW_PAYMENT.format(
                who=self.who(user, user_id),
                amount=self.money(amount, currency),
                provider=PROVIDER_NAMES.get(provider, provider),
                discount=texts.ADMIN_NEW_PAYMENT_DISCOUNT if order.discounted else "",
                end=self.date(access.end),
            )
        )
        return PaymentResult(user_id=user_id, access=access, referrer_rewarded=rewarded)

    async def _reward_referrer(self, user: User, paid_before: int, now: datetime) -> int | None:
        if not should_reward_referrer(user.id, user.referrer_id, user.referral_bonus_granted, paid_before):
            return None
        if not await self.db.mark_referral_bonus(user.id):
            return None
        referrer = await self.db.get_user(user.referrer_id)
        if referrer is None:
            return None
        bonus = self.settings.referral_bonus_days
        access = extend_access(referrer.access, now, bonus)
        await self.db.set_access(referrer.id, access)
        await self.safe_send(
            referrer.id, texts.REFERRAL_BONUS_GRANTED.format(bonus_days=self.days(bonus), end=self.date(access.end))
        )
        return referrer.id

    async def referral_text(self, user_id: int) -> tuple[str, InlineKeyboardMarkup]:
        link = referral_link(await self.bot_username(), user_id)
        percent = self.settings.referral_discount_percent
        bonus = self.days(self.settings.referral_bonus_days)
        share = texts.REFERRAL_SHARE_TEXT.format(percent=percent)
        text = texts.REFERRAL.format(percent=percent, bonus_days=bonus, link=html.escape(link), share_text=share)
        return text, keyboards.referral(link, share)

    # --- channel ------------------------------------------------------------------------------

    async def has_access(self, user_id: int) -> bool:
        user = await self.db.get_user(user_id)
        return user is not None and user.access.is_active(self.clock())

    async def kick_from_channel(self, user_id: int) -> None:
        """Ban + unban = removed now, but can come back after paying again (TZ p.19)."""
        await self.bot.ban_chat_member(self.settings.channel_id, user_id)
        await self.bot.unban_chat_member(self.settings.channel_id, user_id, only_if_banned=True)

    # --- admin actions ------------------------------------------------------------------------

    async def grant_days(self, user_id: int, days: int) -> Access:
        now = self.clock()
        user = await self.db.ensure_user(user_id, now)
        access = extend_access(user.access, now, days)
        await self.db.set_access(user_id, access)
        return access

    async def set_end(self, user_id: int, end: datetime) -> Access:
        now = self.clock()
        user = await self.db.ensure_user(user_id, now)
        access = Access(start=user.access_start or (now if end > now else None), end=end)
        await self.db.set_access(user_id, access)
        return access

    async def revoke(self, user_id: int) -> None:
        now = self.clock()
        user = await self.db.ensure_user(user_id, now)
        access = Access(start=user.access_start, end=now)
        await self.db.set_access(user_id, access)
        # Remember this end date as handled, so the scheduler doesn't send the "expired" text on top
        await self.db.mark_expired(user_id, to_db(now))
        try:
            await self.kick_from_channel(user_id)
        except TelegramAPIError as exc:
            log.warning("revoke: could not remove %s from the channel: %s", user_id, exc)
        await self.safe_send(user_id, self.t(texts.ACCESS_REVOKED))

    async def broadcast(self, admin_chat_id: int, message_id: int, audience: str) -> tuple[int, int]:
        """Copy the admin's message to everyone in the audience. ~20 msg/s, below Telegram's limit."""
        sent = failed = 0
        for chat_id in await self.db.audience(audience, self.clock()):
            for attempt in range(2):
                try:
                    await self.bot.copy_message(chat_id=chat_id, from_chat_id=admin_chat_id, message_id=message_id)
                    sent += 1
                    break
                except TelegramRetryAfter as exc:
                    if attempt == 0:
                        await asyncio.sleep(exc.retry_after)
                        continue
                    failed += 1
                except TelegramAPIError:
                    failed += 1
                    break
            await asyncio.sleep(0.05)
        return sent, failed

    # --- scheduler ----------------------------------------------------------------------------

    async def run_tick(self) -> dict[str, int]:
        """One pass: reminders and removing people whose access is over. Safe to run often."""
        now = self.clock()
        stats = {"reminded": 0, "expired": 0}
        horizon = now + timedelta(days=self.settings.remind_days_before + 1)
        for user in await self.db.users_with_access_until(horizon):
            end = user.access_end
            assert end is not None
            end_key = to_db(end)
            if end <= now:
                if user.expired_for != end_key and await self._expire(user, end_key):
                    stats["expired"] += 1
                continue
            kind = reminder_due(
                end, now, self.tz, self.settings.remind_days_before, user.reminded_before_for, user.reminded_today_for
            )
            if kind is None:
                continue
            offer = await self.offer_for(user)
            terms = dict(end=self.date(end), days=self.days(offer.days), price=self.money(offer.amount, self.settings.currency))
            if kind == "today":
                text = texts.REMIND_TODAY.format(**terms)
            else:
                text = texts.REMIND_BEFORE.format(days_left=self.days(days_left(end, now, self.tz)), **terms)
            await self.safe_send(user.id, text, keyboards.extend())
            await self.db.mark_reminder(user.id, kind, end_key)
            stats["reminded"] += 1
        return stats

    async def _expire(self, user: User, end_key: str) -> bool:
        try:
            await self.kick_from_channel(user.id)
        except TelegramRetryAfter:
            return False  # try again on the next pass
        except TelegramForbiddenError as exc:
            # The bot lost its admin rights - the owner needs to know, people won't get removed
            log.error("cannot remove %s from the channel: %s", user.id, exc)
            await self.notify_admins(texts.ADMIN_ERROR.format(error=html.escape(f"нет прав убрать {user.id} из канала")))
            return False
        except TelegramBadRequest as exc:
            log.warning("kick %s: %s", user.id, exc.message)  # e.g. never joined - nothing to remove
        await self.db.mark_expired(user.id, end_key)
        offer = await self.offer_for(user)
        await self.safe_send(
            user.id,
            texts.ACCESS_EXPIRED.format(
                end=self.date(user.access_end),
                days=self.days(offer.days),
                price=self.money(offer.amount, self.settings.currency),
            ),
            keyboards.extend(texts.BTN_EXTEND_ACCESS),
        )
        return True

    async def daily_backup(self) -> str | None:
        """Copy the database once a day (TZ p.38), keep the last BACKUP_KEEP files."""
        if self.settings.database_path == ":memory:":
            return None
        today = self.clock().astimezone(self.tz).date().isoformat()
        if await self.db.get_setting("last_backup") == today:
            return None
        from pathlib import Path

        folder = Path(self.settings.backup_dir)
        target = folder / f"bot-{today}.sqlite3"
        await self.db.backup_to(str(target))
        await self.db.set_setting("last_backup", today)
        old = sorted(folder.glob("bot-*.sqlite3"))[: -self.settings.backup_keep]
        for path in old:
            path.unlink(missing_ok=True)
        return str(target)

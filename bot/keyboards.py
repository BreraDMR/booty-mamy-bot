"""All keyboards in one place. Labels come from texts.py."""

from __future__ import annotations

from urllib.parse import quote

from aiogram.types import (
    InlineKeyboardButton as Btn,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from . import texts

# callback_data values. They live in old messages too, so don't rename them casually.
CB_HOME = "menu:home"
CB_PROFILE = "profile:open"
CB_BUY_OPEN = "buy:open"
CB_BUY_PAY = "buy:pay"  # "Перейти к оплате": checks if access is already active first
CB_BUY_CONFIRM = "buy:confirm"  # straight to the checkout (Продлить, Повторить оплату)
CB_REFERRAL = "ref:show"
CB_TEST_PAY_PREFIX = "test:pay:"  # + order id, PAYMENT_PROVIDER=test only


def _inline(*rows: list[Btn]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[row for row in rows if row])


def support_url(username: str) -> str:
    return f"https://t.me/{username}"


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=texts.BTN_BUY)],
            [KeyboardButton(text=texts.BTN_PROFILE), KeyboardButton(text=texts.BTN_INFO)],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder=texts.MENU_PLACEHOLDER,
    )


def buy() -> InlineKeyboardMarkup:
    return _inline(
        [Btn(text=texts.BTN_GO_TO_PAYMENT, callback_data=CB_BUY_PAY, style="success")],
        [Btn(text=texts.BTN_BACK, callback_data=CB_HOME)],
    )


def already_active() -> InlineKeyboardMarkup:
    return _inline(
        [Btn(text=texts.BTN_EXTEND, callback_data=CB_BUY_CONFIRM, style="success")],
        [Btn(text=texts.BTN_BACK, callback_data=CB_BUY_OPEN)],
    )


def pay_link(url: str, price: str) -> InlineKeyboardMarkup:
    return _inline([Btn(text=texts.BTN_PAY_LINK.format(price=price), url=url, style="success")])


def test_pay(order_id: str) -> InlineKeyboardMarkup:
    # Only ever built when PAYMENT_PROVIDER=test
    return _inline([Btn(text=texts.BTN_TEST_PAY, callback_data=f"{CB_TEST_PAY_PREFIX}{order_id}", style="success")])


def retry_payment() -> InlineKeyboardMarkup:
    return _inline([Btn(text=texts.BTN_RETRY_PAYMENT, callback_data=CB_BUY_CONFIRM, style="primary")])


def extend(label: str = texts.BTN_EXTEND) -> InlineKeyboardMarkup:
    return _inline([Btn(text=label, callback_data=CB_BUY_CONFIRM, style="primary")])


def go_to_channel(channel_link: str) -> InlineKeyboardMarkup:
    return _inline([Btn(text=texts.BTN_GO_TO_CHANNEL, url=channel_link, style="primary")])


def profile_active(channel_link: str, support: str) -> InlineKeyboardMarkup:
    return _inline(
        [Btn(text=texts.BTN_TRAININGS, url=channel_link, style="primary")],
        [Btn(text=texts.BTN_INVITE, callback_data=CB_REFERRAL)],
        [Btn(text=texts.BTN_SUPPORT, url=support_url(support))],
    )


def profile_inactive(support: str, renewal: bool = False) -> InlineKeyboardMarkup:
    # Paid before -> "Продлить доступ" (550 Kč), otherwise the first purchase
    label = texts.BTN_RENEW if renewal else texts.BTN_BUY
    return _inline(
        [Btn(text=label, callback_data=CB_BUY_OPEN, style="primary")],
        [Btn(text=texts.BTN_SUPPORT, url=support_url(support))],
    )


def info(support: str, privacy_url: str | None) -> InlineKeyboardMarkup:
    return _inline(
        [Btn(text=texts.BTN_PRIVACY, url=privacy_url)] if privacy_url else [],
        [Btn(text=texts.BTN_SUPPORT, url=support_url(support))],
    )


def referral(link: str, share_text: str) -> InlineKeyboardMarkup:
    share_url = f"https://t.me/share/url?url={quote(link, safe='')}&text={quote(share_text, safe='')}"
    return _inline(
        [Btn(text=texts.BTN_SHARE, url=share_url, style="primary")],
        [Btn(text=texts.BTN_BACK, callback_data=CB_PROFILE)],
    )


def join_declined() -> InlineKeyboardMarkup:
    return _inline([Btn(text=texts.BTN_BUY, callback_data=CB_BUY_OPEN, style="primary")])


# --- admin ------------------------------------------------------------------------------------

def admin_home(current: str) -> InlineKeyboardMarkup:
    periods = [
        Btn(text=("• " if key == current else "") + label, callback_data=f"adm:stats:{key}")
        for key, label in texts.ADMIN_BTN_PERIOD.items()
    ]
    return _inline(periods, [Btn(text=texts.ADMIN_BTN_BROADCAST, callback_data="adm:bc")])


def admin_user(user_id: int, days_options: tuple[int, ...]) -> InlineKeyboardMarkup:
    return _inline(
        [Btn(text=texts.ADMIN_BTN_ADD_DAYS.format(days=d), callback_data=f"adm:add:{user_id}:{d}") for d in days_options],
        [Btn(text=texts.ADMIN_BTN_REVOKE, callback_data=f"adm:revoke:{user_id}", style="danger")],
    )


def admin_revoke_confirm(user_id: int) -> InlineKeyboardMarkup:
    return _inline(
        [Btn(text=texts.ADMIN_BTN_CONFIRM_REVOKE, callback_data=f"adm:revoke_ok:{user_id}", style="danger")],
        [Btn(text=texts.ADMIN_BTN_CANCEL, callback_data="adm:cancel")],
    )


def admin_broadcast_audience() -> InlineKeyboardMarkup:
    return _inline(
        *[[Btn(text=label, callback_data=f"adm:bc:{key}")] for key, label in texts.ADMIN_BROADCAST_AUDIENCE.items()],
        [Btn(text=texts.ADMIN_BTN_CANCEL, callback_data="adm:bc:cancel")],
    )


def admin_broadcast_confirm() -> InlineKeyboardMarkup:
    return _inline(
        [Btn(text=texts.ADMIN_BTN_SEND, callback_data="adm:bc:send", style="success")],
        [Btn(text=texts.ADMIN_BTN_CANCEL, callback_data="adm:bc:cancel")],
    )

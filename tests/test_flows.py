"""End-to-end scenarios through the real aiogram Dispatcher, with a fake Telegram (TZ p.55-60)."""

from __future__ import annotations

import re
from datetime import timedelta
from types import SimpleNamespace

from aiogram.methods import (
    AnswerCallbackQuery,
    AnswerPreCheckoutQuery,
    ApproveChatJoinRequest,
    BanChatMember,
    CopyMessage,
    DeclineChatJoinRequest,
    EditMessageCaption,
    EditMessageMedia,
    EditMessageText,
    SendInvoice,
    SendMessage,
    SendPhoto,
    UnbanChatMember,
)
from aiogram.types import FSInputFile, ReplyKeyboardMarkup

from bot import texts

from .conftest import ADMIN_ID, CHANNEL_ID, Harness
from .fake_session import INVITE_LINK, screen_text

BUYER = 501
STRANGER = 502

# The owner's texts exactly as she sent them (U+FEFF removed). The bot must show these word for word.
# Careful: three lines end with a space in her original ("Booty Mamy ", "Твой курс: ", "мини-комплексов ").
CLIENT_WELCOME = """👋 Добро пожаловать в фитнес школу Booty Mamy 

Здесь ты найдёшь 20 онлайн мини-комплексов упражнений, которые помогут укрепить мышцы живота и ягодиц, улучшить осанку, развить мобильность и сделать тело сильнее и функциональнее

Всего 10 минут в день, чтобы уделить внимание своему телу, сформировать полезную привычку и постепенно двигаться к желаемому результату

Тренируйся дома или в зале в удобное для тебя время

🫂Поддержка: @support_test
🖼️Инстаграм: @insta_test"""

CLIENT_BUY = """Твой курс: 
✔️20 мини-комплексов 
✔️Короткие тренировки по 10 минут
✔️Работа над мышцами живота и ягодицами
✔️Улучшение осанки
✔️Доступ к видео в закрытом Telegram-канале
Доступ к курсу:
✔️30 дней с момента покупки
✔️Автоматическая выдача доступа в закрытый Telegram-канал после успешной оплаты
➕7 дней бесплатно в подарок!

Итого 37 дней доступа к тренировкам
Инвентарь для курса:
✔️Гиря 4-6 кг
✔️Коврик для тренировок
✔️Роллер
✔️Фитнес-резинки
✔️Пилатес-мяч
💵 990 Kč"""

RENEW_BUY = """<b>Продление доступа к курсу Booty Mamy</b> 🫶

✔️30 дней доступа к тренировкам
✔️Все 20 мини-комплексов в закрытом Telegram-канале
✔️Если доступ ещё активен — дни добавятся к текущей дате окончания, ничего не сгорит

💵 280 ⭐"""

CLIENT_SUCCESS = """🥳Доступ к курсу Booty Mamy успешно оформлен
Период: 37 дней
Дата окончания: {end}
Ты получаешь доступ к курсу в закрытом Telegram-канале
🫰🏻Нажми на кнопку ниже, чтобы перейти в канал с тренировками"""

CLIENT_PROFILE_ACTIVE_LINES = [
    "👤 Твой профиль Booty Mamy",
    "Информация о курсе",
    "📅 Дата начала: {start}",
    "🏁 Дата окончания: {end}",
    "✅ Статус доступа: Активен",
    "⏳ До окончания доступа осталось: {days}",
    "🏋️‍♀️ Твой курс: 20 мини-комплексов",
]


def plain(html_text: str) -> str:
    return re.sub(r"<[^>]+>", "", html_text)


def last_message(h: Harness, chat_id: int) -> SimpleNamespace:
    """The last screen the user got: .text (or caption), .reply_markup and the raw .call."""
    msgs = h.session.screens_to(chat_id)
    assert msgs, f"no messages to {chat_id}"
    call = msgs[-1]
    return SimpleNamespace(text=screen_text(call), reply_markup=call.reply_markup, call=call)


def button_texts(markup) -> list[str]:
    if isinstance(markup, ReplyKeyboardMarkup):
        return [b.text for row in markup.keyboard for b in row]
    return [b.text for row in markup.inline_keyboard for b in row]


def button(markup, text: str):
    for row in markup.inline_keyboard:
        for b in row:
            if b.text == text:
                return b
    raise AssertionError(f"button {text!r} not found in {button_texts(markup)}")


async def buy_with_stars(h: Harness, user_id: int, charge_id: str) -> SendInvoice:
    await h.press(user_id, "buy:pay")
    invoice = h.session.of(SendInvoice)[-1]
    await h.pre_checkout(user_id, invoice.payload, invoice.prices[0].amount)
    await h.stars_paid(user_id, invoice.payload, invoice.prices[0].amount, charge_id)
    return invoice


# --- p.55: /start -> buy -> pay -> success -> join request approved ---------------------------------

async def test_start_shows_client_welcome_and_three_button_menu(stars):
    await stars.send_text(BUYER, "/start")
    msg = last_message(stars, BUYER)
    assert msg.text == CLIENT_WELCOME
    assert button_texts(msg.reply_markup) == ["Купить курс", "Мой профиль", "Информация"]
    # The welcome comes as the brand banner with her text as the caption
    assert isinstance(msg.call, SendPhoto) and isinstance(msg.call.photo, FSInputFile)
    assert str(msg.call.photo.path).endswith("welcome.jpg")


async def test_brand_photos_are_uploaded_once_then_reused(stars):
    await stars.send_text(BUYER, "/start")
    await stars.send_text(BUYER, "/start")
    first, second = stars.session.of(SendPhoto)
    assert isinstance(first.photo, FSInputFile)
    assert isinstance(second.photo, str) and second.photo.startswith("photo-"), "second time it's the file_id"


async def test_buy_screen_is_client_text_word_for_word(stripe_bot):
    await stripe_bot.send_text(BUYER, "/start")
    await stripe_bot.send_text(BUYER, "Купить курс")
    msg = last_message(stripe_bot, BUYER)
    assert msg.text == CLIENT_BUY
    assert button_texts(msg.reply_markup) == ["Перейти к оплате", "Вернуться"]
    assert isinstance(msg.call, SendPhoto) and str(msg.call.photo.path).endswith("buy.jpg")


async def test_full_stars_purchase_then_channel_join(stars):
    h = stars
    await h.send_text(BUYER, "/start")
    await h.send_text(BUYER, "Купить курс")
    await h.press(BUYER, "buy:pay")

    assert h.session.of(AnswerCallbackQuery), "every tap must be answered"
    invoice = h.session.of(SendInvoice)[-1]
    assert invoice.currency == "XTR"
    assert invoice.prices[0].amount == 500
    assert invoice.payload.startswith("ord:")
    assert not (await h.db.get_user(BUYER)).access.is_active(h.clock()), "no access before the payment"

    await h.pre_checkout(BUYER, invoice.payload, 500)
    answer = h.session.of(AnswerPreCheckoutQuery)[-1]
    assert answer.ok is True

    await h.stars_paid(BUYER, invoice.payload, 500, "tg-charge-1")
    success = [c for c in h.session.of(SendMessage) if c.chat_id == BUYER][-1]
    assert success.text == CLIENT_SUCCESS.format(end="30.12.2026")
    channel_button = button(success.reply_markup, "Перейти в телеграм-канал")
    assert channel_button.url == INVITE_LINK

    # The invite link was created by the bot itself and only accepts join requests
    invite_calls = [c for c in h.session.calls if type(c).__name__ == "CreateChatInviteLink"]
    assert invite_calls and invite_calls[0].creates_join_request is True and invite_calls[0].chat_id == CHANNEL_ID

    # Owner gets told about the payment (p.33)
    assert any("Новая оплата" in t for t in h.session.texts_to(ADMIN_ID))

    await h.join_request(BUYER)
    approve = h.session.of(ApproveChatJoinRequest)
    assert [(c.chat_id, c.user_id) for c in approve] == [(CHANNEL_ID, BUYER)]
    assert not h.session.of(DeclineChatJoinRequest)


async def test_precheckout_refuses_someone_elses_or_changed_invoice(stars):
    h = stars
    await h.send_text(BUYER, "/start")
    await h.press(BUYER, "buy:pay")
    invoice = h.session.of(SendInvoice)[-1]
    await h.pre_checkout(STRANGER, invoice.payload, 500)
    await h.pre_checkout(BUYER, invoice.payload, 1)
    await h.pre_checkout(BUYER, "ord:doesnotexist", 500)
    answers = h.session.of(AnswerPreCheckoutQuery)
    assert [a.ok for a in answers] == [False, False, False]
    assert all(a.error_message == texts.PRECHECKOUT_STALE for a in answers)


# --- p.56: forwarded link doesn't let a non-buyer in ------------------------------------------------

async def test_join_request_from_non_buyer_is_declined(stars):
    await stars.join_request(STRANGER)
    assert [(c.chat_id, c.user_id) for c in stars.session.of(DeclineChatJoinRequest)] == [(CHANNEL_ID, STRANGER)]
    assert not stars.session.of(ApproveChatJoinRequest)
    assert any("после оплаты" in t for t in stars.session.texts_to(STRANGER))


async def test_join_request_for_another_chat_is_ignored(stars):
    await stars.join_request(STRANGER, chat_id=-100999)
    assert not stars.session.of(DeclineChatJoinRequest) and not stars.session.of(ApproveChatJoinRequest)


# --- profile -----------------------------------------------------------------------------------------

async def test_profile_inactive_for_new_user(stars):
    await stars.send_text(BUYER, "/start")
    stars.session.clear()
    await stars.send_text(BUYER, "Мой профиль")
    msg = last_message(stars, BUYER)
    # Owner's answers p.9: plain text with emoji and buttons, no picture
    assert isinstance(msg.call, SendMessage) and not stars.session.of(SendPhoto)
    assert "⛔️ Статус: Не активен" in plain(msg.text)
    assert "Доступ закончился" not in msg.text
    assert button_texts(msg.reply_markup) == ["Купить курс", "Поддержка"]
    assert button(msg.reply_markup, "Поддержка").url == "https://t.me/support_test"


async def test_profile_active_after_purchase(stars):
    h = stars
    await h.send_text(BUYER, "/start")
    await buy_with_stars(h, BUYER, "c1")
    h.clock.shift(days=2)
    h.session.clear()
    await h.send_text(BUYER, "/profile")
    msg = last_message(h, BUYER)
    assert isinstance(msg.call, SendMessage) and not h.session.of(SendPhoto)
    expected = "\n".join(CLIENT_PROFILE_ACTIVE_LINES).format(start="23.11.2026", end="30.12.2026", days="35 дней")
    assert plain(msg.text).replace("\n\n", "\n") == expected
    assert button_texts(msg.reply_markup) == ["Перейти к тренировкам", "Пригласить друга −10%", "Поддержка"]
    assert button(msg.reply_markup, "Перейти к тренировкам").url == INVITE_LINK


async def test_photo_navigation_edits_in_place(stars):
    h = stars
    await h.send_text(BUYER, "/start")
    await buy_with_stars(h, BUYER, "c1")
    h.session.clear()

    # buy cover -> "Перейти к оплате" while active: the cover stays, the caption becomes the warning
    await h.press(BUYER, "buy:pay", message_text=CLIENT_BUY, photo=True)
    warn = last_message(h, BUYER)
    assert isinstance(warn.call, EditMessageCaption) and "активен до" in warn.text
    # "Вернуться" from there: back to the buy cover, picture swapped in the same message
    await h.press(BUYER, "buy:open", message_text=warn.text, photo=True)
    back = last_message(h, BUYER)
    stars_buy = RENEW_BUY  # she has paid once, so "Купить курс" is the renewal now
    assert isinstance(back.call, EditMessageMedia) and back.text == stars_buy
    # buy -> "Вернуться" -> welcome banner, same message
    await h.press(BUYER, "menu:home", message_text=CLIENT_BUY, photo=True)
    home = last_message(h, BUYER)
    assert isinstance(home.call, EditMessageMedia) and home.text == CLIENT_WELCOME
    # text profile -> invite -> back: both are text edits of the same message
    await h.press(BUYER, "ref:show", message_text="profile")
    assert isinstance(last_message(h, BUYER).call, EditMessageText)
    await h.press(BUYER, "profile:open", message_text="referral")
    profile = last_message(h, BUYER)
    assert isinstance(profile.call, EditMessageText) and "Статус доступа: Активен" in profile.text
    assert not h.session.of(SendPhoto) and not h.session.of(SendMessage), "nothing new was sent"


# --- p.57: end date moved to yesterday -> removed in one pass, profile inactive --------------------

async def test_expiry_kicks_with_ban_unban_and_messages(stars):
    h = stars
    await h.send_text(BUYER, "/start")
    await buy_with_stars(h, BUYER, "c1")
    await h.send_text(ADMIN_ID, "/setend 501 22.11.2026")
    h.session.clear()

    stats = await h.services.run_tick()
    assert stats["expired"] == 1
    assert [(c.chat_id, c.user_id) for c in h.session.of(BanChatMember)] == [(CHANNEL_ID, BUYER)]
    unban = h.session.of(UnbanChatMember)
    assert [(c.chat_id, c.user_id, c.only_if_banned) for c in unban] == [(CHANNEL_ID, BUYER, True)]
    # ban first, then unban - otherwise the user would stay banned forever
    names = [type(c).__name__ for c in h.session.calls]
    assert names.index("BanChatMember") < names.index("UnbanChatMember")
    expired_msg = [c for c in h.session.of(SendMessage) if c.chat_id == BUYER][-1]
    assert "закончился" in expired_msg.text
    assert button_texts(expired_msg.reply_markup) == ["Продлить доступ"]

    # A second pass does nothing more
    h.session.clear()
    assert (await h.services.run_tick())["expired"] == 0
    assert not h.session.of(BanChatMember)

    await h.send_text(BUYER, "Мой профиль")
    profile = plain(last_message(h, BUYER).text)
    assert "Статус: Не активен" in profile
    assert "Доступ закончился: 22.11.2026" in profile
    # She has paid before, so the profile offers the renewal
    assert button_texts(last_message(h, BUYER).reply_markup) == ["Продлить доступ", "Поддержка"]

    # And the channel no longer lets her in
    await h.join_request(BUYER)
    assert h.session.of(DeclineChatJoinRequest)


async def test_reminders_three_days_before_and_on_last_day(stars):
    h = stars
    await h.send_text(BUYER, "/start")
    await buy_with_stars(h, BUYER, "c1")  # ends 30.12.2026 10:00 Prague
    h.session.clear()

    h.clock.shift(days=33, hours=1)  # 26.12 -> 4 days left, nothing yet
    assert (await h.services.run_tick())["reminded"] == 0
    h.clock.shift(days=1)  # 27.12 -> 3 days left
    assert (await h.services.run_tick())["reminded"] == 1
    assert (await h.services.run_tick())["reminded"] == 0, "same reminder never twice"
    h.clock.shift(days=3, hours=-3)  # 30.12 morning
    assert (await h.services.run_tick())["reminded"] == 1
    sent = [c for c in h.session.of(SendMessage) if c.chat_id == BUYER]
    assert "через 3 дня" in sent[0].text and "30.12.2026" in sent[0].text
    assert "Сегодня" in sent[1].text
    # Owner's answers p.6: both carry the renewal offer, 30 days for its own price
    assert all("на 30 дней" in m.text and "280 ⭐" in m.text for m in sent)
    assert all(button_texts(m.reply_markup) == ["Продлить"] for m in sent)


# --- p.58: paying again extends from the old end date -------------------------------------------------

async def test_repeat_purchase_is_a_renewal_from_old_end(stars):
    h = stars
    await h.send_text(BUYER, "/start")
    await buy_with_stars(h, BUYER, "c1")  # 37 days, until 30.12.2026
    h.clock.shift(days=10)

    # Owner's answers p.5: paying again is the renewal - 30 days for its own price, no gift days
    await h.press(BUYER, "buy:pay")
    warn = last_message(h, BUYER)
    assert "активен до <b>30.12.2026</b>" in warn.text and "до <b>29.01.2027</b>" in warn.text
    assert "30 дней за 280 ⭐" in warn.text
    assert button_texts(warn.reply_markup) == ["Продлить", "Вернуться"]

    invoices_before = len(h.session.of(SendInvoice))
    await h.press(BUYER, "buy:confirm")
    invoice = h.session.of(SendInvoice)[-1]
    assert len(h.session.of(SendInvoice)) == invoices_before + 1
    assert invoice.prices[0].amount == 280 and "30 дней" in invoice.description
    await h.pre_checkout(BUYER, invoice.payload, 280)
    await h.stars_paid(BUYER, invoice.payload, 280, "c2")

    user = await h.db.get_user(BUYER)
    assert h.services.date(user.access_end) == "29.01.2027"
    assert any("Период: 30 дней" in t for t in h.session.texts_to(BUYER))
    assert h.services.date(user.access_start) == "23.11.2026"


async def test_duplicate_successful_payment_update_is_applied_once(stars):
    h = stars
    await h.send_text(BUYER, "/start")
    invoice = await buy_with_stars(h, BUYER, "dup-charge")
    await h.stars_paid(BUYER, invoice.payload, 500, "dup-charge")
    user = await h.db.get_user(BUYER)
    assert h.services.date(user.access_end) == "30.12.2026"
    successes = [c for c in h.session.of(SendMessage) if c.chat_id == BUYER and c.text.startswith("🥳")]
    assert len(successes) == 1


# --- p.59: friend's purchase by referral link (Stripe, CZK) --------------------------------------------

async def test_referral_purchase_891_and_bonus_for_inviter(stripe_bot):
    from .test_stripe_webhook import post_event, session_completed

    h = stripe_bot
    inviter, friend = 700, 701
    await h.send_text(inviter, "/start")
    order = await h.services.create_order(await h.db.get_user(inviter))
    await h.services.apply_payment("stripe", "cs_inviter", order.id, inviter, 990, "CZK")
    inviter_end_before = (await h.db.get_user(inviter)).access_end

    # Inviter's referral screen
    await h.press(inviter, "ref:show")
    ref_msg = last_message(h, inviter)
    assert "https://t.me/booty_mamy_test_bot?start=ref_700" in ref_msg.text
    assert "Готовый текст для подруги" in ref_msg.text and "скидка 10% на курс" in ref_msg.text
    assert button_texts(ref_msg.reply_markup) == ["Отправить подруге", "Вернуться"]

    await h.send_text(friend, "/start ref_700")
    assert (await h.db.get_user(friend)).referrer_id == inviter
    await h.press(friend, "buy:pay")
    checkout = h.stripe.sessions[-1]
    assert checkout["amount_czk"] == 891
    pay_msg = last_message(h, friend)
    assert "891 Kč" in pay_msg.text and "990 Kč" in pay_msg.text
    assert pay_msg.reply_markup.inline_keyboard[0][0].url.startswith("https://checkout.stripe.test/")

    status, _ = await post_event(h, session_completed(checkout["order_id"], friend, 89100, "cs_friend"))
    assert status == 200

    assert (await h.db.get_user(friend)).access.is_active(h.clock())
    inviter_end = (await h.db.get_user(inviter)).access_end
    assert inviter_end - inviter_end_before == timedelta(days=7)
    assert any("+7 дней" in t for t in h.session.texts_to(inviter))


async def test_self_referral_link_gives_no_discount(stripe_bot):
    h = stripe_bot
    await h.send_text(800, "/start ref_800")
    assert (await h.db.get_user(800)).referrer_id is None
    await h.press(800, "buy:pay")
    assert h.stripe.sessions[-1]["amount_czk"] == 990


# --- admin -----------------------------------------------------------------------------------------

async def test_admin_commands_are_invisible_to_regular_users(stars):
    h = stars
    await h.send_text(BUYER, "/start")
    for cmd in ["/admin", "/find 1", "/grant 501 30", "/setend 501 01.01.2030", "/revoke 501", "/broadcast"]:
        h.session.clear()
        await h.send_text(BUYER, cmd)
        msg = last_message(h, BUYER)
        assert msg.text == h.services.t(texts.UNKNOWN_INPUT), cmd
    assert not (await h.db.get_user(BUYER)).access.is_active(h.clock()), "grant/setend did nothing"

    # Crafted admin callbacks from a regular user do nothing either
    h.session.clear()
    await h.press(BUYER, "adm:add:501:37")
    assert not (await h.db.get_user(BUYER)).access.is_active(h.clock())
    assert h.session.of(AnswerCallbackQuery)[-1].text == texts.STALE_BUTTON


async def test_admin_stats_find_grant_revoke(stars):
    h = stars
    await h.send_text(BUYER, "/start", username="anna_fit")
    await buy_with_stars(h, BUYER, "c1")

    await h.send_text(ADMIN_ID, "/admin")
    home = last_message(h, ADMIN_ID).text
    assert "Оплаты за 30 дней</b>: 1" in home and "500 ⭐" in home and "Активных доступов: 1" in home

    await h.send_text(ADMIN_ID, "/find @anna_fit")
    card = last_message(h, ADMIN_ID)
    assert "<code>501</code>" in card.text and "активен" in card.text
    assert "Отозвать доступ" in button_texts(card.reply_markup)

    await h.send_text(ADMIN_ID, "/grant 501 7")
    assert "06.01.2027" in last_message(h, ADMIN_ID).text

    await h.send_text(ADMIN_ID, "/revoke 501")
    assert button_texts(last_message(h, ADMIN_ID).reply_markup) == ["Да, отозвать", "Отмена"]
    assert (await h.db.get_user(BUYER)).access.is_active(h.clock()), "nothing happens before confirmation"
    h.session.clear()
    await h.press(ADMIN_ID, "adm:revoke_ok:501")
    assert not (await h.db.get_user(BUYER)).access.is_active(h.clock())
    assert h.session.of(BanChatMember) and h.session.of(UnbanChatMember)
    # The scheduler doesn't send an extra "expired" message after a revoke
    h.session.clear()
    assert (await h.services.run_tick())["expired"] == 0


async def test_broadcast_needs_confirmation_and_sends_once(stars):
    h = stars
    for uid in (601, 602):
        await h.send_text(uid, "/start")
    await buy_with_stars(h, 601, "c601")

    await h.send_text(ADMIN_ID, "/broadcast")
    await h.press(ADMIN_ID, "adm:bc:active")
    assert "1 чел." in last_message(h, ADMIN_ID).text
    h.session.clear()
    await h.send_text(ADMIN_ID, "Новый комплекс уже в канале!")
    assert len(h.session.of(CopyMessage)) == 1, "preview copy to the admin only"
    assert button_texts(last_message(h, ADMIN_ID).reply_markup) == ["Отправить", "Отмена"]

    h.session.clear()
    await h.press(ADMIN_ID, "adm:bc:send")
    copies = h.session.of(CopyMessage)
    assert [c.chat_id for c in copies] == [601]
    assert "доставлено 1" in last_message(h, ADMIN_ID).text

    h.session.clear()
    await h.press(ADMIN_ID, "adm:bc:send")  # double tap
    assert not h.session.of(CopyMessage)


# --- small things ------------------------------------------------------------------------------------

async def test_unknown_text_and_cancel(stars):
    await stars.send_text(BUYER, "привет")
    assert last_message(stars, BUYER).text == stars.services.t(texts.UNKNOWN_INPUT)
    await stars.send_text(BUYER, "/cancel")
    assert last_message(stars, BUYER).text == texts.NOTHING_TO_CANCEL


async def test_info_screen_and_back_button(stars):
    await stars.send_text(BUYER, "Информация")
    info = last_message(stars, BUYER)
    assert "Возврат" in info.text and "@support_test" in info.text
    await stars.press(BUYER, "menu:home")
    assert last_message(stars, BUYER).text == CLIENT_WELCOME


async def test_stripe_cancel_return_shows_retry(stripe_bot):
    await stripe_bot.send_text(BUYER, "/start paycancel")
    msg = last_message(stripe_bot, BUYER)
    assert msg.text.startswith("Оплата не прошла")
    assert button_texts(msg.reply_markup) == ["Повторить оплату"]


async def test_lost_channel_rights_are_reported_and_retried(stars):
    from aiogram.exceptions import TelegramForbiddenError
    from aiogram.methods import BanChatMember as Ban

    h = stars
    await h.send_text(BUYER, "/start")
    await buy_with_stars(h, BUYER, "c1")
    await h.send_text(ADMIN_ID, "/setend 501 22.11.2026")
    h.session.fail_for[Ban] = TelegramForbiddenError(method=Ban(chat_id=CHANNEL_ID, user_id=BUYER), message="not enough rights")
    assert (await h.services.run_tick())["expired"] == 0
    assert any("нет прав" in t for t in h.session.texts_to(ADMIN_ID))
    del h.session.fail_for[Ban]
    assert (await h.services.run_tick())["expired"] == 1, "picked up again once rights are back"


async def test_unexpected_error_gives_user_a_human_message(stars):
    from aiogram.methods import GetMe

    h = stars
    await h.send_text(BUYER, "/start")
    h.services._bot_username = None
    h.services.settings.log_chat_id = 999
    token = h.settings.bot_token.get_secret_value()
    h.session.fail_for[GetMe] = RuntimeError(f"boom https://api.telegram.org/bot{token}/getMe")
    await h.press(BUYER, "ref:show")
    msg = last_message(h, BUYER)
    assert msg.text == h.services.t(texts.ERROR_GENERIC)
    report = last_message(h, 999).text
    assert "boom" in report and token not in report and "&lt;token&gt;" in report


async def test_photo_send_failure_falls_back_to_text(stars):
    from aiogram.exceptions import TelegramBadRequest

    h = stars
    h.session.fail_for[SendPhoto] = TelegramBadRequest(method=SendPhoto(chat_id=BUYER, photo="x"), message="IMAGE_PROCESS_FAILED")
    await h.send_text(BUYER, "/start")
    msg = last_message(h, BUYER)
    assert isinstance(msg.call, SendMessage) and msg.text == CLIENT_WELCOME


# --- renewal for 550 Kč (owner's answers p.5-6) ------------------------------------------------------

async def test_buy_screen_turns_into_renewal_after_the_first_payment(stripe_bot):
    h = stripe_bot
    await h.send_text(BUYER, "/start")
    order = await h.services.create_order(await h.db.get_user(BUYER))
    assert (order.amount, order.days) == (990, 37)
    await h.services.apply_payment("stripe", "cs_first", order.id, BUYER, 990, "CZK")

    await h.send_text(BUYER, "Купить курс")
    msg = last_message(h, BUYER)
    assert "Продление доступа" in msg.text and "30 дней доступа" in msg.text and msg.text.endswith("💵 550 Kč")

    await h.press(BUYER, "buy:confirm")
    checkout = h.stripe.sessions[-1]
    assert checkout["amount_czk"] == 550 and "30 дней" in checkout["product_name"]
    assert "<b>550 Kč</b> за 30 дней" in last_message(h, BUYER).text


async def test_never_paid_user_with_granted_access_is_offered_the_full_course(stars):
    # Access given by hand in the admin panel is not a purchase: no 550 for her
    h = stars
    await h.send_text(BUYER, "/start")
    await h.send_text(ADMIN_ID, "/grant 501 5")
    h.session.clear()
    h.clock.shift(days=2, hours=1)
    assert (await h.services.run_tick())["reminded"] == 1
    reminder = [c for c in h.session.of(SendMessage) if c.chat_id == BUYER][-1]
    assert "на 37 дней" in reminder.text and "500 ⭐" in reminder.text


async def test_info_has_renewal_and_refund_rules(stripe_bot):
    h = stripe_bot
    await h.send_text(BUYER, "Информация")
    text = last_message(h, BUYER).text
    assert "37 дней с момента оплаты" in text
    assert "Продление — 30 дней за 550 Kč" in text
    assert "Возврат оплаты не предусмотрен" in text and "@support_test" in text

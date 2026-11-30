"""Business rules without Telegram: dates, prices, referral protections, payment idempotency."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from bot.domain import (
    Access,
    choose_offer,
    days_left,
    discounted_price,
    end_of_local_day,
    extend_access,
    format_date,
    gets_referral_discount,
    parse_referrer,
    plural,
    reminder_due,
    should_reward_referrer,
)

from .conftest import Harness, make_settings

UTC = timezone.utc
PRAGUE = ZoneInfo("Europe/Prague")
NOW = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
DAY_FORMS = ("день", "дня", "дней")


# --- dates ------------------------------------------------------------------------------------

def test_first_purchase_gives_37_days_like_the_mockup():
    access = extend_access(Access(None, None), NOW, 37)
    assert access.start == NOW
    assert format_date(access.start, PRAGUE) == "23.11.2026"
    assert format_date(access.end, PRAGUE) == "30.12.2026"


def test_extension_counts_from_current_end_not_from_today():
    current = Access(start=NOW - timedelta(days=30), end=NOW + timedelta(days=7))
    access = extend_access(current, NOW, 37)
    assert access.end == current.end + timedelta(days=37)
    assert access.start == current.start  # same continuous access keeps its start date


def test_after_expiry_a_new_period_starts_today():
    current = Access(start=NOW - timedelta(days=40), end=NOW - timedelta(days=3))
    access = extend_access(current, NOW, 37)
    assert access.start == NOW
    assert access.end == NOW + timedelta(days=37)


def test_active_until_the_exact_end_moment():
    access = Access(start=NOW, end=NOW + timedelta(hours=1))
    assert access.is_active(NOW)
    assert not access.is_active(NOW + timedelta(hours=1))
    assert not Access(None, None).is_active(NOW)


def test_days_left_counts_calendar_days_in_prague():
    end = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
    assert days_left(end, NOW, PRAGUE) == 37
    # 23:30 UTC on 29.12 is already 30.12 in Prague
    assert days_left(end, datetime(2026, 12, 29, 23, 30, tzinfo=UTC), PRAGUE) == 0


def test_setend_means_until_the_end_of_that_day_in_prague():
    end = end_of_local_day(date(2026, 12, 31), PRAGUE)
    assert end == datetime(2026, 12, 31, 22, 59, 59, tzinfo=UTC)  # 23:59:59 Prague, winter time
    assert format_date(end, PRAGUE) == "31.12.2026"


@pytest.mark.parametrize("n,expected", [(1, "1 день"), (2, "2 дня"), (5, "5 дней"), (11, "11 дней"),
                                        (21, "21 день"), (37, "37 дней"), (0, "0 дней"), (14, "14 дней")])
def test_russian_plural(n, expected):
    assert plural(n, DAY_FORMS) == expected


# --- price and referral rules ----------------------------------------------------------------------

def test_referral_discount_price():
    assert discounted_price(990, 10) == 891
    assert discounted_price(500, 10) == 450
    assert discounted_price(995, 10) == 896  # 895.5 rounds up


def test_parse_referrer():
    assert parse_referrer("ref_777", 5) == 777
    assert parse_referrer("ref_5", 5) is None  # yourself
    assert parse_referrer("ref_abc", 5) is None
    assert parse_referrer("ref_", 5) is None
    assert parse_referrer("paid", 5) is None
    assert parse_referrer(None, 5) is None


def test_discount_only_on_first_purchase():
    assert gets_referral_discount(777, paid_payments=0)
    assert not gets_referral_discount(777, paid_payments=1)
    assert not gets_referral_discount(None, paid_payments=0)


OFFER_ARGS = dict(base_price=990, first_days=37, renewal_price=550, renewal_days=30, discount_percent=10)


@pytest.mark.parametrize("referrer,paid,expected", [
    (None, 0, (990, 37, False, False)),   # first purchase
    (777, 0, (891, 37, True, False)),     # friend by a referral link
    (None, 1, (550, 30, False, True)),    # paid before -> renewal
    (777, 3, (550, 30, False, True)),     # renewal never stacks with the friend discount
])
def test_choose_offer(referrer, paid, expected):
    o = choose_offer(referrer_id=referrer, paid_payments=paid, **OFFER_ARGS)
    assert (o.amount, o.days, o.discounted, o.renewal) == expected


def test_referrer_rewarded_once_for_the_first_payment():
    assert should_reward_referrer(5, 777, bonus_already_granted=False, paid_payments_before=0)
    assert not should_reward_referrer(5, 777, bonus_already_granted=True, paid_payments_before=0)
    assert not should_reward_referrer(5, 777, bonus_already_granted=False, paid_payments_before=1)
    assert not should_reward_referrer(5, None, bonus_already_granted=False, paid_payments_before=0)
    assert not should_reward_referrer(5, 5, bonus_already_granted=False, paid_payments_before=0)


# --- reminders -------------------------------------------------------------------------------------

def test_reminders_three_days_before_and_on_the_day_once_each():
    end = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
    key = end.isoformat()
    four_days = datetime(2026, 12, 26, 8, 0, tzinfo=UTC)
    three_days = datetime(2026, 12, 27, 8, 0, tzinfo=UTC)
    last_day = datetime(2026, 12, 30, 7, 0, tzinfo=UTC)

    assert reminder_due(end, four_days, PRAGUE, 3, None, None) is None
    assert reminder_due(end, three_days, PRAGUE, 3, None, None) == "before"
    assert reminder_due(end, three_days, PRAGUE, 3, key, None) is None  # already sent
    assert reminder_due(end, last_day, PRAGUE, 3, key, None) == "today"
    assert reminder_due(end, last_day, PRAGUE, 3, key, key) is None
    assert reminder_due(end, end, PRAGUE, 3, None, None) is None  # over: that's expiry, not a reminder


def test_reminder_for_an_old_end_date_does_not_block_the_new_one():
    old_end = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
    new_end = old_end + timedelta(days=37)
    near_new_end = new_end - timedelta(days=2)
    assert reminder_due(new_end, near_new_end, PRAGUE, 3, old_end.isoformat(), old_end.isoformat()) == "before"


# --- payment idempotency and referral protections with a real (in-memory) database -------------------

@pytest.fixture
async def harness(clock):
    h = Harness(make_settings("stars"), clock)
    await h.start()
    yield h
    await h.stop()


async def _order(h: Harness, user_id: int):
    user, _ = await h.services.register_user(user_id, "Анна", None)
    return await h.services.create_order(user)


async def test_same_payment_twice_gives_access_once(harness):
    order = await _order(harness, 10)
    first = await harness.services.apply_payment("stars", "charge-1", order.id, 10, 500, "XTR")
    second = await harness.services.apply_payment("stars", "charge-1", order.id, 10, 500, "XTR")
    assert first is not None and second is None
    user = await harness.db.get_user(10)
    assert user.access_end == harness.clock() + timedelta(days=37)
    assert await harness.db.count_paid_payments(10) == 1


async def test_payment_with_wrong_amount_or_foreign_order_is_not_applied(harness):
    order = await _order(harness, 10)
    await harness.services.register_user(11, "Ева", None)
    assert await harness.services.apply_payment("stars", "c-amount", order.id, 10, 1, "XTR") is None
    assert await harness.services.apply_payment("stars", "c-foreign", order.id, 11, 500, "XTR") is None
    assert await harness.services.apply_payment("stars", "c-noorder", "nope", 10, 500, "XTR") is None
    assert not (await harness.db.get_user(10)).access.is_active(harness.clock())
    assert not (await harness.db.get_user(11)).access.is_active(harness.clock())


async def test_paid_order_cannot_be_paid_again_with_another_charge(harness):
    order = await _order(harness, 10)
    assert await harness.services.apply_payment("stars", "c1", order.id, 10, 500, "XTR")
    assert await harness.services.apply_payment("stars", "c2", order.id, 10, 500, "XTR") is None


async def test_referrer_is_written_only_for_a_new_user(harness):
    await harness.services.register_user(100, "Пригласившая", None)
    await harness.services.register_user(200, "Другая", None)
    friend, created = await harness.services.register_user(5, "Подруга", None, referrer_id=100)
    assert created and friend.referrer_id == 100
    # Opening another invite link later doesn't re-assign her
    friend, created = await harness.services.register_user(5, "Подруга", None, referrer_id=200)
    assert not created and friend.referrer_id == 100
    # Existing user without referrer can't get one afterwards either
    await harness.services.register_user(6, "Старая", None)
    late, _ = await harness.services.register_user(6, "Старая", None, referrer_id=100)
    assert late.referrer_id is None


async def test_unknown_referrer_id_is_ignored(harness):
    friend, _ = await harness.services.register_user(5, "Подруга", None, referrer_id=999999)
    assert friend.referrer_id is None


async def test_referral_discount_and_bonus_only_for_first_payment(harness):
    s = harness.services
    await s.register_user(100, "Пригласившая", None)
    friend, _ = await s.register_user(5, "Подруга", None, referrer_id=100)

    first = await s.create_order(friend)
    assert (first.amount, first.discounted) == (450, True)
    result = await s.apply_payment("stars", "f1", first.id, 5, 450, "XTR")
    assert result.referrer_rewarded == 100
    referrer = await harness.db.get_user(100)
    assert referrer.access_end - referrer.access_start == timedelta(days=7)

    # Second purchase is a renewal: its own price, no discount, 30 days
    second = await s.create_order(await harness.db.get_user(5))
    assert (second.amount, second.discounted, second.days) == (280, False, 30)
    result = await s.apply_payment("stars", "f2", second.id, 5, 280, "XTR")
    assert result.referrer_rewarded is None
    assert (await harness.db.get_user(100)).access_end == referrer.access_end

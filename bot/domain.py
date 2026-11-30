"""Pure business rules: dates, prices, referral checks. No Telegram, no database here."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

UTC = timezone.utc
REF_PREFIX = "ref_"


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Access:
    start: datetime | None
    end: datetime | None

    def is_active(self, now: datetime) -> bool:
        return self.end is not None and self.end > now


def extend_access(current: Access, now: datetime, days: int) -> Access:
    """Add days to the access.

    Still active -> the new days go on top of the current end date (TZ p.17, p.58),
    and the start date of this access stays as it was.
    Never had access or it's over -> a fresh period starting right now.
    """
    if current.is_active(now):
        return Access(start=current.start or now, end=current.end + timedelta(days=days))
    return Access(start=now, end=now + timedelta(days=days))


def end_of_local_day(day: date, tz: ZoneInfo) -> datetime:
    """Used by /setend: access until 23:59:59 of that day in the owner's timezone."""
    return datetime.combine(day, time(23, 59, 59), tzinfo=tz).astimezone(UTC)


def local_date(moment: datetime, tz: ZoneInfo) -> date:
    return moment.astimezone(tz).date()


def days_left(end: datetime, now: datetime, tz: ZoneInfo) -> int:
    """Calendar days between today and the end day, the way a person counts them."""
    return (local_date(end, tz) - local_date(now, tz)).days


def format_date(moment: datetime, tz: ZoneInfo) -> str:
    return moment.astimezone(tz).strftime("%d.%m.%Y")


def plural(n: int, forms: tuple[str, str, str]) -> str:
    """Russian plural: 1 день, 2 дня, 5 дней, 21 день, 11 дней."""
    n_abs = abs(n)
    if n_abs % 10 == 1 and n_abs % 100 != 11:
        word = forms[0]
    elif 2 <= n_abs % 10 <= 4 and not 12 <= n_abs % 100 <= 14:
        word = forms[1]
    else:
        word = forms[2]
    return f"{n} {word}"


def discounted_price(base: int, percent: int) -> int:
    """990 Kc with 10% off -> 891. Rounds half up so Stars prices stay whole."""
    return (base * (100 - percent) + 50) // 100


@dataclass(frozen=True)
class Offer:
    """What a person buys right now: price, days and why this price."""

    amount: int
    days: int
    discounted: bool = False  # -10% for a friend who came by a referral link
    renewal: bool = False  # paid before -> the cheaper renewal


def choose_offer(
    *, base_price: int, first_days: int, renewal_price: int, renewal_days: int,
    discount_percent: int, referrer_id: int | None, paid_payments: int,
) -> Offer:
    """First purchase: 990 Kc for 30 + 7 days, a referred friend pays 891.
    Anyone who has paid at least once before: 550 Kc for 30 days, active or not (owner's answers p.5-6).
    """
    if paid_payments > 0:
        return Offer(renewal_price, renewal_days, renewal=True)
    if gets_referral_discount(referrer_id, paid_payments):
        return Offer(discounted_price(base_price, discount_percent), first_days, discounted=True)
    return Offer(base_price, first_days)


def parse_referrer(start_payload: str | None, user_id: int) -> int | None:
    """Pull the inviter id out of ?start=ref_<id>. Inviting yourself doesn't count (TZ p.29)."""
    if not start_payload or not start_payload.startswith(REF_PREFIX):
        return None
    raw = start_payload[len(REF_PREFIX):]
    if not raw.isdigit():
        return None
    referrer = int(raw)
    if referrer == user_id or referrer <= 0:
        return None
    return referrer


def referral_link(bot_username: str, user_id: int) -> str:
    return f"https://t.me/{bot_username}?start={REF_PREFIX}{user_id}"


def gets_referral_discount(referrer_id: int | None, paid_payments: int) -> bool:
    """The friend gets -10% only on her very first purchase (TZ p.27)."""
    return referrer_id is not None and paid_payments == 0


def should_reward_referrer(
    user_id: int, referrer_id: int | None, bonus_already_granted: bool, paid_payments_before: int
) -> bool:
    """Inviter gets her bonus once, only for the friend's first payment (TZ p.28-29)."""
    return (
        referrer_id is not None
        and referrer_id != user_id
        and not bonus_already_granted
        and paid_payments_before == 0
    )


def reminder_due(
    end: datetime | None,
    now: datetime,
    tz: ZoneInfo,
    days_before: int,
    reminded_before_for: str | None,
    reminded_today_for: str | None,
) -> str | None:
    """Which reminder (if any) should go out right now.

    Each reminder remembers the end date it was sent for. If the access gets extended,
    the end date changes and the reminders for the new date can go out again,
    while a stale one is never repeated.
    """
    if end is None or end <= now:
        return None
    key = end.isoformat()
    left = days_left(end, now, tz)
    if left == 0:
        return None if reminded_today_for == key else "today"
    if 0 < left <= days_before:
        return None if reminded_before_for == key else "before"
    return None

from __future__ import annotations

import sqlite3

import pytest
from pydantic import ValidationError

from bot.config import Settings

from .conftest import Harness, make_settings


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("CHANNEL_ID", "-1001")
    monkeypatch.setenv("ADMIN_IDS", "111, 222")
    monkeypatch.setenv("PAYMENT_PROVIDER", "stars")
    monkeypatch.setenv("STARS_PRICE", "650")
    monkeypatch.setenv("RENEWAL_STARS_PRICE", "360")
    monkeypatch.setenv("LOG_CHAT_ID", "")
    monkeypatch.setenv("SUPPORT_USERNAME", "support_test")
    monkeypatch.setenv("INSTAGRAM_USERNAME", "insta_test")
    s = Settings(_env_file=None)
    assert s.admin_ids == [111, 222]
    assert s.log_chat_id is None
    assert s.access_days == 37
    assert s.base_price == 650
    assert s.renewal_days == 30 and s.renewal_price == 360
    assert s.support_username == "support_test" and s.instagram_username == "insta_test"


def test_env_example_loads_once_secrets_are_filled(tmp_path):
    from pathlib import Path

    example = (Path(__file__).parent.parent / ".env.example").read_text()
    filled = (example.replace("BOT_TOKEN=\n", "BOT_TOKEN=123:abc\n")
              .replace("CHANNEL_ID=\n", "CHANNEL_ID=-1001\n")
              .replace("ADMIN_IDS=\n", "ADMIN_IDS=1\n")
              .replace("SUPPORT_USERNAME=\n", "SUPPORT_USERNAME=support_test\n")
              .replace("INSTAGRAM_USERNAME=\n", "INSTAGRAM_USERNAME=insta_test\n")
              .replace("STRIPE_SECRET_KEY=\n", "STRIPE_SECRET_KEY=sk_test_x\n")
              .replace("STRIPE_WEBHOOK_SECRET=\n", "STRIPE_WEBHOOK_SECRET=whsec_x\n"))
    env_file = tmp_path / ".env"
    env_file.write_text(filled)
    s = Settings(_env_file=str(env_file))
    assert s.payment_provider == "stripe" and s.price_czk == 990 and s.stars_price == 0
    assert s.renewal_price_czk == 550 and s.renewal_price == 550 and s.renewal_days == 30
    assert s.privacy_policy_url is None and s.log_chat_id is None


def test_provider_requires_its_settings():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, bot_token="1:a", channel_id=-1, payment_provider="stripe")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, bot_token="1:a", channel_id=-1, payment_provider="stars", stars_price=0)
    with pytest.raises(ValidationError):
        # The renewal needs its own Stars price too
        Settings(_env_file=None, bot_token="1:a", channel_id=-1, payment_provider="stars", stars_price=650)


async def test_daily_backup_once_a_day_keeps_last_n(tmp_path, clock):
    settings = make_settings("stars", database_path=str(tmp_path / "bot.sqlite3"),
                             backup_dir=str(tmp_path / "backups"), backup_keep=2)
    h = Harness(settings, clock)
    h.db.path = settings.database_path
    await h.start()
    try:
        await h.services.register_user(1, "A", None)
        first = await h.services.daily_backup()
        assert first and await h.services.daily_backup() is None  # same day: nothing
        with sqlite3.connect(first) as conn:
            assert conn.execute("select count(*) from users").fetchone()[0] == 1
        for _ in range(3):
            clock.shift(days=1)
            await h.services.daily_backup()
        assert len(list((tmp_path / "backups").glob("bot-*.sqlite3"))) == 2
    finally:
        await h.stop()


async def test_old_database_gets_the_days_column(tmp_path):
    # A database from before renewals: orders without "days". Opening it must add the column, old rows stay.
    path = tmp_path / "old.sqlite3"
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE orders (id TEXT PRIMARY KEY, user_id INTEGER NOT NULL, provider TEXT NOT NULL,"
        " amount INTEGER NOT NULL, currency TEXT NOT NULL, discounted INTEGER NOT NULL DEFAULT 0,"
        " status TEXT NOT NULL, created_at TEXT NOT NULL, paid_at TEXT)"
    )
    con.execute("INSERT INTO orders VALUES ('old1', 5, 'test', 990, 'CZK', 0, 'created', '2026-11-30T10:00:00+00:00', NULL)")
    con.commit()
    con.close()

    from bot.db import Database

    db = Database(str(path))
    await db.connect()
    try:
        order = await db.get_order("old1")
        assert order is not None and order.days is None and order.amount == 990
    finally:
        await db.close()
    await db.connect()  # second start: the column is already there, nothing breaks
    await db.close()

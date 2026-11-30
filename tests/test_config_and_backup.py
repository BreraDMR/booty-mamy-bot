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
    monkeypatch.setenv("LOG_CHAT_ID", "")
    s = Settings(_env_file=None)
    assert s.admin_ids == [111, 222]
    assert s.log_chat_id is None
    assert s.access_days == 37
    assert s.base_price == 650
    assert s.support_username == "kseniamoloz" and s.instagram_username == "kseniamolo"


def test_env_example_loads_once_secrets_are_filled(tmp_path):
    from pathlib import Path

    example = (Path(__file__).parent.parent / ".env.example").read_text()
    filled = (example.replace("BOT_TOKEN=\n", "BOT_TOKEN=123:abc\n")
              .replace("CHANNEL_ID=\n", "CHANNEL_ID=-1001\n")
              .replace("ADMIN_IDS=\n", "ADMIN_IDS=1\n")
              .replace("STRIPE_SECRET_KEY=\n", "STRIPE_SECRET_KEY=sk_test_x\n")
              .replace("STRIPE_WEBHOOK_SECRET=\n", "STRIPE_WEBHOOK_SECRET=whsec_x\n"))
    env_file = tmp_path / ".env"
    env_file.write_text(filled)
    s = Settings(_env_file=str(env_file))
    assert s.payment_provider == "stripe" and s.price_czk == 990 and s.stars_price == 0
    assert s.privacy_policy_url is None and s.log_chat_id is None


def test_provider_requires_its_settings():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, bot_token="1:a", channel_id=-1, payment_provider="stripe")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, bot_token="1:a", channel_id=-1, payment_provider="stars", stars_price=0)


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

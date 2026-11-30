"""Bot name, descriptions, commands and avatar via the Bot API."""

from __future__ import annotations

from aiogram.methods import SetMyCommands, SetMyName, SetMyProfilePhoto
from aiogram.types import BotCommandScopeChat, FSInputFile

from bot import texts
from bot.profile_setup import sync_profile

from .conftest import ADMIN_ID


async def test_profile_is_set_once_and_left_alone_after(stars):
    h = stars
    assert await sync_profile(h.bot, [ADMIN_ID]) == ["name", "description", "short description"]
    assert h.session.profile == {
        "name": "Booty Mamy",
        "description": texts.BOT_DESCRIPTION,
        "short_description": texts.BOT_SHORT_DESCRIPTION,
    }
    assert not h.session.of(SetMyProfilePhoto), "the avatar only goes up with --photo"

    commands = h.session.of(SetMyCommands)
    assert [c.command for c in commands[0].commands] == ["start", "profile", "help", "paysupport"]
    admin = [c for c in commands if isinstance(c.scope, BotCommandScopeChat)]
    assert admin and admin[0].scope.chat_id == ADMIN_ID and "admin" in [c.command for c in admin[0].commands]

    # A restart changes nothing: no setMyName spam (it has a tight rate limit)
    h.session.clear()
    assert await sync_profile(h.bot, [ADMIN_ID]) == []
    assert not h.session.of(SetMyName)


async def test_avatar_upload(stars):
    h = stars
    changed = await sync_profile(h.bot, [], photo=True)
    assert "photo" in changed
    photo = h.session.of(SetMyProfilePhoto)[0].photo
    assert isinstance(photo.photo, FSInputFile) and str(photo.photo.path).endswith("avatar_bot.jpg")


def test_profile_texts_fit_telegram_limits():
    assert len(texts.BOT_NAME) <= 64
    assert len(texts.BOT_DESCRIPTION) <= 512
    assert len(texts.BOT_SHORT_DESCRIPTION) <= 120

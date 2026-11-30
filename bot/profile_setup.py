"""The bot's public profile: name, descriptions, command lists and the avatar.

On start the bot calls sync_profile() without the avatar: it reads the current values and
only changes what differs (setMyName and friends have tight rate limits).
The avatar can't be compared, so it's set by hand once:

    python -m bot.profile_setup --photo
    docker compose exec bot python -m bot.profile_setup --photo   # inside the container
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging

from aiogram import Bot
from aiogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault, FSInputFile, InputProfilePhotoStatic

from . import branding, texts

log = logging.getLogger(__name__)

AVATAR = branding.ASSETS / "avatar_bot.jpg"

USER_COMMANDS = [
    BotCommand(command="start", description="Главное меню"),
    BotCommand(command="profile", description="Мой профиль и доступ"),
    BotCommand(command="help", description="Информация о курсе"),
    BotCommand(command="paysupport", description="Помощь с оплатой"),
]
ADMIN_COMMANDS = USER_COMMANDS + [
    BotCommand(command="admin", description="Статистика и управление"),
    BotCommand(command="find", description="Найти покупательницу"),
    BotCommand(command="broadcast", description="Рассылка"),
]


async def sync_profile(bot: Bot, admin_ids: list[int], photo: bool = False) -> list[str]:
    """Bring the bot profile in line with texts.py. Returns what was changed."""
    changed: list[str] = []
    if (await bot.get_my_name()).name != texts.BOT_NAME:
        await bot.set_my_name(name=texts.BOT_NAME)
        changed.append("name")
    if (await bot.get_my_description()).description != texts.BOT_DESCRIPTION:
        await bot.set_my_description(description=texts.BOT_DESCRIPTION)
        changed.append("description")
    if (await bot.get_my_short_description()).short_description != texts.BOT_SHORT_DESCRIPTION:
        await bot.set_my_short_description(short_description=texts.BOT_SHORT_DESCRIPTION)
        changed.append("short description")

    await bot.set_my_commands(USER_COMMANDS, scope=BotCommandScopeDefault())
    for admin_id in admin_ids:
        # Fails if the admin never opened the bot - not a reason to stop
        with contextlib.suppress(Exception):
            await bot.set_my_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=admin_id))

    if photo:
        await bot.set_my_profile_photo(photo=InputProfilePhotoStatic(photo=FSInputFile(AVATAR)))
        changed.append("photo")
    return changed


async def _main() -> None:
    from .config import Settings

    parser = argparse.ArgumentParser(description="Set the bot's name, descriptions, commands (and avatar).")
    parser.add_argument("--photo", action="store_true", help=f"also upload {AVATAR.name} as the bot's avatar")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = Settings()
    bot = Bot(settings.bot_token.get_secret_value())
    try:
        changed = await sync_profile(bot, settings.admin_ids, photo=args.photo)
        print("changed:", ", ".join(changed) or "nothing, already up to date")
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(_main())

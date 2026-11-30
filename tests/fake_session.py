"""A bot session that never touches the network: it records every API call and returns stubs."""

from __future__ import annotations

import itertools
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    CopyMessage,
    CreateChatInviteLink,
    EditMessageCaption,
    EditMessageMedia,
    EditMessageText,
    GetMe,
    GetMyDescription,
    GetMyName,
    GetMyShortDescription,
    SendInvoice,
    SendMessage,
    SendPhoto,
    SetMyDescription,
    SetMyName,
    SetMyShortDescription,
    TelegramMethod,
)
from aiogram.types import (
    BotDescription,
    BotName,
    BotShortDescription,
    Chat,
    ChatInviteLink,
    Message,
    MessageId,
    PhotoSize,
    User,
)

BOT_USER = User(id=4242, is_bot=True, first_name="Booty Mamy", username="booty_mamy_test_bot")
INVITE_LINK = "https://t.me/+FAKEjoinRequestLink"


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod] = []
        self._ids = itertools.count(1000)
        self.fail_for: dict[type, Exception] = {}  # method class -> exception to raise
        self.profile = {"name": "", "description": "", "short_description": ""}  # what setMyName & co stored

    async def close(self) -> None:  # nothing to close
        pass

    async def stream_content(self, url: str, headers=None, timeout: int = 30, chunk_size: int = 65536,
                             raise_for_status: bool = True) -> AsyncGenerator[bytes, None]:
        raise NotImplementedError
        yield b""  # pragma: no cover

    def _message(self, chat_id: int, text: str | None = None, photo: bool = False) -> Message:
        n = next(self._ids)
        return Message(
            message_id=n,
            date=datetime.now(timezone.utc),
            chat=Chat(id=chat_id, type="private"),
            from_user=BOT_USER,
            text=None if photo else text,
            caption=text if photo else None,
            photo=[PhotoSize(file_id=f"photo-{n}", file_unique_id=f"u{n}", width=1080, height=1080)] if photo else None,
        )

    async def make_request(self, bot: Bot, method: TelegramMethod, timeout: int | None = None) -> Any:
        self.calls.append(method)
        if type(method) in self.fail_for:
            raise self.fail_for[type(method)]
        if isinstance(method, GetMe):
            return BOT_USER
        if isinstance(method, GetMyName):
            return BotName(name=self.profile["name"])
        if isinstance(method, GetMyDescription):
            return BotDescription(description=self.profile["description"])
        if isinstance(method, GetMyShortDescription):
            return BotShortDescription(short_description=self.profile["short_description"])
        if isinstance(method, SetMyName):
            self.profile["name"] = method.name
        if isinstance(method, SetMyDescription):
            self.profile["description"] = method.description
        if isinstance(method, SetMyShortDescription):
            self.profile["short_description"] = method.short_description
        if isinstance(method, (SendMessage, SendInvoice)):
            return self._message(method.chat_id, getattr(method, "text", None))
        if isinstance(method, SendPhoto):
            return self._message(method.chat_id, method.caption, photo=True)
        if isinstance(method, EditMessageText):
            return self._message(method.chat_id or 0, method.text)
        if isinstance(method, EditMessageMedia):
            return self._message(method.chat_id or 0, method.media.caption, photo=True)
        if isinstance(method, EditMessageCaption):
            return self._message(method.chat_id or 0, method.caption, photo=True)
        if isinstance(method, CopyMessage):
            return MessageId(message_id=next(self._ids))
        if isinstance(method, CreateChatInviteLink):
            return ChatInviteLink(
                invite_link=INVITE_LINK, creator=BOT_USER, creates_join_request=True,
                is_primary=False, is_revoked=False, name=method.name,
            )
        # answerCallbackQuery, answerPreCheckoutQuery, approve/decline, ban/unban, setMyCommands...
        return True

    # --- helpers for asserts -------------------------------------------------------------------

    def of(self, method_type: type) -> list:
        return [c for c in self.calls if isinstance(c, method_type)]

    def screens_to(self, chat_id: int) -> list:
        """Everything the user sees as a screen: messages, photos with captions, edits of both."""
        return [c for c in self.calls if isinstance(c, SCREEN_METHODS) and c.chat_id == chat_id]

    def texts_to(self, chat_id: int) -> list[str]:
        return [screen_text(c) for c in self.screens_to(chat_id)]

    def clear(self) -> None:
        self.calls.clear()


SCREEN_METHODS = (SendMessage, EditMessageText, SendPhoto, EditMessageCaption, EditMessageMedia)


def screen_text(call) -> str:
    if isinstance(call, (SendMessage, EditMessageText)):
        return call.text
    if isinstance(call, EditMessageMedia):
        return call.media.caption
    return call.caption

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
    EditMessageText,
    GetMe,
    SendInvoice,
    SendMessage,
    TelegramMethod,
)
from aiogram.types import Chat, ChatInviteLink, Message, MessageId, User

BOT_USER = User(id=4242, is_bot=True, first_name="Booty Mamy", username="booty_mamy_test_bot")
INVITE_LINK = "https://t.me/+FAKEjoinRequestLink"


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod] = []
        self._ids = itertools.count(1000)
        self.fail_for: dict[type, Exception] = {}  # method class -> exception to raise

    async def close(self) -> None:  # nothing to close
        pass

    async def stream_content(self, url: str, headers=None, timeout: int = 30, chunk_size: int = 65536,
                             raise_for_status: bool = True) -> AsyncGenerator[bytes, None]:
        raise NotImplementedError
        yield b""  # pragma: no cover

    def _message(self, chat_id: int, text: str | None = None) -> Message:
        return Message(
            message_id=next(self._ids),
            date=datetime.now(timezone.utc),
            chat=Chat(id=chat_id, type="private"),
            from_user=BOT_USER,
            text=text,
        )

    async def make_request(self, bot: Bot, method: TelegramMethod, timeout: int | None = None) -> Any:
        self.calls.append(method)
        if type(method) in self.fail_for:
            raise self.fail_for[type(method)]
        if isinstance(method, GetMe):
            return BOT_USER
        if isinstance(method, (SendMessage, SendInvoice)):
            return self._message(method.chat_id, getattr(method, "text", None))
        if isinstance(method, EditMessageText):
            return self._message(method.chat_id or 0, method.text)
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

    def texts_to(self, chat_id: int) -> list[str]:
        out = []
        for c in self.calls:
            if isinstance(c, (SendMessage, EditMessageText)) and (c.chat_id == chat_id):
                out.append(c.text)
        return out

    def clear(self) -> None:
        self.calls.clear()

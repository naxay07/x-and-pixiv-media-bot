"""Send files and links to a Telegram chat, within Telegram's limits."""

import asyncio
from html import escape

from aiogram import Bot
from aiogram.exceptions import (TelegramAPIError, TelegramBadRequest, TelegramNetworkError,
                                TelegramRetryAfter)
from aiogram.types import (FSInputFile, InputMediaDocument, InputMediaPhoto, InputMediaVideo,
                           LinkPreviewOptions, ReplyParameters)

from .destinations import SaveError
from .pipeline import Item
from .relay import Post

MB = 1024 * 1024
PHOTO_LIMIT = 10 * MB
UPLOAD_SECONDS = 1800


def shape(item: Item, mode: str) -> str:
    """How an item is sent: photo, video, animation or document."""
    media = item.media
    if mode == "file":
        return "document"
    if media.kind == "video":
        return "animation" if media.gif else "video"
    width, height = media.width or 1, media.height or 1
    fits = width + height <= 10000 and max(width, height) <= 20 * min(width, height)
    return "photo" if fits and item.path.stat().st_size <= PHOTO_LIMIT else "document"


class TelegramChat:
    def __init__(self, bot: Bot, chat_id: int, reply_to: int, limit: int):
        self.bot, self.chat_id, self.limit = bot, chat_id, limit
        self.reply = ReplyParameters(message_id=reply_to, allow_sending_without_reply=True)

    async def _call(self, method, **fields):
        for attempt in (1, 2):
            try:
                return await method(chat_id=self.chat_id, reply_parameters=self.reply,
                                    request_timeout=UPLOAD_SECONDS, **fields)
            except TelegramRetryAfter as wait:
                if attempt == 2:
                    raise SaveError("asked to slow down; try again in a minute") from wait
                await asyncio.sleep(wait.retry_after)
            except TelegramBadRequest:
                raise
            except TelegramNetworkError as error:
                raise SaveError("could not be reached") from error
            except TelegramAPIError as error:
                raise SaveError(f"refused: {error.message}") from error

    def _batches(self, items: list[Item]) -> list[list[Item]]:
        """Albums hold ten files, and one upload must stay within the limit too."""
        batches, size = [], 0
        for item in items:
            weight = item.path.stat().st_size
            if not batches or len(batches[-1]) == 10 or size + weight > self.limit:
                batches.append([])
                size = 0
            batches[-1].append(item)
            size += weight
        return batches

    async def send_files(self, post: Post, items: list[Item], modes: dict[str, str]) -> None:
        caption = f'<a href="https://x.com/{post.handle}/status/{post.id}">@{escape(post.handle)}</a>'
        shapes = {item.name: shape(item, modes[item.media.kind]) for item in items}
        visual = [i for i in items if shapes[i.name] in ("photo", "video")]
        documents = [i for i in items if shapes[i.name] == "document"]
        batches = [[i] for i in items if shapes[i.name] == "animation"] + self._batches(visual)
        for batch in batches:
            try:
                await self._send(batch, shapes, caption)
            except TelegramBadRequest:
                documents += batch  # Telegram cannot show it, but can still deliver it
        for batch in self._batches(documents):
            try:
                await self._send(batch, dict.fromkeys(shapes, "document"), caption)
            except TelegramBadRequest as error:
                raise SaveError(f"refused: {error.message}") from error

    async def _send(self, batch: list[Item], shapes: dict[str, str], caption: str) -> None:
        if len(batch) > 1:
            album = [self._album_entry(item, shapes[item.name], caption if n == 0 else None)
                     for n, item in enumerate(batch)]
            await self._call(self.bot.send_media_group, media=album)
            return
        item, media = batch[0], batch[0].media
        file, kind = FSInputFile(item.path), shapes[item.name]
        size = {"width": media.width, "height": media.height, "duration": media.duration}
        if kind == "photo":
            await self._call(self.bot.send_photo, photo=file, caption=caption)
        elif kind == "video":
            await self._call(self.bot.send_video, video=file, caption=caption, supports_streaming=True, **size)
        elif kind == "animation":
            await self._call(self.bot.send_animation, animation=file, caption=caption, **size)
        else:
            await self._call(self.bot.send_document, document=file, caption=caption,
                             disable_content_type_detection=True)

    @staticmethod
    def _album_entry(item: Item, kind: str, caption: str | None):
        file, media = FSInputFile(item.path), item.media
        if kind == "photo":
            return InputMediaPhoto(media=file, caption=caption)
        if kind == "video":
            return InputMediaVideo(media=file, caption=caption, supports_streaming=True,
                                   width=media.width, height=media.height, duration=media.duration)
        return InputMediaDocument(media=file, caption=caption, disable_content_type_detection=True)

    async def send_link(self, url: str, preview: bool = True) -> None:
        options = LinkPreviewOptions(is_disabled=not preview, prefer_large_media=preview or None)
        try:
            await self._call(self.bot.send_message, text=escape(url), link_preview_options=options)
        except TelegramBadRequest as error:
            raise SaveError(f"refused: {error.message}") from error

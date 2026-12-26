"""What the user sees in the chat: links, tag questions, settings."""

import asyncio
import hashlib
import logging
import secrets
import time
from html import escape

import aiohttp
from aiogram import BaseMiddleware, Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import (BotCommand, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message)

from .download import downloader
from .links import parse
from .naming import safe_folder
from .pairing import Pairing
from .pipeline import NAMES, Report, save_post
from .pixiv import AnimationsOff, NeedsLogin, PixivDown
from .posts import PostNotFound
from .relay import RelayDown
from .settings import DESTINATIONS, MODES, Store
from .sources import fetch_post
from .tags import key, match
from .telegram_out import TelegramChat

COMMANDS = [
    BotCommand(command="settings", description="Choose where images and videos go"),
    BotCommand(command="tags", description="See and remove tags"),
    BotCommand(command="addtag", description="Add a tag: /addtag fatih terim"),
    BotCommand(command="help", description="How this works"),
]
HELP = (
    "Send me an X or Pixiv link and I'll save its images and videos.\n\n"
    "Add a tag to pick the folder, for example:\n"
    "<code>https://x.com/nasa/status/123 fatih terim</code>\n"
    "Small typos and initials (<code>ft</code>) work too.\n\n"
    "/settings: where images and videos go\n"
    "/tags: your tags\n"
    "/addtag name: add a tag"
)
MODE_NAMES = {"quick": "Quick", "file": "File", "vxtwitter": "vxtwitter link", "fixupx": "d.fixupx link"}
PAIR_SECONDS = 2  # how long a link waits for a tag sent as its own message, and the other way round
PROGRESS_SECONDS = 3  # at least this long between updates of one status message
SAVING = "⏳ Saving…"
WAITING = "🕒 Waiting"

log = logging.getLogger(__name__)


def button(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def tag_code(tag: str) -> str:
    return hashlib.sha256(key(tag).encode()).hexdigest()[:16]


class OnlyAllowed(BaseMiddleware):
    def __init__(self, allowed: frozenset[int]):
        self.allowed = allowed

    async def __call__(self, handler, event, data):
        user = event.from_user
        if user and user.id in self.allowed:
            return await handler(event, data)
        if user and not self.allowed and isinstance(event, Message):
            await event.answer("Almost there. Put this in the bot's .env file and restart it:\n"
                               f"<code>ALLOWED_USER_IDS={user.id}</code>")
        return None


class Status:
    """The one message that tells how a post is doing. Trouble with it never stops the saving."""

    def __init__(self, message: Message):
        self.message = message
        self.sent: Message | None = None
        self.counted = float("-inf")

    async def show(self, text: str) -> None:
        """Replace the text; without any, remove the message."""
        try:
            if not text:
                if self.sent:
                    await self.sent.delete()
            elif self.sent:
                await self.sent.edit_text(text, request_timeout=10)
            else:
                self.sent = await self.message.reply(text, request_timeout=10)
        except TelegramAPIError as error:
            log.warning("could not update the status message: %s", error)

    async def progress(self, number: int, total: int) -> None:
        if total > 1 and time.monotonic() - self.counted >= PROGRESS_SECONDS:
            self.counted = time.monotonic()
            await self.show(f"{SAVING} {number} of {total}")


class Chat:
    def __init__(self, session: aiohttp.ClientSession, store: Store, folders: dict, limit: int,
                 allowed: frozenset[int]):
        self.session, self.store, self.folders, self.limit = session, store, folders, limit
        self.waiting: dict[str, tuple[Message, list[tuple[str, str]], str, list[str]]] = {}
        # Separate, so that slow Pixiv downloads never hold up X.
        self.slots = {"x": asyncio.Semaphore(2), "pixiv": asyncio.Semaphore(2)}
        self.pairing = Pairing()

        self.router = router = Router()
        router.message.outer_middleware(OnlyAllowed(allowed))
        router.callback_query.outer_middleware(OnlyAllowed(allowed))
        router.message.register(self.help, CommandStart())
        router.message.register(self.help, Command("help"))
        router.message.register(self.settings, Command("settings"))
        router.message.register(self.tags, Command("tags"))
        router.message.register(self.add_tag, Command("addtag"))
        router.message.register(self.link)
        router.callback_query.register(self.toggle, F.data.startswith("to:"))
        router.callback_query.register(self.set_mode, F.data.startswith("mode:"))
        router.callback_query.register(self.tag_button, F.data.startswith("tag:"))
        router.callback_query.register(self.answer_tag, F.data.startswith("ask:"))
        router.callback_query.register(self.nothing)

    async def help(self, message: Message) -> None:
        await message.answer(HELP)

    async def nothing(self, query: CallbackQuery) -> None:
        await query.answer()

    # Links

    @staticmethod
    def read(message: Message) -> tuple[list[tuple[str, str]], str]:
        """The posts a message links to, and the words that may be a tag."""
        posts, text = parse(message.text or message.caption or "")
        for entity in message.entities or message.caption_entities or []:
            if entity.url:
                posts += [p for p in parse(entity.url)[0] if p not in posts]
        return posts, "" if message.forward_origin else text  # forwarded words are someone else's

    async def link(self, message: Message, bot: Bot) -> None:
        posts, text = self.read(message)
        if not (posts and text and match(text, self.store.tags).tag) and (posts or text):
            other, ours = await self.pairing.meet(message, bool(posts), PAIR_SECONDS)
            if not ours:
                return
            if other and posts:
                text = self.read(other)[1]
            elif other:
                message, posts = other, self.read(other)[0]
        if not posts:
            await message.answer("Send me an X or Pixiv link, with a tag if you like. /help shows how.")
            return
        if not text:
            await self.save(bot, message, posts, None)
            return
        found = match(text, self.store.tags)
        if found.tag:
            await self.save(bot, message, posts, found.tag)
            return
        await self.ask_tag(message, posts, text, found.suggestions[:4])

    async def ask_tag(self, message: Message, posts: list[tuple[str, str]], text: str, suggestions: list[str]) -> None:
        token = secrets.token_hex(4)
        self.waiting[token] = (message, posts, text, suggestions)
        while len(self.waiting) > 100:
            del self.waiting[next(iter(self.waiting))]
        rows = [[button(f"🏷 {tag}", f"ask:{token}:{n}")] for n, tag in enumerate(suggestions)]
        name = safe_folder(text.lstrip("#"))
        if key(name):
            rows.append([button(f"➕ New tag: {name}", f"ask:{token}:new")])
        rows.append([button("Usual folder", f"ask:{token}:usual"), button("Cancel", f"ask:{token}:cancel")])
        await message.reply(f"I don't know the tag “{escape(text[:200])}”. Where should this go?",
                            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

    async def answer_tag(self, query: CallbackQuery, bot: Bot) -> None:
        _, token, choice = query.data.split(":")
        await query.answer()
        waiting = self.waiting.pop(token, None)
        if not waiting:
            await query.message.edit_text("This question has expired. Please send the link again.")
            return
        message, posts, text, suggestions = waiting
        if choice == "cancel":
            await query.message.edit_text("Cancelled.")
            return
        if choice == "new":
            tag = self.store.add_tag(text)
        else:
            tag = None if choice == "usual" else suggestions[int(choice)]
        await query.message.edit_text(f"🏷 {escape(tag)}" if tag else "Usual folder")
        await self.save(bot, message, posts, tag)

    async def save(self, bot: Bot, message: Message, posts: list[tuple[str, str]], tag: str | None) -> None:
        await asyncio.gather(*(self.save_from(site, bot, message, posts, tag) for site in self.slots))

    async def save_from(self, site: str, bot: Bot, message: Message, posts: list[tuple[str, str]],
                        tag: str | None) -> None:
        """Save one message's posts from one site, one after another."""
        numbers = [number for where, number in posts if where == site]
        if not numbers:
            return
        slot = self.slots[site]
        holding = not slot.locked()
        if holding:
            await slot.acquire()  # free, so this does not wait
        try:
            queue = [(number, Status(message)) for number in numbers]
            for n, (_, status) in enumerate(queue):
                await status.show(SAVING if holding and n == 0 else WAITING)
            for number, status in queue:
                if not holding:
                    await slot.acquire()
                    holding = True
                    await status.show(SAVING)
                try:
                    text = await self.save_one(bot, message, site, number, tag, status.progress)
                except Exception:
                    log.exception("saving %s %s failed", site, number)
                    text = "⚠️ Something went wrong. The bot's log has the details."
                slot.release()
                holding = False
                await status.show(text)
        finally:
            if holding:
                slot.release()

    async def save_one(self, bot: Bot, message: Message, site: str, post_id: str, tag: str | None,
                       progress) -> str:
        """Save one post and return what to tell the user; empty if the files speak for themselves."""
        try:
            post = await fetch_post(self.session, site, post_id)
        except PostNotFound:
            return "⚠️ I can't find this post. It may be deleted or private."
        except RelayDown:
            return "⚠️ FxTwitter and VxTwitter are both not answering. Please try again later."
        except PixivDown:
            return "⚠️ Pixiv is not answering as expected. Please try again later."
        except AnimationsOff:
            return "⚠️ This is a Pixiv animation, and animations are turned off on the server."
        except NeedsLogin:
            return "⚠️ Pixiv only shows this post after signing in, so I can't save it."
        if not post.media:
            return "This post has no images or videos."
        telegram = TelegramChat(bot, message.chat.id, message.message_id, self.limit)
        report = await save_post(post, tag, self.store, self.folders, telegram, downloader(self.session),
                                 progress)
        return self.describe(report)

    @staticmethod
    def describe(report: Report) -> str:
        lines = [
            f"✅ {count} {'file' if count == 1 else 'files'} → {NAMES[place]}: {escape(folder)}"
            for (place, folder), count in report.saved.items() if place != "telegram"
        ]
        return "\n".join(lines + [f"⚠️ {escape(error)}" for error in report.errors])

    # Settings

    def settings_menu(self) -> InlineKeyboardMarkup:
        def mark(on: bool, name: str) -> str:
            return f"✅ {name}" if on else name

        rows = []
        for kind, title in (("image", "🖼 Images go to"), ("video", "🎬 Videos and GIFs go to")):
            chosen = self.store.destinations(kind)
            rows.append([button(title, "title")])
            rows.append([button(mark(d in chosen, NAMES[d]), f"to:{kind}:{d}") for d in DESTINATIONS])
        for kind, title in (("image", "🖼 Images in Telegram"), ("video", "🎬 Videos in Telegram")):
            modes = [button(mark(m == self.store.mode(kind), MODE_NAMES[m]), f"mode:{kind}:{m}") for m in MODES[kind]]
            rows.append([button(title, "title")])
            rows += [modes[n:n + 2] for n in range(0, len(modes), 2)]
        rows.append([button(f"🏷 Tags ({len(self.store.tags)})", "tag:list")])
        return InlineKeyboardMarkup(inline_keyboard=rows)

    async def settings(self, message: Message) -> None:
        await message.answer("<b>Settings</b>\nTap to change. Several places can be on at once.",
                             reply_markup=self.settings_menu())

    async def toggle(self, query: CallbackQuery) -> None:
        _, kind, place = query.data.split(":")
        usable = place == "telegram" or place in self.folders
        if not usable and place not in self.store.destinations(kind):
            await query.answer(f"{NAMES[place]} is not set up on the server. See the README.", show_alert=True)
        elif not self.store.toggle(kind, place):
            await query.answer("At least one place has to stay on.", show_alert=True)
        else:
            await query.answer()
            await query.message.edit_reply_markup(reply_markup=self.settings_menu())

    async def set_mode(self, query: CallbackQuery) -> None:
        _, kind, mode = query.data.split(":")
        await query.answer()
        if self.store.mode(kind) != mode:
            self.store.set_mode(kind, mode)
            await query.message.edit_reply_markup(reply_markup=self.settings_menu())

    # Tags

    def tag_list(self) -> tuple[str, InlineKeyboardMarkup | None]:
        tags = sorted(self.store.tags, key=key)
        if not tags:
            return "You have no tags yet. Add one with <code>/addtag fatih terim</code>", None
        rows = [[button(f"🏷 {tag}", f"tag:ask:{tag_code(tag)}")] for tag in tags[:90]]
        return "<b>Tags</b>\nTap one to remove it.", InlineKeyboardMarkup(inline_keyboard=rows)

    async def tags(self, message: Message) -> None:
        text, menu = self.tag_list()
        await message.answer(text, reply_markup=menu)

    async def add_tag(self, message: Message, command: CommandObject) -> None:
        try:
            tag = self.store.add_tag(command.args or "")
        except ValueError:
            await message.answer("Write the tag after the command: <code>/addtag fatih terim</code>")
            return
        await message.answer(f"🏷 {escape(tag)} is ready.")

    async def tag_button(self, query: CallbackQuery) -> None:
        action, _, code = query.data.removeprefix("tag:").partition(":")
        tag = next((t for t in self.store.tags if tag_code(t) == code), None)
        await query.answer()
        if action == "ask" and tag:
            await query.message.edit_text(
                f"Remove the tag “{escape(tag)}”? Files already saved stay where they are.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [button("Remove", f"tag:remove:{code}"), button("Keep", "tag:list")]]))
            return
        if action == "remove" and tag:
            self.store.remove_tag(tag)
        text, menu = self.tag_list()
        await query.message.edit_text(text, reply_markup=menu)

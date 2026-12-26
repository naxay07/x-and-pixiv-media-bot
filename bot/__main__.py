import asyncio
import logging
import os
import sys
import tempfile
from pathlib import Path

import aiohttp
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.utils.token import TokenValidationError

from .chat import COMMANDS, Chat
from .config import Config, ConfigError
from .destinations import LocalFolder, Nextcloud
from .settings import Store
from .telegram_out import MB


def check_writable(folder: Path) -> None:
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=folder):
            pass
    except OSError as error:
        raise ConfigError(f"Cannot write to {folder} as user {os.getuid()}: {error.strerror}. "
                          "See “Folder permissions” in the README.") from None


async def run(config: Config) -> None:
    check_writable(config.data_folder)
    if config.local_folder:
        check_writable(config.local_folder)

    server = {"api": TelegramAPIServer.from_base(config.api_url)} if config.api_url else {}
    try:
        bot = Bot(config.token, AiohttpSession(**server), DefaultBotProperties(parse_mode="HTML"))
    except TokenValidationError:
        raise ConfigError("TELEGRAM_BOT_TOKEN does not look like a bot token.") from None

    async with aiohttp.ClientSession() as session, bot:
        folders = {}
        if config.nextcloud:
            folders["nextcloud"] = Nextcloud(config.nextcloud, session)
        if config.local_folder:
            folders["local"] = LocalFolder(config.local_folder)
        try:
            store = Store(config.data_folder / "settings.json", {next(iter(folders), "telegram")}, {"telegram"})
        except ValueError as error:
            raise ConfigError(f"{config.data_folder / 'settings.json'} is damaged: {error}") from None

        # Telegram's own server takes 50 MB per upload, a self-hosted one 2000 MB.
        chat = Chat(session, store, folders, (2000 if config.api_url else 50) * MB, config.allowed)
        dispatcher = Dispatcher()
        dispatcher.include_router(chat.router)
        try:
            await bot.set_my_commands(COMMANDS)
        except TelegramUnauthorizedError:
            raise ConfigError("Telegram refused TELEGRAM_BOT_TOKEN.") from None
        if not config.allowed:
            logging.warning("ALLOWED_USER_IDS is empty: the bot only tells people their ID.")
        await dispatcher.start_polling(bot, allowed_updates=["message", "callback_query"])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        asyncio.run(run(Config.from_env(os.environ)))
    except ConfigError as error:
        sys.exit(f"Setup problem: {error}")


if __name__ == "__main__":
    main()

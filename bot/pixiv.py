"""Look a post up on Pixiv, without an account."""

import json
import logging
from urllib.parse import urlsplit

import aiohttp

from . import ugoira
from .posts import Media, Post, PostNotFound

API = "https://www.pixiv.net/ajax/illust/{}"
SITE = "https://www.pixiv.net/"
HEADERS = {"User-Agent": "x-media-bot/1.0", "Referer": SITE}
EXTENSIONS = {"jpg", "jpeg", "png", "gif", "webp"}
ANIMATION = 2

log = logging.getLogger(__name__)


class PixivDown(Exception):
    pass


class NeedsLogin(Exception):
    pass


class AnimationsOff(Exception):
    pass


def _checked(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != "i.pximg.net":
        raise ValueError(f"unexpected media address: {url}")
    return url


def _image(page: dict, position: int) -> Media:
    url = page["urls"]["original"]
    if not url:
        raise NeedsLogin
    ext = _checked(url).rpartition(".")[2].lower()
    if ext not in EXTENSIONS:
        raise ValueError(f"unexpected file type: {url}")
    return Media("image", (url,), ext, position, width=page.get("width"), height=page.get("height"), referer=SITE)


async def _get(session: aiohttp.ClientSession, path: str):
    async with session.get(API.format(path), headers=HEADERS, timeout=aiohttp.ClientTimeout(total=20)) as reply:
        if reply.status == 404:
            raise PostNotFound
        if reply.status != 200:
            raise ValueError(f"answered {reply.status}")
        return json.loads(await reply.text())["body"]


async def fetch_post(session: aiohttp.ClientSession, illust_id: str) -> Post:
    try:
        data = await _get(session, illust_id)
        if not data["urls"]["original"]:
            raise NeedsLogin
        if data["illustType"] == ANIMATION:
            if not ugoira.available():
                raise AnimationsOff
            meta = await _get(session, f"{illust_id}/ugoira_meta")
            frames = tuple((str(f["file"]), int(f["delay"])) for f in meta["frames"])
            media = [Media("video", (_checked(meta["originalSrc"]),), "mp4", 1, gif=True, referer=SITE, frames=frames,
                           width=data.get("width"), height=data.get("height"))]
        elif data["pageCount"] > 1:
            media = [_image(p, n) for n, p in enumerate(await _get(session, f"{illust_id}/pages"), 1)]
        else:
            media = [_image(data, 1)]
        return Post(data["userName"], illust_id, media, "pixiv", data["title"])
    except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError) as error:
        log.warning("Pixiv %s failed: %r", illust_id, error)
        raise PixivDown from error

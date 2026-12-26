"""Look a post up through FxTwitter, with VxTwitter as the backup."""

import json
import logging
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

import aiohttp

FX_URL = "https://api.fxtwitter.com/i/status/{}"
VX_URL = "https://api.vxtwitter.com/Twitter/status/{}"
HEADERS = {"User-Agent": "x-media-bot/1.0"}
EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif", "mp4"}

log = logging.getLogger(__name__)


class PostNotFound(Exception):
    pass


class RelayDown(Exception):
    pass


@dataclass(frozen=True)
class Media:
    kind: str  # "image" or "video"
    urls: tuple[str, ...]  # best first
    ext: str
    position: int  # place in the post, from 1
    gif: bool = False
    width: int | None = None
    height: int | None = None
    duration: int | None = None


@dataclass
class Post:
    handle: str
    id: str
    media: list[Media] = field(default_factory=list)


def _checked(url: str) -> str:
    """Relays are third parties, so only ever fetch from X's own media servers."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not (parts.hostname or "").endswith(".twimg.com"):
        raise ValueError(f"unexpected media address: {url}")
    return url


def _image_urls(url: str) -> tuple[tuple[str, ...], str]:
    parts = urlsplit(_checked(url))
    base, dot, ext = parts.path.rpartition(".")
    if not dot:
        base, ext = parts.path, parse_qs(parts.query).get("format", ["jpg"])[0]
    path = f"https://{parts.hostname}{base}.{ext}"
    return (f"{path}?name=orig", f"{path}?name=4096x4096"), ext


def _pixels(url: str) -> int:
    size = re.search(r"/(\d+)x(\d+)/", url)
    return int(size[1]) * int(size[2]) if size else 0


def _media(kind: str, url: str, position: int, variants=(), width=None, height=None, seconds=None) -> Media:
    if kind in ("photo", "image"):
        urls, ext = _image_urls(url)
        kind = "image"
    else:
        mp4 = [v for v in variants if v.get("content_type") == "video/mp4"]
        if mp4:
            url = max(mp4, key=lambda v: (_pixels(v["url"]), v.get("bitrate") or 0))["url"]
        urls, ext = (_checked(url),), urlsplit(url).path.rpartition(".")[2]
    if ext not in EXTENSIONS:
        raise ValueError(f"unexpected file type: {url}")
    return Media("image" if kind == "image" else "video", urls, ext, position, kind == "gif",
                 width, height, round(seconds) if seconds else None)


def _post(handle: str, status_id: str, media: list[Media]) -> Post:
    if not re.fullmatch(r"\w{1,20}", handle, re.ASCII) or not re.fullmatch(r"\d{1,20}", status_id, re.ASCII):
        raise ValueError("unexpected handle or post number")
    return Post(handle, status_id, media)


def parse_fx(data: dict) -> Post:
    tweet = data["tweet"]
    items = [m for m in (tweet.get("media") or {}).get("all", []) if m["type"] in ("photo", "video", "gif")]
    if not items and tweet.get("quote"):
        return parse_fx({"tweet": tweet["quote"] | {"quote": None}})
    return _post(tweet["author"]["screen_name"], str(tweet["id"]), [
        _media(m["type"], m["url"], n, m.get("variants") or (), m.get("width"), m.get("height"), m.get("duration"))
        for n, m in enumerate(items, 1)
    ])


def parse_vx(data: dict) -> Post:
    items = [m for m in data.get("media_extended") or [] if m["type"] in ("image", "video", "gif")]
    if not items and data.get("qrt"):
        return parse_vx(data["qrt"] | {"qrt": None})
    return _post(data["user_screen_name"], str(data["tweetID"]), [
        _media(m["type"], m["url"], n, (), (m.get("size") or {}).get("width"), (m.get("size") or {}).get("height"),
               (m.get("duration_millis") or 0) / 1000)
        for n, m in enumerate(items, 1)
    ])


async def fetch_post(session: aiohttp.ClientSession, status_id: str) -> Post:
    missing = False
    for url, parse in ((FX_URL, parse_fx), (VX_URL, parse_vx)):
        try:
            async with session.get(url.format(status_id), headers=HEADERS,
                                   timeout=aiohttp.ClientTimeout(total=20)) as reply:
                missing = missing or reply.status == 404
                if reply.status == 200:
                    return parse(json.loads(await reply.text()))
                log.warning("%s answered %s", url.format(status_id), reply.status)
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, TypeError, AttributeError) as error:
            log.warning("%s failed: %r", url.format(status_id), error)
    raise PostNotFound if missing else RelayDown

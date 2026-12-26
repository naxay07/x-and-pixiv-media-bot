"""Download one file, carrying on where it stopped if the connection stalls."""

import asyncio
import logging
from pathlib import Path

import aiohttp

from .destinations import SaveError
from .posts import Media
from .ugoira import to_mp4

HEADERS = {"User-Agent": "x-media-bot/1.0", "Accept-Encoding": "identity"}
TYPES = ("image/", "video/", "application/zip")
STALL_SECONDS = 60  # without any data; slow is fine, Pixiv often sends 20-50 KB/s outside Japan
RETRY_WAITS = (2, 10, 30)
BUSY = (429, 500, 502, 503, 504)

log = logging.getLogger(__name__)


class TooBig(Exception):
    pass


class TryAgain(Exception):
    pass


def downloader(session: aiohttp.ClientSession):
    async def attempt(url: str, headers: dict, path: Path, max_bytes: int | None) -> None:
        """Fetch what `path` does not have yet."""
        have = path.stat().st_size if path.exists() else 0
        if have:
            headers = headers | {"Range": f"bytes={have}-"}
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=STALL_SECONDS)
        async with session.get(url, headers=headers, timeout=timeout, allow_redirects=False) as reply:
            if reply.status in BUSY:
                raise TryAgain(f"the site answered {reply.status}")
            if have and reply.status != 200:
                begins = reply.headers.get("Content-Range", "").startswith(f"bytes {have}-")
                if reply.status != 206 or not begins:
                    path.unlink()
                    raise TryAgain(f"the site answered {reply.status} when resuming")
            elif reply.status != 200 or not reply.content_type.startswith(TYPES):
                raise SaveError(f"the site answered {reply.status} ({reply.content_type})")
            else:
                have = 0
            if max_bytes and have + (reply.content_length or 0) > max_bytes:
                raise TooBig
            with path.open("ab" if have else "wb") as file:
                async for chunk in reply.content.iter_chunked(1 << 18):
                    have += len(chunk)
                    if max_bytes and have > max_bytes:
                        raise TooBig
                    file.write(chunk)
            if not have:
                raise TryAgain("the site sent an empty file")

    async def download(media: Media, path: Path, max_bytes: int | None = None) -> None:
        headers = HEADERS | ({"Referer": media.referer} if media.referer else {})
        problem = "no address"
        for url in media.urls:
            path.unlink(missing_ok=True)
            for wait in (*RETRY_WAITS, None):
                try:
                    await attempt(url, headers, path, max_bytes)
                    return
                except SaveError as error:
                    problem = str(error)
                    break
                except TimeoutError:
                    problem = "the connection stalled"
                except TryAgain as error:
                    problem = str(error)
                except aiohttp.ClientError as error:
                    problem = f"the connection broke ({type(error).__name__})"
                if wait is not None:
                    log.info("%s: %s, trying again in %s s", path.name, problem, wait)
                    await asyncio.sleep(wait)
        raise SaveError(f"download failed: {problem}")

    async def fetch(media: Media, path: Path, max_bytes: int | None = None) -> None:
        if not media.frames:
            await download(media, path, max_bytes)
            return
        archive = path.with_name("frames.zip")
        await download(media, archive)
        try:
            await to_mp4(archive, media.frames, path)
        finally:
            archive.unlink()

    return fetch

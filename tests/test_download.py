import asyncio

import pytest
from aiohttp import web

from bot import download
from bot.destinations import SaveError
from bot.download import TooBig, downloader
from bot.posts import Media
from test_media import serving

DATA = bytes(range(256)) * 4000  # about 1 MB


class Site:
    """Serves DATA, but misbehaves on the first answers as told: a status, or "cut" / "stall" halfway."""

    def __init__(self, *troubles, resumes=True):
        self.troubles, self.resumes, self.ranges = list(troubles), resumes, []

    async def handle(self, request):
        wanted = request.headers.get("Range")
        self.ranges.append(wanted)
        trouble = self.troubles.pop(0) if self.troubles else None
        if isinstance(trouble, int):
            return web.Response(status=trouble)
        if wanted and self.resumes == "refuses":
            return web.Response(status=403)
        start = int(wanted.removeprefix("bytes=").rstrip("-")) if wanted and self.resumes else 0
        body = DATA[start:]
        reply = web.StreamResponse(status=206 if start else 200, headers={
            "Content-Type": "image/png", "Content-Length": str(len(body))})
        if start:
            reply.headers["Content-Range"] = f"bytes {start}-{len(DATA) - 1}/{len(DATA)}"
        await reply.prepare(request)
        if trouble:
            await reply.write(body[:len(body) // 2])
            if trouble == "stall":
                await asyncio.sleep(1)
            request.transport.close()
            return reply
        await reply.write(body)
        return reply


def get(site, tmp_path, monkeypatch, urls=1, max_bytes=None):
    monkeypatch.setattr(download, "RETRY_WAITS", (0, 0, 0))
    monkeypatch.setattr(download, "STALL_SECONDS", 0.3)

    async def run():
        async with serving(site.handle) as (url, session):
            media = Media("image", tuple(f"{url}/{n}" for n in range(urls)), "png", 1)
            await downloader(session)(media, tmp_path / "f", max_bytes)
    asyncio.run(run())
    return (tmp_path / "f").read_bytes()


@pytest.mark.parametrize("trouble", ["cut", "stall"])
def test_interrupted_download_continues_where_it_stopped(tmp_path, monkeypatch, trouble):
    site = Site(trouble, trouble)
    assert get(site, tmp_path, monkeypatch) == DATA
    assert site.ranges[0] is None and len(site.ranges) == 3
    assert all(r and r != "bytes=0-" for r in site.ranges[1:])


@pytest.mark.parametrize("resumes", [False, "refuses"])
def test_starts_over_when_the_site_cannot_resume(tmp_path, monkeypatch, resumes):
    assert get(Site("cut", resumes=resumes), tmp_path, monkeypatch) == DATA


@pytest.mark.parametrize("status", [429, 503])
def test_busy_site_is_tried_again(tmp_path, monkeypatch, status):
    assert get(Site(status, status), tmp_path, monkeypatch) == DATA


def test_missing_file_is_not_tried_again(tmp_path, monkeypatch):
    site = Site(404, 404, 404, 404, 404)
    with pytest.raises(SaveError, match="404"):
        get(site, tmp_path, monkeypatch)
    assert len(site.ranges) == 1


def test_gives_up_in_the_end(tmp_path, monkeypatch):
    site = Site(*[503] * 9)
    with pytest.raises(SaveError, match="503"):
        get(site, tmp_path, monkeypatch)
    assert len(site.ranges) == 4


def test_next_address_does_not_continue_the_previous_file(tmp_path, monkeypatch):
    site = Site("cut", 404)
    assert get(site, tmp_path, monkeypatch, urls=2) == DATA
    assert site.ranges[1] and site.ranges[2] is None


def test_limit_counts_the_whole_file_when_resuming(tmp_path, monkeypatch):
    with pytest.raises(TooBig):
        get(Site(), tmp_path, monkeypatch, max_bytes=len(DATA) - 1)
    assert get(Site("cut"), tmp_path, monkeypatch, max_bytes=len(DATA)) == DATA

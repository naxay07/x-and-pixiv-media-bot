import asyncio
from contextlib import asynccontextmanager
from urllib.parse import unquote

import aiohttp
import pytest
from aiohttp import web

from bot import relay
from bot.config import NextcloudConfig
from bot.destinations import LocalFolder, Nextcloud, SaveError
from bot.download import TooBig
from bot.pipeline import save_post
from bot.posts import Media, Post, PostNotFound
from bot.relay import RelayDown, fetch_post, parse_fx, parse_vx
from bot.settings import Store

V = "https://video.twimg.com/ext_tw_video/1/pu/vid"
FX = {"code": 200, "tweet": {"id": "77", "author": {"screen_name": "nasa"}, "media": {"all": [
    {"type": "photo", "url": "https://pbs.twimg.com/media/AAA.jpg?name=orig", "width": 10, "height": 20},
    {"type": "video", "url": f"{V}/640x360/low.mp4?tag=1", "width": 1920, "height": 1080, "duration": 15.4,
     "variants": [
         {"url": f"{V}/pl/x.m3u8", "bitrate": 0, "content_type": "application/x-mpegURL"},
         {"url": f"{V}/1280x720/high.mp4?tag=1", "bitrate": 2000, "content_type": "video/mp4"},
         {"url": f"{V}/640x360/low.mp4?tag=1", "bitrate": 800, "content_type": "video/mp4"}]},
    {"type": "gif", "url": "https://gif.fxtwitter.com/tweet_video/G.gif",
     "variants": [{"url": "https://video.twimg.com/tweet_video/G.mp4", "content_type": "video/mp4"}]},
]}}}
VX = {"tweetID": "77", "user_screen_name": "nasa", "media_extended": [
    {"type": "image", "url": "https://pbs.twimg.com/media/AAA.jpg", "size": {"width": 10, "height": 20}},
    {"type": "video", "url": f"{V}/1280x720/high.mp4", "duration_millis": 15400, "size": {}}]}


def test_parse_fx():
    post = parse_fx(FX)
    assert (post.author, post.id) == ("nasa", "77")
    photo, video, gif = post.media
    assert photo.kind == "image" and photo.ext == "jpg"
    assert photo.urls[0] == "https://pbs.twimg.com/media/AAA.jpg?name=orig"
    assert video.kind == "video" and video.urls == (f"{V}/1280x720/high.mp4?tag=1",)
    assert (video.width, video.height, video.duration, video.position) == (1920, 1080, 15, 2)
    assert gif.kind == "video" and gif.gif and gif.ext == "mp4"


def test_parse_vx():
    photo, video = parse_vx(VX).media
    assert photo.urls[0] == "https://pbs.twimg.com/media/AAA.jpg?name=orig"
    assert video.urls == (f"{V}/1280x720/high.mp4",) and video.duration == 15


def test_quoted_media_is_used_when_the_post_has_none():
    quote = FX["tweet"]
    post = parse_fx({"code": 200, "tweet": {"id": "88", "author": {"screen_name": "me"}, "quote": quote}})
    assert (post.author, post.id) == ("nasa", "77")
    post = parse_vx({"tweetID": "88", "user_screen_name": "me", "media_extended": [], "qrt": VX})
    assert (post.author, post.id) == ("nasa", "77")


@pytest.mark.parametrize("url", ["https://evil.example/a.jpg", "http://pbs.twimg.com/a.jpg",
                                 "https://twimg.com.evil.example/a.jpg", "file:///etc/passwd"])
def test_media_outside_x_is_refused(url):
    with pytest.raises(ValueError):
        parse_vx({"tweetID": "1", "user_screen_name": "a", "media_extended": [{"type": "image", "url": url}]})


def test_bad_handle_is_refused():
    with pytest.raises(ValueError):
        parse_vx({"tweetID": "1", "user_screen_name": "../a", "media_extended": []})


@asynccontextmanager
async def serving(handler):
    app = web.Application(client_max_size=10**8)
    app.router.add_route("*", "/{path:.*}", handler)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    async with aiohttp.ClientSession() as session:
        try:
            yield f"http://127.0.0.1:{port}", session
        finally:
            await runner.cleanup()


def lookup(monkeypatch, fx, vx):
    async def handler(request):
        status, body = fx if request.path.startswith("/fx") else vx
        return web.json_response(body, status=status) if body else web.Response(text="<html>", status=status)

    async def run():
        async with serving(handler) as (url, session):
            monkeypatch.setattr(relay, "FX_URL", url + "/fx/{}")
            monkeypatch.setattr(relay, "VX_URL", url + "/vx/{}")
            return await fetch_post(session, "77")
    return asyncio.run(run())


def test_backup_relay_takes_over(monkeypatch):
    assert len(lookup(monkeypatch, (500, None), (200, VX)).media) == 2


def test_missing_post(monkeypatch):
    with pytest.raises(PostNotFound):
        lookup(monkeypatch, (404, {"code": 404}), (200, None))


def test_both_relays_down(monkeypatch):
    with pytest.raises(RelayDown):
        lookup(monkeypatch, (500, None), (200, None))


class FakeDav:
    """Enough WebDAV to notice missing folders and wrong passwords."""

    def __init__(self):
        self.folders, self.files = {"/remote.php/dav/files/u"}, {}

    async def handle(self, request):
        if request.headers.get("Authorization") != aiohttp.encode_basic_auth("u", "p"):
            return web.Response(status=401)
        path = unquote(request.raw_path)
        parent = path.rsplit("/", 1)[0]
        if parent not in self.folders:
            return web.Response(status=409)
        if request.method == "MKCOL":
            if path in self.folders:
                return web.Response(status=405)
            self.folders.add(path)
        elif request.method == "PUT":
            self.files[path] = await request.read()
        return web.Response(status=201)


def cloud(url, session, password="p"):
    return Nextcloud(NextcloudConfig(url, "u", password, "Pics/X", "Tags"), session)


def test_nextcloud(tmp_path):
    (tmp_path / "f").write_bytes(b"data")
    dav = FakeDav()

    async def run():
        async with serving(dav.handle) as (url, session):
            nc = cloud(url, session)
            assert await nc.save(tmp_path / "f", "@a-1.jpg", None) == "Pics/X"
            assert await nc.save(tmp_path / "f", "@a-1.jpg", "fatih ş #1") == "Tags/fatih ş #1"
            dav.folders = {"/remote.php/dav/files/u"}  # someone deleted the folders
            await nc.save(tmp_path / "f", "@a-2.jpg", None)
            with pytest.raises(SaveError, match="password"):
                await cloud(url, session, "wrong").save(tmp_path / "f", "@a-1.jpg", None)
    asyncio.run(run())
    base = "/remote.php/dav/files/u"
    assert dav.files == {f"{base}/Pics/X/@a-1.jpg": b"data", f"{base}/Tags/fatih ş #1/@a-1.jpg": b"data",
                         f"{base}/Pics/X/@a-2.jpg": b"data"}


def test_local_folder(tmp_path):
    (tmp_path / "f").write_bytes(b"data")
    local = LocalFolder(tmp_path / "out")
    asyncio.run(local.save(tmp_path / "f", "@a-1.jpg", None))
    asyncio.run(local.save(tmp_path / "f", "@a-1.jpg", "cats"))
    files = [str(p.relative_to(tmp_path / "out")) for p in (tmp_path / "out").rglob("*") if p.is_file()]
    assert sorted(files) == ["@a-1.jpg", "cats/@a-1.jpg"]


class Folder:
    def __init__(self, error=None):
        self.saved, self.error = [], error

    async def save(self, path, name, tag):
        if self.error:
            raise self.error
        assert path.read_bytes()
        self.saved.append((name, tag))
        return tag or "usual"


class Telegram:
    limit = 100

    def __init__(self):
        self.files, self.links = [], []

    async def send_files(self, post, items, modes):
        self.files += [(i.name, modes[i.media.kind]) for i in items if i.path.read_bytes()]

    async def send_link(self, url, preview=True):
        self.links.append(url)


POST = Post("nasa", "77", [
    Media("image", ("https://pbs.twimg.com/1",), "jpg", 1),
    Media("video", ("https://video.twimg.com/2",), "mp4", 2),
])


def save(tmp_path, image, video, tag=None, folders=None, mode="quick", post=POST, sizes=None):
    store = Store(tmp_path / "s.json", image, video)
    store.set_mode("video", mode)
    folders = {"nextcloud": Folder()} if folders is None else folders
    telegram, fetched = Telegram(), []

    async def fetch(media, path, max_bytes=None):
        fetched.append(media.position)
        if max_bytes and (sizes or {}).get(media.position, 1) > max_bytes:
            raise TooBig
        path.write_bytes(b"x")

    report = asyncio.run(save_post(post, tag, store, folders, telegram, fetch))
    return folders, telegram, fetched, report


def test_kinds_go_to_their_own_places(tmp_path):
    folders, telegram, _, report = save(tmp_path, {"nextcloud"}, {"telegram"})
    assert folders["nextcloud"].saved == [("@nasa-77-1.jpg", None)]
    assert telegram.files == [("@nasa-77-2.mp4", "quick")]
    assert not report.errors


def test_everything_everywhere_downloads_once(tmp_path):
    every = {"nextcloud", "local", "telegram"}
    folders, telegram, fetched, _ = save(tmp_path, every, every, "cats", {"nextcloud": Folder(), "local": Folder()})
    names = ["@nasa-77-1.jpg", "@nasa-77-2.mp4"]
    assert folders["nextcloud"].saved == folders["local"].saved == [(n, "cats") for n in names]
    assert [n for n, _ in telegram.files] == names
    assert fetched == [1, 2]


def test_tag_reaches_a_folder_even_if_only_telegram_is_chosen(tmp_path):
    folders, telegram, _, _ = save(tmp_path, {"telegram"}, {"telegram"}, "cats")
    assert len(folders["nextcloud"].saved) == 2 and len(telegram.files) == 2


def test_nextcloud_down_still_sends_to_telegram(tmp_path):
    both = {"nextcloud", "telegram"}
    _, telegram, _, report = save(tmp_path, both, both, folders={"nextcloud": Folder(SaveError("is down"))})
    assert len(telegram.files) == 2
    assert any("is down" in e for e in report.errors)


def test_destination_that_is_not_set_up_is_reported(tmp_path):
    _, _, _, report = save(tmp_path, {"local"}, {"telegram"}, folders={})
    assert any("not set up" in e for e in report.errors)


@pytest.mark.parametrize("mode, link", [
    ("fixupx", "https://d.fixupx.com/nasa/status/77/video/2"), ("vxtwitter", "https://vxtwitter.com/nasa/status/77")])
def test_video_links_need_no_download(tmp_path, mode, link):
    _, telegram, fetched, _ = save(tmp_path, {"nextcloud"}, {"telegram"}, mode=mode)
    assert telegram.links == [link]
    assert fetched == [1]


def test_video_link_and_nextcloud_together(tmp_path):
    folders, telegram, _, _ = save(tmp_path, {"nextcloud"}, {"nextcloud", "telegram"}, mode="fixupx")
    assert len(folders["nextcloud"].saved) == 2
    assert telegram.links and not telegram.files


def test_too_big_for_telegram_gives_the_direct_link(tmp_path):
    _, telegram, _, _ = save(tmp_path, {"nextcloud"}, {"telegram"}, sizes={2: 101})
    assert telegram.links == ["https://video.twimg.com/2"] and not telegram.files


def test_too_big_pixiv_file_gives_the_post_link(tmp_path):
    post = Post("a", "5", [Media("image", ("https://i.pximg.net/1",), "png", 1)], "pixiv", "t")
    _, telegram, _, _ = save(tmp_path, {"telegram"}, {"telegram"}, post=post, sizes={1: 101})
    assert telegram.links == ["https://www.pixiv.net/artworks/5"]

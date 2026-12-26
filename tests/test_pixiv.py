import asyncio
import io
import json
import shutil
import subprocess
import zipfile

import pytest
from aiohttp import web

from bot import pixiv
from bot.destinations import SaveError
from bot.pixiv import AnimationsOff, NeedsLogin, PixivDown, fetch_post
from bot.posts import PostNotFound
from bot.ugoira import to_mp4
from test_media import serving

ORIGINAL = "https://i.pximg.net/img-original/img/2026/12/13/18/59/11/5_p{}.png"
ZIP = "https://i.pximg.net/img-zip-ugoira/img/2026/12/24/5_ugoira1920x1080.zip"


def body(**extra):
    return {"title": "commission", "userName": "LOWRISE", "illustType": 0, "pageCount": 1, "width": 1800,
            "height": 1000, "urls": {"original": ORIGINAL.format(0)}} | extra


def lookup(monkeypatch, answers):
    async def handler(request):
        status, content = answers[request.path.removeprefix("/5") or "/"]
        return web.json_response({"error": status != 200, "body": content}, status=status)

    async def run():
        async with serving(handler) as (url, session):
            monkeypatch.setattr(pixiv, "API", url + "/{}")
            return await fetch_post(session, "5")
    return asyncio.run(run())


def test_single_image(monkeypatch):
    post = lookup(monkeypatch, {"/": (200, body())})
    [media] = post.media
    assert post.file_name(media) == "LOWRISE - 5 - commission.png"
    assert post.url == "https://www.pixiv.net/artworks/5"
    assert media.urls == (ORIGINAL.format(0),) and media.referer == "https://www.pixiv.net/"
    assert (media.kind, media.width, media.height) == ("image", 1800, 1000)


def test_several_pages(monkeypatch):
    pages = [{"urls": {"original": ORIGINAL.format(n)}, "width": 1, "height": 2} for n in range(3)]
    post = lookup(monkeypatch, {"/": (200, body(pageCount=3)), "/pages": (200, pages)})
    assert [post.file_name(m) for m in post.media] == [f"LOWRISE - 5 - commission - {n}.png" for n in (1, 2, 3)]


def test_animation(monkeypatch):
    monkeypatch.setattr(pixiv.ugoira, "available", lambda: True)
    meta = {"originalSrc": ZIP, "frames": [{"file": "000000.jpg", "delay": 100}, {"file": "000001.jpg", "delay": 60}]}
    [media] = lookup(monkeypatch, {"/": (200, body(illustType=2)), "/ugoira_meta": (200, meta)}).media
    assert (media.kind, media.ext, media.gif, media.urls) == ("video", "mp4", True, (ZIP,))
    assert media.frames == (("000000.jpg", 100), ("000001.jpg", 60))


def test_animations_turned_off(monkeypatch):
    monkeypatch.setattr(pixiv.ugoira, "available", lambda: False)
    with pytest.raises(AnimationsOff):
        lookup(monkeypatch, {"/": (200, body(illustType=2))})
    assert lookup(monkeypatch, {"/": (200, body())}).media  # still images are unaffected


@pytest.mark.parametrize("answer, error", [
    ((404, []), PostNotFound), ((500, []), PixivDown), ((403, []), PixivDown),
    ((200, body(urls={"original": None})), NeedsLogin),
    ((200, body(urls={"original": "https://evil.example/a.png"})), PixivDown),
])
def test_problems(monkeypatch, answer, error):
    with pytest.raises(error):
        lookup(monkeypatch, {"/": answer})


def make_zip(path, count, size="33x21"):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc=s={size}", "-frames:v", str(count),
                          "-f", "image2pipe", "-c:v", "mjpeg", "-"], capture_output=True, check=True).stdout
    images = [b"\xff\xd8" + part for part in raw.split(b"\xff\xd8")[1:]]
    with zipfile.ZipFile(path, "w") as archive:
        for n, image in enumerate(images):
            archive.writestr(f"{n:06}.jpg", image)


needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is not installed")


@needs_ffmpeg
def test_animation_keeps_its_timing(tmp_path):
    make_zip(tmp_path / "a.zip", 4)
    delays = (100, 30, 250, 70)
    asyncio.run(to_mp4(tmp_path / "a.zip", tuple((f"{n:06}.jpg", d) for n, d in enumerate(delays)), tmp_path / "a.mp4"))
    info = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "frame=pts_time:stream=width,height,pix_fmt:format=duration",
         "-of", "json", tmp_path / "a.mp4"], capture_output=True, check=True).stdout)
    assert [round(float(f["pts_time"]) * 1000) for f in info["frames"]] == [0, 100, 130, 380, 450]
    assert abs(float(info["format"]["duration"]) - 0.45) < 0.005
    [stream] = info["streams"]
    assert (stream["width"], stream["height"], stream["pix_fmt"]) == (34, 22, "yuv420p")


def test_broken_animation_is_reported(tmp_path):
    (tmp_path / "a.zip").write_bytes(b"not a zip")
    with pytest.raises(SaveError):
        asyncio.run(to_mp4(tmp_path / "a.zip", (("000000.jpg", 100),), tmp_path / "a.mp4"))


def test_frame_names_cannot_leave_the_folder(tmp_path):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("../x.jpg", b"x")
    (tmp_path / "a.zip").write_bytes(data.getvalue())
    with pytest.raises(SaveError):
        asyncio.run(to_mp4(tmp_path / "a.zip", (("../x.jpg", 100),), tmp_path / "a.mp4"))
    assert not (tmp_path.parent / "x.jpg").exists()

import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from aiohttp import web

from bot import chat
from bot.__main__ import run
from bot.config import Config
from bot.posts import Media, Post, PostNotFound
from fake_telegram import FakeTelegram

IMAGE = Media("image", ("https://pbs.twimg.com/1",), "jpg", 1)
VIDEO = Media("video", ("https://video.twimg.com/2",), "mp4", 2, width=4, height=2, duration=3)
GIF = Media("video", ("https://video.twimg.com/3",), "mp4", 1, gif=True)
LINK = "https://x.com/nasa/status/77"


class Bot(FakeTelegram):
    async def until(self, check):
        for _ in range(300):
            if check():
                return
            await asyncio.sleep(0.01)
        raise AssertionError(self.calls)

    async def reply(self, text):
        await self.until(lambda: any(text in f.get("text", "") for f in self.named("sendMessage", "editMessageText")))


@pytest.fixture
def play(tmp_path, monkeypatch):
    def go(scenario, media=(IMAGE, VIDEO), sizes=None, before=None, **env):
        async def fetch_post(session, site, status_id):
            if status_id == "404":
                raise PostNotFound
            return Post("nasa", status_id, list(media), site, "moon")

        async def fetch(item, path, max_bytes=None):
            if before:
                await before(path.name)
            with path.open("wb") as file:
                file.truncate((sizes or {}).get(item.position, 10))

        monkeypatch.setattr(chat, "PAIR_SECONDS", 0.3)
        monkeypatch.setattr(chat, "PROGRESS_SECONDS", 0, raising=False)
        monkeypatch.setattr(chat, "fetch_post", fetch_post)
        monkeypatch.setattr(chat, "downloader", lambda session: fetch)

        async def main():
            telegram = Bot()
            runner = web.AppRunner(telegram.app())
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            port = site._server.sockets[0].getsockname()[1]
            config = Config.from_env({"TELEGRAM_BOT_TOKEN": "1:abc", "ALLOWED_USER_IDS": "5",
                                      "DATA_FOLDER": str(tmp_path / "data"), "LOCAL_FOLDER": str(tmp_path / "out"),
                                      "TELEGRAM_API_URL": f"http://127.0.0.1:{port}"} | env)
            task = asyncio.create_task(run(config))
            try:
                await telegram.until(lambda: telegram.named("setMyCommands") or task.done())
                await scenario(telegram)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                await runner.cleanup()
        asyncio.run(main())
        return sorted(str(p.relative_to(tmp_path / "out")) for p in (tmp_path / "out").rglob("*") if p.is_file())
    return go


def test_link_saves_image_and_sends_video(play):
    async def scenario(t):
        t.say(LINK)
        await t.reply("Local folder")
        [video] = t.named("sendVideo")
        assert video["width"] == "4" and video["supports_streaming"] == "true"
        assert ("@nasa-77-2.mp4", 10) in video.values()
    assert play(scenario) == ["@nasa-77-1.jpg"]


def test_unknown_tag_becomes_a_folder_then_typos_work(play):
    async def scenario(t):
        t.say(f"{LINK} fatih terim")
        await t.reply("fatih terim")
        assert not t.named("sendVideo")
        t.press(t.button("New tag"))
        await t.until(lambda: t.named("sendVideo"))
        t.say("ft https://x.com/nasa/status/78")
        await t.until(lambda: len(t.named("sendVideo")) == 2)
        t.say("https://x.com/nasa/status/79 fatıh trim")
        await t.until(lambda: len(t.named("sendVideo")) == 3)
        await asyncio.sleep(0.1)
    files = play(scenario)
    assert files == sorted(f"fatih terim/@nasa-{i}-{n}" for i in (77, 78, 79) for n in ("1.jpg", "2.mp4"))


def test_usual_folder_and_cancel_buttons(play):
    async def scenario(t):
        t.say(f"{LINK} lovely picture")
        await t.reply("lovely picture")
        t.press(t.button("Usual folder"))
        await t.until(lambda: t.named("sendVideo"))
        t.say("https://x.com/nasa/status/78 lovely picture")
        await t.until(lambda: len([f for f in t.named("sendMessage") if "lovely" in f["text"]]) == 2)
        t.press(t.button("Cancel"))
        await t.reply("Cancelled")
    assert play(scenario) == ["@nasa-77-1.jpg"]


def test_settings_buttons(play):
    async def scenario(t):
        t.say("/settings")
        await t.until(lambda: t.named("sendMessage"))
        t.press("to:image:telegram")
        t.press("to:image:local")
        t.press("mode:image:file")
        t.press("mode:video:fixupx")
        await t.until(lambda: len(t.named("editMessageReplyMarkup")) == 4)
        t.press("to:video:nextcloud")
        await t.until(lambda: any("not set up" in f.get("text", "") for f in t.named("answerCallbackQuery")))
        t.say(LINK)
        await t.reply("https://d.fixupx.com/nasa/status/77/video/2")
        [document] = t.named("sendDocument")
        assert document["disable_content_type_detection"] == "true"
        assert not t.named("sendVideo", "sendPhoto")
    assert play(scenario) == []


def test_albums_and_gifs(play):
    async def scenario(t):
        t.press("to:image:telegram")
        t.say(LINK)
        await t.until(lambda: t.named("sendMediaGroup"))
        assert [m["type"] for m in json.loads(t.named("sendMediaGroup")[0]["media"])] == ["photo", "video"]
    play(scenario)

    async def gif(t):
        t.say(LINK)
        await t.until(lambda: t.named("sendAnimation"))
    play(gif, media=(GIF,))


def test_photo_telegram_cannot_show_is_sent_as_a_file(play):
    async def refused(t):
        t.refuse.add("sendPhoto")
        t.press("to:image:telegram")
        t.say(LINK)
        await t.until(lambda: t.named("sendDocument"))
    play(refused, media=(IMAGE,))

    async def big(t):
        t.press("to:image:telegram")
        t.press("to:image:local")
        t.press("to:image:telegram")
        t.say(LINK)
        await t.until(lambda: t.named("sendDocument", "sendPhoto"))
        assert t.named("sendDocument")
    play(big, media=(IMAGE,), sizes={1: 11 * 1024 * 1024})


def test_messages_that_cannot_be_saved(play):
    async def scenario(t):
        t.say("hello")
        await t.reply("Send me")
        t.say("https://x.com/nasa/status/404")
        await t.reply("deleted or private")
    play(scenario)

    async def empty(t):
        t.say(LINK)
        await t.reply("no images or videos")
    play(empty, media=())


def test_strangers_are_ignored(play):
    async def scenario(t):
        t.say(LINK, user=9)
        t.press("to:image:telegram", user=9)
        t.say("hello")
        await t.reply("Send me")
        assert all(f["chat_id"] == "5" for f in t.named("sendMessage"))
        assert not t.named("editMessageReplyMarkup")
    assert play(scenario) == []


def test_first_run_tells_you_your_id_and_nothing_else(play):
    async def scenario(t):
        t.say(LINK, user=9)
        await t.reply("ALLOWED_USER_IDS=9")
    assert play(scenario, ALLOWED_USER_IDS="") == []


def test_tags_can_be_added_and_removed(play):
    async def scenario(t):
        t.say("/addtag <b>cats")
        await t.reply("b cats")
        t.say("/tags")
        await t.until(lambda: any("b cats" in f.get("reply_markup", "") for f in t.named("sendMessage")))
        t.press(t.button("b cats"))
        await t.reply("Files already saved stay")
        t.press(t.button("Remove"))
        await t.reply("no tags yet")
    play(scenario)


def test_pixiv_post_with_a_tag(play):
    async def scenario(t):
        t.say("/addtag fatih terim")
        await t.reply("is ready")
        t.press("to:image:telegram")
        t.press("mode:video:vxtwitter")
        await t.until(lambda: len(t.named("editMessageReplyMarkup")) == 2)
        t.say("https://www.pixiv.net/artworks/9 ft")
        await t.until(lambda: t.named("sendMediaGroup"))
        [album] = t.named("sendMediaGroup")
        assert ("nasa - 9 - moon - 1.jpg", 10) in album.values()
        assert "https://www.pixiv.net/artworks/9" in album["media"]
        assert not any("vxtwitter" in f.get("text", "") for f in t.named("sendMessage"))
    assert play(scenario) == ["fatih terim/nasa - 9 - moon - 1.jpg", "fatih terim/nasa - 9 - moon - 2.mp4"]


# The iOS share sheet sends the comment and the link as two messages.

@pytest.mark.parametrize("parts", [("ft", LINK), (LINK, "ft")])
def test_tag_in_a_separate_message(play, parts):
    async def scenario(t):
        t.say("/addtag fatih terim")
        await t.reply("is ready")
        for part in parts:
            t.say(part)
        await t.until(lambda: t.named("sendVideo"))
        await asyncio.sleep(0.5)
        assert len(t.named("sendVideo")) == 1
        assert not any("Send me" in f["text"] for f in t.named("sendMessage"))
    assert play(scenario) == ["fatih terim/@nasa-77-1.jpg", "fatih terim/@nasa-77-2.mp4"]


@pytest.mark.parametrize("parts", [("brand new", LINK), (LINK, "brand new")])
def test_unknown_tag_in_a_separate_message_asks_once(play, parts):
    async def scenario(t):
        for part in parts:
            t.say(part)
        await t.reply("brand new")
        t.press(t.button("New tag"))
        await t.until(lambda: t.named("sendVideo"))
        await asyncio.sleep(0.5)
        assert len([f for f in t.named("sendMessage") if "know the tag" in f["text"]]) == 1
    assert play(scenario) == ["brand new/@nasa-77-1.jpg", "brand new/@nasa-77-2.mp4"]


def test_separate_tag_beats_text_an_app_added_to_the_link(play):
    async def scenario(t):
        t.say("/addtag fatih terim")
        await t.reply("is ready")
        t.say(f"commission | LOWRISE #pixiv {LINK}")
        t.say("ft")
        await t.until(lambda: t.named("sendVideo"))
        assert not any("know the tag" in f["text"] for f in t.named("sendMessage"))
    assert play(scenario) == ["fatih terim/@nasa-77-1.jpg", "fatih terim/@nasa-77-2.mp4"]


def test_messages_sent_at_different_times_are_not_joined(play):
    async def scenario(t):  # both waited on the server while the bot was off
        t.say("ft", date=1000)
        t.say(LINK, date=1060)
        await t.until(lambda: t.named("sendVideo"))
        await t.reply("Send me")
    assert play(scenario) == ["@nasa-77-1.jpg"]


def test_one_comment_goes_with_one_link(play):
    async def scenario(t):
        t.say("/addtag fatih terim")
        await t.reply("is ready")
        t.say("ft")
        t.say(LINK)
        t.say("https://x.com/nasa/status/78")
        await t.until(lambda: len(t.named("sendVideo")) == 2)
        await asyncio.sleep(0.1)
    assert play(scenario) == ["@nasa-78-1.jpg", "fatih terim/@nasa-77-1.jpg", "fatih terim/@nasa-77-2.mp4"]


def test_slow_pixiv_posts_do_not_hold_up_x(play):
    async def slow_pixiv(name):
        if not name.startswith("@"):
            await asyncio.sleep(60)

    async def scenario(t):
        for n in range(4):
            t.say(f"https://www.pixiv.net/artworks/{n}")
        t.say(f"https://www.pixiv.net/artworks/9 {LINK}")  # and not within one message either
        await t.until(lambda: t.named("sendVideo"))
    assert play(scenario, before=slow_pixiv) == ["@nasa-77-1.jpg"]


def test_progress_is_shown_for_posts_with_several_files(play):
    async def scenario(t):
        t.say(LINK)
        await t.reply("Local folder")
        shown = [f["text"] for f in t.named("editMessageText")]
        assert shown[:2] == ["⏳ Saving… 1 of 2", "⏳ Saving… 2 of 2"]
        assert "✅" in shown[2] and len(shown) == 3
    play(scenario)


def test_no_count_for_a_single_file(play):
    async def scenario(t):
        t.say(LINK)
        await t.reply("Local folder")
        assert not any(" of " in f["text"] for f in t.named("editMessageText"))
    play(scenario, media=(IMAGE,))


def test_failed_progress_message_does_not_stop_saving(play):
    async def scenario(t):
        t.refuse.add("editMessageText")
        t.say(LINK)
        await t.until(lambda: t.named("sendVideo"))
    assert play(scenario) == ["@nasa-77-1.jpg"]


def statuses(t):
    return sorted(f["text"] for f in t.named("sendMessage") if f["text"][0] in "⏳🕒")


@pytest.mark.parametrize("together, saving", [(False, 2), (True, 1)])
def test_posts_show_that_they_are_waiting(play, together, saving):
    gate = asyncio.Event()

    async def hold(name):
        await gate.wait()

    async def scenario(t):
        links = [f"https://www.pixiv.net/artworks/{n}" for n in range(1, 6)]
        for text in [" ".join(links)] if together else links:
            t.say(text)
        await t.until(lambda: len(statuses(t)) == 5)
        assert statuses(t) == ["⏳ Saving…"] * saving + ["🕒 Waiting"] * (5 - saving)
        gate.set()
        await t.until(lambda: sum("✅" in f["text"] for f in t.named("editMessageText")) == 5)
        assert sum(f["text"] == "⏳ Saving…" for f in t.named("editMessageText")) == 5 - saving
    assert len(play(scenario, media=(IMAGE,), before=hold)) == 5


def test_posts_are_saved_even_if_the_status_cannot_be_sent(play):
    async def scenario(t):
        t.refuse.add("sendMessage")
        t.say(f"{LINK} https://x.com/nasa/status/78")
        await t.until(lambda: len(t.named("sendVideo")) == 2)
    assert play(scenario) == ["@nasa-77-1.jpg", "@nasa-78-1.jpg"]

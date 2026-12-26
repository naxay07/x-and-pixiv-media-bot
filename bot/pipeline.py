"""Download each file of a post once and hand it to every place it belongs."""

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory

from .destinations import SaveError
from .download import TooBig
from .posts import Media, Post
from .settings import LINK_MODES, Store

NAMES = {"nextcloud": "Nextcloud", "telegram": "Telegram", "local": "Local folder"}
FOLDERS = ("nextcloud", "local")


@dataclass
class Item:
    media: Media
    name: str
    path: Path


@dataclass
class Report:
    saved: Counter = field(default_factory=Counter)  # (place, folder) -> number of files
    errors: list[str] = field(default_factory=list)

    def error(self, text: str) -> None:
        if text not in self.errors:
            self.errors.append(text)


def link_for(post: Post, media: Media, mode: str) -> str:
    if mode == "vxtwitter":
        return f"https://vxtwitter.com/{post.author}/status/{post.id}"
    number = f"/video/{media.position}" if len(post.media) > 1 else ""
    return f"https://d.fixupx.com/{post.author}/status/{post.id}{number}"


async def save_post(post: Post, tag: str | None, store: Store, folders: dict, telegram, fetch,
                    progress=None) -> Report:
    """`progress` is told which file is being fetched, and out of how many."""
    report = Report()
    modes = {kind: store.mode(kind) for kind in ("image", "video")}
    if post.site != "x" and modes["video"] in LINK_MODES:
        modes["video"] = "quick"  # those services only know X
    queue: list[Item] = []
    links: list[str] = []
    too_big: list[str] = []

    with TemporaryDirectory(prefix="x-media-") as temp:
        for media in post.media:
            targets = store.destinations(media.kind)
            if tag and not targets & set(FOLDERS):
                targets |= set([f for f in FOLDERS if f in folders][:1])
            for missing in [t for t in targets if t in FOLDERS and t not in folders]:
                report.error(f"{NAMES[missing]} is not set up on the server.")
                targets.discard(missing)
            if "telegram" in targets and modes[media.kind] in LINK_MODES:
                links.append(link_for(post, media, modes[media.kind]))
                targets.discard("telegram")
            if not targets:
                continue

            name = post.file_name(media)
            item = Item(media, name, Path(temp) / name)
            if progress:
                await progress(media.position, len(post.media))
            try:
                await fetch(media, item.path, telegram.limit if targets == {"telegram"} else None)
            except TooBig:
                too_big.append(media.urls[0] if post.site == "x" else post.url)
                continue
            except (SaveError, OSError) as error:
                report.error(f"{name}: {error}")
                continue

            for place in FOLDERS:
                if place in targets:
                    try:
                        used = await folders[place].save(item.path, name, tag)
                        report.saved[place, used] += 1
                    except SaveError as error:
                        report.error(f"{NAMES[place]} {error}.")
            if "telegram" not in targets:
                item.path.unlink(missing_ok=True)
            elif item.path.stat().st_size > telegram.limit:
                too_big.append(media.urls[0] if post.site == "x" else post.url)
            else:
                queue.append(item)

        try:
            if queue:
                await telegram.send_files(post, queue, modes)
                report.saved["telegram", ""] += len(queue)
            for link in dict.fromkeys(links):
                await telegram.send_link(link)
            for link in dict.fromkeys(too_big):
                report.error("Too big for Telegram, so here is the link.")
                await telegram.send_link(link, preview=False)
        except SaveError as error:
            report.error(f"Telegram {error}.")
    return report

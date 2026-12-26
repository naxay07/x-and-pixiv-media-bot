"""What every site's lookup returns."""

from dataclasses import dataclass, field

from .naming import pixiv_name, x_name


class PostNotFound(Exception):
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
    referer: str | None = None
    frames: tuple[tuple[str, int], ...] = ()  # (file, milliseconds) when the URL is a zip of frames


@dataclass
class Post:
    author: str  # X handle or Pixiv artist name
    id: str
    media: list[Media] = field(default_factory=list)
    site: str = "x"
    title: str = ""

    @property
    def url(self) -> str:
        if self.site == "pixiv":
            return f"https://www.pixiv.net/artworks/{self.id}"
        return f"https://x.com/{self.author}/status/{self.id}"

    @property
    def label(self) -> str:
        if self.site == "pixiv":
            return f"{self.author}: {self.title}" if self.title else self.author
        return f"@{self.author}"

    def file_name(self, media: Media) -> str:
        if self.site == "pixiv":
            return pixiv_name(self.author, self.id, self.title, media.position, len(self.media), media.ext)
        return x_name(self.author, self.id, media.position, len(self.media), media.ext)

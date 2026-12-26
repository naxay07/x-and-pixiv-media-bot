"""Find X and Pixiv posts in a message; whatever else it says is the tag."""

import re

START = r"(?<![\w.@/-])(?:https?://)?(?:[a-z]+\.)?"
POST = re.compile(
    rf"{START}(?:x|twitter|fxtwitter|vxtwitter|fixupx|fixvx)\.com/(?:i/web|\w+)/status(?:es)?/(?P<x>\d{{1,20}})(?!\d)\S*"
    rf"|{START}ph?ixiv\.net/(?:[a-z]{{2}}/)?(?:artworks/|i/|member_illust\.php\?(?:\S*&)?illust_id=)"
    r"(?P<pixiv>\d{1,20})(?!\d)\S*",
    re.IGNORECASE,
)


def parse(text: str) -> tuple[list[tuple[str, str]], str]:
    """The posts as (site, number), each once, and the remaining words."""
    posts = [(found.lastgroup, found[found.lastgroup]) for found in POST.finditer(text)]
    return list(dict.fromkeys(posts)), " ".join(POST.sub(" ", text).split())

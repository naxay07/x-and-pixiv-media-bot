"""Find X posts in a message; whatever else it says is the tag."""

import re

HOSTS = r"(?:x|twitter|fxtwitter|vxtwitter|fixupx|fixvx)\.com"
POST = re.compile(
    rf"(?<![\w.@/-])(?:https?://)?(?:[a-z]+\.)?{HOSTS}/(?:i/web|\w+)/status(?:es)?/(\d{{1,20}})(?!\d)\S*",
    re.IGNORECASE,
)


def parse(text: str) -> tuple[list[str], str]:
    ids = list(dict.fromkeys(POST.findall(text)))
    return ids, " ".join(POST.sub(" ", text).split())

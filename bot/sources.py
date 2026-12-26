"""Pick the lookup for a site."""

import aiohttp

from . import pixiv, relay
from .posts import Post


async def fetch_post(session: aiohttp.ClientSession, site: str, post_id: str) -> Post:
    return await {"x": relay, "pixiv": pixiv}[site].fetch_post(session, post_id)

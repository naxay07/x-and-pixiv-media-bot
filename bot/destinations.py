"""Folders that files are saved into. Each `save` returns the folder it used."""

import asyncio
import os
import shutil
from pathlib import Path
from urllib.parse import quote

import aiohttp
from yarl import URL

from .config import NextcloudConfig


class SaveError(Exception):
    """Something the user can read and act on."""


class LocalFolder:
    def __init__(self, root: Path):
        self.root = root

    async def save(self, path: Path, name: str, tag: str | None) -> str:
        folder = self.root / tag if tag else self.root

        def copy() -> None:
            folder.mkdir(parents=True, exist_ok=True)
            part = folder / f".{name}.part"
            try:
                shutil.copyfile(path, part)
                os.replace(part, folder / name)
            finally:
                part.unlink(missing_ok=True)

        try:
            await asyncio.to_thread(copy)
        except OSError as error:
            raise SaveError(f"could not write the file ({error.strerror})") from error
        return tag or "usual folder"


class Nextcloud:
    PROBLEMS = {
        401: "refused the user name or password",
        403: "does not allow writing to this folder",
        413: "or a proxy in front of it says the file is too large",
        423: "says the file is locked",
        507: "is out of space",
    }

    def __init__(self, config: NextcloudConfig, session: aiohttp.ClientSession):
        self.config = config
        self.session = session
        self.headers = {"Authorization": aiohttp.encode_basic_auth(config.user, config.password)}
        self.made: set[str] = set()

    async def _request(self, method: str, path: str, body=None) -> int:
        parts = ["remote.php", "dav", "files", self.config.user, *path.split("/")]
        url = URL(self.config.url + "/" + "/".join(quote(p, safe="") for p in parts), encoded=True)
        timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=600)
        try:
            async with self.session.request(method, url, data=body, headers=self.headers, timeout=timeout,
                                            allow_redirects=False) as reply:
                return reply.status
        except (aiohttp.ClientError, TimeoutError) as error:
            raise SaveError("could not be reached") from error

    def _fail(self, status: int) -> None:
        if 300 <= status < 400:
            raise SaveError("answered with a redirect; check NEXTCLOUD_URL (http or https?)")
        raise SaveError(self.PROBLEMS.get(status, f"answered with error {status}"))

    async def _make_folder(self, folder: str) -> None:
        parts = folder.split("/")
        for depth in range(1, len(parts) + 1):
            path = "/".join(parts[:depth])
            if path in self.made:
                continue
            status = await self._request("MKCOL", path)
            if status not in (201, 405):  # 405: already there
                self._fail(status)
            self.made.add(path)

    async def save(self, path: Path, name: str, tag: str | None) -> str:
        root = self.config.tags_folder if tag else self.config.folder
        folder = "/".join(p for p in (root, tag) if p)
        for attempt in (1, 2):
            if folder:
                await self._make_folder(folder)
            with path.open("rb") as body:
                status = await self._request("PUT", f"{folder}/{name}".lstrip("/"), body)
            if status in (200, 201, 204):
                return folder or "/"
            if status not in (404, 409) or attempt == 2:
                self._fail(status)
            self.made.clear()  # the folder was removed since we made it
        raise AssertionError

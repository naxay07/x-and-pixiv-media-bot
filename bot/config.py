"""Everything read from environment variables."""

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class NextcloudConfig:
    url: str
    user: str
    password: str
    folder: str
    tags_folder: str


@dataclass(frozen=True)
class Config:
    token: str
    allowed: frozenset[int]
    nextcloud: NextcloudConfig | None
    local_folder: Path | None
    data_folder: Path
    api_url: str | None

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Config":
        def get(name: str, default: str = "") -> str:
            return env.get(name, "").strip() or default

        token = get("TELEGRAM_BOT_TOKEN")
        if not token:
            raise ConfigError("TELEGRAM_BOT_TOKEN is missing. Get one from @BotFather.")
        try:
            allowed = frozenset(int(i) for i in get("ALLOWED_USER_IDS").replace(",", " ").split())
        except ValueError:
            raise ConfigError("ALLOWED_USER_IDS must be numbers separated by commas.") from None

        login = [get("NEXTCLOUD_URL").rstrip("/"), get("NEXTCLOUD_USER"), get("NEXTCLOUD_PASSWORD")]
        nextcloud = None
        if all(login):
            folder = get("NEXTCLOUD_FOLDER", "X media").strip("/")
            nextcloud = NextcloudConfig(*login, folder, get("NEXTCLOUD_TAGS_FOLDER", folder).strip("/"))
        elif any(login):
            raise ConfigError("Set all of NEXTCLOUD_URL, NEXTCLOUD_USER and NEXTCLOUD_PASSWORD, or none.")

        local = get("LOCAL_FOLDER")
        return cls(token, allowed, nextcloud, Path(local) if local else None,
                   Path(get("DATA_FOLDER", "data")), get("TELEGRAM_API_URL") or None)

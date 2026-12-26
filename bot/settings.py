"""What the user chose in the chat, kept in one JSON file."""

import json
import os
from pathlib import Path

from .naming import safe_folder
from .tags import key

DESTINATIONS = ("nextcloud", "telegram", "local")
LINK_MODES = ("vxtwitter", "fixupx")
MODES = {"image": ("quick", "file"), "video": ("quick", "file", *LINK_MODES)}


class Store:
    """`image` and `video` are the two kinds of media; GIFs count as video."""

    def __init__(self, path: Path, image_to: set[str], video_to: set[str]):
        self.path = path
        saved = json.loads(path.read_text("utf-8")) if path.exists() else {}
        self._data = {"tags": [t for t in saved.get("tags", []) if safe_folder(t) == t and key(t)]}
        for kind, default in (("image", image_to), ("video", video_to)):
            mine = saved.get(kind, {})
            to = [d for d in DESTINATIONS if d in mine.get("to", [])]
            mode = mine.get("mode")
            self._data[kind] = {
                "to": to or [d for d in DESTINATIONS if d in default],
                "mode": mode if mode in MODES[kind] else "quick",
            }

    def save(self) -> None:
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), "utf-8")
        os.replace(temp, self.path)

    def destinations(self, kind: str) -> set[str]:
        return set(self._data[kind]["to"])

    def toggle(self, kind: str, destination: str) -> bool:
        """Switch a destination on or off; False if it is the only one left."""
        if destination not in DESTINATIONS:
            raise ValueError(destination)
        chosen = self.destinations(kind) ^ {destination}
        if not chosen:
            return False
        self._data[kind]["to"] = [d for d in DESTINATIONS if d in chosen]
        self.save()
        return True

    def mode(self, kind: str) -> str:
        return self._data[kind]["mode"]

    def set_mode(self, kind: str, mode: str) -> None:
        if mode not in MODES[kind]:
            raise ValueError(mode)
        self._data[kind]["mode"] = mode
        self.save()

    @property
    def tags(self) -> list[str]:
        return list(self._data["tags"])

    def add_tag(self, name: str) -> str:
        """Add a tag and return its name, or the name it already has."""
        name = safe_folder(name.strip().lstrip("#"))
        if not key(name):
            raise ValueError("A tag needs at least one letter or number.")
        for tag in self.tags:
            if key(tag) == key(name):
                return tag
        self._data["tags"].append(name)
        self.save()
        return name

    def remove_tag(self, name: str) -> None:
        self._data["tags"] = [t for t in self.tags if t != name]
        self.save()

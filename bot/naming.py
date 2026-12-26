import re


def clean(name: str) -> str:
    """Drop what some systems refuse in a name."""
    return " ".join(re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]', " ", name).split())


def safe_folder(name: str) -> str:
    """A single folder name that every system accepts; empty when nothing usable is left."""
    return clean(name).strip(". ")[:60].strip(". ")


def x_name(handle: str, status_id: str, number: int, total: int, ext: str) -> str:
    suffix = f"-{number}" if total > 1 else ""
    return f"@{handle}-{status_id}{suffix}.{ext}"


def shorten(text: str, size: int) -> str:
    """Cut to a number of bytes, which is what file systems count, without splitting a letter."""
    return text.encode()[:size].decode(errors="ignore").strip()


def pixiv_name(artist: str, illust_id: str, title: str, number: int, total: int, ext: str) -> str:
    parts = [shorten(clean(artist).lstrip(". "), 70) or "unknown", illust_id, shorten(clean(title), 120)]
    if total > 1:
        parts.append(str(number))
    return " - ".join(p for p in parts if p) + f".{ext}"

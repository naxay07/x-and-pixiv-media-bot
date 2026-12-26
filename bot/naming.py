import re


def file_name(handle: str, status_id: str, number: int, total: int, ext: str) -> str:
    suffix = f"-{number}" if total > 1 else ""
    return f"@{handle}-{status_id}{suffix}.{ext}"


def safe_folder(name: str) -> str:
    """A single folder name that every system accepts; empty when nothing usable is left."""
    name = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]', " ", name)
    return " ".join(name.split()).strip(". ")[:60].strip(". ")

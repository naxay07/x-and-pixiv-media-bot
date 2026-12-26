"""Turn a Pixiv animation, a zip of frames, into an MP4."""

import asyncio
import re
import shutil
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from .destinations import SaveError


def available() -> bool:
    """Images built with ANIMATIONS=false have no ffmpeg."""
    return shutil.which("ffmpeg") is not None


def _unpack(archive: Path, frames: tuple[tuple[str, int], ...], folder: Path) -> None:
    lines = ["ffconcat version 1.0"]
    with zipfile.ZipFile(archive) as source:
        for name, milliseconds in frames:
            if not re.fullmatch(r"\w+\.(jpg|jpeg|png|gif)", name, re.ASCII):
                raise ValueError(f"unexpected frame name: {name}")
            (folder / name).write_bytes(source.read(name))
            # Images are read at 25 a second by default, which would round every delay to 40 ms.
            lines += [f"file {name}", "option framerate 1000", f"duration {milliseconds}ms"]
    # The last delay only counts if another frame follows it.
    lines += [f"file {frames[-1][0]}", "option framerate 1000"]
    (folder / "list.txt").write_text("\n".join(lines) + "\n")


async def to_mp4(archive: Path, frames: tuple[tuple[str, int], ...], target: Path) -> None:
    with TemporaryDirectory(dir=target.parent) as temp:
        try:
            await asyncio.to_thread(_unpack, archive, frames, Path(temp))
            process = await asyncio.create_subprocess_exec(
                "ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "concat", "-safe", "0", "-i", f"{temp}/list.txt",
                "-vf",
                "pad=ceil(iw/2)*2:ceil(ih/2)*2,scale=out_range=tv:out_color_matrix=bt709,format=yuv420p",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-fps_mode", "vfr", "-c:v", "libx264", "-crf", "16",
                "-bf", "0",  # reordered frames make the reported length wrong
                "-movflags", "+faststart", str(target),
                stderr=asyncio.subprocess.PIPE)
        except (zipfile.BadZipFile, KeyError, ValueError) as error:
            raise SaveError(f"the animation is damaged ({error})") from error
        except FileNotFoundError as error:
            raise SaveError("ffmpeg is not installed, so animations cannot be converted") from error
        try:
            _, problem = await process.communicate()
        finally:
            if process.returncode is None:
                process.kill()
        if process.returncode:
            raise SaveError(f"the animation could not be converted ({problem.decode(errors='replace')[-200:].strip()})")

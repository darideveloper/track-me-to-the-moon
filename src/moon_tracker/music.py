"""Playlist resolution: your folder wins, then the bundled tracks.

Nothing here decodes audio; a file that will not play is skipped later, when
the player tries it, so a bad file in a folder never breaks the scan.
"""
from __future__ import annotations

from pathlib import Path

# miniaudio decodes all of these; .oga is the same container under another name.
SUFFIXES = {".ogg", ".oga", ".mp3", ".flac", ".wav"}


def files_in(folder: str | Path) -> list[Path]:
    """Playable files directly inside `folder`, sorted, missing folder = none."""
    try:
        return sorted(p for p in Path(folder).expanduser().iterdir()
                      if p.is_file() and p.suffix.lower() in SUFFIXES)
    except OSError:
        return []


def resolve(value: str, bundled: str | Path) -> list[Path]:
    """Tracks to play: your folder or file, else the bundled set, else none."""
    value = (value or "").strip()
    if value:
        path = Path(value).expanduser()
        if path.is_file():
            return [path]
        found = files_in(path)
        if found:
            return found
    return files_in(bundled)

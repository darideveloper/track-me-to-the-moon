"""Verify the bundled music folder against its catalogue and credits.

Every `.ogg` needs a `catalog.toml` row with an allowed licence and a
`CREDITS.md` mention, and every row needs a real, mono, 44.1 kHz file of a
sane length. Run it directly or through `tests/test_music_catalog.py`; exit 1
means the folder and the paperwork disagree.
"""
from __future__ import annotations

import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MUSIC = ROOT / "assets" / "music"
CATALOG = MUSIC / "catalog.toml"
CREDITS = MUSIC / "CREDITS.md"

ALLOWED = {"CC0-1.0", "CC-BY-4.0"}
REQUIRED = ("file", "title", "artist", "license", "source")
MIN_SEC, MAX_SEC = 60, 600


def tracks() -> list[dict]:
    with open(CATALOG, "rb") as fh:
        return tomllib.load(fh)["track"]


def _audio(path: Path) -> tuple[int, int, float]:
    import miniaudio  # the decoder the player uses

    info = miniaudio.get_file_info(str(path))
    return info.nchannels, info.sample_rate, float(info.duration)


def problems(rows: list[dict]) -> list[str]:
    found = sorted(p.name for p in MUSIC.glob("*.ogg"))
    credited = CREDITS.read_text(encoding="utf-8")
    listed = [str(r.get("file", "")) for r in rows]
    out: list[str] = []

    for row in rows:
        name = str(row.get("file", ""))
        for key in REQUIRED:
            if not str(row.get(key, "")).strip():
                out.append(f"{name or '<row>'}: empty {key}")
        if row.get("license") not in ALLOWED:
            out.append(f"{name}: licence {row.get('license')!r} is not allowed")
        path = MUSIC / name
        if not path.exists():
            out.append(f"{name}: catalogued but not bundled")
            continue
        if name not in credited:
            out.append(f"{name}: not credited in CREDITS.md")
        try:
            channels, rate, seconds = _audio(path)
        except Exception as exc:
            out.append(f"{name}: will not decode ({exc})")
            continue
        if channels != 1 or rate != 44100:
            out.append(f"{name}: {channels} ch at {rate} Hz, expected mono 44100")
        if not MIN_SEC <= seconds <= MAX_SEC:
            out.append(f"{name}: {seconds:.0f}s outside {MIN_SEC}-{MAX_SEC}s")

    for name in found:
        if name not in listed:
            out.append(f"{name}: bundled but not in catalog.toml")
    for name in {n for n in listed if listed.count(n) > 1}:
        out.append(f"{name}: listed twice")
    return out


def main() -> int:
    rows = tracks()
    bad = problems(rows)
    seconds = 0.0
    for row in rows:
        path = MUSIC / str(row.get("file", ""))
        if path.exists():
            try:
                seconds += _audio(path)[2]
            except Exception:
                pass
    size = sum(p.stat().st_size for p in MUSIC.glob("*.ogg")) / 1e6
    print(f"catalogue: {len(rows)} rows, {len(list(MUSIC.glob('*.ogg')))} files, "
          f"{seconds / 60:.1f} min, {size:.1f} MB")
    for line in bad:
        print(f"FAIL {line}")
    if bad:
        print(f"{len(bad)} problem(s)")
        return 1
    print("ok: every file has a row, an allowed licence, a credit and a sane encode")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

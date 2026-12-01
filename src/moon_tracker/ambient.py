"""The generated focus bed: a seamless drone, no licensed audio.

Every partial frequency is a whole number of cycles in `SECONDS`, so the last
sample meets the first exactly and the loop has no click. Nothing here is
committed: the file is built once into the data dir and reused.
"""
from __future__ import annotations

import array
import math
import os
import wave
from pathlib import Path

RATE = 16000
SECONDS = 45
PEAK = 0.25  # headroom: the bed is mixed under the cues, never over them

# Detuned pairs beat slowly (1 Hz) without any LFO maths, so the drone breathes.
PARTIALS = (
    (110.0, 0.22),  # A2
    (111.0, 0.10),
    (165.0, 0.16),  # E3
    (164.0, 0.09),
    (220.0, 0.10),  # A3
    (219.0, 0.07),
    (330.0, 0.05),  # E4
)
_AUTHORITY = sum(amp for _, amp in PARTIALS)


def samples() -> array.array:
    """One loop of mono 16-bit samples."""
    n = int(RATE * SECONDS)
    buf = array.array("h", bytes(2 * n))
    two_pi = 2.0 * math.pi
    scale = PEAK / _AUTHORITY
    for i in range(n):
        t = i / RATE
        value = 0.0
        for freq, amp in PARTIALS:
            value += amp * math.sin(two_pi * freq * t)
        buf[i] = int(max(-1.0, min(1.0, value * scale)) * 32767)
    return buf


def write(path: Path) -> Path:
    """Write the loop atomically: a half-built file is never picked up."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(RATE)
        fh.writeframes(samples().tobytes())
    os.replace(tmp, path)
    return path


def ensure(path: Path) -> Path | None:
    """Generate the bed when it is missing; None when it cannot be built."""
    path = Path(path)
    if path.exists():
        return path
    try:
        return write(path)
    except Exception:
        return None

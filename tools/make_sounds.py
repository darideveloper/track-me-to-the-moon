"""Generate the two phase cues (committed) and verify the ambient loop.

The cues are tiny, deterministic WAVs: a falling pair for the end of a focus
and a rising pair for the end of a break, so the two events sound different
without looking at the screen. Run `--write` once and commit the files; the
bed is generated at runtime by `moon_tracker.ambient` and only checked here.
"""
from __future__ import annotations

import argparse
import math
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "sounds"
RATE = 44100
NOTES = {"A5": 880.0, "E5": 659.255, "C5": 523.251, "G5": 783.991}

# (filename, [(note, seconds), ...]) — focus falls, break rises, a call rings.
CUES = {
    "focus_done.wav": [("A5", 0.22), ("E5", 0.23)],
    "break_done.wav": [("E5", 0.22), ("A5", 0.23)],
    "ring.wav": [("C5", 0.15), ("E5", 0.15), ("C5", 0.15), ("E5", 0.15)],
}


def _note(freq: float, seconds: float, attack: float = 0.012,
          decay: float = 0.085) -> list[float]:
    """Soft chime: sine plus two overtones, quick attack, exponential tail."""
    count = int(seconds * RATE)
    out = []
    for i in range(count):
        t = i / RATE
        env = min(1.0, t / attack) * math.exp(-t / decay)
        value = (math.sin(2 * math.pi * freq * t)
                 + 0.35 * math.sin(4 * math.pi * freq * t)
                 + 0.12 * math.sin(6 * math.pi * freq * t))
        out.append(value * env)
    return out


def render(cue: list[tuple[str, float]]) -> list[float]:
    buffer: list[float] = []
    for name, seconds in cue:
        buffer.extend(_note(NOTES[name], seconds))
    peak = max(abs(v) for v in buffer) or 1.0
    return [v / peak * 0.35 for v in buffer]  # -9 dBFS headroom


def write_cue(path: Path, cue) -> None:
    frames = b"".join(int(max(-1.0, min(1.0, v)) * 32767).to_bytes(2, "little", signed=True)
                      for v in render(cue))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(RATE)
        fh.writeframes(frames)


def check() -> int:
    """Every cue on disk is a valid, audible WAV of the expected length."""
    problems = 0
    for name, cue in CUES.items():
        path = OUT / name
        want = round(sum(seconds for _, seconds in cue) * RATE)
        try:
            with wave.open(str(path), "rb") as fh:
                frames = fh.getnframes()
                rate = fh.getframerate()
                width = fh.getsampwidth()
                data = fh.readframes(frames)
        except Exception as exc:
            print(f"FAIL {name}: {exc}")
            problems += 1
            continue
        peak = max(abs(int.from_bytes(data[i:i + 2], "little", signed=True))
                   for i in range(0, len(data), 2)) if data else 0
        ok = (rate == RATE and width == 2 and frames == want and peak > 3000)
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {frames} frames @ {rate} Hz, "
              f"{width * 8}-bit, peak {peak}")
        problems += 0 if ok else 1

    from moon_tracker import ambient

    data = ambient.samples()
    seam = abs(data[-1] - data[0])
    integer_cycles = all(abs(freq * ambient.SECONDS - round(freq * ambient.SECONDS)) < 1e-9
                         for freq, _ in ambient.PARTIALS)
    peak = max(abs(v) for v in data)
    loop_ok = (len(data) == ambient.RATE * ambient.SECONDS and seam < 600
               and integer_cycles and peak > 2000)
    print(f"{'ok  ' if loop_ok else 'FAIL'} ambient: {len(data)} samples, "
          f"seam {seam}, peak {peak}, whole cycles {integer_cycles}")
    problems += 0 if loop_ok else 1
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate the pomodoro cues.")
    ap.add_argument("--write", action="store_true", help="write the cue WAVs")
    ap.add_argument("--check", action="store_true", help="verify cues and the loop")
    args = ap.parse_args()
    if args.write:
        for name, cue in CUES.items():
            write_cue(OUT / name, cue)
            print(f"wrote {OUT / name}")
    if args.check or not args.write:
        problems = check()
        if problems:
            print(f"{problems} problem(s)")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

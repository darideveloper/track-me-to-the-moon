"""The bundled catalogue, the files and the credits must agree."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_catalog_matches_files_and_credits():
    got = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "check_music.py")],
        capture_output=True, text=True,
    )

    assert got.returncode == 0, got.stdout + got.stderr

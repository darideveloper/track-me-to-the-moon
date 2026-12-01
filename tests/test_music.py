"""Playlist resolution: your folder wins, then the bundled tracks, then the bed."""
from moon_tracker import music


def _touch(folder, *names):
    for name in names:
        (folder / name).write_bytes(b"x")


def test_your_folder_replaces_the_bundled_tracks(tmp_path):
    mine = tmp_path / "mine"
    mine.mkdir()
    _touch(mine, "a.ogg", "b.mp3", "notes.txt")
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    _touch(bundled, "space.ogg")

    got = music.resolve(str(mine), bundled)

    assert [p.name for p in got] == ["a.ogg", "b.mp3"]


def test_a_single_file_is_a_one_track_playlist(tmp_path):
    track = tmp_path / "song.flac"
    track.write_bytes(b"x")
    bundled = tmp_path / "bundled"
    bundled.mkdir()

    assert music.resolve(str(track), bundled) == [track]


def test_empty_or_missing_path_falls_back_to_bundled(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    _touch(bundled, "space.ogg")

    assert music.resolve(str(empty), bundled) == music.files_in(bundled)
    assert music.resolve(str(tmp_path / "nope"), bundled) == music.files_in(bundled)
    assert music.resolve("", bundled) == music.files_in(bundled)


def test_no_bundled_tracks_is_an_empty_playlist(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()

    assert music.resolve("", empty) == []


def test_every_bundled_track_is_credited():
    from moon_tracker import brand

    folder = brand.asset_path("music")
    credits = (folder / "CREDITS.md").read_text()
    tracks = sorted(p.name for p in folder.glob("*.ogg"))

    assert len(tracks) >= 20
    for name in tracks:
        assert name in credits, f"{name} is bundled but not in CREDITS.md"


def test_bundled_tracks_resolve_when_no_folder_is_set():
    from moon_tracker import brand

    got = music.resolve("", brand.asset_path("music"))

    assert len(got) >= 20

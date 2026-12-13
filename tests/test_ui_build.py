"""The Flet page must build without a window: catches wiring NameErrors."""
import flet as ft

from moon_tracker import app, brand, config, ui


class FakePage:
    height = 0
    window = None
    snack_bar = None

    def __init__(self):
        self.added = []

    def update(self) -> None:
        pass

    def add(self, *controls) -> None:
        self.added.extend(controls)

    def run_task(self, fn):
        return None


class FakeWindow:
    def __init__(self):
        self.prevent_close = False
        self.visible = True
        self.on_event = None


class CloseEvent:
    type = ft.WindowEventType.CLOSE


class FakeIcon:
    def __init__(self):
        self.on_show = None
        self.stopped = 0

    def stop(self):
        self.stopped += 1


def _build(monkeypatch, tmp_path, window=None, **extra) -> FakePage:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(ui, "start_background_threads", lambda *a, **k: [])
    config.save({**config.DEFAULTS, **extra})
    page = FakePage()
    if window is not None:
        page.window = window
    ui.main(page, data_dir=str(tmp_path / "data" / "moon-tracker"))
    brand.set_scale(0.75)  # main() applies the config scale; restore the test default
    return page


def _labels(control) -> set[str]:
    """Every TextField label reachable from one control tree."""
    found, stack = set(), [control]
    while stack:
        node = stack.pop()
        label = getattr(node, "label", None)
        if isinstance(label, str):
            found.add(label)
        for attr in ("controls", "content", "actions", "title"):
            child = getattr(node, attr, None)
            if isinstance(child, (list, tuple)):
                stack.extend(child)
            elif child is not None and not isinstance(child, str):
                stack.append(child)
    return found


def test_main_builds_the_page(monkeypatch, tmp_path):
    assert _build(monkeypatch, tmp_path).added


def test_the_settings_screen_carries_the_team_fields(monkeypatch, tmp_path):
    """A declared field that never joins the column is invisible: catch that."""
    page = _build(monkeypatch, tmp_path)
    labels = _labels(page.added[1])  # home, settings, debug, team
    assert "Display name" in labels
    assert "Meet link (blank = a fresh Jitsi room)" in labels


def test_forced_mode_hides_the_window_instead_of_quitting(monkeypatch, tmp_path):
    window = FakeWindow()
    icon = FakeIcon()

    def fake_start_tray(on_show):
        icon.on_show = on_show
        return icon

    monkeypatch.setattr(app, "start_tray", fake_start_tray)
    _build(monkeypatch, tmp_path, window=window, always_record=True)
    assert window.prevent_close is True

    window.on_event(CloseEvent())

    assert window.visible is False
    assert icon.on_show is not None  # the tray can bring it back


def test_normal_mode_keeps_the_native_close(monkeypatch, tmp_path):
    window = FakeWindow()
    _build(monkeypatch, tmp_path, window=window)
    assert window.prevent_close is False

"""The Flet page must build without a window: catches wiring NameErrors."""
from moon_tracker import brand, ui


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


def _build(monkeypatch, tmp_path) -> FakePage:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(ui, "start_background_threads", lambda *a, **k: [])
    page = FakePage()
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

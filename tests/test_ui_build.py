"""The Flet page must build without a window: catches wiring NameErrors."""
from moon_tracker import brand, ui


class FakePage:
    height = 0
    window = None
    snack_bar = None

    def update(self) -> None:
        pass

    def add(self, *controls) -> None:
        pass

    def run_task(self, fn):
        return None


def test_main_builds_the_page(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(ui, "start_background_threads", lambda *a, **k: [])

    ui.main(FakePage(), data_dir=str(tmp_path / "data" / "moon-tracker"))

    brand.set_scale(0.75)  # main() applies the config scale; restore the test default

"""The phase-end flash: three tints, a moon cycle, and a restore that sticks."""
import asyncio

import flet as ft

from moon_tracker import brand, ui


class FakePage:
    def __init__(self):
        self.updated = 0

    def update(self):
        self.updated += 1


def test_pulse_tints_three_times_and_restores():
    page = FakePage()
    line = ft.Container(bgcolor=None)
    label = ft.Text("Focus 12:00", color=brand.ACCENT_SKY)
    moon = ft.Text(brand.MOON_STOPPED)
    sleeps = []
    restored = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)
        assert line.bgcolor is not None or len(sleeps) % 2 == 0

    def restore():
        restored.append(True)
        moon.value = brand.MOON_STOPPED
        line.bgcolor = None
        label.color = brand.DARK_MUTED

    asyncio.run(ui.pulse_pomodoro(page, line, label, moon, restore,
                                 sleep_fn=fake_sleep))

    assert len(sleeps) == 6                     # three on/off cycles
    assert len(restored) == 1
    assert line.bgcolor is None
    assert label.color == brand.DARK_MUTED
    assert moon.value == brand.MOON_STOPPED
    assert page.updated >= 6


def test_pulse_survives_a_dead_page():
    class DeadPage:
        def update(self):
            raise RuntimeError("window already closed")

    line = ft.Container(bgcolor=None)
    label = ft.Text("Break 04:00", color=brand.ACCENT_SKY)
    moon = ft.Text(brand.MOON_STOPPED)

    async def fake_sleep(_):
        pass

    asyncio.run(ui.pulse_pomodoro(DeadPage(), line, label, moon, lambda: None,
                                 sleep_fn=fake_sleep))


def test_phase_snack_carries_an_icon_and_brand_colour():
    page = FakePage()

    ui._snack(page, "Focus done", icon=ft.Icons.BEDTIME)

    bar = page.snack_bar
    assert bar.bgcolor == brand.NIGHT_SKY
    assert bar.duration == 6000
    assert bar.show_close_icon is True
    assert isinstance(bar.content, ft.Row)
    assert isinstance(bar.content.controls[0], ft.Icon)


def test_plain_snack_keeps_the_default_look():
    page = FakePage()

    ui._snack(page, "Sync failed")

    bar = page.snack_bar
    assert isinstance(bar.content, ft.Text)
    assert bar.duration != 6000

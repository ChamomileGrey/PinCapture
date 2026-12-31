"""Window capture takes the program the user works in: never the taskbar, the desktop or PinCapture itself."""
import ctypes

import pytest
from PySide6.QtCore import QRect, QSize
from PySide6.QtGui import QColor, QPainter, QPixmap

from conftest import gray, real_input, spin


class Monitor:
    """As Qt describes one on Windows: the corner in real pixels, the size divided by the scale."""
    def __init__(self, area, scale, color):
        self.area, self.scale, self.color = QRect(*area), scale, QColor(color)

    def geometry(self):
        return QRect(self.area.topLeft(), self.area.size() / self.scale)

    def devicePixelRatio(self):
        return self.scale

    def picture(self):
        """One color, with a white pixel at 100, 50."""
        pixmap = QPixmap(self.area.size())
        pixmap.fill(self.color)
        painter = QPainter(pixmap)
        painter.fillRect(100, 50, 1, 1, QColor("white"))
        painter.end()
        return pixmap


@pytest.fixture
def monitors(pc, monkeypatch):
    monitors = [Monitor((0, 0, 1920, 1080), 1.0, "red"), Monitor((1920, -200, 3840, 2160), 1.5, "blue"),
                Monitor((-2560, 300, 2560, 1600), 2.0, "green")]
    monkeypatch.setattr(pc.QGuiApplication, "screens", staticmethod(lambda: monitors))
    monkeypatch.setattr(pc, "grab_screen_raw", Monitor.picture)


@pytest.mark.parametrize("window, size, color", [
    ((100, 50, 600, 400), (600, 400), "red"),
    ((2020, -150, 3000, 1800), (3000, 1800), "blue"),                # beyond 2560, where Qt says the monitor ends
    ((-2460, 350, 2400, 1500), (2400, 1500), "green"),
    ((2020, -150, 9000, 1800), (3740, 1800), "blue"),                # what is off the screen is not there
])
def test_part_of_the_screen_where_the_window_is(pc, monitors, window, size, color):
    """Used when a window does not draw itself. It took the monitor under the mouse, wherever the window was."""
    image = pc.crop_from_screen(QRect(*window))
    assert image.size() == QSize(*size)
    assert image.pixelColor(0, 0) == QColor("white") and image.pixelColor(1, 1) == QColor(color)


def test_window_across_two_monitors(pc, monitors):
    left, right = (pc.crop_from_screen(QRect(x, 100, 400, 300)) for x in (1600, 1800))
    assert (left.size(), left.pixelColor(5, 5)) == (QSize(320, 300), QColor("red"))
    assert (right.size(), right.pixelColor(5, 5)) == (QSize(280, 300), QColor("blue"))


def test_window_that_is_on_no_monitor(pc, monitors):
    """It used to give a picture of the whole monitor."""
    assert pc.crop_from_screen(QRect(0, 5000, 400, 300)) is None


def test_no_window_to_capture(pc, shown, monkeypatch):
    monkeypatch.setattr(pc, "capture_active_window", lambda _last: None)
    shown.capture("window")
    spin(700)
    assert shown.isVisible() and not shown._capturing and shown.history == []
    assert "캡처할 창을 찾지 못했어요" in shown._notice_toast.label.text()


@real_input
def test_window_capture_from_the_tray(pc, toolbar, other_program, monkeypatch):
    """Clicking a tray icon brings a part of the taskbar to the front, or a hidden window that Qt has for its menu."""
    monkeypatch.setattr(pc, "grab_screen_raw", gray)
    user32 = ctypes.WinDLL("user32")

    def captured():
        spin(500)                                                    # the program in front is noted every 400 ms
        toolbar.history.clear()
        toolbar.capture("window")
        spin(500)
        return [entry.full_image().size().toTuple() for entry in toolbar.history]

    assert other_program("front")
    assert captured() == [(300, 200)]                                # by hotkey, with the program in front
    assert other_program("tray")
    assert captured() == [(300, 200)]

    for style in (0, 0x90000000):                                    # that hidden window, and one like a pin
        assert other_program("front")
        spin(500)
        ours = pc._hotkey_api.CreateWindowExW(0, "Static", None, style, 0, 0, 160, 90, None, None, None, None)
        try:
            user32.mouse_event(0, 0, 0, 0, 0)                        # the last input is ours, as after that click
            user32.SetForegroundWindow(ours)
            assert user32.GetForegroundWindow() == ours
            assert captured() == [(300, 200)]
            with monkeypatch.context() as patch:
                patch.setattr(pc, "_print_window", lambda _hwnd: None)
                assert captured() == [(300, 200)]                    # cut out of the picture of the screen
        finally:
            pc._hotkey_api.DestroyWindow(ours)

    for gone in ("minimize", "hide", "cloak"):
        assert other_program("front")
        spin(500)
        assert other_program("tray")                                 # the mouse is on that window, too
        assert other_program(gone)
        assert captured() == [], gone
        assert "캡처할 창을 찾지 못했어요" in toolbar._notice_toast.label.text()

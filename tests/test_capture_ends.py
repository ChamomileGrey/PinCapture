"""However a capture ends, the next one must work: the capture state is released, no frozen screen is left
open, and the main window that was hidden for the capture comes back.

Before this, closing the frozen screen with Alt+F4, or an error while capturing, left `_capturing` on.
Every later hotkey and button press was then ignored until PinCapture was restarted."""
import pytest
from PySide6.QtGui import QColor, QGuiApplication, QPixmap
from PySide6.QtWidgets import QApplication

from conftest import spin


def _gray(screen):
    pixmap = QPixmap(screen.geometry().size())
    pixmap.fill(QColor(120, 130, 140))
    return pixmap


def _broken(*_args, **_kwargs):
    raise RuntimeError("Internal C++ object (QScreen) already deleted.")


def _frozen_screens(pc):
    return [w for w in QApplication.topLevelWidgets()
            if isinstance(w, (pc.SelectionOverlay, pc.InspectOverlay)) and w.isVisible()]


@pytest.fixture
def shown(pc, toolbar, monkeypatch):
    """The main window is open, and hides itself while capturing (the default setting). Two monitors."""
    screen = QGuiApplication.primaryScreen()
    monkeypatch.setattr(pc.QGuiApplication, "screens", lambda: [screen, screen])
    monkeypatch.setattr(pc, "grab_screen_raw", _gray)
    toolbar.cfg["hide_during_capture"] = True
    toolbar.show()
    return toolbar


def _start(toolbar, mode):
    if mode in ("eyedropper", "ruler"):
        toolbar.start_inspect(mode)
    else:
        toolbar.capture(mode)
    assert toolbar._capturing is True and not toolbar.isVisible()
    spin(300)


def _assert_released(pc, toolbar, monkeypatch):
    assert toolbar._capturing is False
    assert toolbar._session is None
    assert _frozen_screens(pc) == []
    assert toolbar.isVisible(), "the main window stayed hidden"
    monkeypatch.setattr(pc, "grab_screen_raw", _gray)
    before = len(toolbar.history)
    toolbar.capture("full")
    spin(300)
    assert len(toolbar.history) == before + 1, "the next capture was ignored"


@pytest.mark.parametrize("mode", ["region", "pin", "eyedropper", "ruler"])
def test_closing_a_frozen_screen_cancels_the_capture(pc, shown, monkeypatch, mode):
    """Alt+F4 closes only the window that has the keyboard; the one on the other monitor must go too."""
    _start(shown, mode)
    frozen = _frozen_screens(pc)
    assert len(frozen) == 2
    assert frozen[0].close()                            # what Qt does when Windows asks a window to close
    assert shown.history == [] and shown._pins == []
    _assert_released(pc, shown, monkeypatch)


def test_finishing_normally_is_not_also_a_cancel(pc, shown):
    """The session closes the frozen screens itself after a choice. That must not count as a second ending."""
    ended = []
    finish = shown._finish
    shown._finish = lambda img, gpos, pin: (ended.append(img is not None), finish(img, gpos, pin=pin))
    _start(shown, "region")
    chosen = _frozen_screens(pc)[0]
    chosen.selected.emit(_gray(chosen._screen).toImage(), chosen.pos())
    spin(50)
    assert ended == [True]
    assert len(shown.history) == 1
    assert _frozen_screens(pc) == []


@pytest.mark.parametrize("mode", ["region", "pin", "window", "full"])
def test_a_failed_grab_ends_the_capture_and_says_so(pc, shown, monkeypatch, mode):
    monkeypatch.setattr(pc, "grab_screen_raw", _broken)
    with monkeypatch.context() as m:
        m.setattr(pc, "capture_active_window", _broken)
        _start(shown, mode)
    assert "못했어요" in shown._last_notice
    assert shown._notice_toast.isVisible()
    _assert_released(pc, shown, monkeypatch)


def test_a_frozen_screen_that_fails_to_open_takes_the_others_with_it(pc, shown, monkeypatch):
    class Second(pc.SelectionOverlay):
        def __init__(self, screen, frozen):
            if _frozen_screens(pc):
                raise RuntimeError("second monitor")
            super().__init__(screen, frozen)

    monkeypatch.setattr(pc, "SelectionOverlay", Second)
    _start(shown, "region")
    assert "못했어요" in shown._last_notice
    _assert_released(pc, shown, monkeypatch)


def test_no_monitor_ends_the_capture(pc, shown, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(pc.QGuiApplication, "screens", lambda: [])
        _start(shown, "region")
    assert "못했어요" in shown._last_notice
    _assert_released(pc, shown, monkeypatch)


def test_a_failure_after_the_choice_brings_the_window_back(pc, shown, monkeypatch):
    """The frozen screens are already gone here, so nothing else would bring the main window back."""
    with monkeypatch.context() as m:
        m.setattr(shown, "_make_pin", _broken)
        _start(shown, "pin")
        chosen = _frozen_screens(pc)[0]
        chosen.selected.emit(_gray(chosen._screen).toImage(), chosen.pos())
        spin(50)
    assert "못했어요" in shown._last_notice
    _assert_released(pc, shown, monkeypatch)

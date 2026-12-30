"""Captures started while the settings, or any window that blocks the others until it is closed, are open.

Qt gives no input to a window that such a dialog blocks. The frozen screen covered every monitor and took
neither a drag nor Esc: the first Esc closed the settings behind it, and the changes in them were lost."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu

from conftest import frozen_screens, isolated_env, spin

LEFT, NO_KEYS = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier


@pytest.fixture
def settings(pc, shown):
    """The settings, blocking every other window as they do under exec()."""
    dialog = pc.SettingsDialog(shown.cfg, hotkey_ok=True)
    dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    dialog.show()
    yield dialog
    while (open_dialog := QApplication.activeModalWidget()) is not None:
        open_dialog.close()


# Input goes to the window, as it does from Windows. QTest on the widget would skip Qt's check for a dialog.
def _drag(widget, start=QPoint(20, 20), end=QPoint(90, 70)):
    window = widget.windowHandle()
    QTest.mousePress(window, LEFT, NO_KEYS, start)
    QTest.mouseMove(window, end)
    QTest.mouseRelease(window, LEFT, NO_KEYS, end)
    spin(50)


def _click(button):
    window = button.window()
    QTest.mouseClick(window.windowHandle(), LEFT, NO_KEYS, button.mapTo(window, button.rect().center()))
    spin(50)


def _escape(widget):
    QTest.keyClick(widget.windowHandle(), Qt.Key.Key_Escape)
    spin(50)


def _freeze(toolbar, mode):
    (toolbar.start_inspect if mode in ("eyedropper", "ruler") else toolbar.capture)(mode)
    spin(300)
    frozen = frozen_screens()
    assert len(frozen) == 2
    return frozen


def _moves(pin):
    before = pin.pos()
    _drag(pin)
    return pin.pos() != before


@pytest.mark.parametrize("monitor", [0, 1])
@pytest.mark.parametrize("mode", ["region", "pin"])
def test_a_drag_captures(shown, settings, mode, monitor):
    _drag(_freeze(shown, mode)[monitor])
    assert len(shown.history) == 1
    assert len(shown._pins) == (mode == "pin")
    assert frozen_screens() == []
    assert settings.isVisible()


@pytest.mark.parametrize("mode", ["region", "pin", "eyedropper", "ruler"])
def test_esc_closes_the_frozen_screens_and_not_the_settings(shown, settings, mode):
    _escape(_freeze(shown, mode)[1])
    assert frozen_screens() == []
    assert shown._capturing is False
    assert settings.isVisible()


def test_the_main_window_is_not_hidden_meanwhile(shown, settings):
    """Coming back it would cover the settings. It is blocked as well, so then nothing would take a click."""
    _freeze(shown, "region")
    assert shown.isVisible()


@pytest.mark.parametrize("folder_dialog", [False, True])
def test_the_result_opens_behind_the_settings(shown, settings, folder_dialog):
    if folder_dialog:                                        # Windows shows its own. Qt keeps an invisible one.
        dialog = QFileDialog(settings)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialog.show()
    shown.hide()                                             # PinCapture usually sits in the tray
    shown.cfg["show_viewer_after_capture"] = True
    _drag(_freeze(shown, "region")[0])
    spin(700)                                                # _bring_to_front tries again for a while
    assert len(shown.history) == 1
    assert shown.isVisible()
    assert QApplication.activeWindow() is settings


def test_a_pin_made_meanwhile_takes_input_and_outlives_the_settings(shown, settings):
    """It often lands right on the settings, and then neither could be reached."""
    _drag(_freeze(shown, "pin")[0])
    pin = shown._pins[0]
    assert _moves(pin)
    settings.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    settings.close()
    spin(50)
    assert pin.isVisible() and _moves(pin)


def test_drawing_on_an_older_pin(shown, settings):
    """The hotkey starts drawing on a pin that the settings already block."""
    image = QImage(200, 150, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    settings.hide()
    pin = shown._make_pin(image, QPoint(100, 100))
    settings.show()
    assert not _moves(pin)
    pin.begin_markup("pen")
    _drag(pin)
    assert len(pin._marks) == 1
    _click(pin._bar._undo)
    assert pin._marks == []


def test_the_dialog_of_a_pin_stays_its_child(shown):
    """The hotkey starts drawing while the pin's own color dialog is open. As each other's parent, the two
    made Qt go round in circles as soon as one more dialog opened."""
    image = QImage(200, 150, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    pin = shown._make_pin(image, QPoint(100, 100))
    pin.begin_markup("pen")
    dialog = pin._markup_color_dialog(QColor("red"))
    dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
    dialog.show()
    shown.start_pin_markup()
    parents = [window.windowHandle().transientParent() for window in (dialog, pin, pin._bar)]
    dialog.close()
    assert parents == [pin.windowHandle(), None, None]


def test_the_blocked_capture_notice_can_be_closed(shown, settings):
    shown._capture_blocked()
    box = shown._blocked_box
    _click(box.button(box.StandardButton.Ok))
    assert not box.isVisible()


def test_an_open_menu_does_not_take_the_first_esc(shown):
    menu = QMenu()
    menu.addAction("item")
    menu.popup(QPoint(50, 50))
    assert QApplication.activePopupWidget() is menu
    _escape(_freeze(shown, "region")[0])
    assert frozen_screens() == []
    assert not menu.isVisible()


@pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("CI"),
                    reason="moves the real mouse and presses real keys; only on the Windows build machine")
def test_with_the_real_mouse_and_keyboard(tmp_path):
    """Which window is in front, and which one gets the input, is decided by Windows and not by Qt."""
    r = subprocess.run([sys.executable, "-X", "faulthandler", str(Path(__file__).with_name("real_input_probe.py"))],
                       env=dict(isolated_env(tmp_path), QT_QPA_PLATFORM="windows"),
                       capture_output=True, text=True, encoding="utf-8", timeout=180)
    print(r.stdout, r.stderr)
    held = json.loads(r.stdout.splitlines()[-1])
    assert [what for what, true in held.items() if not true] == []
    assert r.returncode == 0, "it got stuck after the last check above, or crashed while closing"

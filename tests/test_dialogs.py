"""The settings, the quick guide and the about window: they fit on a low screen, and nothing in them is cut off.

Created: 2026-12-31 by Claude Code
"""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox

from conftest import spin


@pytest.fixture
def opened(pc, monkeypatch):
    """Opens a window on a screen with that much height left above the taskbar."""
    dialogs = []

    def open_on(height, make):
        screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1280, height))
        monkeypatch.setattr(pc.QGuiApplication, "screenAt", staticmethod(lambda _pos: screen))
        dialogs.append(make())
        dialogs[-1].show()
        spin(20)
        return dialogs[-1]
    yield open_on
    for dialog in dialogs:
        dialog.close()


WINDOWS = {
    "settings": lambda pc: pc.SettingsDialog(pc.load_config(), hotkey_ok=True, hotkey_failed={"pin": "이미 쓰고 있어요"}),
    "guide": lambda pc: pc.WelcomeDialog(pc.load_config()),
    "about": lambda pc: pc.AboutDialog(),
}


# 1920x1080 at 100%, 125% and 150%, without the taskbar. Laptops usually come set to 125% or 150%.
@pytest.mark.parametrize("height", [1032, 816, 672])
@pytest.mark.parametrize("name", WINDOWS)
def test_the_window_fits_and_nothing_is_cut(pc, opened, name, height):
    dialog = opened(height, lambda: WINDOWS[name](pc))
    assert dialog.height() + 31 <= height, "higher than the screen, with its title bar"
    scrolls = dialog._area.verticalScrollBar().maximum() > 0
    assert not scrolls or dialog.height() == height - 40, "scrolls although there is room left"
    assert dialog._area.viewport().width() >= dialog.minimumWidth(), "the scroll bar takes its room from the text"
    assert dialog._area.horizontalScrollBar().maximum() == 0, "never sideways"
    last = dialog.findChildren(QPushButton)[-1]
    assert last.text() in ("취소", "시작하기", "닫기") and last.isVisible()
    assert dialog.rect().contains(QRect(last.mapTo(dialog, QPoint(0, 0)), last.size())), "out of reach"
    for label in dialog.findChildren(QLabel):
        assert label.height() >= label.heightForWidth(label.width()), f"cut off: {label.text()}"
    for kind in (QLineEdit, QComboBox, QSpinBox, QPushButton):
        for box in dialog.findChildren(kind):
            assert box.height() >= box.minimumSizeHint().height(), f"squeezed: {box}"


def test_the_window_gets_wider_for_a_wide_font(pc, opened):
    def make():
        dialog = pc.ScrollDialog("", 300, (22, 18, 22, 16))
        dialog.body.addWidget(QPushButton("넓은 글꼴 " * 20))
        return dialog
    area = opened(1032, make)._area
    assert area.horizontalScrollBar().maximum() == 0 and area.verticalScrollBar().maximum() == 0


def test_enter_still_presses_the_button_at_the_bottom(pc, opened, monkeypatch):
    monkeypatch.setattr(pc, "open_doc", lambda *_: pytest.fail("not this button"))
    for name in ("guide", "settings"):
        dialog = opened(672, lambda: WINDOWS[name](pc))
        QTest.keyClick(dialog, Qt.Key.Key_Return)
        assert dialog.result() == dialog.DialogCode.Accepted and not dialog.isVisible(), name


def _wheel(dialog, box):
    """One turn towards the user, with the mouse over the box."""
    QTest.wheelEvent(dialog.windowHandle(), QPointF(box.mapTo(dialog, box.rect().center())), QPoint(0, -120))
    spin(20)


def test_scrolling_past_a_box_does_not_change_it(pc, opened):
    dialog = opened(672, lambda: WINDOWS["settings"](pc))
    dialog.activateWindow()
    spin(20)
    bar = dialog._area.verticalScrollBar()
    for box, value in ((dialog.cb_format, dialog.cb_format.currentText), (dialog.sp_quality, dialog.sp_quality.value)):
        bar.setValue(0)
        before = value()
        _wheel(dialog, box)
        assert value() == before and not box.hasFocus(), "the setting stays"
        assert bar.value() > 0, "the page scrolls"

        bar.setValue(0)
        box.setFocus()
        _wheel(dialog, box)
        assert value() != before and bar.value() == 0, "a box that was clicked still takes the wheel"
        dialog.ed_dir.setFocus()


@pytest.fixture
def startup(pc, monkeypatch):
    """Stands in for Windows: is auto-start on, what was asked of it, and why it refuses."""
    windows = SimpleNamespace(on=False, asked=[], refuses="", warnings=[])

    def set_startup(on):
        windows.asked.append(on)
        if windows.refuses:
            return False, windows.refuses
        windows.on = on
        return True, ""
    monkeypatch.setattr(pc, "IS_WINDOWS", True)
    monkeypatch.setattr(pc, "startup_enabled", lambda: windows.on)
    monkeypatch.setattr(pc, "set_startup", set_startup)
    monkeypatch.setattr(QMessageBox, "warning", lambda _parent, *text: windows.warnings.append(text))
    return windows


@pytest.mark.parametrize("on", [False, True])
def test_auto_start_shows_what_is_set_and_changes_on_ok(pc, startup, on):
    startup.on = on
    cfg = pc.load_config()
    dialog = pc.SettingsDialog(cfg, hotkey_ok=True)
    assert dialog.ck_startup.isChecked() is on and dialog.ck_startup.isEnabled()
    dialog._accept()
    assert startup.asked == [], "not touched, so Windows is left alone"

    dialog = pc.SettingsDialog(cfg, hotkey_ok=True)
    dialog.ck_startup.setChecked(not on)
    assert startup.asked == [], "only when OK is pressed"
    dialog._accept()
    assert startup.asked == [not on] and startup.on is not on and not startup.warnings
    assert dialog.result() == dialog.DialogCode.Accepted


def test_auto_start_that_cannot_be_changed(pc, startup):
    """The window stays open and shows how it really is. OK then saves the rest."""
    startup.refuses = "시작 프로그램에 바로가기를 만들지 못했어요.\n액세스가 거부되었습니다."
    cfg = pc.load_config()
    dialog = pc.SettingsDialog(cfg, hotkey_ok=True)
    dialog.ed_prefix.setText("샷")
    dialog.ck_startup.setChecked(True)
    dialog._accept()
    assert startup.warnings == [("자동 실행", startup.refuses)]
    assert not dialog.ck_startup.isChecked() and dialog.result() != dialog.DialogCode.Accepted
    assert cfg["filename_prefix"] == "캡처"
    dialog._accept()
    assert startup.asked == [True] and cfg["filename_prefix"] == "샷"
    assert dialog.result() == dialog.DialogCode.Accepted

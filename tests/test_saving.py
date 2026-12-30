"""A capture, or a copy of one, that could not be written must not look saved."""
import json
from pathlib import Path

import pytest
from PySide6.QtCore import QFile, QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from conftest import frozen_screens, gray, spin


@pytest.fixture
def image():
    image = QImage(300, 200, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.darkCyan)
    return image


@pytest.fixture
def full_disk(pc, monkeypatch):
    """Everything can be opened and nothing can be written. Qt only finds out when it empties its buffer."""
    class Full(QFile):
        def flush(self):
            super().flush()
            return False

        def errorString(self):
            return "disk full"
    monkeypatch.setattr(pc, "QFile", Full)


class Tray:
    def __init__(self):
        self.said = []

    def showMessage(self, title, text, *rest):
        self.said.append(text)


def _saved(toolbar):
    folder = Path(toolbar.cfg["save_dir"])
    return sorted(folder.iterdir()) if folder.is_dir() else []


@pytest.mark.parametrize("pin", [False, True])
@pytest.mark.parametrize("notify, clipboard", [(True, True), (False, True), (False, False)])
def test_a_folder_that_cannot_be_used(toolbar, image, tmp_path, pin, notify, clipboard):
    """The drive is unplugged, or Windows protects the folder. It used to say "copied to the clipboard", or nothing."""
    (tmp_path / "file").write_text("in the way")
    toolbar.cfg.update(save_dir=str(tmp_path / "file" / "captures"), notify=notify, clipboard=clipboard)
    toolbar._tray = tray = Tray()
    toolbar._finish(image, QPoint(50, 50) if pin else None, pin)
    told = toolbar._notice_toast.label.text()
    assert "저장하지 못했어요" in told and toolbar.cfg["save_dir"] in told
    assert tray.said == ([told] if notify else [])
    assert toolbar.history[0].path is None
    assert toolbar.history[0].full_image() is not None


def test_a_full_disk(toolbar, image, full_disk):
    """QImage.save(path) calls this a success and leaves an empty file."""
    toolbar._finish(image, None, False)
    assert "disk full" in toolbar._notice_toast.label.text()
    assert toolbar.history[0].path is None
    assert _saved(toolbar) == []


@pytest.mark.parametrize("start", ["full", "region", "eyedropper"])
def test_the_message_is_not_in_the_next_capture(pc, toolbar, image, full_disk, monkeypatch, start):
    """It stays for 8 seconds, in front of everything. So does the one on a pin, for 6."""
    toolbar._finish(image, None, False)
    pin = toolbar._make_pin(image, QPoint(10, 10))
    pin.show_toast("저장하지 못했어요.", 6000)
    messages = [toolbar._notice_toast, pin._toast]
    assert all(m.isVisible() for m in messages)
    seen = []
    monkeypatch.setattr(pc, "grab_screen_raw",
                        lambda screen: seen.extend(m.isVisible() for m in messages) or gray(screen))
    toolbar.start_inspect(start) if start == "eyedropper" else toolbar.capture(start)
    spin(200)
    for frozen in frozen_screens():
        frozen.close()
    assert seen and not any(seen)


def test_a_saved_capture_is_announced_as_before(toolbar, image):
    toolbar.cfg["notify"] = True
    toolbar._tray = tray = Tray()
    toolbar._finish(image, None, False)
    [path] = _saved(toolbar)
    assert QImage(str(path)).size() == image.size()
    assert toolbar.history[0].path == str(path)
    assert tray.said == [f"저장했어요: {path}"]


@pytest.mark.parametrize("kind", ["png", "jpg"])
def test_a_prefix_that_windows_does_not_allow(pc, toolbar, image, monkeypatch, tmp_path, kind):
    """From an older version or a hand-edited file. On Windows ':' hid the capture and still said "saved"."""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"filename_prefix": '..\\../10:12 a*b?"<|>\t'}), encoding="utf-8")
    monkeypatch.setattr(pc, "CONFIG_PATH", config)
    toolbar.cfg.update(filename_prefix=pc.load_config()["filename_prefix"], file_format=kind)
    toolbar._finish(image, None, False)
    [path] = _saved(toolbar)
    assert path.name.startswith(".._.._10_12 a_b______"), path.name
    assert not QImage(str(path)).isNull()


def test_the_settings_replace_such_characters_at_once(pc, toolbar):
    dialog = pc.SettingsDialog(toolbar.cfg, hotkey_ok=True)
    dialog.show()
    field = dialog.ed_prefix
    field.setText("ab")
    field.setCursorPosition(1)
    QTest.keyClicks(field, "1/2")
    assert field.text() == "a1_2b"
    assert "_로 바꿨어요" in pc.QToolTip.text()
    QApplication.clipboard().setText('10:12 "x"')
    field.selectAll()
    field.paste()
    assert field.text() == "10_12 _x_"
    dialog._accept()
    assert toolbar.cfg["filename_prefix"] == "10_12 _x_"


def _pick(monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (str(path), "")))


@pytest.mark.parametrize("name", ["gone/x.png", "x.pdf", "x"])
def test_save_as_that_fails(pc, toolbar, image, monkeypatch, tmp_path, name):
    """The pin said "saved" and the library said nothing."""
    target = tmp_path / name
    _pick(monkeypatch, target)
    pin = toolbar._make_pin(image, QPoint(10, 10))
    _, acts = pin.build_menu()
    pin.apply_menu_action(acts["save"], acts)
    assert "저장하지 못했어요" in pin._toast.label.text()
    told = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda parent, title, text: told.append(text)))
    toolbar.history = [pc.HistoryEntry(image=image)]
    toolbar.populate()
    toolbar._save_selected_as()
    assert len(told) == 1 and "저장하지 못했어요" in told[0]
    assert not target.exists()


@pytest.mark.parametrize("name", ["x.png", "x.jpg", "X.PNG"])
def test_save_as(pc, toolbar, image, monkeypatch, tmp_path, name):
    target = tmp_path / name
    _pick(monkeypatch, target)
    pin = toolbar._make_pin(image, QPoint(10, 10))
    _, acts = pin.build_menu()
    pin.apply_menu_action(acts["save"], acts)
    assert pin._toast.label.text() == "저장했어요."
    assert QImage(str(target)).size() == image.size()


def test_an_existing_file_is_kept_when_its_type_is_wrong(toolbar, pc, image, tmp_path):
    notes = tmp_path / "notes.txt"
    notes.write_text("mine")
    assert pc.write_image(image, notes)
    assert notes.read_text() == "mine"


def test_copying_several_says_how_many_are_missing(pc, toolbar, image, full_disk):
    """Captures that are not saved are first written to a temporary file."""
    toolbar.history = [pc.HistoryEntry(image=image), pc.HistoryEntry(image=image)]
    toolbar.populate()
    toolbar.listw.selectAll()
    toolbar._copy_selected()
    assert toolbar._notice_toast.label.text() == "2개 가운데 2개는 복사하지 못했어요."

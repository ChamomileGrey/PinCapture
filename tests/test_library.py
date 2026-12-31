"""The library: its right-click menu, new names, the recycle bin, dragging to other programs, pictures read when seen.

Created: 2026-12-31 by Claude Code
"""
import ctypes
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QFile, QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QDrag, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMenu, QMessageBox

from conftest import isolated_env, real_input, spin

LEFT, RIGHT = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
CTRL, NO_KEYS = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.NoModifier
SHOW, RENAME, TRASH = "탐색기에서 보기", "이름 바꾸기…", "파일을 휴지통으로 보내기"


def _picture(color, width=300, height=200):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    return image


@pytest.fixture
def library(pc, toolbar):
    """Row 0 is not saved. Rows 1 to 3 are files."""
    folder = Path(toolbar.cfg["save_dir"])
    folder.mkdir()
    for age, color in enumerate(("red", "green", "blue")):
        file = folder / f"{color}.png"
        _picture(color).save(str(file))
        os.utime(file, (1e9 - age, 1e9 - age))
    toolbar._scan_existing_files()
    toolbar.history.insert(0, pc.HistoryEntry(image=_picture("white")))
    toolbar.populate()
    toolbar.resize(1000, 1000)
    toolbar.show()
    toolbar.activateWindow()
    toolbar.listw.setFocus()
    spin(100)
    return toolbar


def _files(library):
    return sorted(file.name for file in Path(library.cfg["save_dir"]).iterdir())


def _shown(library):
    """What the list says, row by row."""
    items = [library.listw.item(row) for row in range(library.listw.count())]
    assert len(items) == len(library.history)
    return [Path(item.toolTip()).name if entry.path else None for item, entry in zip(items, library.history)]


def _select(library, *rows):
    library._select_only(rows[0])
    for row in rows[1:]:
        library.listw.item(row).setSelected(True)


def _middle(library, row):
    return library.listw.visualItemRect(library.listw.item(row)).center()


def _mouse(action, widget, spot, *button_and_keys):
    """Input goes to the window, as it does from Windows."""
    window = widget.window()
    action(window.windowHandle(), *button_and_keys, widget.mapTo(window, spot))


def _right_click(widget, spot):
    _mouse(QTest.mouseMove, widget, spot - QPoint(9, 9))             # Qt opens the menu of the widget it last moved over
    _mouse(QTest.mouseClick, widget, spot, RIGHT, NO_KEYS)
    spin(20)


@pytest.fixture
def menu(pc, monkeypatch):
    """Chooses the entry that begins with menu.choose. Every menu that opened is in menu.seen: text -> is it on."""
    class Menu(QMenu):
        choose, seen = None, []

        def exec(self, _place):
            entries = [entry for entry in self.actions() if entry.text()]
            Menu.seen.append({entry.text().split("\t")[0]: entry.isEnabled() for entry in entries})
            return next((entry for entry in entries if self.choose and entry.text().startswith(self.choose)), None)
    monkeypatch.setattr(pc, "QMenu", Menu)
    return Menu


@pytest.mark.parametrize("selected, clicked, about, off", [
    ([0], 2, [2], []), ([2, 3], 3, [2, 3], [RENAME]), ([2], 0, [0], [SHOW, RENAME, TRASH]), ([0, 2], 0, [0, 2], [RENAME])])
def test_the_menu_is_about_the_capture_that_was_clicked(library, menu, selected, clicked, about, off):
    _select(library, *selected)
    _right_click(library.listw.viewport(), _middle(library, clicked))
    offered, = menu.seen
    assert library._selected_rows() == about
    assert [text for text, on in offered.items() if not on] == off


def test_the_menu_of_the_big_picture(library, menu):
    """It is about that picture, even while several captures are selected."""
    _select(library, 1, 3)
    _right_click(library.preview, library.preview.rect().center())
    assert library._selected_rows() == [1] and menu.seen[0][RENAME]
    library.listw.selectAll()
    library._remove_selected()
    _right_click(library.preview, library.preview.rect().center())
    assert len(menu.seen) == 1


def test_no_menu_where_no_capture_is(library, menu):
    viewport = library.listw.viewport()
    _right_click(viewport, QPoint(20, viewport.height() - 10))
    assert menu.seen == []


@pytest.mark.parametrize("text, action", [
    ("클립보드에 복사", "_copy_selected"), ("다른 이름으로 저장", "_save_selected_as"), ("화면에 고정", "_pin_selected"),
    (SHOW, "_show_selected_in_folder"), (RENAME, "_rename_selected"), ("목록에서 제거", "_remove_selected"),
    (TRASH, "_trash_selected")])
def test_the_entries_of_the_menu(library, menu, monkeypatch, text, action):
    done = []
    monkeypatch.setattr(library, action, lambda: done.append(library._selected_rows()))
    menu.choose = text
    _right_click(library.listw.viewport(), _middle(library, 1))
    assert done == [[1]]


def test_a_capture_taken_while_the_menu_is_open_is_left_alone(library, menu, monkeypatch):
    """It is the selected one then, so the menu would throw away the wrong file."""
    trashed, choose = [], menu.exec
    menu.choose = TRASH
    monkeypatch.setattr(library, "_trash_selected", lambda: trashed.append(library._selected_rows()))
    monkeypatch.setattr(menu, "exec", lambda self, place: library._finish(_picture("gold"), None, False) or choose(self, place))
    _right_click(library.listw.viewport(), _middle(library, 1))
    assert len(menu.seen) == 1 and len(library.history) == 5 and trashed == []


# ---------- new names ----------
def _answer(*answers):
    """Type each answer into the next dialog that asks for a name, and press Enter. None presses Esc.

    Returns the names that the dialogs opened with. They are selected, so that typing replaces them.
    A dialog too many is emptied and closed, and is in that list as well."""
    asked = []

    def next_dialog():
        dialog = QApplication.activeModalWidget()
        if dialog is None:
            return
        QTimer.singleShot(0, next_dialog)
        field = dialog.findChild(QLineEdit)
        asked.append(field and field.text())
        answer = answers[len(asked) - 1] if field and len(asked) <= len(answers) else None
        if field and len(asked) > len(answers):
            field.clear()                                            # or it would be asked forever, if Esc did not work
        if answer is None:
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            return
        assert field.selectedText() == field.text()
        QTest.keyClicks(field, answer)
        QTest.keyClick(dialog, Qt.Key.Key_Return)
    QTimer.singleShot(0, next_dialog)
    return asked


def test_a_new_name(library):
    library._select_only(2)
    name = "figure 1 of the second measurement"
    asked = _answer(name)
    QTest.keyClick(library.listw, Qt.Key.Key_F2)
    assert asked == ["green"]
    assert _files(library) == ["blue.png", f"{name}.png", "red.png"]
    assert _shown(library) == [None, "red.png", f"{name}.png", "blue.png"]
    assert library.listw.item(2).text().startswith(f"{name}\n") and f"{name}.png" in library.info.text()
    assert abs(_middle(library, 2).x() - _middle(library, 1).x()) <= 1       # it is wider now, and still in the middle
    assert library.history[2].full_image().pixelColor(5, 5) == QColor("green")


@pytest.mark.parametrize("typed, name", [
    ("Red", "Red.png"), ("a/b:c", "a_b_c.png"), ("x.png", "x.png"), (" x ", "x.png"), ("v1.2", "v1.2.png"),
    (" ", "red.png"), ("red", "red.png"), (None, "red.png")])
def test_what_can_be_typed_as_a_name(library, typed, name):
    library._select_only(1)
    asked = _answer(typed)
    library._rename_selected()
    assert asked == ["red"] and _files(library) == sorted(["blue.png", "green.png", name])
    assert _shown(library)[1] == name


def test_a_name_that_is_taken(library, monkeypatch):
    """Nothing is overwritten. It asks again, with what was typed."""
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda parent, title, text: warned.append(text)))
    library._select_only(1)
    asked = _answer("blue", "green", None)
    library._rename_selected()
    assert asked == ["red", "blue", "green"]
    assert len(warned) == 2 and all("같은 이름의 파일이 이미 있어요." in text for text in warned)
    assert _shown(library) == [None, "red.png", "green.png", "blue.png"]
    for entry, color in zip(library.history[1:], ("red", "green", "blue")):
        assert entry.full_image().pixelColor(5, 5) == QColor(color)


@pytest.mark.parametrize("name", ["a\0b", "x" * 300])
def test_a_name_that_the_disk_refuses(pc, library, name):
    path, reason = pc.rename_file(library.history[1].path, name)
    assert not path and reason
    assert _files(library) == ["blue.png", "green.png", "red.png"]


def test_the_same_name_changes_nothing(pc, library, monkeypatch):
    monkeypatch.setattr(pc, "rename_file", lambda old, name: pytest.fail(name))
    library._select_only(1)
    _answer("red")
    library._rename_selected()


def test_a_capture_taken_while_the_name_is_asked(library):
    """The rows move down by one then."""
    library._select_only(1)
    QTimer.singleShot(0, lambda: library._finish(_picture("gold"), None, False))
    _answer("renamed")
    library._rename_selected()
    assert _shown(library)[1:] == [None, "renamed.png", "green.png", "blue.png"]


def test_a_capture_that_leaves_the_list_while_the_name_is_asked(library):
    """A new one pushes the last one out of a full list."""
    library._select_only(3)
    QTimer.singleShot(0, lambda: library._take_off_list(library.history[3:]))
    _answer("renamed")
    library._rename_selected()
    assert _files(library) == ["green.png", "red.png", "renamed.png"] and _shown(library) == [None, "red.png", "green.png"]


@pytest.mark.parametrize("rows", [[0], [1, 2]])
def test_only_one_saved_capture_gets_a_new_name(library, monkeypatch, rows):
    asked = []
    monkeypatch.setattr(library, "_ask_name", lambda name: asked.append(name) or "")
    _select(library, *rows)
    QTest.keyClick(library.listw, Qt.Key.Key_F2)
    assert asked == [] and "하나만 고르면" in library._notice_toast.label.text()


@pytest.mark.parametrize("name, shown", [
    ("캡처_20261231_235959", False), ("_20261231_235959_12", False), ("캡처_20261231_235959 수정", True), ("그림 1", True)])
def test_a_name_that_was_given_is_in_the_list(pc, name, shown):
    """The names that PinCapture gives only repeat the time."""
    assert (name in pc.HistoryEntry(path=f"/captures/{name}.png").label().split("\n")) is shown


# ---------- the recycle bin ----------
@pytest.fixture
def recycled(pc, monkeypatch):
    """What the tests put into the real recycle bin. It is taken out of there again."""
    files = []
    if sys.platform != "win32":
        (Path.home() / ".local/share").mkdir(parents=True, exist_ok=True)           # it is in there on Linux

    class File:
        def __init__(self, path):
            self.file = QFile(path)                                  # PySide crashes with super().moveToTrash()

        def moveToTrash(self):
            moved = self.file.moveToTrash()
            if moved:
                files.append(Path(self.file.fileName()))
            return moved

        def errorString(self):
            return self.file.errorString()
    monkeypatch.setattr(pc, "QFile", File)
    yield files
    for file in files:
        file.unlink()
        if sys.platform == "win32":
            file.with_name("$I" + file.name[2:]).unlink()            # its note about where the file was


def test_to_the_recycle_bin(library, recycled):
    """A capture that is not saved exists nowhere else, so it stays."""
    _select(library, 0, 1, 3)
    library._trash_selected()
    assert [QImage(str(file)).pixelColor(5, 5).name() for file in recycled] == ["#ff0000", "#0000ff"]
    assert _files(library) == ["green.png"]
    assert _shown(library) == [None, "green.png"] and library._selected_rows() == [1]
    assert library._notice_toast.label.text() == "2개를 휴지통으로 보냈어요. Windows 휴지통에서 되살릴 수 있어요."


def test_a_file_that_cannot_go_to_the_recycle_bin(pc, library, recycled, monkeypatch):
    """There is none on a network drive. The file must not be deleted instead."""
    class InUse(pc.QFile):
        def moveToTrash(self):
            return "green" not in self.file.fileName() and super().moveToTrash()

        def errorString(self):
            return "in use"
    monkeypatch.setattr(pc, "QFile", InUse)
    _select(library, 1, 2)
    library._trash_selected()
    assert _files(library) == ["blue.png", "green.png"]
    assert _shown(library) == [None, "green.png", "blue.png"]
    said = library._notice_toast.label.text().split("\n")
    assert said[0].startswith("1개를 휴지통으로 보냈어요.") and said[1].startswith("1개는") and said[2] == "in use"


# ---------- the folder ----------
def test_the_folder_of_a_capture(pc, library, monkeypatch):
    shown, folder = [], library.cfg["save_dir"]
    monkeypatch.setattr(pc, "show_in_folder", shown.append)
    library.history[1].path = os.path.join(folder, ".", "red.png")   # Explorer knows a file only by its plain path
    _select(library, 0, 1, 3)
    library._show_selected_in_folder()
    assert shown == [[os.path.join(folder, "red.png"), os.path.join(folder, "blue.png")]]

    def refused(_files):
        raise OSError(5, "access denied")
    monkeypatch.setattr(pc, "show_in_folder", refused)
    library._show_selected_in_folder()
    assert library._notice_toast.label.text() == "탐색기를 열지 못했어요.\naccess denied"
    library._select_only(1)
    os.unlink(library.history[1].path)                               # while the menu was open
    library._show_selected_in_folder()
    assert library._notice_toast.label.text().startswith("파일을 찾지 못했어요.")


@pytest.fixture
def com():
    ctypes.windll.ole32.CoInitialize(None)                           # Qt does this in the app, but not offscreen
    yield
    ctypes.windll.ole32.CoUninitialize()


@pytest.mark.skipif(sys.platform != "win32", reason="the shell of Windows")
def test_explorer_is_not_opened_for_a_file_that_is_gone(pc, com, tmp_path):
    with pytest.raises(OSError):
        pc.show_in_folder([str(tmp_path / "gone.png")])


@pytest.mark.skipif(sys.platform != "win32", reason="the shell of Windows")
@pytest.mark.parametrize("in_front, asked", [("CabinetWClass", 2), ("Notepad", 1)])
def test_explorer_is_asked_again(pc, monkeypatch, in_front, asked):
    """It selects nothing in a folder that it shows for the first time. A window that was closed is not opened again."""
    calls, errors = [], []

    def select(files):
        calls.append(files)
        if len(calls) == 2:
            raise OSError("gone meanwhile")
    monkeypatch.setattr(sys, "excepthook", lambda *error: errors.append(error))
    monkeypatch.setattr(pc, "_select_in_explorer", select)
    monkeypatch.setattr(pc, "window_class", lambda _hwnd: in_front)
    pc.show_in_folder(["a.png"])
    assert calls == [["a.png"]]
    spin(700)
    assert calls == [["a.png"]] * asked and not errors


# ---------- dragging ----------
@pytest.fixture
def drags(pc, monkeypatch):
    """The files of every drag to another program. The offscreen platform ends a drag at once."""
    done = []

    class Drag(QDrag):
        def exec(self, *actions):
            assert actions == (Qt.DropAction.CopyAction,)            # or Explorer would move the files away
            assert not self.pixmap().isNull()
            done.append([Path(url.toLocalFile()) for url in self.mimeData().urls()])
            return super().exec(*actions)
    monkeypatch.setattr(pc, "QDrag", Drag)
    return done


NEARLY_STILL, ANOTHER_PROGRAM = QPoint(3, 0), QPoint(-600, 0)


def _drag(widget, spot, way=ANOTHER_PROGRAM, button=LEFT):
    _mouse(QTest.mousePress, widget, spot, button, NO_KEYS)
    _mouse(QTest.mouseMove, widget, spot + NEARLY_STILL)
    _mouse(QTest.mouseMove, widget, spot + way)                      # the drag starts here, and Windows lets no other move through
    _mouse(QTest.mouseRelease, widget, spot + way, button, NO_KEYS)
    spin(20)


def test_dragging_captures_out_of_the_list(library, drags):
    viewport, places = library.listw.viewport(), [_middle(library, row) for row in range(4)]
    _drag(viewport, places[2], NEARLY_STILL)
    assert drags == [] and library._selected_rows() == [2]
    _drag(viewport, places[1])
    assert [file.name for file in drags[0]] == ["red.png"] and library._selected_rows() == [1]
    _mouse(QTest.mouseClick, viewport, places[3], LEFT, CTRL)
    for way in (ANOTHER_PROGRAM, places[2] - places[1]):             # the second one ends over another capture
        _drag(viewport, places[1], way)
        assert [file.name for file in drags[-1]] == ["red.png", "blue.png"] and library._selected_rows() == [1, 3]
    assert len(drags) == 3
    _mouse(QTest.mouseClick, viewport, places[1], LEFT, NO_KEYS)
    assert library._selected_rows() == [1]


def test_dragging_from_an_empty_place_still_selects(library, drags):
    viewport = library.listw.viewport()
    empty = QPoint(viewport.width() - 4, viewport.height() - 10)
    _drag(viewport, empty, QPoint(-20, _middle(library, 2).y()) - empty)
    _mouse(QTest.mouseMove, viewport, _middle(library, 0))
    assert library._selected_rows() == [2, 3] and drags == []


def test_dragging_the_big_picture(library, drags, menu):
    """Only that one, even while several captures are selected."""
    started, middle = [], library.preview.rect().center()
    library.preview.dragged.connect(lambda: started.append(True))
    _select(library, 2, 3)
    _drag(library.preview, middle, NEARLY_STILL)
    _drag(library.preview, middle, button=RIGHT)
    assert drags == []
    _select(library, 2, 3)                                           # the right button was about one capture
    _drag(library.preview, middle)
    assert drags == [[Path(library.history[2].path)]]
    library.listw.selectAll()
    library._remove_selected()
    _drag(library.preview, middle)
    assert len(started) == 1


def test_dragging_a_capture_that_is_not_saved(pc, library, drags):
    """The other program may read the file later, so the next copy must not delete it. The next start does."""
    _drag(library.listw.viewport(), _middle(library, 0))
    file = drags[0][0]
    assert file.parent == pc.DRAGGED_DIR and QImage(str(file)).pixelColor(5, 5) == QColor("white")
    library.listw.selectAll()
    library._copy_selected()
    assert file.exists()
    _drag(library.listw.viewport(), _middle(library, 0))
    assert len(drags[1]) == 4 and drags[1][0] != file
    pc.clear_copies()
    assert list(pc.DRAGGED_DIR.iterdir()) == []


def test_dragging_the_last_capture_after_its_file_was_deleted(pc, library, drags):
    """Its picture is still in memory."""
    library._finish(_picture("gold"), None, False)
    os.unlink(library.history[0].path)
    _drag(library.listw.viewport(), _middle(library, 0))
    file = drags[0][0]
    assert file.parent == pc.DRAGGED_DIR and QImage(str(file)).pixelColor(5, 5) == QColor("gold")


def test_copying_captures_when_the_first_cannot_be_read(library):
    """A program that takes a picture instead of files gets the next one."""
    Path(library.history[1].path).write_bytes(b"not a picture")
    _select(library, 1, 2)
    library._copy_selected()
    copied = QApplication.clipboard().mimeData()
    assert [Path(url.toLocalFile()).name for url in copied.urls()] == ["red.png", "green.png"]
    assert copied.imageData().pixelColor(5, 5) == QColor("green")


def test_a_capture_that_cannot_become_a_file(pc, library, drags, monkeypatch, tmp_path):
    """It is said once, not with every further move of the mouse."""
    (tmp_path / "file").write_text("in the way")
    monkeypatch.setattr(pc, "DRAGGED_DIR", tmp_path / "file" / "dragged")
    _select(library, 0, 1)
    library._drag(library._selected_entries())
    assert [file.name for files in drags for file in files] == ["red.png"]
    assert library._notice_toast.label.text() == "2개 가운데 1개는 파일로 만들지 못했어요."
    tried = []
    library.preview.dragged.connect(lambda: tried.append(True))
    library._select_only(0)
    _mouse(QTest.mousePress, library.preview, QPoint(200, 200), LEFT, NO_KEYS)
    for x in (100, 50):
        _mouse(QTest.mouseMove, library.preview, QPoint(x, 200))
    _mouse(QTest.mouseRelease, library.preview, QPoint(50, 200), LEFT, NO_KEYS)
    assert len(tried) == len(drags) == 1


# ---------- pictures are read when they are seen ----------
NOT_READ_YET = "#e3e7ee"


def _color(toolbar, row):
    return toolbar.listw.item(row).icon().pixmap(40, 40).toImage().pixelColor(20, 9).name()


def test_a_new_capture_has_its_picture_at_once(library):
    library.hide()
    library._finish(_picture("gold"), None, False)
    assert _color(library, 0) == QColor("gold").name()


def test_pictures_are_read_when_they_are_seen(pc, toolbar, monkeypatch):
    """Reading all 60 at the start took seconds. PinCapture starts with Windows, and mostly stays in the tray."""
    folder = Path(toolbar.cfg["save_dir"])
    folder.mkdir()
    for number in range(20):
        _picture("red", 400, 100 + number).save(str(folder / f"{number:02}.png"))
        os.utime(folder / f"{number:02}.png", (1e9 - number, 1e9 - number))
    (folder / "00.png").write_bytes(b"not a picture")
    read = []

    class Reader(pc.QImageReader):
        def __init__(self, path):
            super().__init__(path)
            read.append(int(Path(path).stem))
    monkeypatch.setattr(pc, "QImageReader", Reader)
    toolbar._scan_existing_files()
    toolbar.populate()
    spin(100)
    assert read == [] and {_color(toolbar, row) for row in range(20)} == {NOT_READ_YET}
    toolbar.show()
    spin(300)
    seen = len(read)
    assert 1 < seen < 10 and read == list(range(seen))
    assert [_color(toolbar, row) for row in (1, seen - 1, seen)] == ["#ff0000", "#ff0000", NOT_READ_YET]
    toolbar.listw.scrollToBottom()
    toolbar._read_next_thumbnail()
    assert len(read) == seen + 1                                     # one at a time, or the window would not answer
    spin(300)
    assert len(read) == len(set(read)) < 20 and read[-1] == 19
    assert toolbar.listw.item(19).text().endswith("400×119") and "×" not in toolbar.listw.item(0).text()
    assert _color(toolbar, 0) not in (NOT_READ_YET, "#000000")       # the icon of PinCapture for what is no picture


@real_input
def test_with_the_real_mouse_and_keyboard(other_program, tmp_path):
    """Whether another program gets the files, and the menu the keyboard, is decided by Windows and not by Qt."""
    assert other_program("front")
    r = subprocess.run([sys.executable, "-X", "faulthandler", str(Path(__file__).with_name("real_input_probe.py")), "library"],
                       env=dict(isolated_env(tmp_path), QT_QPA_PLATFORM="windows"),
                       capture_output=True, text=True, encoding="utf-8", timeout=180)
    print(r.stdout, r.stderr)
    held = json.loads(r.stdout.splitlines()[-1])
    assert [what for what, true in held.items() if not true] == []
    assert r.returncode == 0, "it got stuck after the last check above, or crashed while closing"
    assert [[Path(file).name for file in files] for files in other_program("dropped")] == [
        ["red.png"], ["red.png", "blue.png"], ["green.png"]]

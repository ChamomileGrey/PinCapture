"""History pane (보관함): multi-select copy / save / pin / remove (v0.5.3)."""
import os
import pathlib

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from conftest import spin


def _img(w, h, color):
    im = QImage(w, h, QImage.Format.Format_RGB32)
    im.fill(QColor(color))
    return im


def _setup(pc, toolbar, tmp_path):
    save = pathlib.Path(toolbar.cfg["save_dir"])
    save.mkdir(parents=True, exist_ok=True)
    for i, c in enumerate(["red", "green", "blue"]):
        f = save / f"캡처_2026102{i}_120000.png"
        _img(300 + i * 10, 200, c).save(str(f), "PNG")
        os.utime(f, (1e9 + i, 1e9 + i))
    toolbar.history = []
    toolbar._scan_existing_files()
    toolbar.history.insert(0, pc.HistoryEntry(image=_img(400, 240, "yellow")))   # unsaved, in memory
    toolbar.populate()
    toolbar.show()
    spin(50)
    return save


def test_multi_select_actions(pc, toolbar, tmp_path, monkeypatch):
    _setup(pc, toolbar, tmp_path)
    L = toolbar.listw
    assert L.count() == 4 and toolbar._selected_rows() == [0]

    L.clearSelection()
    L.item(0).setSelected(True)
    L.item(2).setSelected(True)
    spin(20)
    assert toolbar._selected_rows() == [0, 2]
    assert "2개 선택" in toolbar.info.text()
    assert toolbar.b_remove.text() == "목록에서 제거 (2)"

    toolbar._copy_selected()
    md = QApplication.clipboard().mimeData()
    urls = [u.toLocalFile() for u in md.urls()]
    assert len(urls) == 2 and all(pathlib.Path(u).exists() for u in urls)
    assert md.hasImage()

    out = tmp_path / "out"
    out.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", staticmethod(lambda *a, **k: str(out)))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: None))
    toolbar._save_selected_as()
    assert len(list(out.iterdir())) == 2

    toolbar._pin_selected()
    spin(20)
    assert len(toolbar._pins) == 2
    assert len({(p.x(), p.y()) for p in toolbar._pins}) == 2       # cascaded, not stacked

    toolbar._remove_selected()
    spin(20)
    assert len(toolbar.history) == 2 and L.count() == 2
    assert toolbar._selected_rows() == [0]


def test_quitting_leaves_only_a_picture_on_the_clipboard(pc, toolbar, tmp_path, monkeypatch):
    """The files are deleted then, so nothing may point to them any more."""
    _setup(pc, toolbar, tmp_path)
    pc.COPIES_DIR.mkdir(parents=True, exist_ok=True)
    earlier = pc.COPIES_DIR / "earlier.png"
    earlier.touch()
    toolbar.listw.selectAll()
    toolbar._copy_selected()
    clip = QApplication.clipboard()
    assert len(clip.mimeData().urls()) == 4                          # three are saved, one is not
    copy, = pc.COPIES_DIR.iterdir()
    assert copy != earlier and str(copy.name) in [u.fileName() for u in clip.mimeData().urls()]

    pc.clear_copies_at_exit()                                        # another program has copied something since
    assert len(clip.mimeData().urls()) == 4 and not copy.exists()

    monkeypatch.setattr(type(clip), "ownsClipboard", lambda _clip: True)     # never true on the offscreen platform
    pc.clear_copies_at_exit()
    assert clip.mimeData().urls() == []
    assert clip.image().size().toTuple() == (400, 240)


def test_saved_captures_do_not_stay_in_memory(toolbar):
    """One 4K screen takes 33 MB, and the library holds up to 150 captures."""
    for color in ("red", "green", "blue"):
        toolbar._finish(_img(300, 200, color), None, False)
    assert [e._image is not None for e in toolbar.history] == [True, False, False]
    toolbar._select_only(2)
    assert toolbar._cur_img.pixelColor(5, 5) == QColor("red")        # read from its file


def test_captures_that_are_nowhere_else_stay_in_memory(toolbar):
    toolbar.cfg["autosave"] = False
    toolbar._finish(_img(300, 200, "red"), None, False)
    toolbar.cfg["autosave"] = True
    toolbar._finish(_img(300, 200, "green"), None, False)
    os.unlink(toolbar.history[0].path)
    toolbar.cfg["filename_prefix"] = "next"                          # or it gets the name that is free again
    toolbar._finish(_img(300, 200, "blue"), None, False)
    assert [e.full_image().pixelColor(5, 5).name() for e in toolbar.history] == ["#0000ff", "#008000", "#ff0000"]


def test_an_older_capture_still_finds_its_pin(toolbar):
    """A JPG no longer has the same pixels as the pin."""
    toolbar.cfg.update(file_format="jpg", pin_after_capture=True)
    for color in ("red", "green", "blue"):
        image = _img(300, 200, color)
        for x in range(300):
            image.setPixelColor(x, x % 200, QColor("white"))
        toolbar._finish(image, None, False)
    toolbar._select_only(2)
    assert toolbar._pin_for_tool() is toolbar._pins[0]


def test_a_capture_whose_file_is_gone(pc, toolbar):
    for color in ("red", "green"):
        toolbar._finish(_img(300, 200, color), None, False)
    os.unlink(toolbar.history[1].path)
    toolbar._select_only(1)
    assert toolbar.preview._no_image == pc.PreviewPane.FILE_GONE
    toolbar._select_only(0)
    toolbar._remove_selected()
    toolbar._remove_selected()
    assert toolbar.preview._no_image == pc.PreviewPane.NO_CAPTURES


def test_keyboard_shortcuts(pc, toolbar, tmp_path):
    _setup(pc, toolbar, tmp_path)
    L = toolbar.listw
    toolbar.activateWindow()
    L.setFocus()
    QTest.keyClick(L, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert len(toolbar._selected_rows()) == 4
    QApplication.clipboard().clear()
    QTest.keyClick(L, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    md = QApplication.clipboard().mimeData()
    assert md.hasUrls() and len(md.urls()) == 4                      # files, not item text
    QTest.keyClick(L, Qt.Key.Key_Delete)
    assert L.count() == 0 and not toolbar.history
    assert "아직 캡처가 없어요" in toolbar.info.text()

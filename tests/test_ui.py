"""v0.7.0 UI: welcome guide, About dialog, Ko-fi link, hotkey labels, config compatibility."""
import json
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton

from conftest import spin


def _blob(widget):
    return "\n".join(w.text() for w in widget.findChildren(QLabel))


def test_hotkey_label(pc):
    assert pc.hotkey_label("<ctrl>+<alt>+a") == "Ctrl+Alt+A"
    assert pc.hotkey_label("<ctrl>+<shift>+s") == "Ctrl+Shift+S"
    assert pc.hotkey_label("<print_screen>") == "PrintScreen"
    assert pc.hotkey_label("") == "없음"
    assert pc.hotkey_label("   ") == "없음"


def test_prepare_config_fresh_install_shows_welcome_later(pc, tmp_path, monkeypatch):
    cfg_dir = tmp_path / ".pincapture"
    path = cfg_dir / "config.json"
    monkeypatch.setattr(pc, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(pc, "CONFIG_PATH", path)
    cfg = pc.prepare_config()
    assert cfg["welcome_seen"] is False
    assert path.is_file()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["welcome_seen"] is False
    assert saved["hotkeys"]["region"] == "<ctrl>+<alt>+a"
    assert pc.should_auto_welcome(cfg, start_in_tray=False, tray_available=True) is True
    assert pc.should_auto_welcome(cfg, start_in_tray=True, tray_available=True) is False
    assert pc.should_auto_welcome(cfg, start_in_tray=True, tray_available=False) is True


def test_prepare_config_upgrade_does_not_nag(pc, tmp_path, monkeypatch):
    """0.6.x files have no welcome_seen. Treat them as people who already use the app."""
    cfg_dir = tmp_path / ".pincapture"
    cfg_dir.mkdir()
    path = cfg_dir / "config.json"
    path.write_text(json.dumps({
        "autosave": False,
        "filename_prefix": "샷",
        "hotkeys": {"region": "<ctrl>+<alt>+b"},
        "custom_future": {"keep": True},
    }, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(pc, "CONFIG_DIR", cfg_dir)
    monkeypatch.setattr(pc, "CONFIG_PATH", path)
    cfg = pc.prepare_config()
    assert cfg["welcome_seen"] is True
    assert cfg["autosave"] is False
    assert cfg["filename_prefix"] == "샷"
    assert cfg["hotkeys"]["region"] == "<ctrl>+<alt>+b"
    assert cfg["hotkeys"]["window"] == "<ctrl>+<alt>+w"   # missing modes still get defaults
    assert cfg["custom_future"] == {"keep": True}
    assert pc.should_auto_welcome(cfg, start_in_tray=False, tray_available=False) is False
    again = json.loads(path.read_text(encoding="utf-8"))
    assert again["custom_future"] == {"keep": True}
    assert again["welcome_seen"] is True


def test_welcome_lists_hotkeys_and_pin_usage(pc):
    dlg = pc.WelcomeDialog(pc.DEFAULTS)
    blob = _blob(dlg)
    assert "Ctrl+Alt+A" in blob
    assert "Ctrl+Alt+W" in blob
    assert "Ctrl+Alt+F" in blob
    assert "Ctrl+Alt+Q" in blob
    assert "휠" in blob
    assert "핀" in blob
    buttons = [b.text() for b in dlg.findChildren(QPushButton)]
    assert "시작하기" in buttons
    assert "후원하기" not in buttons
    dlg.close()


def test_the_guide_opens_the_manual(pc, monkeypatch, tmp_path):
    opened, told = [], []
    monkeypatch.setattr(pc.QDesktopServices, "openUrl", lambda url: opened.append(Path(url.toLocalFile())) or True)
    monkeypatch.setattr(QMessageBox, "information", lambda _parent, _title, text: told.append(text))
    dlg = pc.WelcomeDialog(pc.DEFAULTS)
    button = next(b for b in dlg.findChildren(QPushButton) if b.text() == "자세한 사용법")
    button.click()
    assert [path.name for path in opened] == ["사용법.txt"] and opened[0].is_file() and not told
    monkeypatch.setattr(pc, "app_dir", lambda: tmp_path)
    button.click()
    assert len(opened) == 1 and str(tmp_path / "사용법.txt") in told[0], "it is gone, so say where it should be"


def test_about_has_brand_license_and_kofi(pc, monkeypatch):
    opened = []

    def _open(url):
        opened.append(url.toString())
        return True

    monkeypatch.setattr(pc.QDesktopServices, "openUrl", _open)
    dlg = pc.AboutDialog()
    blob = _blob(dlg)
    assert pc.APP_VERSION in blob
    assert "캐모마일그레이" in blob
    assert "ChamomileGrey" in blob
    assert "All rights reserved" in blob
    assert "재배포" in blob
    buttons = {b.text(): b for b in dlg.findChildren(QPushButton)}
    assert "후원하기" in buttons
    assert "서드파티 고지 열기" in buttons
    buttons["후원하기"].click()
    assert opened == [pc.KOFI_URL]
    assert "knighft" not in pc.KOFI_URL.lower()
    buttons["서드파티 고지 열기"].click()
    assert opened[-1].endswith("THIRD_PARTY_NOTICES.txt")
    assert "knighft" not in opened[-1].lower()
    dlg.close()


def test_tray_menu_groups_and_donate(pc, toolbar, monkeypatch):
    opened = []
    monkeypatch.setattr(pc.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()) or True)
    menu = toolbar._tray_menu()
    texts = [a.text() for a in menu.actions() if a.text()]
    assert texts[0] in ("창 열기", "창 숨기기")
    assert "후원하기" in texts
    assert "빠른 안내" in texts
    assert "정보" in texts
    assert "종료" in texts
    assert "창 보이기/숨기기" not in texts
    assert all("knighft" not in t.lower() for t in texts)
    for act in menu.actions():
        if act.text() == "후원하기":
            act.trigger()
    assert opened == [pc.KOFI_URL]
    menu.close()


def test_tray_menu_shows_the_hotkeys_as_they_are_now(pc, toolbar):
    menu = toolbar._tray_menu()

    def names():
        menu.aboutToShow.emit()
        return [a.text() for a in menu.actions()]
    assert "영역 지정" in names() and "클릭 통과 해제" in names(), "none is set"
    toolbar.cfg["hotkeys"] = dict(pc.DEFAULTS["hotkeys"], pin="<f9>")
    toolbar.hotkeys.failed = {"window": "다른 프로그램이나 Windows가 이미 쓰고 있어요"}
    assert {"영역 지정\tCtrl+Alt+A", "핀 고정\tF9", "최근 핀 다시 열기\tCtrl+Alt+R",
            "클릭 통과 해제\tCtrl+Alt+X"} <= set(names())
    assert "창 캡처" in names(), "one that does not work is not shown"
    assert names() == names(), "opening the menu again adds nothing"


def test_the_first_screen_shows_the_hotkeys_that_work(pc, toolbar):
    assert toolbar.preview._no_image == pc.PreviewPane.NO_CAPTURES and toolbar.preview._hotkeys == []
    toolbar.cfg["hotkeys"] = dict(pc.DEFAULTS["hotkeys"], full="")
    toolbar.hotkeys.failed = {"window": "다른 프로그램이나 Windows가 이미 쓰고 있어요"}
    toolbar._update_tooltips()
    assert toolbar.preview._hotkeys == [("영역 지정", "Ctrl+Alt+A"), ("핀 고정", "Ctrl+Alt+Q")]


def test_the_first_screen_shows_where_captures_go(pc, toolbar, tmp_path):
    assert toolbar.cfg["save_dir"] in toolbar.info.text()

    def save(autosave):
        settings = QApplication.activeModalWidget()
        settings.ed_dir.setText(str(tmp_path / "다른 폴더"))
        settings.ck_autosave.setChecked(autosave)
        settings._accept()
    QTimer.singleShot(0, lambda: save(True))
    toolbar.open_settings()
    assert str(tmp_path / "다른 폴더") in toolbar.info.text()
    QTimer.singleShot(0, lambda: save(False))
    toolbar.open_settings()
    assert "다른 폴더" not in toolbar.info.text() and "저장하지 않아요" in toolbar.info.text()


def test_an_error_says_whether_the_app_still_runs(pc, monkeypatch):
    shown = []
    monkeypatch.setattr(pc, "_msgbox", lambda title, text: shown.append(text))
    error = (RuntimeError, RuntimeError("broken"), None)
    pc._excepthook(*error)                                           # while it starts: that is the end of it
    QTimer.singleShot(0, lambda: pc._excepthook(*error))             # later, from a button or a timer
    spin(20)
    assert "켜지 못했어요" in shown[0] and "계속 켜져 있어요" in shown[1]
    assert all("broken" in text and str(pc.LOG_PATH) in text for text in shown)


def test_tooltips_follow_hotkeys(pc, toolbar):
    assert "없음" in toolbar.btn_region.toolTip()
    toolbar.cfg["hotkeys"] = dict(pc.DEFAULTS["hotkeys"])
    toolbar._update_tooltips()
    assert "Ctrl+Alt+A" in toolbar.btn_region.toolTip()
    assert "Ctrl+Alt+Q" in toolbar.btn_pin.toolTip()
    assert toolbar.btn_about.text() == "정보"
    assert toolbar.btn_help.text() == "안내"
    assert toolbar.b_copy.toolTip()
    assert toolbar.b_remove.text() == "목록에서 제거"


def test_show_welcome_marks_seen_without_a_second_popup(pc, toolbar, monkeypatch):
    saved = []
    monkeypatch.setattr(pc, "save_config", lambda cfg: saved.append(dict(cfg)))
    toolbar.cfg["welcome_seen"] = False
    QTimer.singleShot(0, lambda: QApplication.activeModalWidget().accept())
    toolbar.show_welcome()
    spin(20)
    assert toolbar.cfg["welcome_seen"] is True
    assert saved and saved[-1]["welcome_seen"] is True


def test_source_has_only_the_chamomilegrey_kofi_link():
    text = (pc_source()).lower()
    assert "ko-fi.com/chamomilegrey" in text
    assert "knighft" not in text


def pc_source():
    from pathlib import Path
    return Path(__file__).resolve().parent.parent.joinpath("pincapture.py").read_text(encoding="utf-8")

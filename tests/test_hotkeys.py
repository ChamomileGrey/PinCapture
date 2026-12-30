"""Global hotkeys (v0.10.5): reading combos, registering them, and saying which one fails and why.

Most tests use a fake window and run everywhere. The Windows ones call the real RegisterHotKey, with
combos nobody uses (Ctrl+Alt+Shift+F22..F24). The last test presses real keys, so it runs only on the
Windows build machine (CI) and never on a developer's desktop.
Created: 2026-12-30 by Claude Code
"""
import ctypes
import os
import sys
import time

import pytest
from PySide6.QtWidgets import QDialog, QGroupBox, QLabel, QMessageBox

from conftest import spin

CTRL, ALT, SHIFT, WIN = 2, 1, 4, 8
TAKEN = 1409                                      # ERROR_HOTKEY_ALREADY_REGISTERED
RARE = "<ctrl>+<alt>+<shift>+<f22>"
on_windows = pytest.mark.skipif(sys.platform != "win32", reason="needs the real RegisterHotKey")


# --- reading combos ----------------------------------------------------------------------------

@pytest.mark.parametrize("combo, mods, vk, saved", [
    ("<ctrl>+<alt>+a", CTRL | ALT, 0x41, "<ctrl>+<alt>+a"),          # what configs up to 0.10.4 hold
    ("<ctrl>+<alt>+A", CTRL | ALT, 0x41, "<ctrl>+<alt>+a"),
    ("Ctrl+Alt+A", CTRL | ALT, 0x41, "<ctrl>+<alt>+a"),              # what the app itself shows
    (" alt + <Control> + a ", CTRL | ALT, 0x41, "<ctrl>+<alt>+a"),
    ("<shift>+<ctrl>+s", CTRL | SHIFT, 0x53, "<ctrl>+<shift>+s"),
    ("<alt_gr>+q", ALT, 0x51, "<alt>+q"),                            # RegisterHotKey has one Alt
    ("Win+Shift+F5", SHIFT | WIN, 0x74, "<shift>+<cmd>+<f5>"),
    ("<ctrl>+<alt>+1", CTRL | ALT, 0x31, "<ctrl>+<alt>+1"),
    ("<ctrl>+<space>", CTRL, 0x20, "<ctrl>+<space>"),
    ("<ctrl>+PageDown", CTRL, 0x22, "<ctrl>+<page_down>"),
    ("<ctrl>+<44>", CTRL, 44, "<ctrl>+<44>"),                        # pynput's notation for a key code
    ("<ctrl>+<8>", CTRL, 8, "<ctrl>+<8>"),                           # Backspace by its code, not the digit 8
    ("<print_screen>", 0, 0x2C, "<print_screen>"),
    ("PrtSc", 0, 0x2C, "<print_screen>"),
    ("<f24>", 0, 0x87, "<f24>"),
    ("<media_play_pause>", 0, 0xB3, "<media_play_pause>"),
])
def test_combo_is_read_and_saved_in_the_old_format(pc, combo, mods, vk, saved):
    assert pc.parse_hotkey(combo) == (mods, vk)
    assert pc.normalize_hotkey(combo) == saved
    assert pc.normalize_hotkey(saved) == saved


@pytest.mark.parametrize("combo, why", [
    ("<ctrl>+<alt>", "하나 있어야"),
    ("<ctrl>+", "마지막 +"),
    ("<ctrl>+a+b", "하나만"),
    ("<ctrl>+<nope>", "'<nope>'"),
    ("<ctrl>+ㅁ", "'ㅁ'"),
    ("<ctrl>+44", "'44'"),                                           # a key code needs the brackets
    ("<ctrl>+<999>", "'<999>'"),
    ("a", "Ctrl, Alt, Win"),                                         # would swallow the letter everywhere
    ("<shift>+a", "Ctrl, Alt, Win"),
    ("<left>", "Ctrl, Alt, Win"),
])
def test_unusable_combo_says_why(pc, combo, why):
    with pytest.raises(ValueError) as caught:
        pc.parse_hotkey(combo)
    assert why in str(caught.value)
    assert str(caught.value).endswith("요")                          # shown to the user as it is


def test_default_hotkeys_are_saved_back_unchanged(pc):
    for mode, combo in pc.DEFAULTS["hotkeys"].items():
        assert pc.normalize_hotkey(combo) == combo, mode
    assert {mode for mode, _label in pc.HOTKEY_LABELS} == set(pc.DEFAULTS["hotkeys"])


def test_label_of_a_plus_key_and_of_other_spellings(pc):
    assert pc.hotkey_label("<ctrl>++") == "Ctrl++"
    assert pc.hotkey_label("alt + ctrl + PgUp") == "Alt+Ctrl+PageUp"
    assert pc.hotkey_label("<cmd>+<f5>") == "Win+F5"


def test_same_keys_written_differently_clash(pc):
    hotkeys = {"region": "<ctrl>+<alt>+a", "window": "", "pin": "Alt+Ctrl+A", "full": "<ctrl>+<alt>+f"}
    skipped = {}
    assert list(pc.iter_hotkey_bindings(hotkeys, skipped)) == [
        ("region", "<ctrl>+<alt>+a"), ("full", "<ctrl>+<alt>+f")]
    assert list(skipped) == ["pin"] and "영역 지정" in skipped["pin"]
    assert pc.duplicate_hotkey(hotkeys) == "Alt+Ctrl+A"
    assert pc.duplicate_hotkey(pc.DEFAULTS["hotkeys"]) == ""


# --- registering, with a fake window --------------------------------------------------------------

@pytest.fixture
def fake(pc, monkeypatch):
    """Replace the Win32 window. `taken` maps (mods, vk) to the error code Windows would return."""
    class FakeWindow:
        taken, opened = {}, []

        def __init__(self, on_hotkey):
            self.on_hotkey, self.registered = on_hotkey, {}
            self.opened.append(self)

        def register(self, hotkey_id, mods, vk):
            code = self.taken.get((mods, vk), 0)
            if not code:
                self.registered[hotkey_id] = (mods, vk)
            return code

        def is_alive(self):
            return self in self.opened

        def close(self):
            self.opened.remove(self)

        def press(self, combo):
            keys = pc.parse_hotkey(combo)
            for hotkey_id, registered in self.registered.items():
                if registered == keys:
                    self.on_hotkey(hotkey_id)

    monkeypatch.setattr(pc, "_HotkeyWindow", FakeWindow)
    return FakeWindow


def test_one_taken_combo_does_not_stop_the_others(pc, fake):
    fake.taken[pc.parse_hotkey("<ctrl>+<alt>+a")] = TAKEN
    fake.taken[pc.parse_hotkey("<ctrl>+<alt>+f")] = 87
    manager, fired = pc.HotkeyManager(), []
    manager.triggered.connect(fired.append)
    manager.restart(pc.DEFAULTS["hotkeys"])

    assert set(manager.failed) == {"region", "full"}
    assert "이미 쓰고 있어요" in manager.failed["region"]
    assert "오류 87" in manager.failed["full"]
    assert manager.available and "region <ctrl>+<alt>+a" in manager.error
    window, = fake.opened
    assert len(window.registered) == len(pc.DEFAULTS["hotkeys"]) - 2
    window.press("<ctrl>+<alt>+q")
    window.press("<ctrl>+<alt>+x")
    window.on_hotkey(999)                                            # not ours
    assert fired == ["pin", "clickthrough"]


def test_restart_replaces_the_window_and_stop_closes_it(pc, fake):
    manager, fired = pc.HotkeyManager(), []
    manager.triggered.connect(fired.append)
    manager.restart({"region": "<ctrl>+<alt>+a"})
    old, = fake.opened
    manager.restart({"region": "<ctrl>+<alt>+b"})
    new, = fake.opened
    assert new is not old
    new.press("<ctrl>+<alt>+a")
    assert fired == []
    new.press("<ctrl>+<alt>+b")
    assert fired == ["region"]
    manager.stop()
    assert fake.opened == []


def test_blank_hotkeys_are_not_a_failure(pc, fake):
    manager = pc.HotkeyManager()
    manager.restart(dict.fromkeys(pc.DEFAULTS["hotkeys"], ""))
    assert (manager.failed, manager.error, manager.available) == ({}, "", True)
    assert fake.opened == []


def test_nothing_registered_leaves_no_window(pc, fake):
    fake.taken[pc.parse_hotkey("<ctrl>+<alt>+a")] = TAKEN
    manager = pc.HotkeyManager()
    manager.restart({"region": "<ctrl>+<alt>+a", "someone_elses_key": "<ctrl>+<alt>+z"})
    assert set(manager.failed) == {"region"}
    assert manager.available is False and fake.opened == []


def test_hand_edited_config_keeps_the_good_hotkeys(pc, fake):
    manager = pc.HotkeyManager()
    manager.restart({"region": "a", "window": "<ctrl>+<alt>+w", "full": "Ctrl+Alt+W", "pin": None})
    assert set(manager.failed) == {"region", "full"}
    assert "창 캡처" in manager.failed["full"]
    assert list(fake.opened[0].registered.values()) == [pc.parse_hotkey("<ctrl>+<alt>+w")]


def test_app_survives_when_the_window_cannot_be_made(pc, monkeypatch):
    def broken(on_hotkey):
        raise OSError("no window")
    monkeypatch.setattr(pc, "_HotkeyWindow", broken)
    manager = pc.HotkeyManager()
    manager.restart(pc.DEFAULTS["hotkeys"])
    assert set(manager.failed) == set(pc.DEFAULTS["hotkeys"])
    assert manager.available is False


# --- telling the user --------------------------------------------------------------------------------

def _texts(widget):
    return [label.text() for label in widget.findChildren(QLabel)]


def _marked(pc, dlg):
    return [mode for mode, field in dlg.ed_hk.items() if pc.WARN in field.styleSheet()]


def test_settings_name_the_failing_hotkey_and_mark_its_field(pc):
    cfg = pc.load_config()
    dlg = pc.SettingsDialog(cfg, hotkey_ok=True, hotkey_failed={"pin": "이미 쓰고 있어요"})
    assert any("핀 고정 Ctrl+Alt+Q: 이미 쓰고 있어요." in text for text in _texts(dlg))
    assert _marked(pc, dlg) == ["pin"]
    dlg.ed_hk["pin"].setText("<ctrl>+<alt>+9")                       # not tried yet, so no verdict
    assert _marked(pc, dlg) == []
    dlg.ed_hk["pin"].setText(cfg["hotkeys"]["pin"])
    assert _marked(pc, dlg) == ["pin"]
    dlg.close()

    fine = pc.SettingsDialog(cfg, hotkey_ok=True)
    assert _marked(pc, fine) == [] and not any("쓸 수 없는" in text for text in _texts(fine))
    fine.close()

    everything_failed = pc.SettingsDialog(cfg, hotkey_ok=False, hotkey_failed={"pin": "x"})
    not_windows = pc.SettingsDialog(cfg, hotkey_ok=False)
    titles = [[g.title() for g in d.findChildren(QGroupBox)] for d in (everything_failed, not_windows)]
    assert "전역 단축키" in titles[0]
    assert "전역 단축키  (현재 사용 불가)" in titles[1]
    everything_failed.close()
    not_windows.close()


def test_the_warning_is_never_cut_off(pc):
    """The offscreen screen is only 800 px high, so both windows are squeezed to their minimum height."""
    cfg = pc.load_config()
    failed = dict.fromkeys(cfg["hotkeys"], "다른 프로그램이나 Windows가 이미 쓰고 있어요")
    for dlg in (pc.SettingsDialog(cfg, hotkey_ok=False, hotkey_failed=failed),
                pc.WelcomeDialog(cfg, hotkey_failed=failed)):
        dlg.show()
        spin(30)
        warning, = [label for label in dlg.findChildren(QLabel) if "쓸 수 없는" in label.text()]
        assert warning.height() >= warning.heightForWidth(warning.width()) > 0
        dlg.close()


def test_settings_save_the_old_format_and_refuse_unusable_combos(pc, monkeypatch):
    warned = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: warned.append(a[2]))
    cfg = pc.load_config()
    dlg = pc.SettingsDialog(cfg, hotkey_ok=True)
    dlg.ed_hk["region"].setText("a")
    dlg._accept()
    assert "Ctrl, Alt, Win" in warned[0] and dlg.result() != QDialog.DialogCode.Accepted
    assert cfg["hotkeys"] == pc.DEFAULTS["hotkeys"]

    dlg.ed_hk["region"].setText("Alt+Ctrl+W")                        # same keys as 창 캡처
    dlg._accept()
    assert "겹" in warned[1]

    dlg.ed_hk["region"].setText("Ctrl+Shift+S")
    dlg.ed_hk["ruler"].setText("  ")
    dlg._accept()
    assert len(warned) == 2 and dlg.result() == QDialog.DialogCode.Accepted
    assert cfg["hotkeys"]["region"] == "<ctrl>+<shift>+s"
    assert cfg["hotkeys"]["ruler"] == ""
    assert cfg["hotkeys"]["window"] == "<ctrl>+<alt>+w"
    dlg.close()


def test_guide_tooltip_and_notice_name_the_failing_hotkey(pc, toolbar, fake):
    fake.taken[pc.parse_hotkey("<ctrl>+<alt>+a")] = TAKEN
    fake.taken[pc.parse_hotkey("<ctrl>+<alt>+q")] = TAKEN
    toolbar.cfg["hotkeys"] = dict(pc.DEFAULTS["hotkeys"])
    toolbar._restart_hotkeys()

    toolbar.announce_hotkey_failures()
    notice = toolbar._last_notice
    assert "영역 지정 Ctrl+Alt+A, 핀 고정 Ctrl+Alt+Q: 다른 프로그램이나 Windows가 이미 쓰고 있어요." in notice
    assert "창 캡처" not in notice
    assert "지금 쓸 수 없어요" in toolbar._hotkey_line("region")
    assert toolbar._hotkey_line("window") == "단축키: Ctrl+Alt+W"

    guide = pc.WelcomeDialog(toolbar.cfg, hotkey_failed=toolbar.hotkeys.failed)
    assert notice in _texts(guide)
    guide.close()

    fake.taken.clear()
    toolbar._restart_hotkeys()
    toolbar._last_notice = ""
    toolbar.announce_hotkey_failures()
    assert toolbar._last_notice == ""


def test_click_through_never_points_at_a_dead_hotkey(pc, toolbar, fake):
    fake.taken[pc.parse_hotkey("<ctrl>+<alt>+x")] = TAKEN
    toolbar.cfg["hotkeys"] = dict(pc.DEFAULTS["hotkeys"])
    toolbar._restart_hotkeys()
    image = pc.QImage(60, 40, pc.QImage.Format.Format_RGB32)
    image.fill(0)
    pin = toolbar._make_pin(image, None)
    pin.set_click_through(True)
    text = pin._toast.label.text()
    assert "Ctrl+Alt+X" not in text and "'클릭 통과 해제'를 눌러" in text

    fake.taken.clear()
    toolbar._restart_hotkeys()                                       # pins already on screen learn it too
    pin.set_click_through(False)
    pin.set_click_through(True)
    assert "'클릭 통과 해제' 또는 Ctrl+Alt+X 를 눌러" in pin._toast.label.text()


def test_opening_settings_retries_what_failed(pc, toolbar, fake, monkeypatch):
    fake.taken[pc.parse_hotkey("<ctrl>+<alt>+a")] = TAKEN
    toolbar.cfg["hotkeys"] = dict(pc.DEFAULTS["hotkeys"])
    toolbar._restart_hotkeys()
    shown = []

    def cancel(dlg):
        shown.append(_marked(pc, dlg))
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(pc.SettingsDialog, "exec", cancel)
    toolbar.open_settings()
    fake.taken.clear()                                               # the other program let go
    toolbar.open_settings()
    assert shown == [["region"], []]
    assert toolbar.hotkeys.failed == {}


# --- the real thing -------------------------------------------------------------------------------------

@on_windows
def test_registering_the_same_combo_twice_gives_1409(pc):
    mods, vk = pc.parse_hotkey(RARE)
    first, second = pc._HotkeyWindow(print), pc._HotkeyWindow(print)
    manager = pc.HotkeyManager()
    try:
        assert first.is_alive() and second.is_alive()
        assert first.register(1, mods, vk) == 0
        assert second.register(1, mods, vk) == TAKEN
        manager.restart({"region": RARE, "window": "<ctrl>+<alt>+<shift>+<f23>"})
        assert list(manager.failed) == ["region"]
        assert "이미 쓰고 있어요" in manager.failed["region"]
        first.close()
        assert not first.is_alive()
        assert second.register(1, mods, vk) == 0                     # closing gives the combo back
    finally:
        manager.stop()
        second.close()
        first.close()


@on_windows
def test_symbol_keys_follow_the_keyboard_layout(pc):
    assert pc.parse_hotkey("<ctrl>+,") == (CTRL, 0xBC)               # ord(",") would be PrintScreen
    assert pc.parse_hotkey("<ctrl>++") == (CTRL | SHIFT, 0xBB)       # typed with Shift on this layout
    assert pc.normalize_hotkey("<ctrl>++") == "<ctrl>++"


@on_windows
def test_wm_hotkey_message_starts_a_capture(pc, toolbar, monkeypatch):
    captured = []
    monkeypatch.setattr(toolbar, "capture", captured.append)
    toolbar.cfg["hotkeys"] = {"region": RARE, "pin": "<ctrl>+<alt>+<shift>+<f24>"}
    toolbar._restart_hotkeys()
    assert toolbar.hotkeys.failed == {}
    post = ctypes.WinDLL("user32").PostMessageW
    post.argtypes = pc._hotkey_api.DefWindowProcW.argtypes
    hwnd = toolbar.hotkeys._listener.hwnd
    assert post(hwnd, pc.WM_HOTKEY, 2, 0)
    assert post(hwnd, pc.WM_HOTKEY, 1, 0)
    assert post(hwnd, pc.WM_HOTKEY, 77, 0)                           # an id we never registered
    spin(100)
    assert captured == ["pin", "region"]


@pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("CI"),
                    reason="presses real keys; only on the Windows build machine")
def test_front_window_never_gets_the_hotkey(pc, toolbar, monkeypatch):
    """The bug behind v0.10.5: Ctrl+Alt+A captured the screen and also reached the app in front."""
    VK_CONTROL, VK_MENU, VK_A = 0x11, 0x12, 0x41
    user32, downs, captured = ctypes.WinDLL("user32"), [], []
    monkeypatch.setattr(toolbar, "capture", captured.append)

    @pc._WNDPROC
    def front_proc(hwnd, msg, wparam, lparam):
        if msg in (0x0100, 0x0104):                                  # WM_KEYDOWN, WM_SYSKEYDOWN
            downs.append(wparam)
        return pc._hotkey_api.DefWindowProcW(hwnd, msg, wparam, lparam)

    def key(vk, up=False):
        user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0), 2 if up else 0, 0)
        spin(30)

    def press_ctrl_alt_a():
        """Hold the keys long enough for the A to repeat, as a real press does."""
        downs.clear()
        captured.clear()
        key(VK_CONTROL)
        key(VK_MENU)
        for _repeat in range(4):
            key(VK_A)
        for vk in (VK_A, VK_MENU, VK_CONTROL):
            key(vk, up=True)
        spin(100)

    window_class = pc._WNDCLASSW(lpfnWndProc=front_proc, lpszClassName="PinCaptureTestFrontWindow")
    assert pc._hotkey_api.RegisterClassW(ctypes.byref(window_class))
    front = pc._hotkey_api.CreateWindowExW(                          # WS_EX_TOPMOST, WS_POPUP | WS_VISIBLE
        0x8, "PinCaptureTestFrontWindow", None, 0x90000000, 100, 100, 300, 200, None, None, None, None)
    try:
        user32.SetCursorPos(200, 200)                                # click it, as a user would
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        deadline = time.monotonic() + 5
        while user32.GetForegroundWindow() != front and time.monotonic() < deadline:
            spin(50)
        assert user32.GetForegroundWindow() == front, "the test window did not come to the front"

        press_ctrl_alt_a()                                           # nothing registered: it gets the A
        assert VK_A in downs and captured == []

        toolbar.cfg["hotkeys"] = dict(pc.DEFAULTS["hotkeys"])
        toolbar._restart_hotkeys()
        assert toolbar.hotkeys.failed == {}
        press_ctrl_alt_a()
        assert VK_CONTROL in downs and VK_MENU in downs              # the window was listening
        assert VK_A not in downs
        assert captured == ["region"]                                # once, however long it is held

        downs.clear()
        key(VK_A)                                                    # the letter alone is just a letter
        key(VK_A, up=True)
        assert downs == [VK_A] and captured == ["region"]
    finally:
        for vk in (VK_A, VK_MENU, VK_CONTROL):
            user32.keybd_event(vk, 0, 2, 0)
        pc._hotkey_api.DestroyWindow(front)

"""Global hotkeys (v0.10.5): reading combos, registering them, and saying which one fails and why.

Most tests use a fake window and run everywhere. The Windows ones call the real RegisterHotKey, with
combos nobody uses (Ctrl+Alt+Shift+F22..F24). The last four press real keys, so they run only on the
Windows build machine (CI) and never on a developer's desktop.
Created: 2026-12-30 by Claude Code
"""
import ctypes
import json
import os
import queue
import subprocess
import sys
import threading
import time
import warnings
from pathlib import Path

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
    """Replace the Win32 window. `taken` maps (mods, vk) to the error code Windows would return.
    `hook_works` says whether the keyboard hook, which takes a combo from another program, can be set."""
    class FakeWindow:
        taken, opened, hook_works = {}, [], True

        def __init__(self, on_hotkey):
            self.on_hotkey, self.registered = on_hotkey, {}
            self.opened.append(self)

        def register(self, hotkey_id, mods, vk):
            code = self.taken.get((mods, vk), 0)
            if not code:
                self.registered[hotkey_id] = (mods, vk)
            return code

        def take_over(self, combos):
            if self.hook_works:
                self.registered.update({hotkey_id: keys for keys, hotkey_id in combos.items()})
            return self.hook_works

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


def test_a_combo_another_program_registered_first_still_works(pc, fake):
    fake.taken[pc.parse_hotkey("<ctrl>+<alt>+a")] = TAKEN
    manager, fired = pc.HotkeyManager(), []
    manager.triggered.connect(fired.append)
    manager.restart(pc.DEFAULTS["hotkeys"])
    assert (manager.shared, manager.failed, manager.error, manager.available) == (["region"], {}, "", True)
    window, = fake.opened
    window.press("<ctrl>+<alt>+a")
    window.press("<ctrl>+<alt>+q")
    assert fired == ["region", "pin"]
    manager.restart({"region": "<ctrl>+<alt>+b"})
    assert manager.shared == []


def test_win_l_and_ctrl_alt_delete_stay_with_windows(pc, fake):
    hotkeys = {"region": "<cmd>+l", "window": "<ctrl>+<alt>+<delete>"}
    fake.taken.update((pc.parse_hotkey(combo), TAKEN) for combo in hotkeys.values())
    manager = pc.HotkeyManager()
    manager.restart(hotkeys)
    assert set(manager.failed) == set(hotkeys) and manager.shared == []


def test_one_taken_combo_does_not_stop_the_others(pc, fake):
    fake.hook_works = False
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
    fake.hook_works = False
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


# --- deciding which keys the hook takes -------------------------------------------------------------

class Keyboard:
    """Keys on their way through the hook. `passed` is what other programs still get: "A" down, "a" up."""

    def __init__(self, pc, combo):
        self.mods, self.now, self.fired, self.passed = 0, 0, [], []
        self._filter = pc._HotkeyFilter({pc.parse_hotkey(combo): 7}, lambda: self.mods, self.fired.append)

    def key(self, name, after_ms=30):
        self.now += after_ms
        if not self._filter.takes(ord(name.upper()), name.isupper(), self.now):
            self.passed.append(name)


def test_hook_takes_only_the_exact_combo_and_once_per_press(pc):
    keyboard = Keyboard(pc, "<ctrl>+<alt>+a")
    for mods in (0, CTRL, ALT, SHIFT, CTRL | ALT | SHIFT, CTRL | ALT | WIN):
        keyboard.mods, keyboard.passed = mods, []
        keyboard.key("A")
        keyboard.key("a")
        assert keyboard.passed == ["A", "a"], mods
    keyboard.mods, keyboard.passed = CTRL | ALT, []
    keyboard.key("B")
    keyboard.key("b")
    assert keyboard.passed == ["B", "b"] and keyboard.fired == []
    for _press in range(2):
        for _held in range(100):
            keyboard.key("A")
        keyboard.key("a")
    assert keyboard.passed == ["B", "b"] and keyboard.fired == [7, 7]


def test_hook_keeps_the_key_until_it_is_released(pc):
    """Letting go of Ctrl and Alt first must not type the letter into the app in front."""
    keyboard = Keyboard(pc, "<ctrl>+<alt>+a")
    keyboard.mods = CTRL | ALT
    keyboard.key("A")
    keyboard.mods = 0
    keyboard.key("A")                                                # still down, so it repeats
    keyboard.key("a")
    assert keyboard.passed == [] and keyboard.fired == [7]
    keyboard.key("A")
    keyboard.key("a")
    assert keyboard.passed == ["A", "a"] and keyboard.fired == [7]


def test_hook_never_believes_a_key_is_still_down(pc):
    """Before 0.10.5 a key released on the lock screen stayed "down", and one letter started a capture."""
    keyboard = Keyboard(pc, "<ctrl>+<alt>+a")
    keyboard.mods = CTRL | ALT
    keyboard.key("A")                                                # released where the hook cannot see it
    keyboard.mods = 0
    keyboard.key("A", after_ms=5000)
    keyboard.key("a")
    assert keyboard.passed == ["A", "a"] and keyboard.fired == [7]
    keyboard.mods = CTRL | ALT
    keyboard.key("A")
    keyboard.key("A", after_ms=5000)                                 # and pressed again
    assert keyboard.passed == ["A", "a"] and keyboard.fired == [7, 7, 7]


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
    assert not any("핀캡처가 먼저" in text for text in _texts(fine))
    fine.close()

    shared = pc.SettingsDialog(cfg, hotkey_ok=True, hotkey_shared=["region", "ruler"])
    assert _marked(pc, shared) == [] and not any("쓸 수 없는" in text for text in _texts(shared))
    assert any("영역 지정 Ctrl+Alt+A, 자 Ctrl+Alt+D: 다른 프로그램과 겹치지만 핀캡처가 먼저 받아요." in text
               for text in _texts(shared))
    shared.close()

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
    fake.hook_works = False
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

    fake.hook_works = True                                           # nothing to do for the user
    toolbar._restart_hotkeys()
    toolbar._last_notice = ""
    toolbar.announce_hotkey_failures()
    assert toolbar._last_notice == ""
    assert toolbar._hotkey_line("region") == "단축키: Ctrl+Alt+A"


def test_click_through_never_points_at_a_dead_hotkey(pc, toolbar, fake):
    fake.hook_works = False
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


@pytest.mark.parametrize("hook_works, first", [(True, ([], True)), (False, (["region"], False))])
def test_opening_settings_tries_a_clashing_combo_again(pc, toolbar, fake, monkeypatch, hook_works, first):
    fake.hook_works = hook_works
    fake.taken[pc.parse_hotkey("<ctrl>+<alt>+a")] = TAKEN
    toolbar.cfg["hotkeys"] = dict(pc.DEFAULTS["hotkeys"])
    toolbar._restart_hotkeys()
    shown = []

    def cancel(dlg):
        shown.append((_marked(pc, dlg), any("핀캡처가 먼저" in text for text in _texts(dlg))))
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(pc.SettingsDialog, "exec", cancel)
    toolbar.open_settings()
    fake.taken.clear()                                               # the other program let go
    toolbar.open_settings()
    assert shown == [first, ([], False)]
    assert (toolbar.hotkeys.failed, toolbar.hotkeys.shared) == ({}, [])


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
        assert (manager.shared, manager.failed) == (["region"], {})   # the hook takes it over
        assert manager._listener.is_alive()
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


# Real keys, pressed by another program (tests/other_program.py) that is in front.
VK_CONTROL, VK_ALT, VK_A = 0x11, 0x12, 0x41
real_keys = pytest.mark.skipif(sys.platform != "win32" or not os.environ.get("CI"),
                               reason="presses real keys; only on the Windows build machine")


@pytest.fixture
def other_program():
    """Send a command to that program and return its answer. Our own event loop keeps running meanwhile."""
    proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("other_program.py"))],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    answers = queue.Queue()
    threading.Thread(target=lambda: [answers.put(line) for line in proc.stdout], daemon=True).start()

    def ask(*command):
        proc.stdin.write(" ".join(map(str, command)) + "\n")
        proc.stdin.flush()
        deadline = time.monotonic() + 30
        while answers.empty() and time.monotonic() < deadline:
            spin(20)
        return json.loads(answers.get_nowait())

    yield ask
    proc.stdin.close()                                               # it quits when the pipe closes
    proc.wait(10)


@real_keys
def test_front_window_never_gets_the_hotkey(pc, toolbar, other_program, monkeypatch):
    """The bug behind v0.10.5: Ctrl+Alt+A captured the screen and also reached the app in front."""
    captured = []
    monkeypatch.setattr(toolbar, "capture", captured.append)
    assert other_program("front"), "the other window did not come to the front"
    assert VK_A in other_program("press", VK_CONTROL, VK_ALT, VK_A)["keys"]      # nothing registered yet
    assert captured == []

    toolbar.cfg["hotkeys"] = dict(pc.DEFAULTS["hotkeys"])
    toolbar._restart_hotkeys()
    assert (toolbar.hotkeys.failed, toolbar.hotkeys.shared) == ({}, [])
    keys = other_program("press", VK_CONTROL, VK_ALT, VK_A)["keys"]
    assert VK_CONTROL in keys and VK_ALT in keys                     # the window was listening
    assert VK_A not in keys
    assert captured == ["region"]                                    # once, however long it is held

    assert set(other_program("press", VK_A)["keys"]) == {VK_A}       # the letter alone is just a letter
    assert captured == ["region"]


@real_keys
def test_pincapture_comes_first_when_another_program_has_the_combo(pc, toolbar, other_program, monkeypatch):
    captured = []
    monkeypatch.setattr(toolbar, "capture", captured.append)
    monkeypatch.setattr(pc._HotkeyHook, "REFRESH_MS", 100)           # renewed many times while keys are down
    assert other_program("front")
    assert other_program("register", CTRL | ALT, VK_A) == 0
    assert other_program("register", ALT, VK_A) == 0
    assert other_program("press", VK_CONTROL, VK_ALT, VK_A)["hotkeys"] > 0

    toolbar.cfg["hotkeys"] = {"region": "<ctrl>+<alt>+a", "window": "<alt>+a", "full": "<ctrl>+<alt>+f"}
    toolbar._restart_hotkeys()
    assert (toolbar.hotkeys.failed, toolbar.hotkeys.shared) == ({}, ["region", "window"])
    for combo, mode in [((VK_CONTROL, VK_ALT, VK_A), "region"), ((VK_ALT, VK_A), "window")] * 2:
        captured.clear()
        got = other_program("press", *combo)
        assert captured == [mode]
        assert got["hotkeys"] == 0 and VK_A not in got["keys"] and VK_ALT in got["keys"]
        assert not got["menu"]                                       # it saw Alt go down and up, and no A
    captured.clear()
    assert set(other_program("press", VK_A)["keys"]) == {VK_A}
    assert captured == []

    toolbar.hotkeys.stop()                                           # what quitting does
    assert other_program("press", VK_CONTROL, VK_ALT, VK_A)["hotkeys"] > 0
    assert captured == []


@real_keys
def test_no_key_slips_through_while_the_hook_is_renewed(pc, toolbar, other_program, monkeypatch):
    """The hook is renewed every 30 seconds. A key that comes at that very moment is still PinCapture's."""
    captured = []
    monkeypatch.setattr(toolbar, "capture", captured.append)
    monkeypatch.setattr(pc._HotkeyHook, "REFRESH_MS", 10)            # as often as Windows allows
    toolbar.cfg["hotkeys"] = {"region": "<ctrl>+<alt>+a"}
    assert other_program("front")
    assert other_program("register", CTRL | ALT, VK_A) == 0

    def tap():
        captured.clear()
        toolbar._restart_hotkeys()
        assert toolbar.hotkeys.shared == ["region"]
        got = other_program("tap", 1000, VK_CONTROL, VK_ALT, VK_A)
        spin(100)
        return len(captured), got["hotkeys"], got["keys"].count(VK_A)

    assert tap() == (1000, 0, 0)
    monkeypatch.setattr(pc._hotkey_api, "PeekMessageW", lambda *_args: 0)   # drop the old hook with a key waiting
    if tap() == (1000, 0, 0):
        warnings.warn("no key slipped through without the fix either, so this test proves nothing")


@real_keys
def test_capture_screen_takes_the_keyboard_from_another_program(pc, other_program, monkeypatch):
    """Windows lets a program with a registered hotkey come to the front. A key taken by the hook gives no
    such right, and without the keyboard Esc would not close the capture screen."""
    user32 = ctypes.WinDLL("user32")
    monkeypatch.setattr(pc.QGuiApplication, "platformName", lambda: "windows")
    # The first step has to be enough. The second one waits for the program in front, which may be hanging.
    monkeypatch.setattr(ctypes.windll.user32, "AttachThreadInput", lambda *_args: 0)
    host = pc._HotkeyWindow(print)                                   # registers the window class
    ours = pc._hotkey_api.CreateWindowExW(0, host.CLASS_NAME, None, 0x90000000, 500, 100, 200, 150,
                                          None, None, None, None)
    try:
        for _again in range(2):
            assert other_program("front")
            other_program("press", VK_A)                             # the last input went to that program
            assert pc.force_foreground(ours) and user32.GetForegroundWindow() == ours
        assert other_program("front")
        other_program("press", VK_A)
        user32.SetForegroundWindow(ours)
        if user32.GetForegroundWindow() == ours:
            warnings.warn("Windows allowed a plain SetForegroundWindow here, so this test proves nothing")
    finally:
        pc._hotkey_api.DestroyWindow(ours)
        host.close()

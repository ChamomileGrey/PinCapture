"""Captures with the real mouse and keyboard, most of them while the settings window is open, for
test_capture_with_dialog.py on the Windows build machine. With the argument "library": dragging captures to
another program and the right-click menu, for test_library.py.

It runs in its own process: the other tests use Qt's offscreen platform, where Windows never decides which
window is in front or gets the input. It moves the mouse and presses keys, so nothing else should start it.
It prints one JSON object: what was checked -> whether it held. The exit code is 0 when it reached the end
and the process then closed the way PinCapture does, without a crash.
Created: 2026-12-30 by Claude Code
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer            # noqa: E402
from PySide6.QtGui import QColor, QPixmap                            # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget                  # noqa: E402

app = QApplication([])
app.setQuitOnLastWindowClosed(False)
import pincapture as pc                                              # noqa: E402

user32 = ctypes.WinDLL("user32")
user32.GetForegroundWindow.restype = user32.WindowFromPoint.restype = user32.GetAncestor.restype = wintypes.HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
MOVE, DOWN, UP, RIGHT_DOWN, RIGHT_UP = 0, 2, 4, 8, 16
VK_RETURN, VK_ALT, VK_ESCAPE, VK_DOWN, VK_F4 = 0x0D, 0x12, 0x1B, 0x28, 0x73
held = {}


def give_up(code):
    """An error, or stuck: say how far it got."""
    print(json.dumps(held), flush=True)
    sys.stderr.flush()
    os._exit(code)


def on_error(*error):
    sys.__excepthook__(*error)
    give_up(1)


def spin(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def wait(condition, ms=5000):
    end = time.monotonic() + ms / 1000
    while not condition() and time.monotonic() < end:
        spin(50)
    return bool(condition())


def mouse(x, y, what=MOVE):
    user32.SetCursorPos(int(x), int(y))
    spin(40)
    if what:
        user32.mouse_event(what, 0, 0, 0, 0)
        spin(60)


def drag(x1, y1, x2, y2):
    mouse(x1, y1, DOWN)
    mouse((x1 + x2) / 2, (y1 + y2) / 2)
    mouse(x2, y2)
    mouse(x2, y2, UP)


def click(x, y):
    mouse(x, y, DOWN)
    mouse(x, y, UP)


def press(*keys):
    for key in keys:
        user32.keybd_event(key, user32.MapVirtualKeyW(key, 0), 0, 0)
        spin(40)
    for key in reversed(keys):
        user32.keybd_event(key, user32.MapVirtualKeyW(key, 0), 2, 0)
        spin(40)


def gray(screen):
    pixmap = QPixmap(screen.geometry().size())
    pixmap.fill(QColor(120, 130, 140))
    return pixmap


def frozen_screens():
    return [w for w in QApplication.topLevelWidgets()
            if isinstance(w, (pc.SelectionOverlay, pc.InspectOverlay)) and w.isVisible()]


def freeze(mode):
    """Start a capture and wait for the frozen screen."""
    (tb.start_inspect if mode == "eyedropper" else tb.capture)(mode)
    wait(frozen_screens)
    spin(300)


def drag_captures():
    """Drag on the frozen screen. True when that made a capture and the frozen screen is gone."""
    before = len(tb.history)
    drag(40, 60, 240, 160)
    return wait(lambda: len(tb.history) == before + 1 and not frozen_screens())


def cancels(*keys):
    press(*keys)
    return wait(lambda: not frozen_screens() and not tb._capturing)


def middle_of(widget):
    return widget.frameGeometry().center()


def in_front(widget):
    """Would a click in its middle reach it, and does it have the keyboard?"""
    spin(500)
    point = wintypes.POINT(middle_of(widget).x(), middle_of(widget).y())
    return user32.GetAncestor(user32.WindowFromPoint(point), 2) == user32.GetForegroundWindow() == int(widget.winId())


def moves(pin):
    before, middle = pin.pos(), middle_of(pin)
    drag(middle.x(), middle.y(), middle.x() + 90, middle.y() + 70)
    return pin.pos() != before


def message_on_the_screen():
    """The one check that looks at the real screen: Windows needs a moment to take a closed window off it."""
    paper = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
    paper.setStyleSheet("background: white")
    paper.setGeometry(app.primaryScreen().geometry())
    paper.show()
    spin(500)
    tb._show_notice("a message", msec=8000)
    spin(500)
    message = tb._notice_toast.geometry()
    spot = (message.topLeft() + QPoint(6, message.height() // 2)) * paper.devicePixelRatio()
    held["message: on the screen"] = real_picture(app.primaryScreen()).toImage().pixelColor(spot) != QColor("white")
    pc.grab_screen_raw = real_picture
    before = len(tb.history)
    tb.capture("full")
    held["message: not in the next capture"] = wait(lambda: len(tb.history) > before) and (
        tb.history[0].full_image().pixelColor(spot) == QColor("white"))
    pc.grab_screen_raw = gray
    paper.close()


def with_settings_open():
    settings = QApplication.activeModalWidget()
    held["settings: all of the window is on the screen"] = (
        settings.screen().availableGeometry().contains(settings.frameGeometry()))
    settings.move(60, 40)
    pc.force_foreground(int(settings.winId()))
    held["settings: open and in front"] = in_front(settings)
    freeze("region")
    held["settings: a drag captures"] = drag_captures()
    held["settings: in front again after it"] = in_front(settings)
    freeze("region")
    held["settings: Esc cancels"] = cancels(VK_ESCAPE)
    freeze("eyedropper")
    held["settings: Esc cancels the eyedropper"] = cancels(VK_ESCAPE)
    held["settings: Esc did not close them"] = in_front(settings)
    freeze("pin")
    held["settings: a drag pins"] = drag_captures() and len(tb._pins) == 1
    held["settings: that pin can be moved"] = moves(tb._pins[0])
    tb.hide()                                                        # PinCapture usually sits in the tray
    tb.cfg["show_viewer_after_capture"] = True
    freeze("region")
    held["settings, from the tray: a drag captures"] = drag_captures()
    held["settings, from the tray: the result opens at the same place"] = wait(tb.isVisible) and (
        tb.frameGeometry().contains(middle_of(settings)))
    held["settings, from the tray: and behind them"] = in_front(settings)
    QTimer.singleShot(0, with_folder_dialog_open)
    settings._browse()
    settings.reject()


def with_folder_dialog_open(tries=150):
    """This one is Windows' own, not a Qt window. While Windows builds it, it can already be in front without
    being visible, and our timers run. Come back later then: waiting here would keep it from being finished."""
    ours = [int(w.winId()) for w in QApplication.topLevelWidgets() if w.isVisible()]
    dialog = user32.GetForegroundWindow()
    is_open = dialog not in ours and bool(user32.IsWindowVisible(dialog))
    if not is_open and tries:
        QTimer.singleShot(100, lambda: with_folder_dialog_open(tries - 1))
        return
    held["folder dialog: open"] = is_open
    freeze("region")
    held["folder dialog: a drag captures"] = drag_captures()
    freeze("region")
    held["folder dialog: Esc cancels"] = cancels(VK_ESCAPE)
    held["folder dialog: Esc did not close it"] = bool(user32.IsWindowVisible(dialog))
    user32.PostMessageW(dialog, 0x0010, 0, 0)                        # WM_CLOSE


def all_checks():
    message_on_the_screen()
    tb.show()
    tb.move(20, 20)
    spin(500)
    QTimer.singleShot(1000, with_settings_open)
    tb.open_settings()
    held["settings closed: the pin can still be moved"] = moves(tb._pins[0])
    freeze("region")
    held["settings closed: Alt+F4 cancels"] = cancels(VK_ALT, VK_F4)
    freeze("region")
    held["settings closed: the next drag captures"] = drag_captures()
    tb.quit_app()


def explorer_shows(folder, *names, close=False):
    """True once Explorer has one window with this folder, and exactly these files selected there."""
    expected = f"1: {' '.join(names)}"
    look = subprocess.Popen(["powershell", "-NoProfile", "-Command", """
        $shell = New-Object -ComObject Shell.Application
        foreach ($try in 1..40) {
            $windows = @($shell.Windows() | Where-Object { $_.Document.Folder.Self.Path -eq $env:FOLDER })
            $names = @($windows | ForEach-Object { $_.Document.SelectedItems() } | ForEach-Object { $_.Path } | Sort-Object)
            $seen = "$($windows.Count): $(($names | Split-Path -Leaf) -join ' ')"
            if ($seen -eq $env:EXPECTED) { break }
            Start-Sleep -Milliseconds 250
        }
        $seen
        if ($env:CLOSE) { $windows | ForEach-Object { $_.Quit() } }"""], stdout=subprocess.PIPE, text=True,
                            env=dict(os.environ, FOLDER=str(folder), EXPECTED=expected, CLOSE="1" if close else ""))
    wait(lambda: look.poll() is not None, 60000)
    seen = look.stdout.read().strip()
    print("Explorer:", seen, flush=True)
    return seen == expected


def library_checks():
    folder = Path(os.path.realpath(cfg["save_dir"]))
    for age, color in enumerate(("red", "green", "blue")):
        picture = QPixmap(300, 200)
        picture.fill(QColor(color))
        picture.save(str(folder / f"{color}.png"))
        os.utime(folder / f"{color}.png", (1e9 - age, 1e9 - age))
    tb._reload_library()
    tb.setGeometry(10, 40, 1000, 700)
    tb.show()
    spin(500)
    viewport = tb.listw.viewport()

    def place(row):
        spot = viewport.mapToGlobal(tb.listw.visualItemRect(tb.listw.item(row)).center())
        return spot.x(), spot.y()

    def drag_out(x, y):
        """To the window of other_program.py. Windows keeps this thread busy until the button is let go."""
        def hand():
            for x_, y_, what in ((x, y, DOWN), (x - 30, y, MOVE), (270, 220, MOVE), (260, 210, MOVE), (250, 200, UP)):
                user32.SetCursorPos(x_, y_)
                time.sleep(0.2)
                user32.mouse_event(1 | what, 0, 0, 0, 0)             # and a move by nothing, for whoever waits for one
                time.sleep(0.2)
        thread = threading.Thread(target=hand)
        thread.start()
        wait(lambda: not thread.is_alive())
        spin(300)

    def by_menu(row, downs, *typed):
        """Right-click a capture, go down to an entry, and type into the dialog that opens."""
        def choose():
            for key in [VK_DOWN] * downs + [VK_RETURN]:
                press(key)
            QTimer.singleShot(700, lambda: [press(key) for key in typed])
        QTimer.singleShot(700, choose)
        mouse(*place(row), RIGHT_DOWN)
        mouse(*place(row), RIGHT_UP)                                 # comes back when the menu and the dialog are closed
        spin(1000)

    drag_out(*place(0))
    tb.listw.item(2).setSelected(True)
    drag_out(*place(0))
    held["library: two are still selected after they were dragged"] = tb._selected_rows() == [0, 2]
    click(*place(1))
    middle = tb.preview.mapToGlobal(tb.preview.rect().center())
    drag_out(middle.x(), middle.y())
    held["library: the dragged files are still there"] = len(list(folder.iterdir())) == 3

    click(*place(0))
    tb.listw.item(1).setSelected(True)
    by_menu(0, 4)
    held["library: Explorer shows a new folder with both selected"] = explorer_shows(folder, "green.png", "red.png")
    pc.force_foreground(int(tb.winId()))
    spin(300)
    click(*place(2))
    by_menu(2, 4)
    held["library: Explorer selects another one in the same window"] = explorer_shows(folder, "blue.png", close=True)
    spin(500)
    pc.force_foreground(int(tb.winId()))
    spin(300)

    by_menu(0, 5, *b"NEW", VK_RETURN)
    held["library: a new name by the menu"] = Path(tb.history[0].path).name == "new.png" and (folder / "new.png").is_file()
    by_menu(0, 7)
    held["library: to the recycle bin by the menu"] = len(tb.history) == 2 and not (folder / "new.png").exists()
    tb.quit_app()


sys.excepthook = on_error
watchdog = threading.Timer(120, give_up, [3])
watchdog.start()
pc.save_config = lambda cfg: None
real_picture, pc.grab_screen_raw = pc.grab_screen_raw, gray
cfg = pc.load_config()
cfg.update(notify=False, clipboard=False, show_viewer_after_capture=False, hotkeys=dict.fromkeys(cfg["hotkeys"], ""))
tb = pc.MainToolbar(cfg, None)
QTimer.singleShot(0, library_checks if "library" in sys.argv else all_checks)
code = app.exec()
watchdog.cancel()
print(json.dumps(held), flush=True)
sys.exit(code)

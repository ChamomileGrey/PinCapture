"""A trial for the Windows build machine, to be removed: when does Explorer select the files it is asked to show?
It fails on purpose, so that the log has what it saw. The first one showed: a window that opens behind the
window in front selects nothing, whatever asks for it. Here PinCapture is in front, as it is for a user.

Created: 2026-12-31 by Claude Code
"""
import base64
import io
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from conftest import ROOT, isolated_env, real_input

WATCH = r"""
$shell = New-Object -ComObject Shell.Application
function Say($text) { [Console]::Out.WriteLine("    " + [DateTime]::Now.ToString('HH:mm:ss.fff') + ' ' + $text); [Console]::Out.Flush() }
Say 'watching'
$end = [DateTime]::Now.AddSeconds(14)
$last = '-'
while ([DateTime]::Now -lt $end) {
    $now = @(foreach ($w in $shell.Windows()) {
        $d = $w.Document
        $chosen = @(foreach ($i in $d.SelectedItems()) { [IO.Path]::GetFileName($i.Path) }) -join '+'
        "[window $($w.HWND) folder $([IO.Path]::GetFileName($d.Folder.Self.Path)) items $($d.Folder.Items().Count) selected ($chosen) focused $($d.FocusedItem.Name)]"
    }) -join ' '
    if ($now -ne $last) { Say $now; $last = $now }
    Start-Sleep -Milliseconds 200
}
foreach ($w in @($shell.Windows())) { $w.Quit() }
"""
APP = r"""
import ctypes, os, subprocess, sys, time
from ctypes import c_void_p, wintypes
sys.path[:0] = [sys.argv[1]]
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication
app = QApplication([])
app.setQuitOnLastWindowClosed(False)
import pincapture as pc
user32 = ctypes.WinDLL("user32")
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
way = sys.argv[3]

def spin(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()

def front():
    hwnd, name = user32.GetForegroundWindow(), ctypes.create_unicode_buffer(200)
    user32.GetClassNameW(hwnd, name, 200)
    return f"{hwnd} {name.value}" + (" = PinCapture" if hwnd == int(tb.winId()) else "")

def say(*words):
    print("   ", time.strftime("%H:%M:%S") + f".{time.time_ns() // 10**6 % 1000:03}", *words, flush=True)

def mouse(spot, *what):
    user32.SetCursorPos(spot.x(), spot.y())
    spin(60)
    for button in what:
        user32.mouse_event(button, 0, 0, 0, 0)
        spin(80)

def press(*keys):
    for key in keys:
        for up in (0, 2):
            user32.keybd_event(key, user32.MapVirtualKeyW(key, 0), up, 0)
            spin(40)

def complete_ids(files):
    shell, ole = ctypes.windll.shell32, ctypes.windll.ole32
    shell.ILCreateFromPathW.restype = c_void_p
    folder = c_void_p(shell.ILCreateFromPathW(os.path.dirname(files[0])))
    items = [shell.ILCreateFromPathW(file) for file in files]
    shell.SHOpenFolderAndSelectItems(folder, len(items), (c_void_p * len(items))(*items), 0)
    for item in [folder.value, *items]:
        ole.CoTaskMemFree(c_void_p(item))

def go():
    tb.setGeometry(10, 40, 1000, 700)
    tb.show()
    spin(500)
    pc.force_foreground(int(tb.winId()))
    spin(300)
    viewport = tb.listw.viewport()
    first = viewport.mapToGlobal(tb.listw.visualItemRect(tb.listw.item(0)).center())
    mouse(first, 2, 4)
    if way != "one":
        tb.listw.item(1).setSelected(True)
    files = [e.path for e in tb._selected_entries()]
    say("selected", [os.path.basename(file) for file in files], "in front:", front())
    if way == "complete ids":
        complete_ids(files)
    elif way == "explorer select":
        subprocess.Popen(f'explorer.exe /select,"{files[0]}"')
    elif way == "twice":
        tb._show_selected_in_folder()
        spin(1500)
        say("again")
        tb._show_selected_in_folder()
    else:
        QTimer.singleShot(700, lambda: press(*[0x28] * 4, 0x0D))
        mouse(first, 8, 16)
    say("asked")
    said, end = None, time.monotonic() + 6
    while time.monotonic() < end:
        if front() != said:
            said = front()
            say("in front:", said)
        spin(100)
    app.quit()

cfg = pc.load_config()
cfg.update(save_dir=sys.argv[2], hotkeys=dict.fromkeys(cfg["hotkeys"], ""))
tb = pc.MainToolbar(cfg, None)
QTimer.singleShot(0, go)
app.exec()
os._exit(0)
"""


def picture_of_the_screen(name):
    try:
        from PIL import ImageGrab
        shot, data = ImageGrab.grab(), io.BytesIO()
        shot.convert("RGB").save(data, "JPEG", quality=30)
        text = base64.b64encode(data.getvalue()).decode()
        print(f"PICTURE {name} {shot.size}", *(text[i:i + 160] for i in range(0, len(text), 160)), "END", sep="\n")
    except Exception as e:
        print("no picture:", repr(e))


@real_input
@pytest.mark.parametrize("way", ["menu", "one", "open already", "complete ids", "explorer select", "twice"])
def test_trial(tmp_path, way):
    folder = Path(os.path.realpath(tmp_path)) / way.replace(" ", "-")
    folder.mkdir()
    for age, color in enumerate(("red", "green", "blue")):
        image = QImage(300, 200, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        image.save(str(folder / f"{color}.png"))
        os.utime(folder / f"{color}.png", (1e9 - age, 1e9 - age))
    watch = tmp_path / "watch.ps1"
    watch.write_text(WATCH, encoding="ascii")
    if way == "open already":
        subprocess.Popen(["explorer.exe", str(folder)])
        time.sleep(3)
    seen = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(watch)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    timer = threading.Timer(8, picture_of_the_screen, [way])
    timer.start()
    r = subprocess.run([sys.executable, "-X", "faulthandler", "-c", APP, str(ROOT), str(folder), way],
                       env=dict(isolated_env(tmp_path / "home"), QT_QPA_PLATFORM="windows"),
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    print(f"== {way}", r.stdout, r.stderr, seen.communicate()[0], sep="\n")
    timer.join()
    pytest.fail("this is only a trial")

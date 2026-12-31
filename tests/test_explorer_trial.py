"""A trial for the Windows build machine, to be removed: when does Explorer select the files it is asked to show?
It fails on purpose, so that the log has what it saw.

Created: 2026-12-31 by Claude Code
"""
import base64
import ctypes
import io
import os
import subprocess
import sys
import threading
import time
from ctypes import c_void_p, wintypes
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from conftest import ROOT, isolated_env, real_input, spin

WATCH = r"""
$shell = New-Object -ComObject Shell.Application
function Say($text) { [Console]::Out.WriteLine("    " + [DateTime]::Now.ToString('HH:mm:ss.fff') + ' ' + $text); [Console]::Out.Flush() }
foreach ($p in Get-CimInstance Win32_Process -Filter "name='explorer.exe'") { Say "process $($p.ProcessId) session $($p.SessionId): $($p.CommandLine)" }
Say 'watching'
$end = [DateTime]::Now.AddSeconds(9)
$last = '-'
while ([DateTime]::Now -lt $end) {
    $now = @(foreach ($w in $shell.Windows()) {
        $d = $w.Document
        $chosen = @(foreach ($i in $d.SelectedItems()) { [IO.Path]::GetFileName($i.Path) }) -join '+'
        "[window $($w.HWND) state $($w.ReadyState) busy $($w.Busy) folder $($d.Folder.Self.Path) items $($d.Folder.Items().Count) selected ($chosen) focused $($d.FocusedItem.Name)]"
    }) -join ' '
    if ($now -ne $last) { Say $now; $last = $now }
    Start-Sleep -Milliseconds 200
}
foreach ($w in @($shell.Windows())) { $w.Quit() }
"""
APP = r"""
import sys
sys.path[:0] = [sys.argv[1]]
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
app = QApplication([])
import pincapture as pc
cfg = pc.load_config()
cfg["save_dir"] = sys.argv[2]
tb = pc.MainToolbar(cfg, None)
tb.show()
def show():
    tb._select_only(0)
    tb.listw.item(1).setSelected(True)
    print("    the app asks for", [e.path for e in tb._selected_entries()], flush=True)
    tb._show_selected_in_folder()
QTimer.singleShot(1000, show)
QTimer.singleShot(8000, app.quit)
app.exec()
import os
os._exit(0)
"""


def say(*words):
    print("   ", time.strftime("%H:%M:%S") + f".{time.time_ns() // 10**6 % 1000:03}", *words, flush=True)


def picture_of_the_screen(name):
    try:
        from PIL import ImageGrab
        shot, data = ImageGrab.grab(), io.BytesIO()
        shot.convert("RGB").save(data, "JPEG", quality=30)
        text = base64.b64encode(data.getvalue()).decode()
        print(f"PICTURE {name} {shot.size}", *(text[i:i + 160] for i in range(0, len(text), 160)), "END", sep="\n")
    except Exception as e:
        say("no picture:", repr(e))


def whole_ids(files):
    """The same call with complete item IDs, as Chromium and Firefox make it."""
    shell, ole = ctypes.windll.shell32, ctypes.windll.ole32
    shell.ILCreateFromPathW.restype = c_void_p
    folder = c_void_p(shell.ILCreateFromPathW(os.path.dirname(files[0])))
    items = [shell.ILCreateFromPathW(file) for file in files]
    say("answer", hex(shell.SHOpenFolderAndSelectItems(folder, len(items), (c_void_p * len(items))(*items), 0) & 0xffffffff))
    for item in [folder.value, *items]:
        ole.CoTaskMemFree(c_void_p(item))


@real_input
def test_trial(pc, tmp_path, monkeypatch):
    home = os.environ["USERPROFILE"]
    size = wintypes.DWORD(300)
    real_home = ctypes.create_unicode_buffer(300)
    token = wintypes.HANDLE()
    kernel, advapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.OpenProcessToken(kernel.GetCurrentProcess(), 8, ctypes.byref(token))
    ctypes.WinDLL("userenv").GetUserProfileDirectoryW(token, real_home, ctypes.byref(size))
    print("home of the tests:", home, "real home:", real_home.value)
    watch = tmp_path / "watch.ps1"
    watch.write_text(WATCH, encoding="ascii")
    ctypes.windll.ole32.CoInitialize(None)

    def run(name, call, loop, picture=False):
        folder = Path(os.path.realpath(tmp_path)) / name.replace(" ", "-").replace(",", "")
        folder.mkdir()
        for color in ("red", "green", "blue"):
            image = QImage(300, 200, QImage.Format.Format_RGB32)
            image.fill(QColor(color))
            image.save(str(folder / f"{color}.png"))
        files = [str(folder / "blue.png"), str(folder / "red.png")]
        print(f"== {name}")
        proc = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(watch)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        seen = []
        reader = threading.Thread(target=lambda: seen.extend(iter(proc.stdout.readline, "")))
        reader.start()
        while not any("watching" in line for line in seen) and proc.poll() is None:
            time.sleep(0.05)
        say("call")
        try:
            call(files)
        except Exception as e:
            say(repr(e))
        say("returned")
        if picture:
            timer = threading.Timer(6, picture_of_the_screen, [name])
            timer.start()
        while reader.is_alive():
            if loop:
                spin(20)
            else:
                reader.join()
        if picture:
            timer.join()
        print("".join(seen).rstrip())

    def twice(files):
        pc.show_in_folder(files)
        spin(3000)
        say("again")
        pc.show_in_folder(files)

    def app(files):
        env = isolated_env(tmp_path / "home")
        env["QT_QPA_PLATFORM"] = "windows"
        r = subprocess.run([sys.executable, "-c", APP, str(ROOT), os.path.dirname(files[0])], env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(r.stdout, r.stderr)

    run("as in the failed test", pc.show_in_folder, loop=False, picture=True)
    run("with the event loop", pc.show_in_folder, loop=True, picture=True)
    run("complete ids", whole_ids, loop=False)
    run("complete ids with the event loop", whole_ids, loop=True)
    monkeypatch.setenv("USERPROFILE", real_home.value)
    run("real home", pc.show_in_folder, loop=False)
    run("real home with the event loop", pc.show_in_folder, loop=True, picture=True)
    run("called twice", twice, loop=True)
    monkeypatch.setenv("USERPROFILE", home)
    run("the app", app, loop=True, picture=True)
    run("explorer select", lambda files: subprocess.Popen(f'explorer.exe /select,"{files[0]}"'), loop=True)
    ctypes.windll.ole32.CoUninitialize()
    pytest.fail("this is only a trial")

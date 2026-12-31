"""A trial for the Windows build machine, to be removed: does Explorer select files only in a folder it has shown before?
It fails on purpose, so that the log has what it saw. The earlier ones showed: in a new folder nothing is
selected, whoever is in front and whatever asks for it, even explorer /select. A second call does select.

Created: 2026-12-31 by Claude Code
"""
import ctypes
import os
import subprocess
import time
from ctypes import c_void_p
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from conftest import real_input, spin

WATCH = r"""
$shell = New-Object -ComObject Shell.Application
function Say($text) { [Console]::Out.WriteLine("    " + [DateTime]::Now.ToString('HH:mm:ss.fff') + ' ' + $text); [Console]::Out.Flush() }
Say 'watching'
$last = @{}
while (-not (Test-Path $env:TRIAL_END)) {
    $now = @{}
    foreach ($w in $shell.Windows()) {
        $d = $w.Document
        $chosen = @(foreach ($i in $d.SelectedItems()) { [IO.Path]::GetFileName($i.Path) }) -join '+'
        $now[$w.HWND] = "$([IO.Path]::GetFileName($d.Folder.Self.Path)): window $($w.HWND) items $($d.Folder.Items().Count) selected ($chosen)"
    }
    foreach ($key in $now.Keys) { if ($last[$key] -ne $now[$key]) { Say $now[$key] } }
    foreach ($key in $last.Keys) { if (-not $now.ContainsKey($key)) { Say "closed $key" } }
    $last = $now
    Start-Sleep -Milliseconds 150
}
foreach ($w in @($shell.Windows())) { $w.Quit() }
"""


def say(*words):
    print("   ", time.strftime("%H:%M:%S") + f".{time.time_ns() // 10**6 % 1000:03}", *words)


@real_input
def test_trial(pc, tmp_path):
    ctypes.windll.ole32.CoInitialize(None)
    shell, ole = ctypes.windll.shell32, ctypes.windll.ole32
    shell.ILCreateFromPathW.restype = c_void_p
    root, end = Path(os.path.realpath(tmp_path)), tmp_path / "end"

    def picture(folder, color):
        image = QImage(300, 200, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        image.save(str(folder / f"{color}.png"))

    def new(name):
        folder = root / name
        folder.mkdir()
        for color in ("red", "green", "blue"):
            picture(folder, color)
        say("==", name)
        return folder

    def children(folder, *colors):
        pc.show_in_folder([str(folder / f"{color}.png") for color in colors or ("blue", "red")])
        say(folder.name, "children returned")

    def whole(folder):
        item = c_void_p(shell.ILCreateFromPathW(str(folder / "red.png")))
        answer = shell.SHOpenFolderAndSelectItems(item, 0, None, 0)
        ole.CoTaskMemFree(item)
        say(folder.name, "whole returned", hex(answer & 0xFFFFFFFF))

    def close(folder):
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "foreach ($w in @((New-Object -ComObject Shell.Application).Windows())) "
                        "{ if ($w.Document.Folder.Self.Path -eq $env:FOLDER) { $w.Quit() } }"],
                       env=dict(os.environ, FOLDER=str(folder)), timeout=60)
        say(folder.name, "closed by the trial")
        spin(1500)

    watch = tmp_path / "watch.ps1"
    watch.write_text(WATCH, encoding="ascii")
    seen = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(watch)],
                            env=dict(os.environ, TRIAL_END=str(end)), stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, errors="replace")
    spin(2500)

    children(new("new-children"))
    spin(4000)
    whole(new("new-whole"))
    spin(4000)

    folder = new("shown-by-explorer")
    subprocess.Popen(["explorer.exe", str(folder)])
    spin(4000)
    close(folder)
    children(folder)
    spin(4000)

    folder = new("shown-by-us")
    children(folder)
    spin(4000)
    close(folder)
    children(folder)
    spin(4000)

    folder = new("shown-then-a-new-file")
    subprocess.Popen(["explorer.exe", str(folder)])
    spin(4000)
    close(folder)
    picture(folder, "gold")
    children(folder, "gold")
    spin(4000)
    picture(folder, "pink")                                          # and while the window is still open
    children(folder, "pink")
    spin(3000)

    for wait in (0, 300, 700):
        folder = new(f"children-twice-{wait}")
        children(folder)
        spin(wait)
        children(folder)
        spin(4000)
        folder = new(f"whole-then-children-{wait}")
        whole(folder)
        spin(wait)
        children(folder)
        spin(4000)

    end.write_text("")
    print(seen.communicate(timeout=60)[0])
    pytest.fail("this is only a trial")

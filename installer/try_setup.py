# PinCapture setup trial — v0.11.0 — install, update and uninstall the finished setup for real
# Created: 2026-12-31 by Claude Code
# Install path: installer/try_setup.py (run by .github/workflows/build.yml after build.py)
# Changelog:
#   v0.11.0 2026-12-31 Claude Code — first version
"""
Use output/PinCapture-Setup-<version>.exe the way people do, and stop at the first thing that goes wrong.

    python installer/try_setup.py

  1. An older version is installed. It has settings and captures, and it is running.
  2. The update closes it, replaces it, keeps the settings and starts it again.
  3. Starting with Windows was turned off in the app. The next update leaves it off.
  4. Uninstalling closes the app and removes it, but not the settings and the captures.
  5. The first installation on a PC: every shortcut starts the app, and it takes a capture and ends well.

All of this happens to the real account of the PC, and PinCapture is gone from it afterwards. So it runs on the
build machine only. What is left to try by hand is in docs/RELEASE.md, section 4.
"""
import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import winreg
from pathlib import Path

from PIL import Image

from build import BUILD, HERE, OUT, app_version, configure_stdio, step

OLD = "0.10.4"
OLD_URL = f"https://github.com/ChamomileGrey/PinCapture/releases/download/v{OLD}/PinCapture-Setup-{OLD}.exe"
OLD_SHA256 = "37b5960fc69a308be266c110be2c9b1d20290526585d9fa8e46f8d8fc42544d7"

APP = Path(os.environ["LOCALAPPDATA"], "Programs", "PinCapture")
EXE = APP / "PinCapture.exe"
LISTED = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{6F1C2B8E-3D4A-4E9B-9A7C-2E5D1F0B8C41}_is1"

DATA = Path.home() / ".pincapture"
CONFIG = DATA / "config.json"
LOG = DATA / "pincapture.log"
SETTINGS = {"filename_prefix": "내 캡처", "notify": False, "recent_pin_limit": 7}
CAPTURE = Path.home() / "Pictures" / "PinCapture" / "내 캡처_20260101_090000.png"

MENU = Path(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs")
AUTOSTART = MENU / "Startup" / "핀캡처.lnk"
GUIDE = MENU / "핀캡처 사용법.lnk"
STARTS = {MENU / "핀캡처.lnk": [], Path.home() / "Desktop" / "핀캡처.lnk": [], AUTOSTART: ["--tray"]}


def check(what: str, ok) -> None:
    if not ok:
        for log in (LOG, BUILD / "setup.log"):
            if log.exists():
                print(f"\n--- {log}\n" + "\n".join(log.read_text(encoding="utf-8", errors="replace").split("\n")[-60:]))
        sys.exit(f"\nFAILED: {what}")
    print(f"ok: {what}", flush=True)


def wait(what: str, true, seconds: int = 60) -> None:
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        time.sleep(0.2)
    check(what, true())


def run(exe: Path, *flags: str) -> None:
    code = subprocess.run([str(exe), *flags], timeout=180).returncode
    check(f"{exe.name} {' '.join(flags[:1])} ended with {code}", code == 0)


def setup(exe: Path, how: str) -> None:
    run(exe, how, "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={BUILD / 'setup.log'}")


def running() -> bool:
    """The app holds this mutex as long as its process lives. The setup looks at it too."""
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    handle = kernel32.OpenMutexW(0x00100000, False, "PinCaptureRunning")
    if handle:
        kernel32.CloseHandle(ctypes.c_void_p(handle))
    return bool(handle)


def starts(version: str, args: "list[str]") -> int:
    """How often the installed app has been started like this. It writes a line in its log each time."""
    line = rf"  핀캡처 {re.escape(version)} \(exe\)  python \S+  {re.escape(str(EXE))}  args={re.escape(str(args))}$"
    return len(re.findall(line, LOG.read_text(encoding="utf-8"), re.M | re.I)) if LOG.exists() else 0


def listed() -> "str | None":
    """The version that Windows shows in its list of apps."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, LISTED) as key:
            return winreg.QueryValueEx(key, "DisplayVersion")[0]
    except FileNotFoundError:
        return None


def files(folder: Path) -> "set[str]":
    return {f.relative_to(folder).as_posix() for f in folder.rglob("*") if f.is_file()}


def settings_kept() -> bool:
    now = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
    return {key: now.get(key) for key in SETTINGS} == SETTINGS


def old_setup() -> Path:
    path = HERE / "older" / f"PinCapture-Setup-{OLD}.exe"              # the workflow keeps this folder for later builds
    path.parent.mkdir(exist_ok=True)
    for pause in (10, 30, 0):
        if path.exists():
            break
        try:
            with urllib.request.urlopen(OLD_URL, timeout=60) as answer:
                path.write_bytes(answer.read())
        except OSError as error:
            print(f"{OLD_URL}: {error}", flush=True)
            time.sleep(pause)
    check(f"{path.name} is the published one",
          path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == OLD_SHA256)
    return path


def check_installed(version: str) -> None:
    should = files(BUILD / "dist" / "PinCapture") | {"사용법.txt", "THIRD_PARTY_NOTICES.txt"}
    should |= {f"licenses/{name}" for name in files(HERE / "docs" / "licenses")}
    there = {name for name in files(APP) if not name.startswith("unins")}
    check(f"all {len(should)} files are there, and no others: missing {sorted(should - there)[:5]}, "
          f"too many {sorted(there - should)[:5]}", there == should)
    check(f"Windows lists version {version}", listed() == version)


def uninstall() -> None:
    run(APP / "unins000.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")
    wait("the program folder is gone", lambda: not APP.exists())       # a copy of the uninstaller finishes the work
    wait("Windows no longer lists it", lambda: listed() is None)
    wait("the shortcuts are gone", lambda: not any(link.exists() for link in (*STARTS, GUIDE)))
    check("the app was closed", not running())
    check("the settings and the captures are still there", settings_kept() and CAPTURE.exists())


def main() -> None:
    configure_stdio()
    if os.environ.get("GITHUB_ACTIONS") != "true" or APP.exists():
        sys.exit("This would remove PinCapture from the PC. It is for the build machine only.")
    version = app_version()
    new = OUT / f"PinCapture-Setup-{version}.exe"

    step(f"1/5 {OLD} is installed and running")
    old = old_setup()
    LOG.unlink(missing_ok=True)
    DATA.mkdir(exist_ok=True)
    CONFIG.write_text(json.dumps(SETTINGS), encoding="utf-8")
    CAPTURE.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (40, 30), "red").save(CAPTURE)
    setup(old, "/VERYSILENT")
    (APP / "_internal" / "no longer used.dll").touch()
    os.startfile(EXE)
    wait("it is running", lambda: starts(OLD, []) and running())

    step(f"2/5 the update to {version}")
    setup(new, "/SILENT")
    wait("the new one is running in the tray", lambda: starts(version, ["--tray"]) == 1 and running())
    check_installed(version)
    check("the settings are the same", settings_kept())
    check("it still starts with Windows", AUTOSTART.exists())

    step("3/5 an update after auto-start was turned off")
    AUTOSTART.unlink()                                                 # what the app does
    setup(new, "/SILENT")
    wait("it is running again", lambda: starts(version, ["--tray"]) == 2 and running())
    check("it does not start with Windows again", not AUTOSTART.exists())

    step("4/5 uninstalling while it is running")
    uninstall()

    step("5/5 the first installation")
    setup(new, "/VERYSILENT")
    check_installed(version)
    check("nobody asked it to start", not running())
    check("the guide is in the start menu", GUIDE.exists())
    for link, args in STARTS.items():
        before = starts(version, args)
        os.startfile(link)
        wait(f"{link.parent.name}\\{link.name} starts it", lambda: starts(version, args) > before and running())
    run(EXE, "--quit")
    check("it has ended", not running())
    app = subprocess.Popen([str(EXE), "--full"])
    wait("it saves a capture of the screen", lambda: files(CAPTURE.parent) - {CAPTURE.name})
    run(EXE, "--quit")
    check(f"it ended with {app.wait(60)}", app.returncode == 0)        # Qt can crash at the very end
    name, = files(CAPTURE.parent) - {CAPTURE.name}
    size = Image.open(CAPTURE.with_name(name)).size
    check(f"{name} is as large as the screen: {size}",
          size == tuple(map(ctypes.windll.user32.GetSystemMetrics, (0, 1))))
    uninstall()
    check("no error in the log", "Traceback" not in LOG.read_text(encoding="utf-8"))
    print("\nThe setup works.")


if __name__ == "__main__":
    main()

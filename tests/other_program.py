"""Another program, for the tests on the Windows build machine. It was running before PinCapture.

It shows a plain window and presses real keys, so nothing else should start it. It reads one command per
line on stdin and answers each with one JSON line:
  front               click the window to the front, as a user would   -> true when it is in front
  tray                the same with a window like that of the hidden tray icons (^), a part of the taskbar
  minimize, hide      put the plain window away while that of the tray is in front -> true when that one still is
  cloak               the same, the way Windows does it with the windows of another virtual desktop
  register MODS KEY   take a combo with RegisterHotKey                -> the error code, 0 when it is ours
  press KEY...        hold the keys in order, the last one long enough to repeat, then let go
                      -> what this program got: {"hotkeys": count, "keys": [...], "menu": opened by Alt alone}
  tap COUNT KEY...    the same, but press and let go of the last key COUNT times, as fast as Windows takes it
  dropped             the files that were dropped on the plain window: a list for each time
Created: 2026-12-30 by Claude Code
"""
import ctypes
import json
import queue
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pincapture as pc                                              # noqa: E402  (its Win32 declarations)

user32, shell32 = ctypes.WinDLL("user32"), ctypes.WinDLL("shell32")
shell32.DragAcceptFiles.argtypes = [ctypes.c_void_p, ctypes.c_int]
shell32.DragQueryFileW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_uint]
shell32.DragFinish.argtypes = [ctypes.c_void_p]
hotkeys, keys, menus, drops = [], [], [], []


@pc._WNDPROC
def on_message(hwnd, msg, wparam, lparam):
    if msg in (0x0100, 0x0104):                                      # WM_KEYDOWN, WM_SYSKEYDOWN
        keys.append(wparam)
    elif msg == 0x0112:                                              # WM_SYSCOMMAND
        menus.append(wparam)
        return 0
    elif msg == 0x0233:                                              # WM_DROPFILES
        name, files = ctypes.create_unicode_buffer(1024), []
        for number in range(shell32.DragQueryFileW(wparam, 0xFFFFFFFF, None, 0)):
            shell32.DragQueryFileW(wparam, number, name, 1024)
            files.append(name.value)
        shell32.DragFinish(wparam)
        drops.append(files)
        return 0
    return pc._hotkey_api.DefWindowProcW(hwnd, msg, wparam, lparam)


def pump(ms):
    """Handle this program's own messages for a while."""
    msg, end = pc.wintypes.MSG(), time.monotonic() + ms / 1000
    while time.monotonic() < end:
        while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
            user32.DispatchMessageW(ctypes.byref(msg))
        time.sleep(0.005)


def key(vk, up=False, wait=30):
    user32.keybd_event(vk, user32.MapVirtualKeyW(vk, 0), 2 if up else 0, 0)
    pump(wait)


def front(hwnd, x, y):
    user32.ShowWindow(hwnd, 9)                                       # SW_RESTORE
    pump(50)
    user32.SetCursorPos(x, y)
    user32.mouse_event(0x0002, 0, 0, 0, 0)
    user32.mouse_event(0x0004, 0, 0, 0, 0)
    deadline = time.monotonic() + 5
    while user32.GetForegroundWindow() != hwnd and time.monotonic() < deadline:
        pump(50)
    return user32.GetForegroundWindow() == hwnd


def put_away(function, *arguments):
    """SW_MINIMIZE and SW_HIDE would bring another window to the front. On the build machine there is one."""
    function(window, *arguments)
    pump(50)
    return user32.GetForegroundWindow() == tray


def press(*vks, taps=0):
    for got in (hotkeys, keys, menus):
        got.clear()
    try:
        for vk in vks[:-1] if taps else vks[:-1] + vks[-1:] * 4:
            key(vk)
        for _tap in range(taps):
            key(vks[-1], wait=0)
            key(vks[-1], up=True, wait=0)
    finally:
        for vk in reversed(vks):
            key(vk, up=True)
    pump(100)
    return {"hotkeys": len(hotkeys), "keys": keys, "menu": bool(menus)}


def create_window(name, style, *place):
    white = pc._WNDCLASSW(lpfnWndProc=on_message, lpszClassName=name, hbrBackground=6)   # COLOR_WINDOW + 1
    pc._hotkey_api.RegisterClassW(ctypes.byref(white))
    return pc._hotkey_api.CreateWindowExW(0x8, name, None, style, *place, None, None, None, None)   # WS_EX_TOPMOST


window = create_window("PinCaptureTestOtherProgram", 0x90000000, 100, 100, 300, 200)     # WS_POPUP | WS_VISIBLE
shell32.DragAcceptFiles(window, True)
tray = create_window("TopLevelWindowForOverflowXamlIsland", 0x80000000, 500, 100, 240, 120)
holder = pc._HotkeyWindow(hotkeys.append)
commands = {"front": lambda: front(window, 200, 200), "tray": lambda: front(tray, 600, 150),
            "minimize": lambda: put_away(user32.ShowWindow, 7),      # SW_SHOWMINNOACTIVE
            "hide": lambda: put_away(user32.SetWindowPos, None, 0, 0, 0, 0, 0x97),     # SWP_HIDEWINDOW, all else stays
            "cloak": lambda: put_away(ctypes.windll.dwmapi.DwmSetWindowAttribute, 13, ctypes.byref(ctypes.c_int(1)), 4),
            "press": press, "tap": lambda taps, *vks: press(*vks, taps=taps), "dropped": lambda: drops,
            "register": lambda mods, vk: holder.register(mods * 256 + vk, mods, vk)}

lines = queue.Queue()


def read_stdin():
    for line in sys.stdin:
        lines.put(line)
    lines.put("")                                                    # the test closed the pipe


threading.Thread(target=read_stdin, daemon=True).start()
while True:
    pump(10)
    if lines.empty():
        continue
    name, *numbers = lines.get().split() or [""]
    if not name:
        break
    print(json.dumps(commands[name](*map(int, numbers))), flush=True)

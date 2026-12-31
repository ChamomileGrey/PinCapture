"""The shortcuts (.lnk) that the settings make, and starting with Windows. Here they go to a temporary folder.

Created: 2026-12-30 by Claude Code
"""
import ctypes
import shutil
import subprocess
import sys
import uuid

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="made by the Windows shell")


@pytest.fixture
def places(pc, tmp_path, monkeypatch):
    ctypes.windll.ole32.CoInitialize(None)                           # Qt does this in the app, but not offscreen
    home = tmp_path / "O'Brien 한글 & 100%"
    for folder in (home, tmp_path / "Desktop", tmp_path / "Startup", tmp_path / "Programs"):
        folder.mkdir()
    program = home / "pythonw.exe"
    program.touch()
    monkeypatch.setattr(pc, "_special_folder", lambda name: tmp_path / name)
    monkeypatch.setattr(pc, "launch_argv", lambda *extra: [str(program), str(home / "pincapture.py"), *extra])
    monkeypatch.setattr(pc, "app_dir", lambda: home)
    monkeypatch.setattr(pc, "app_icon_path", lambda: home / "pincapture.ico")
    yield tmp_path
    ctypes.windll.ole32.CoUninitialize()


def _read(pc, lnk):
    """What Windows finds in the file: program, arguments, folder, icon."""
    pointer, number = ctypes.c_void_p, ctypes.c_int
    link, icon_index = pointer(), number(-1)
    pc._check(ctypes.windll.ole32.CoCreateInstance(
        ctypes.byref(pc._GUID("{00021401-0000-0000-C000-000000000046}")), None, 1,
        ctypes.byref(pc._GUID("{000214F9-0000-0000-C000-000000000046}")), ctypes.byref(link)))
    file = pc._com_query(link, pc._GUID("{0000010B-0000-0000-C000-000000000046}"))
    pc._check(pc._com_method(file, 5, ctypes.c_wchar_p, number)(file, str(lnk), 0))              # Load
    found = []
    for index, types, more in ((3, (pointer, number), (None, 4)),                                # GetPath
                               (10, (), ()), (8, (), ()),                  # GetArguments, GetWorkingDirectory
                               (16, (pointer,), (ctypes.byref(icon_index),))):                   # GetIconLocation
        text = ctypes.create_unicode_buffer(1024)
        pc._check(pc._com_method(link, index, pointer, number, *types)(link, text, 1024, *more))
        found.append(text.value)
    for thing in (file, link):
        pc._com_method(thing, 2)(thing)                                                          # Release
    assert icon_index.value == 0
    return found


def test_shortcuts_are_made_without_starting_another_program(pc, places, monkeypatch):
    """A hidden "powershell -EncodedCommand" made them. That is what malware does, so security programs stop it."""
    def started(*args, **_kwargs):
        raise AssertionError(f"started {args}")
    monkeypatch.setattr(subprocess, "Popen", started)
    (places / "Startup" / "핀캡처.lnk").write_bytes(b"broken")

    ok, message = pc.create_shortcut("Startup")
    assert ok, message
    assert "시작 프로그램 · 시작 메뉴" in message
    program, script, home, icon = pc.launch_argv() + [str(pc.app_dir()), str(pc.app_icon_path())]
    assert _read(pc, places / "Startup" / "핀캡처.lnk") == [program, f'"{script}" --tray', home, icon]
    assert _read(pc, places / "Programs" / "핀캡처.lnk") == [program, f'"{script}"', home, icon]

    # The taskbar needs the same AppUserModelID as the window has, or it shows the icon of Python.
    data = (places / "Programs" / "핀캡처.lnk").read_bytes()
    assert uuid.UUID(pc._FMTID_AppUserModel).bytes_le in data and pc.APP_USER_MODEL_ID.encode("utf-16-le") in data


def test_a_shortcut_that_cannot_be_made(pc, places):
    shutil.rmtree(places / "Desktop")
    ok, message = pc.create_shortcut("Desktop")
    assert not ok
    what, why = message.splitlines()
    assert what == "바탕화면에 바로가기를 만들지 못했어요." and why


@pytest.fixture
def turned_off(pc, monkeypatch):
    """Stands in for the place where Windows notes what was turned off in its own settings. Takes the bytes to note."""
    import winreg
    path = f"Software\\PinCapture-test-{uuid.uuid4()}"
    monkeypatch.setattr(pc, "_STARTUP_OFF_KEY", path)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        yield lambda note: winreg.SetValueEx(key, "핀캡처.lnk", 0, winreg.REG_BINARY, note)
    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)


def test_starting_with_windows_on_and_off(pc, places, turned_off):
    startup, programs = places / "Startup" / "핀캡처.lnk", places / "Programs" / "핀캡처.lnk"
    assert not pc.startup_enabled()
    assert pc.set_startup(True) == (True, "")
    assert pc.startup_enabled() and startup.is_file() and programs.is_file()
    assert _read(pc, startup)[1].endswith("--tray")

    assert pc.set_startup(False) == (True, "")
    assert not pc.startup_enabled() and not startup.exists()
    assert programs.is_file(), "the taskbar needs the one in the start menu"
    assert pc.set_startup(False) == (True, ""), "it was off already"


def test_starting_with_windows_was_turned_off_in_windows(pc, places, turned_off):
    """Task Manager and the settings of Windows leave the shortcut, and note next to it that it is off."""
    pc.set_startup(True)
    for note, on in ((b"\x03\0\0\0" + b"\1" * 8, False), (b"\x07\0\0\0" + b"\1" * 8, False),
                     (b"\x02" + b"\0" * 11, True), (b"\x06" + b"\0" * 11, True), (b"", True)):
        turned_off(note)
        assert pc.startup_enabled() is on, note

    turned_off(b"\x03\0\0\0" + b"\1" * 8)
    assert pc.set_startup(True) == (True, "") and pc.startup_enabled(), "asked for in the app, so it really is on"


def test_starting_with_windows_cannot_be_changed(pc, places, turned_off, monkeypatch):
    (places / "Startup" / "핀캡처.lnk").mkdir()                      # cannot be deleted as a file
    ok, message = pc.set_startup(False)
    assert not ok
    what, why = message.splitlines()
    assert what == "자동 실행을 끄지 못했어요." and why
    shutil.rmtree(places / "Startup")
    ok, message = pc.set_startup(True)
    assert not ok and message.startswith("시작 프로그램에 바로가기를 만들지 못했어요.\n")

    def no_folder(_name):
        raise ctypes.WinError(-2147024893)                           # it is on a drive that is not there
    monkeypatch.setattr(pc, "_special_folder", no_folder)
    assert not pc.startup_enabled()
    assert not pc.set_startup(True)[0] and not pc.set_startup(False)[0]


def test_the_real_folders_are_there(pc):
    """Windows makes a folder that is missing, as one was on the build machine."""
    for name in ("Desktop", "Startup", "Programs"):
        folder = pc._special_folder(name)
        assert folder.is_absolute() and folder.is_dir(), name

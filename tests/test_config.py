"""The settings file: a wrong value, a damaged file or a failed save must not cost the user their settings.

Created: 2026-12-31 by Claude Code
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QSaveFile
from PySide6.QtWidgets import QDialog, QMessageBox

from _isolation import isolated_env

APP = Path(__file__).resolve().parent.parent / "pincapture.py"


@pytest.fixture
def config(pc, tmp_path, monkeypatch):
    """A settings file of our own. Nothing is in it yet."""
    folder = tmp_path / ".pincapture"
    folder.mkdir()
    monkeypatch.setattr(pc, "CONFIG_DIR", folder)
    monkeypatch.setattr(pc, "CONFIG_PATH", folder / "config.json")
    return pc.CONFIG_PATH


@pytest.fixture
def full_disk(pc, monkeypatch):
    class Full(QSaveFile):
        def write(self, data):
            super().write(data[:10])
            return 10

        def errorString(self):
            return "disk full"
    monkeypatch.setattr(pc, "QSaveFile", Full)


@pytest.mark.parametrize("key, value", [
    ("hotkeys", 5), ("hotkeys", ""), ("hotkeys", None),
    ("toolbar_pos", [1, "b"]), ("toolbar_pos", [None, None]), ("window_size", ["a", "b"]),
    ("window_size", [99999999999, 5]), ("window_size", [800]),
    ("save_dir", 5), ("file_format", 5), ("jpg_quality", "high"), ("jpg_quality", 99999999999),
    ("filename_prefix", None), ("autosave", "false"),
])
def test_a_value_that_cannot_be_used(pc, config, monkeypatch, tmp_path, key, value):
    """PinCapture did not start, or the settings window did not open. "false" counted as on."""
    monkeypatch.setitem(pc.DEFAULTS, "save_dir", str(tmp_path / "captures"))
    monkeypatch.setitem(pc.DEFAULTS, "hotkeys", {"region": ""})
    config.write_text(json.dumps({"recent_pin_limit": 7, key: value}), encoding="utf-8")
    cfg = pc.prepare_config()
    assert cfg[key] == pc.DEFAULTS[key]
    assert cfg["recent_pin_limit"] == 7
    toolbar = pc.MainToolbar(cfg, None)
    try:
        pc.SettingsDialog(cfg, hotkey_ok=True)._accept()
    finally:
        toolbar.hotkeys.stop()


def test_everything_else_in_the_file_is_kept(pc, config, capsys):
    """Also what a newer version wrote, and a file that Notepad saved with a byte order mark."""
    assert pc.keep_broken_config() == ""                # the first start: there is no file yet
    mine = {"filename_prefix": "내 캡처", "autosave": 0, "toolbar_pos": [-1200, 40], "window_size": None,
            "from_a_newer_version": [1, None]}
    config.write_text(json.dumps(mine, ensure_ascii=False), encoding="utf-8-sig")
    assert pc.keep_broken_config() == ""
    pc.prepare_config()
    saved = json.loads(config.read_text(encoding="utf-8"))
    assert {k: saved[k] for k in mine} == mine
    assert capsys.readouterr().out == ""                # nothing to complain about
    assert [f.name for f in config.parent.iterdir()] == ["config.json"]


@pytest.mark.parametrize("content", [
    b"", b'{"filename_prefix": "mi', b"\0" * 300, b"[]", b"[" * 100000, '{"filename_prefix": "내 것"}'.encode("cp949")],
    ids=["empty", "half", "zeros", "a list", "endless", "cp949"])
def test_a_file_that_cannot_be_read_is_kept(pc, config, content):
    config.write_bytes(content)
    said = pc.keep_broken_config()
    pc.prepare_config()
    kept = config.with_name("config.bad.json")
    assert "읽을 수 없어서" in said and str(kept) in said
    assert kept.read_bytes() == content
    assert json.loads(config.read_text(encoding="utf-8"))["filename_prefix"] == "캡처"
    assert pc.keep_broken_config() == ""                # the next start has nothing to say


@pytest.mark.parametrize("prefix, why", [("new", "disk full"), ("half an emoji \ud83d", "surrogates")])
def test_a_save_that_fails_leaves_the_old_settings(pc, config, full_disk, prefix, why):
    """The old file was emptied first. It was lost when the disk was full or the PC went off at that moment."""
    config.write_text('{"filename_prefix": "mine"}', encoding="utf-8")
    assert why in pc.save_config({"filename_prefix": prefix})
    assert config.read_text(encoding="utf-8") == '{"filename_prefix": "mine"}'
    assert [f.name for f in config.parent.iterdir()] == ["config.json"]


def test_the_settings_window_tells_when_nothing_was_saved(pc, toolbar, monkeypatch):
    told = []
    monkeypatch.setattr(pc.SettingsDialog, "exec", lambda self: QDialog.DialogCode.Accepted)
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda parent, title, text: told.append(text)))
    monkeypatch.setattr(pc, "save_config", lambda cfg: "")
    toolbar.open_settings()
    assert told == []
    monkeypatch.setattr(pc, "save_config", lambda cfg: "disk full")
    toolbar.open_settings()
    [text] = told
    assert "저장하지 못했어요" in text and "disk full" in text


@pytest.mark.parametrize("typed, kept", [
    ("", "pictures/PinCapture"), ("회의", "pictures/회의"), ("회의/오늘", "pictures/회의/오늘"),
    ("{here}/회의", "회의")])
def test_a_save_folder_without_a_drive_is_in_the_pictures_folder(pc, tmp_path, monkeypatch, typed, kept):
    """It depended on where PinCapture was started: the program folder, or wherever the shortcut points."""
    monkeypatch.setattr(pc, "_default_save_dir", lambda: str(tmp_path / "pictures" / "PinCapture"))
    dialog = pc.SettingsDialog(pc.load_config(), hotkey_ok=True)
    dialog.ed_dir.setText(typed.format(here=tmp_path))
    dialog._accept()
    assert dialog._cfg["save_dir"] == str(tmp_path / kept)


def test_starting_with_a_damaged_file(tmp_path):
    """The defaults replaced it without a word."""
    env = isolated_env(tmp_path)
    config = tmp_path / ".pincapture" / "config.json"
    config.write_text('{"filename_prefix": "mi', encoding="utf-8")
    code = """if True:
        import sys
        import pincapture as pc
        pc.DEFAULTS.update(save_dir=sys.argv.pop(), hotkeys={})      # nothing of the real PC
        pc.MainToolbar._show_notice = lambda self, text, **how: (print(text, flush=True), self._exit_now())
        pc.main()"""
    r = subprocess.run([sys.executable, "-c", code, "--tray", str(tmp_path)], cwd=APP.parent, env=env,
                       capture_output=True, text=True, encoding="utf-8", timeout=60)
    kept = config.with_name("config.bad.json")
    assert str(kept) in r.stdout, r.stderr[-800:]
    assert kept.read_text(encoding="utf-8") == '{"filename_prefix": "mi'


def test_a_second_start_leaves_the_file_alone(pc, tmp_path):
    """Only the PinCapture that stays open may touch it. The other one could not even tell the user."""
    env = isolated_env(tmp_path)
    config = tmp_path / ".pincapture" / "config.json"
    config.write_text(json.dumps(
        {"save_dir": str(tmp_path), "hotkeys": dict.fromkeys(pc.DEFAULTS["hotkeys"], "")}), encoding="utf-8")
    before = config.stat().st_size

    def start(*flags):
        return subprocess.Popen([sys.executable, str(APP), *flags], env=env, stdout=subprocess.DEVNULL)

    app = start("--tray")
    try:
        deadline = time.monotonic() + 30
        while config.stat().st_size == before and time.monotonic() < deadline:
            time.sleep(0.1)
        config.write_text("being edited", encoding="utf-8")
        assert start("--tray").wait(30) == 0
        assert config.read_text(encoding="utf-8") == "being edited"
        assert start("--quit").wait(30) == 0
        assert app.wait(30) == 0
    finally:
        app.kill()

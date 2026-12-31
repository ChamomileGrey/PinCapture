# PinCapture README pictures — v0.11.0 — draw docs/images/screenshot-*.png again
# Created: 2026-12-31 by Claude Code
# Install path: docs/images/make.py
# Changelog:
#   v0.11.0 2026-12-31 Claude Code — first version
"""
Draw the pictures of the README again. Do it on Windows, where the windows look the way people see them.

    py -3.13 docs/images/make.py            # or another folder to put them in, as an argument

No window appears, and nothing of the account it runs in is used or shown: the home folder is a temporary one,
the settings are the defaults, and the captures in the pictures are drawn here.
"""
import datetime
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
HOME = tempfile.TemporaryDirectory()
os.environ.update(USERPROFILE=HOME.name, HOME=HOME.name, PINCAP_NO_LOG="1", QT_SCALE_FACTOR="2")
sys.path.insert(0, str(HERE.parent.parent))

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt                                          # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPixmap      # noqa: E402
from PySide6.QtWidgets import QApplication                                                             # noqa: E402

import pincapture as pc                                                                                # noqa: E402

FOLDER = r"C:\Users\사용자\Pictures\PinCapture"


def _paint(width: int, height: int, background: str):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(background))
    p = QPainter(image)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    return image, p


def _write(p: QPainter, x: int, y: int, text: str, size: int, color: str = "#2B3442", bold: bool = False) -> None:
    font = QFont(QApplication.font())
    font.setPixelSize(size)
    font.setBold(bold)
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(QPoint(x, y), text)
    p.setPen(Qt.PenStyle.NoPen)


def chart() -> QImage:
    image, p = _paint(1280, 800, "#FFFFFF")
    _write(p, 80, 110, "이번 주 걸음 수", 48, bold=True)
    for i, (day, tall) in enumerate(zip("월화수목금토일", (300, 390, 260, 450, 340, 520, 410))):
        p.setBrush(QColor("#2F6BFF" if tall == 520 else "#C9D8FB"))
        p.drawRoundedRect(QRectF(100 + i * 160, 690 - tall, 96, tall), 14, 14)
        _write(p, 130 + i * 160, 750, day, 36, "#6B7686")
    p.end()
    return image


def memo() -> QImage:
    image, p = _paint(840, 520, "#FFF7D6")
    _write(p, 60, 100, "회의 메모", 46, bold=True)
    for i, line in enumerate(("시안 두 개 가운데 하나 고르기", "화요일까지 답장 보내기", "다음 회의는 목요일 오후 2시", "사진은 공유 폴더에 올리기")):
        p.setBrush(QColor("#F2B705"))
        p.drawEllipse(QPointF(76, 174 + i * 84), 9, 9)
        _write(p, 110, 188 + i * 84, line, 36)
    p.end()
    return image


def view() -> QImage:
    image, p = _paint(1200, 800, "#FFFFFF")
    sky = QLinearGradient(0, 0, 0, 800)
    sky.setColorAt(0, QColor("#5B8DEF"))
    sky.setColorAt(1, QColor("#FDE7C8"))
    p.fillRect(image.rect(), sky)
    p.setBrush(QColor("#FFF3D0"))
    p.drawEllipse(QPointF(880, 260), 80, 80)
    for color, top, bend in (("#7FA3C7", 470, 230), ("#4F7F6B", 590, 420), ("#2F5D4A", 690, 560)):
        hill = QPainterPath(QPointF(0, 800))
        hill.lineTo(0, top)
        hill.cubicTo(300, bend, 500, top + 60, 760, top - 60)
        hill.cubicTo(940, bend + 60, 1080, top, 1200, top - 40)
        hill.lineTo(1200, 800)
        p.fillPath(hill, QColor(color))
    p.end()
    return image


def desktop() -> QPixmap:
    image, p = _paint(2560, 1600, "#DCE6F5")
    for x, y, picture in ((220, 240, view()), (1040, 420, chart())):
        p.setBrush(QColor(0, 0, 0, 40))
        p.drawRoundedRect(QRectF(x - 6, y - 74, picture.width() + 24, picture.height() + 98), 24, 24)
        p.setBrush(QColor("#F3F5F9"))
        p.drawRoundedRect(QRectF(x - 6, y - 80, picture.width() + 12, picture.height() + 86), 20, 20)
        p.drawImage(x, y, picture)
    p.end()
    return QPixmap.fromImage(image)


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    app = QApplication(sys.argv[:1])
    pc.apply_ui_font(app)
    high = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1920, 1032))
    pc.QGuiApplication.screenAt = staticmethod(lambda _pos: high)      # so that no dialog has to scroll
    pc.startup_enabled = lambda: True
    cfg = pc.load_config()
    cfg["save_dir"] = FOLDER

    def save(widget, name):
        if isinstance(widget, pc.ScrollDialog):
            widget._fit()
        picture = widget.grab()
        assert picture.save(str(out / f"screenshot-{name}.png")), name
        print(f"{name}: {picture.width()}x{picture.height()}")

    save(pc.SettingsDialog(cfg, hotkey_ok=True), "settings")
    save(pc.WelcomeDialog(cfg), "welcome")
    save(pc.AboutDialog(), "about")
    save(pc.PinWindow(memo(), 2), "pin")

    overlay = pc.SelectionOverlay(app.primaryScreen(), desktop())
    overlay.resize(1280, 800)
    overlay._origin, overlay._current = QPoint(520, 210), QPoint(1159, 609)
    save(overlay, "overlay")

    window = pc.MainToolbar(dict(cfg, hotkeys=dict.fromkeys(cfg["hotkeys"], "")))      # registers no hotkey
    window.history = [pc.HistoryEntry(picture, rf"{FOLDER}\{name}.png", datetime.datetime(2026, 12, 30, *time).timestamp())
                      for picture, name, time in ((chart(), "캡처_20261230_143210", (14, 32, 10)),
                                                  (memo(), "회의 메모", (11, 5, 42)),
                                                  (view(), "캡처_20261230_091530", (9, 15, 30)))]
    window.populate()
    window.resize(1080, 720)
    save(window, "main")
    window.hotkeys.stop()


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    HOME.cleanup()
    os._exit(0)                                                        # Qt may crash while Python ends

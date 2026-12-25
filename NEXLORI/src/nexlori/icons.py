"""Einheitliche, selbst gezeichnete Symbole für die Browserleiste.

Schriftzeichen wie ⟳ oder ⌂ sehen je nach Windows-Schriftart verschieden groß und schief aus. Diese Symbole liegen
auf einem 24er-Raster und bleiben auch auf hochauflösenden Bildschirmen scharf.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

NAMES = (
    "back", "forward", "reload", "stop", "home", "star", "star-filled", "music", "text", "palette", "menu", "plus",
    "up", "down", "close", "minimize", "maximize", "restore", "globe", "more",
)


def _star() -> QPainterPath:
    path = QPainterPath()
    for i in range(10):
        radius = 8.6 if i % 2 == 0 else 3.9
        angle = -math.pi / 2 + i * math.pi / 5
        point = QPointF(12 + radius * math.cos(angle), 12.6 + radius * math.sin(angle))
        path.moveTo(point) if i == 0 else path.lineTo(point)
    path.closeSubpath()
    return path


def _draw(p: QPainter, name: str, color: QColor) -> None:
    def line(*points) -> None:
        p.drawPolyline([QPointF(x, y) for x, y in points])

    def dot(x: float, y: float, r: float) -> None:
        p.save()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(x, y), r, r)
        p.restore()

    if name == "back":
        line((20, 12), (4.5, 12))
        line((11, 5), (4, 12), (11, 19))
    elif name == "forward":
        line((4, 12), (19.5, 12))
        line((13, 5), (20, 12), (13, 19))
    elif name == "reload":
        p.drawArc(QRectF(4.5, 4.5, 15, 15), 40 * 16, 290 * 16)
        line((19.4, 3.6), (19.4, 8.4), (14.6, 8.4))
    elif name in ("stop", "close"):
        line((6, 6), (18, 18))
        line((18, 6), (6, 18))
    elif name == "home":
        line((3.5, 11.5), (12, 4), (20.5, 11.5))
        line((6, 10), (6, 20), (10, 20), (10, 14.5), (14, 14.5), (14, 20), (18, 20), (18, 10))
    elif name in ("star", "star-filled"):
        if name == "star-filled":
            p.setBrush(color)
        p.drawPath(_star())
    elif name == "music":
        line((9, 17.5), (9, 5.5), (19, 3.8), (19, 15.5))
        dot(6.7, 17.5, 2.9)
        dot(16.7, 15.5, 2.9)
    elif name == "text":
        line((3, 18.5), (8, 5.5), (13, 18.5))
        line((4.8, 14.2), (11.2, 14.2))
        p.drawEllipse(QRectF(15, 11.5, 6, 7))
        line((21, 11), (21, 18.8))
    elif name == "palette":
        path = QPainterPath(QPointF(12, 3.5))
        path.cubicTo(6.8, 3.5, 3.5, 7.4, 3.5, 12)
        path.cubicTo(3.5, 16.8, 7.4, 20.5, 12, 20.5)
        path.cubicTo(14.6, 20.5, 14.2, 18.2, 13.4, 17)
        path.cubicTo(12.6, 15.6, 13.6, 14.4, 15.2, 14.4)
        path.lineTo(17.4, 14.4)
        path.cubicTo(19.4, 14.4, 20.5, 13.2, 20.5, 11.2)
        path.cubicTo(20.5, 6.8, 16.6, 3.5, 12, 3.5)
        p.drawPath(path)
        for x, y in ((7.6, 11.6), (10.2, 7.8), (14.6, 7.8)):
            dot(x, y, 1.35)
    elif name == "menu":
        for y in (5.5, 12, 18.5):
            dot(12, y, 1.75)
    elif name == "plus":
        line((12, 5), (12, 19))
        line((5, 12), (19, 12))
    elif name == "up":
        line((5.5, 15), (12, 8.5), (18.5, 15))
    elif name == "down":
        line((5.5, 9), (12, 15.5), (18.5, 9))
    elif name == "more":
        line((5, 6), (11, 12), (5, 18))
        line((13, 6), (19, 12), (13, 18))
    elif name == "minimize":
        line((6, 12), (18, 12))
    elif name == "maximize":
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 1.5, 1.5)
    elif name == "restore":
        p.drawRoundedRect(QRectF(5.5, 8.5, 10, 10), 1.5, 1.5)
        line((8.8, 5.5), (18.5, 5.5), (18.5, 15.2))
    elif name == "globe":
        p.drawEllipse(QRectF(4, 4, 16, 16))
        p.drawEllipse(QRectF(8.4, 4, 7.2, 16))
        line((4, 12), (20, 12))
    else:
        raise ValueError(f"Unbekanntes Symbol: {name}")


def icon(name: str, color: str, *, disabled: str | None = None, weight: float = 1.8) -> QIcon:
    """Liefert das Symbol in der gewünschten Farbe; ``disabled`` ist die Farbe für nicht anklickbare Knöpfe."""
    result = QIcon()
    for mode, shade in ((QIcon.Mode.Normal, color), (QIcon.Mode.Disabled, disabled or color)):
        pixmap = QPixmap(72, 72)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(3, 3)
        paint = QColor(shade)
        painter.setPen(QPen(paint, weight, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        _draw(painter, name, paint)
        painter.end()
        result.addPixmap(pixmap, mode)
    return result

"""Update-Center: ein Fenster für Suche, Download, Neustart und Fehler – statt vieler einzelner Meldungen."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from .animations import Motion, _Track
from .core.themes import Theme

STATES = ("idle", "checking", "current", "available", "downloading", "ready", "error")


class UpdateRing(QWidget):
    """Kreisanzeige: dreht sich beim Suchen, füllt sich beim Laden, zeichnet am Ende Haken, Pfeil oder Ausrufezeichen."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(112, 112)
        self.motion = Motion("off")
        self._accent, self._fg = QColor("#8AB4FF"), QColor("#FFFFFF")
        self.state = "idle"
        self._angle = 0.0
        self._fill = 0.0
        self._mark = 1.0
        self._timer = QTimer(self)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self._tick)
        self._fill_track = _Track(self, lambda v: self._put("_fill", v))
        self._mark_track = _Track(self, lambda v: self._put("_mark", v), "inout")

    def _put(self, name: str, value: float) -> None:
        setattr(self, name, value)
        self.update()

    def set_look(self, theme: Theme, motion: Motion) -> None:
        self._accent, self._fg, self.motion = QColor(theme.accent), QColor(theme.fg), motion
        self._sync()
        self.update()

    def set_state(self, state: str, percent: int | None = None) -> None:
        changed = state != self.state
        self.state = state
        if state == "downloading":
            self._fill_track.go(0.0 if changed else self._fill, (percent or 0) / 100, self.motion.ms(240))
        elif changed:
            self._mark_track.go(0.0, 1.0, self.motion.ms(520))
        self._sync()

    def _sync(self) -> None:
        if self.state == "checking" and self.motion.continuous and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def _tick(self) -> None:
        self._angle = (self._angle + 7) % 360
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(8, 8, -8, -8)
        track = QColor(self._accent)
        track.setAlphaF(0.2)
        painter.setPen(QPen(track, 7))
        painter.drawEllipse(box)
        color = QColor("#E5484D") if self.state == "error" else self._accent
        pen = QPen(color, 7, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        if self.state == "checking":
            painter.drawArc(box, round((90 - self._angle) * 16), -95 * 16)
        elif self.state == "downloading":
            if self._fill > 0:
                painter.drawArc(box, 90 * 16, round(-360 * self._fill * 16))
            painter.setPen(self._fg)
            font = self.font()
            font.setPixelSize(23)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{round(self._fill * 100)} %")
        elif self.state != "idle":
            painter.drawArc(box, 90 * 16, round(-360 * self._mark * 16))
            c = QRectF(self.rect()).center()
            strokes = {
                "current": [[(-17, 1), (-5, 13), (18, -12)]],
                "ready": [[(-17, 1), (-5, 13), (18, -12)]],
                "available": [[(0, -19), (0, 16)], [(-13, 4), (0, 17), (13, 4)]],
                "error": [[(0, -20), (0, 4)], [(0, 17), (0, 17.1)]],
            }[self.state]
            for stroke in strokes:
                self._draw_partial(painter, [QPointF(c.x() + x, c.y() + y) for x, y in stroke], self._mark)
        painter.end()

    @staticmethod
    def _draw_partial(painter: QPainter, points: list[QPointF], amount: float) -> None:
        lengths = [((b.x() - a.x()) ** 2 + (b.y() - a.y()) ** 2) ** 0.5 for a, b in zip(points, points[1:])]
        remaining = sum(lengths) * amount
        for (a, b), length in zip(zip(points, points[1:]), lengths):
            if remaining <= 0:
                return
            part = min(1.0, remaining / length) if length else 1.0
            painter.drawLine(a, QPointF(a.x() + (b.x() - a.x()) * part, a.y() + (b.y() - a.y()) * part))
            remaining -= length


class UpdateCenter(QDialog):
    """Zeigt nur an und meldet Klicks; die Update-Logik bleibt im Browserfenster."""

    primary = Signal()
    whats_new = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Nexlori · Update-Center")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 20)
        layout.setSpacing(10)
        self.ring = UpdateRing(self)
        layout.addWidget(self.ring, 0, Qt.AlignmentFlag.AlignHCenter)
        self.heading = QLabel(self)
        self.heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.heading.setWordWrap(True)
        self.heading.setStyleSheet("font-size:20px; font-weight:700;")
        layout.addWidget(self.heading)
        self.detail = QLabel(self)
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        self.notes = QTextBrowser(self)
        self.notes.setOpenLinks(False)
        self.notes.setMinimumHeight(150)
        self.notes.hide()
        layout.addWidget(self.notes, 1)
        self.last_check = QLabel(self)
        self.last_check.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.last_check)
        row = QHBoxLayout()
        news = QPushButton("Was ist neu?", self)
        news.setAutoDefault(False)
        news.clicked.connect(self.whats_new)
        close = QPushButton("Schließen", self)
        close.setAutoDefault(False)
        close.clicked.connect(self.close)
        self.button = QPushButton(self)
        self.button.setObjectName("primaryButton")
        self.button.setDefault(True)
        self.button.clicked.connect(self.primary)
        row.addWidget(news)
        row.addStretch(1)
        row.addWidget(close)
        row.addWidget(self.button)
        layout.addLayout(row)

    def set_look(self, theme: Theme, motion: Motion) -> None:
        self.ring.set_look(theme, motion)

    def render_state(
        self, state: str, heading: str, detail: str, *, button: str = "", percent: int | None = None,
        notes: str = "", last_check: str = "",
    ) -> None:
        self.ring.set_state(state, percent)
        self.heading.setText(heading)
        self.detail.setText(detail)
        self.button.setText(button)
        self.button.setVisible(bool(button))
        self.last_check.setText(last_check)
        show_notes = bool(notes.strip()) and state in ("available", "downloading", "ready")
        if show_notes and self.notes.property("source") != notes:
            self.notes.setProperty("source", notes)
            self.notes.setMarkdown(notes[:20000])
        self.notes.setVisible(show_notes)

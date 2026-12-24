"""Sanfte Animationen für Nexlori – alle abschaltbar (Einstellungen → Animationen).

Stufen:
- ``full``: fließender Farbverlauf in der Akzentlinie, weiche Theme-Wechsel, Fenster-Einblendung, Lade-Animation
- ``reduced``: nur kurze Übergänge, keine Dauerbewegung (schont Akku und ist ruhiger)
- ``off``: keine Animationen
"""
from __future__ import annotations

import math

from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QGraphicsOpacityEffect, QLabel, QProgressBar, QToolButton, QWidget

from .core.themes import Theme


class Motion:
    """Übersetzt die Einstellung in konkrete Dauern."""

    def __init__(self, mode: str = "full"):
        self.mode = mode if mode in ("full", "reduced", "off") else "full"

    @property
    def enabled(self) -> bool:
        return self.mode != "off"

    @property
    def continuous(self) -> bool:
        return self.mode == "full"

    def ms(self, base: int) -> int:
        if self.mode == "off":
            return 0
        return base if self.mode == "full" else max(1, base // 2)


class AccentLine(QWidget):
    """Farbleiste unter der Titelleiste: zeigt die Theme-Streifen und lässt sie langsam fließen."""

    PERIOD_MS = 14000
    TICK_MS = 40

    def __init__(self, parent: QWidget | None = None, height: int = 4):
        super().__init__(parent)
        self.setFixedHeight(height)
        self._colors: tuple[str, ...] = ("#888888",)
        self._phase = 0.0
        self._flow = False
        self._paused = False
        self._timer = QTimer(self)
        self._timer.setInterval(self.TICK_MS)
        self._timer.timeout.connect(self._tick)

    def set_theme(self, theme: Theme) -> None:
        colors = tuple(theme.stripes) or (theme.accent,)
        self._colors = colors if len(colors) > 1 else (colors[0], colors[0])
        self.update()

    def set_flow(self, enabled: bool) -> None:
        """Dauerbewegung ein-/ausschalten (nur sinnvoll, wenn mehrere Farben vorhanden sind)."""
        self._flow = bool(enabled)
        self._sync_timer()
        self.update()

    def _sync_timer(self) -> None:
        should_run = self._flow and not self._paused and self.isVisible() and len(set(self._colors)) > 1
        if should_run and not self._timer.isActive():
            self._timer.start()
        elif not should_run and self._timer.isActive():
            self._timer.stop()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._sync_timer()

    def pause(self, paused: bool) -> None:
        """Pausiert die Bewegung, solange das Fenster im Hintergrund ist (spart Akku)."""
        self._paused = bool(paused)
        self._sync_timer()

    def _tick(self) -> None:
        self._phase = (self._phase + self.TICK_MS / self.PERIOD_MS) % 1.0
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        width, height = self.width(), self.height()
        if width <= 0:
            return
        painter = QPainter(self)
        colors = self._colors
        loop = list(colors) + [colors[0]]  # nahtloser Übergang vom Ende zum Anfang
        offset = self._phase * width if self._flow else 0.0
        for start in (-offset, width - offset):
            gradient = QLinearGradient(start, 0, start + width, 0)
            for index, color in enumerate(loop):
                gradient.setColorAt(index / (len(loop) - 1), QColor(color))
            painter.fillRect(QRect(int(start), 0, width + 1, height), gradient)
        painter.end()


def crossfade(window: QWidget, region: QRect, apply_change, motion: Motion) -> None:
    """Führt ``apply_change`` aus und blendet den alten Zustand von ``region`` weich aus.

    Nur die Bedienleisten werden überblendet – der Webseiten-Bereich enthält GPU-Inhalt und wird nicht abfotografiert.
    """
    duration = motion.ms(260)
    if duration <= 0 or region.height() <= 0 or not window.isVisible():
        apply_change()
        return
    overlay = QLabel(window)
    overlay.setPixmap(window.grab(region))
    overlay.setGeometry(region)
    overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    overlay.show()
    overlay.raise_()
    apply_change()
    effect = QGraphicsOpacityEffect(overlay)
    overlay.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", overlay)
    animation.setDuration(duration)
    animation.setStartValue(1.0)
    animation.setEndValue(0.0)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.finished.connect(overlay.deleteLater)
    animation.start()
    overlay._animation = animation  # Referenz halten, bis die Animation fertig ist


def cascade_in(widgets: list[QWidget], motion: Motion) -> None:
    """Blendet Titelleiste, Tabs und Suchleiste nacheinander ein.

    Bewusst nur für die Bedienleisten: ein Deckkraft-Effekt auf dem Fenster oder auf der Webseite kann bei
    Chromium zu Flackern führen. Der Effekt wird nach der Animation wieder entfernt.
    """
    duration = motion.ms(320)
    if duration <= 0:
        return
    for index, widget in enumerate(w for w in widgets if w is not None):
        effect = QGraphicsOpacityEffect(widget)
        effect.setOpacity(0.0)
        widget.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", widget)
        animation.setDuration(duration)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(lambda w=widget: w.setGraphicsEffect(None))
        widget._cascade_animation = animation
        QTimer.singleShot(index * motion.ms(90), animation.start)


def animate_progress(bar: QProgressBar, value: int, motion: Motion) -> None:
    """Lässt den Ladebalken gleiten, statt zu springen."""
    duration = motion.ms(220)
    previous = getattr(bar, "_value_animation", None)
    if previous is not None:
        previous.stop()
    if duration <= 0 or value <= bar.value():
        bar.setValue(value)
        return
    animation = QPropertyAnimation(bar, b"value", bar)
    animation.setDuration(duration)
    animation.setStartValue(bar.value())
    animation.setEndValue(value)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.start()
    bar._value_animation = animation


def _curve(kind: str = "out") -> QEasingCurve:
    return QEasingCurve({
        "out": QEasingCurve.Type.OutCubic, "inout": QEasingCurve.Type.InOutCubic, "back": QEasingCurve.Type.OutBack,
    }[kind])


class _Track(QVariantAnimation):
    """Eine wiederverwendbare Zahl-Animation; Dauer 0 setzt sofort den Endwert."""

    def __init__(self, parent: QWidget, apply, curve: str = "out"):
        super().__init__(parent)
        self._apply = apply
        self.setEasingCurve(_curve(curve))
        self.valueChanged.connect(lambda value: self._apply(float(value)))

    def go(self, start: float, end: float, duration: int) -> None:
        self.stop()
        if duration <= 0:
            self._apply(float(end))
            return
        self.setDuration(duration)
        self.setStartValue(float(start))
        self.setEndValue(float(end))
        self.start()


class MotionButton(QToolButton):
    """Symbolknopf mit weichem Hover, Klick-Welle sowie Dreh-, Hüpf- und Puls-Effekt.

    Der Hintergrund wird hier gezeichnet; das Stylesheet lässt ihn deshalb durchsichtig.
    """

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.motion = Motion("off")
        self._surface = QColor("#333333")
        self._accent = QColor("#8AB4FF")
        self._hover = 0.0
        self._ripple = 1.0
        self._ripple_at = QPointF()
        self._angle = 0.0
        self._scale = 1.0
        self._pulse = 0.0
        self._hover_track = _Track(self, lambda v: self._put("_hover", v))
        self._ripple_track = _Track(self, lambda v: self._put("_ripple", v))
        self._spin_track = _Track(self, lambda v: self._put("_angle", v % 360.0), "inout")
        self._pop_track = _Track(self, lambda v: self._put("_scale", 1.0 + 0.38 * math.sin(math.pi * v)))
        self._pulse_track = _Track(self, lambda v: self._put("_pulse", math.sin(math.pi * v * 3) ** 2))

    def _put(self, name: str, value: float) -> None:
        setattr(self, name, value)
        self.update()

    def set_look(self, theme: Theme, motion: Motion) -> None:
        self._surface, self._accent = QColor(theme.surface), QColor(theme.accent)
        self.motion = motion
        self.update()

    def spin(self) -> None:
        self._spin_track.go(0.0, 360.0, self.motion.ms(620))

    def pop(self) -> None:
        self._pop_track.go(0.0, 1.0, self.motion.ms(360))

    def pulse(self) -> None:
        self._pulse_track.go(0.0, 1.0, self.motion.ms(2400))

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover_track.go(self._hover, 1.0 if self.isEnabled() else 0.0, self.motion.ms(150))
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover_track.go(self._hover, 0.0, self.motion.ms(220))
        super().leaveEvent(event)

    def hideEvent(self, event) -> None:  # noqa: N802
        self._hover_track.go(0.0, 0.0, 0)
        super().hideEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._ripple_at = event.position()
            self._ripple_track.go(0.0, 1.0, self.motion.ms(420))
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        strength = max(self._hover, 1.0 if self.isChecked() or self.isDown() else 0.0)
        if strength > 0:
            fill = QColor(self._surface)
            fill.setAlphaF(strength)
            painter.fillPath(shape, fill)
        if self._pulse > 0.01:
            glow = QColor(self._accent)
            glow.setAlphaF(0.34 * self._pulse)
            painter.fillPath(shape, glow)
        if self._ripple < 1.0:
            wave = QColor(self._accent)
            wave.setAlphaF(0.32 * (1.0 - self._ripple))
            painter.setClipPath(shape)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(wave)
            radius = max(self.width(), self.height()) * (0.15 + self._ripple)
            painter.drawEllipse(self._ripple_at, radius, radius)
            painter.setClipping(False)
        transformed = self._angle != 0.0 or abs(self._scale - 1.0) > 0.001
        if transformed:
            painter.translate(QRectF(self.rect()).center())
            painter.rotate(self._angle)
            painter.scale(self._scale, self._scale)
            if not self.icon().isNull():
                size = self.iconSize()
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                pixmap = self.icon().pixmap(size * 2)
                painter.drawPixmap(
                    QRectF(-size.width() / 2, -size.height() / 2, size.width(), size.height()), pixmap, QRectF(pixmap.rect())
                )
                painter.end()
                return
            painter.setFont(self.font())
            painter.setPen(self._accent)
            half = QRectF(-self.width() / 2, -self.height() / 2, self.width(), self.height())
            painter.drawText(half, Qt.AlignmentFlag.AlignCenter, self.text())
            painter.end()
            return
        painter.end()
        super().paintEvent(event)


class ShimmerBar(QProgressBar):
    """Schmaler Ladebalken mit wanderndem Lichtstreifen; der Timer läuft nur, solange der Balken sichtbar ist."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._accent = QColor("#8AB4FF")
        self._track = QColor("#333333")
        self._shine = 0.0
        self._continuous = False
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)

    def set_look(self, theme: Theme, motion: Motion, track: str | None = None) -> None:
        self._accent, self._track = QColor(theme.accent), QColor(track or theme.surface)
        self._continuous = motion.continuous
        self._sync()
        self.update()

    def _sync(self) -> None:
        if self._continuous and self.isVisible():
            self._timer.start()
        else:
            self._timer.stop()

    def _tick(self) -> None:
        self._shine = (self._shine + 0.02) % 1.0
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), self._track)
        span = max(1, self.maximum() - self.minimum())
        width = self.width() * (self.value() - self.minimum()) / span
        if width > 0:
            filled = QRectF(0, 0, width, self.height())
            painter.fillRect(filled, self._accent)
            if self._continuous:
                center = -80 + self._shine * (width + 160)
                light = QLinearGradient(center - 80, 0, center + 80, 0)
                clear, bright = QColor(255, 255, 255, 0), QColor(255, 255, 255, 170)
                light.setColorAt(0.0, clear)
                light.setColorAt(0.5, bright)
                light.setColorAt(1.0, clear)
                painter.fillRect(filled, light)
        painter.end()


def ring_pixmap(size: int, color: str, *, start: float, span: float, track: float = 0.22) -> QPixmap:
    """Kreisring als Symbol. ``start``/``span`` in Grad im Uhrzeigersinn ab oben."""
    scale = 2
    pixmap = QPixmap(size * scale, size * scale)
    pixmap.setDevicePixelRatio(scale)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    width = max(1.8, size * 0.13)
    box = QRectF(width / 2 + 0.5, width / 2 + 0.5, size - width - 1, size - width - 1)
    base = QColor(color)
    base.setAlphaF(track)
    painter.setPen(QPen(base, width))
    painter.drawEllipse(box)
    painter.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.drawArc(box, round((90 - start) * 16), round(-span * 16))
    painter.end()
    return pixmap


def slide_visible(widget: QWidget, visible: bool, motion: Motion) -> None:
    """Klappt eine Leiste weich auf oder zu, statt sie ein- und auszuschalten."""
    previous = getattr(widget, "_slide_animation", None)
    if previous is not None:
        previous.stop()
        widget._slide_animation = None
    unlimited = 16777215
    duration = motion.ms(180)
    if duration <= 0 or not widget.parentWidget() or not widget.parentWidget().isVisible():
        widget.setMaximumHeight(unlimited)
        widget.setVisible(visible)
        return
    current = widget.height() if widget.isVisible() else 0
    if visible:
        widget.setMaximumHeight(current)
        widget.show()
    elif not widget.isVisible():
        return
    animation = QPropertyAnimation(widget, b"maximumHeight", widget)
    animation.setDuration(duration)
    animation.setStartValue(current)
    animation.setEndValue(widget.sizeHint().height() if visible else 0)
    animation.setEasingCurve(_curve())

    def done() -> None:
        widget.setVisible(visible)
        widget.setMaximumHeight(unlimited)

    animation.finished.connect(done)
    widget._slide_animation = animation
    animation.start()


def fade_in_window(window: QWidget, motion: Motion) -> None:
    """Blendet Menüs und Dialoge kurz ein. Endet immer bei voller Deckkraft, auch bei schnellem Schließen."""
    previous = getattr(window, "_fade_animation", None)
    if previous is not None:
        previous.stop()
    duration = motion.ms(130)
    if duration <= 0:
        window.setWindowOpacity(1.0)
        return
    window.setWindowOpacity(0.0)
    animation = QPropertyAnimation(window, b"windowOpacity", window)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(_curve())
    window._fade_animation = animation
    animation.start()

"""Kleine Hinweiskarten, die unten rechts ins Fenster gleiten (Downloads, Updates).

Es wird nur die Position animiert: Deckkraft-Effekte über der Chromium-Ansicht können flackern.
"""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QObject, QPoint, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QToolButton, QVBoxLayout, QWidget

from .animations import Motion, ShimmerBar
from .core.themes import Theme

MARGIN = 18
GAP = 10
WIDTH = 340
MAX_TOASTS = 4


class Toast(QFrame):
    def __init__(self, host: "ToastHost", parent: QWidget):
        super().__init__(parent)
        self._host = host
        self.closing = False
        self.setObjectName("toast")
        self.setFixedWidth(WIDTH)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 10, 14)
        layout.setSpacing(5)
        head = QHBoxLayout()
        self.title = QLabel(self)
        self.title.setObjectName("toastTitle")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        head.addWidget(self.title, 1)
        close = QToolButton(self)
        close.setObjectName("toastClose")
        close.setText("×")
        close.setToolTip("Hinweis schließen")
        close.clicked.connect(self.dismiss)
        head.addWidget(close, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(head)
        self.detail = QLabel(self)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)  # Dateinamen stammen aus dem Web
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)
        self.bar = ShimmerBar(self)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(4)
        self.bar.setRange(0, 100)
        self.bar.hide()
        layout.addWidget(self.bar)
        self.action = QPushButton(self)
        self.action.hide()
        self.action.clicked.connect(self._run_action)
        layout.addWidget(self.action, 0, Qt.AlignmentFlag.AlignLeft)
        self._callback: Callable[[], None] | None = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)

    def set_content(
        self, title: str, detail: str = "", *, progress: int | None = None,
        action: tuple[str, Callable[[], None]] | None = None, timeout_ms: int = 6000,
    ) -> None:
        """``timeout_ms=0`` lässt den Hinweis stehen, bis er geschlossen oder geändert wird."""
        self.title.setText(title)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.bar.setVisible(progress is not None)
        if progress is not None:
            self.bar.setValue(max(0, min(100, progress)))
        self._callback = action[1] if action else None
        self.action.setVisible(action is not None)
        if action:
            self.action.setText(action[0])
        self._timer.stop()
        if timeout_ms > 0:
            self._timer.start(timeout_ms)
        self._host.layout_toasts()

    def _run_action(self) -> None:
        callback = self._callback
        self.dismiss()
        if callback is not None:
            callback()

    def dismiss(self) -> None:
        self._host.remove(self)


class ToastHost(QObject):
    """Stapelt die Hinweise über der Webseite und schiebt sie bei Größenänderungen mit."""

    def __init__(self, window: QWidget, anchor: QWidget):
        super().__init__(window)
        self._window = window
        self._anchor = anchor
        self._theme: Theme | None = None
        self.motion = Motion("off")
        self.toasts: list[Toast] = []

    def set_look(self, theme: Theme, motion: Motion) -> None:
        self._theme, self.motion = theme, motion
        for toast in self.toasts:
            toast.bar.set_look(theme, motion, theme.bg)

    def show(self, title: str, detail: str = "", **options) -> Toast:
        while len(self.toasts) >= MAX_TOASTS:
            self.remove(self.toasts[0], animated=False)
        toast = Toast(self, self._window)
        if self._theme is not None:
            toast.bar.set_look(self._theme, self.motion, self._theme.bg)
        self.toasts.append(toast)
        toast.set_content(title, detail, **options)
        toast.adjustSize()
        spot = self._spots()[toast]
        toast.move(self._window.width() + MARGIN, spot.y())
        toast.show()
        toast.raise_()
        self.layout_toasts()
        return toast

    def _spots(self) -> dict[Toast, QPoint]:
        origin = self._anchor.mapTo(self._window, QPoint(0, 0))
        right = origin.x() + self._anchor.width() - MARGIN
        bottom = origin.y() + self._anchor.height() - MARGIN
        spots: dict[Toast, QPoint] = {}
        for toast in reversed(self.toasts):  # der neueste Hinweis liegt unten
            bottom -= toast.height()
            spots[toast] = QPoint(right - toast.width(), bottom)
            bottom -= GAP
        return spots

    def layout_toasts(self, *, animated: bool = True) -> None:
        for toast in self.toasts:
            toast.layout().activate()
            toast.adjustSize()
        for toast, spot in self._spots().items():
            self._move(toast, spot, animated=animated)

    def _move(self, toast: Toast, spot: QPoint, *, animated: bool, then=None) -> None:
        previous = getattr(toast, "_move_animation", None)
        if previous is not None:
            if then is None and animated and previous.endValue() == spot:
                return  # schon auf dem Weg dorthin (häufige Fortschritts-Meldungen)
            previous.stop()
            toast._move_animation = None
        duration = self.motion.ms(280) if animated else 0
        if duration <= 0 or toast.pos() == spot:
            toast.move(spot)
            if then is not None:
                then()
            return
        animation = QPropertyAnimation(toast, b"pos", toast)
        animation.setDuration(duration)
        animation.setStartValue(toast.pos())
        animation.setEndValue(spot)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)

        def finished() -> None:
            toast._move_animation = None
            if then is not None:
                then()

        animation.finished.connect(finished)
        toast._move_animation = animation
        animation.start()

    def remove(self, toast: Toast, *, animated: bool = True) -> None:
        if toast.closing:
            return
        toast.closing = True
        if toast in self.toasts:
            self.toasts.remove(toast)

        def gone() -> None:
            toast.hide()
            toast.deleteLater()

        self._move(toast, QPoint(self._window.width() + MARGIN, toast.y()), animated=animated, then=gone)
        self.layout_toasts()

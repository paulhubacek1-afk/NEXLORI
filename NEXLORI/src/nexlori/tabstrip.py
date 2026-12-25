"""Tab-Leiste und Seitenstapel als getrennte Widgets.

Die Tab-Leiste (``bar``) sitzt unter der Titelleiste, der Seitenstapel (``stack``) unter der Adress-/Suchleiste.
Mit einem normalen ``QTabWidget`` wäre das nicht möglich, weil dort Leiste und Seiten untrennbar zusammenhängen –
genau deshalb lag die Suchleiste früher unter der Webseite.

``TabStrip`` bietet dieselben Methoden wie ``QTabWidget`` (``addTab``, ``widget``, ``indexOf`` …), damit der
restliche Browsercode unverändert bleiben kann. Leiste und Stapel haben immer dieselbe Reihenfolge.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter
from PySide6.QtWidgets import QStackedWidget, QTabBar, QWidget

from .animations import Motion, _Track, ring_pixmap
from .core.themes import Theme

SPINNER_FRAMES = 24
TAB_MAX, TAB_MIN, TAB_HEIGHT = 220, 72, 34


class FluidTabBar(QTabBar):
    """Tab-Leiste mit gleitender Akzentlinie, kurzem Aufleuchten neuer Tabs und Schließen per Mittelklick."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.motion = Motion("off")
        self._accent = QColor("#8AB4FF")
        self._divider = QColor("#555555")
        self.available_width = None  # Funktion der Titelleiste: so viel Platz haben alle Tabs zusammen
        self._from = QRectF()
        self._slide = 1.0
        self._glow = 0.0
        self._glow_index = -1
        self._slide_track = _Track(self, lambda v: self._put("_slide", v))
        self._glow_track = _Track(self, lambda v: self._put("_glow", v))
        self.currentChanged.connect(self._glide)

    def _put(self, name: str, value: float) -> None:
        setattr(self, name, value)
        self.update()

    def set_look(self, theme: Theme, motion: Motion) -> None:
        self._accent = QColor(theme.accent)
        self._divider = QColor(theme.fg)
        self._divider.setAlphaF(0.22)
        self.motion = motion
        self.update()

    def _tab_width(self) -> int:
        """Gleich breite Tabs wie in anderen Browsern: normal 220 px, bei vielen Tabs schmaler."""
        room = self.available_width() if self.available_width is not None else self.width()
        return max(TAB_MIN, min(TAB_MAX, int(room / max(1, self.count()))))

    def tabSizeHint(self, _index: int) -> QSize:  # noqa: N802
        return QSize(self._tab_width(), TAB_HEIGHT)

    def minimumTabSizeHint(self, _index: int) -> QSize:  # noqa: N802
        return QSize(TAB_MIN, TAB_HEIGHT)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(self._tab_width() * max(1, self.count()), TAB_HEIGHT)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(TAB_MIN, TAB_HEIGHT)

    def indicator_rect(self) -> QRectF:
        """Aktuelle Lage der Akzentlinie. Das Ziel wird jedes Mal neu gelesen und folgt so Titeländerungen."""
        if self.currentIndex() < 0:
            return QRectF()
        target = QRectF(self.tabRect(self.currentIndex()))
        if self._slide >= 1.0 or self._from.isNull():
            return target
        t = self._slide
        left = self._from.left() + (target.left() - self._from.left()) * t
        width = self._from.width() + (target.width() - self._from.width()) * t
        return QRectF(left, target.top(), width, target.height())

    def _glide(self, _index: int) -> None:
        self._from = QRectF(getattr(self, "_painted", QRectF()))
        self._slide_track.go(0.0, 1.0, self.motion.ms(240))

    def tabInserted(self, index: int) -> None:  # noqa: N802
        super().tabInserted(index)
        self.updateGeometry()
        self._glow_index = index
        self._glow_track.go(1.0, 0.0, self.motion.ms(650))

    def tabRemoved(self, index: int) -> None:  # noqa: N802
        super().tabRemoved(index)
        self.updateGeometry()
        self._glow_index = -1

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        if self._glow > 0 and 0 <= self._glow_index < self.count():
            color = QColor(self._accent)
            color.setAlphaF(0.30 * self._glow)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(self.tabRect(self._glow_index)).adjusted(0, 0, -2, 0), 9, 9)
        rect = self.indicator_rect()
        self._painted = rect
        if not rect.isNull():
            painter.setBrush(self._accent)  # oben, damit der aktive Tab unten nahtlos in die Leiste übergeht
            painter.drawRoundedRect(QRectF(rect.left() + 10, rect.top(), max(4.0, rect.width() - 22), 2.5), 1.2, 1.2)
        current = self.currentIndex()
        painter.setBrush(self._divider)
        for index in range(self.count()):
            if index in (current, current - 1):
                continue
            tab = QRectF(self.tabRect(index))
            painter.drawRect(QRectF(tab.right() - 1, tab.top() + 9, 1, tab.height() - 17))
        painter.end()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.MiddleButton:
            index = self.tabAt(event.position().toPoint())
            if index >= 0:
                self.tabCloseRequested.emit(index)
                event.accept()
                return
        super().mouseReleaseEvent(event)


class TabStrip(QObject):
    currentChanged = Signal(int)
    tabCloseRequested = Signal(int)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.bar = FluidTabBar()
        self.bar.setObjectName("tabBar")
        self.bar.setDocumentMode(True)
        self.bar.setMovable(True)
        self.bar.setTabsClosable(True)
        self.bar.setExpanding(False)
        self.bar.setDrawBase(False)
        self.bar.setUsesScrollButtons(True)
        self.bar.setElideMode(Qt.TextElideMode.ElideRight)
        self.bar.setIconSize(QSize(16, 16))
        self.stack = QStackedWidget()
        self.stack.setObjectName("pageStack")
        self.bar.currentChanged.connect(self._bar_current_changed)
        self.bar.tabCloseRequested.connect(self.tabCloseRequested)
        self.bar.tabMoved.connect(self._bar_tab_moved)
        self._icons: dict[QWidget, QIcon] = {}
        self._loading: set[QWidget] = set()
        self._frames: list[QIcon] = []
        self._frame = 0
        self._spinner = QTimer(self)
        self._spinner.setInterval(40)
        self._spinner.timeout.connect(self._spin)
        self._accent = "#8AB4FF"

    # ------------------------------------------------------------------ Symbole und Lade-Animation
    def set_look(self, theme: Theme, motion: Motion) -> None:
        self.bar.set_look(theme, motion)
        if theme.accent != self._accent or not self._frames:
            self._accent = theme.accent
            self._frames = [
                QIcon(ring_pixmap(16, theme.accent, start=360 * i / SPINNER_FRAMES, span=100))
                for i in range(SPINNER_FRAMES)
            ]
        self._sync_spinner()

    def set_page_icon(self, widget: QWidget, icon: QIcon) -> None:
        """Merkt sich das Seitensymbol; während des Ladens bleibt der Ladering sichtbar."""
        self._icons[widget] = icon
        if widget not in self._loading:
            self._show_icon(widget, icon)

    def set_loading(self, widget: QWidget, loading: bool) -> None:
        if loading and self.stack.indexOf(widget) >= 0:
            self._loading.add(widget)
            if self._frames:
                self._show_icon(widget, self._frames[self._frame])
        elif widget in self._loading:
            self._loading.discard(widget)
            self._show_icon(widget, self._icons.get(widget, QIcon()))
        self._sync_spinner()

    def _show_icon(self, widget: QWidget, icon: QIcon) -> None:
        index = self.stack.indexOf(widget)
        if index >= 0:
            self.bar.setTabIcon(index, icon)

    def _sync_spinner(self) -> None:
        """Ohne ladende Tabs (oder ohne Dauerbewegung) läuft kein Timer."""
        if self._loading and self.bar.motion.continuous:
            if not self._spinner.isActive():
                self._spinner.start()
        else:
            self._spinner.stop()

    def _spin(self) -> None:
        if not self.bar.isVisible():
            return
        self._frame = (self._frame + 1) % SPINNER_FRAMES
        for widget in self._loading:
            self._show_icon(widget, self._frames[self._frame])

    # ------------------------------------------------------------------ Synchronisation
    def _bar_current_changed(self, index: int) -> None:
        if 0 <= index < self.stack.count():
            self.stack.setCurrentIndex(index)
            self.currentChanged.emit(index)

    def _bar_tab_moved(self, source: int, target: int) -> None:
        widget = self.stack.widget(source)
        if widget is None:
            return
        self.stack.removeWidget(widget)
        self.stack.insertWidget(target, widget)
        self.stack.setCurrentIndex(self.bar.currentIndex())

    # ------------------------------------------------------------------ QTabWidget-kompatible API
    def addTab(self, widget: QWidget, title: str) -> int:  # noqa: N802
        index = self.bar.count()
        self.stack.insertWidget(index, widget)  # zuerst der Stapel, damit currentChanged einen Index findet
        return self.bar.addTab(title)

    def removeTab(self, index: int) -> None:  # noqa: N802
        widget = self.stack.widget(index)
        if widget is not None:
            self.stack.removeWidget(widget)
            self._icons.pop(widget, None)
            self._loading.discard(widget)
            self._sync_spinner()
        self.bar.removeTab(index)

    def widget(self, index: int) -> QWidget | None:
        return self.stack.widget(index)

    def indexOf(self, widget: QWidget) -> int:  # noqa: N802
        return self.stack.indexOf(widget)

    def count(self) -> int:
        return self.bar.count()

    def currentIndex(self) -> int:  # noqa: N802
        return self.bar.currentIndex()

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        self.bar.setCurrentIndex(index)

    def currentWidget(self) -> QWidget | None:  # noqa: N802
        return self.stack.widget(self.bar.currentIndex()) if self.bar.currentIndex() >= 0 else None

    def setTabText(self, index: int, text: str) -> None:  # noqa: N802
        self.bar.setTabText(index, text)

    def tabText(self, index: int) -> str:  # noqa: N802
        return self.bar.tabText(index)

    def setTabToolTip(self, index: int, text: str) -> None:  # noqa: N802
        self.bar.setTabToolTip(index, text)

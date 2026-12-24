"""Klassische Browser-Bausteine: Statusblase unten links und Lesezeichenleiste."""
from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMenu, QSizePolicy, QToolButton, QWidget

MAX_LABEL = 22


class StatusBubble(QLabel):
    """Zeigt Linkziele und kurze Meldungen nur bei Bedarf über der Seite, statt dauernd eine Leiste zu belegen.

    Bietet ``showMessage`` wie ``QStatusBar``, damit der übrige Browsercode unverändert bleibt.
    """

    def __init__(self, parent: QWidget, anchor: QWidget):
        super().__init__(parent)
        self._anchor = anchor
        self._message = ""
        self.setObjectName("statusBubble")
        self.setTextFormat(Qt.TextFormat.PlainText)  # Linkziele stammen von Webseiten
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.clearMessage)
        self.hide()

    def currentMessage(self) -> str:  # noqa: N802
        return self._message

    def showMessage(self, text: str, timeout: int = 0) -> None:  # noqa: N802
        self._timer.stop()
        self._message = text
        if not text:
            self.hide()
            return
        self.place()
        self.show()
        self.raise_()
        if timeout > 0:
            self._timer.start(timeout)

    def clearMessage(self) -> None:  # noqa: N802
        self.showMessage("")

    def place(self) -> None:
        if not self._message:
            return
        limit = max(120, int(self._anchor.width() * 0.62))
        self.setText(self.fontMetrics().elidedText(self._message, Qt.TextElideMode.ElideMiddle, limit - 24))
        self.adjustSize()
        corner = self._anchor.mapTo(self.parentWidget(), QPoint(0, self._anchor.height()))
        self.move(corner.x(), corner.y() - self.height())


class BookmarkButton(QToolButton):
    middleClicked = Signal()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.MiddleButton and self.rect().contains(event.position().toPoint()):
            self.middleClicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class BookmarksBar(QWidget):
    """Lesezeichen unter der Adressleiste; was nicht hineinpasst, steht im »-Menü rechts."""

    def __init__(
        self, parent: QWidget, open_url: Callable[[str], None], open_in_tab: Callable[[str], None],
        remove: Callable[[str], None],
    ):
        super().__init__(parent)
        self.setObjectName("bookmarksBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(34)
        self._open, self._open_tab, self._remove = open_url, open_in_tab, remove
        self._items: list[dict[str, str]] = []
        self.buttons: list[BookmarkButton] = []
        self._icon = QIcon()
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(8, 0, 8, 4)
        self._row.setSpacing(2)
        self._row.addStretch(1)
        self.more = QToolButton(self)
        self.more.setObjectName("bookmarkButton")
        self.more.setToolTip("Weitere Lesezeichen")
        self.more.clicked.connect(self._show_more)
        self._row.addWidget(self.more)

    def set_icons(self, page: QIcon, more: QIcon) -> None:
        self._icon = page
        self.more.setIcon(more)
        for button in self.buttons:
            button.setIcon(page)

    def set_bookmarks(self, items: list[dict[str, str]]) -> None:
        self._items = [dict(item) for item in items]
        for button in self.buttons:
            self._row.removeWidget(button)
            button.hide()
            button.deleteLater()
        self.buttons = []
        for index, item in enumerate(self._items[:60]):
            url = str(item.get("url", ""))
            title = str(item.get("title") or url)
            button = BookmarkButton(self)
            button.setObjectName("bookmarkButton")
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setIcon(self._icon)
            button.setIconSize(QSize(15, 15))
            short = title[:MAX_LABEL] + ("…" if len(title) > MAX_LABEL else "")
            button.setText(short.replace("&", "&&"))
            button.setToolTip(url)
            button.clicked.connect(lambda _checked=False, u=url: self._open(u))
            button.middleClicked.connect(lambda u=url: self._open_tab(u))
            button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            button.customContextMenuRequested.connect(
                lambda pos, b=button, u=url: self._context_menu(u, b.mapToGlobal(pos))
            )
            self._row.insertWidget(index, button)
            self.buttons.append(button)
        QTimer.singleShot(0, self._fit)

    def _context_menu(self, url: str, where: QPoint) -> None:
        menu = QMenu(self)
        menu.addAction("Öffnen", lambda: self._open(url))
        menu.addAction("In neuem Tab öffnen", lambda: self._open_tab(url))
        menu.addSeparator()
        menu.addAction("Lesezeichen entfernen", lambda: self._remove(url))
        menu.exec(where)
        menu.deleteLater()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._fit()

    def _fit(self) -> None:
        available = self.width() - 16
        widths = [button.sizeHint().width() + 2 for button in self.buttons]
        everything = sum(widths) <= available and len(self._items) == len(self.buttons)
        room = available if everything else available - 36
        used = 0
        for button, width in zip(self.buttons, widths):
            used += width
            button.setVisible(used <= room)
        self.more.setVisible(not everything)

    def hidden_items(self) -> list[dict[str, str]]:
        shown = sum(1 for button in self.buttons if not button.isHidden())
        return self._items[shown:]

    def _show_more(self) -> None:
        menu = QMenu(self)
        for item in self.hidden_items():
            url = str(item.get("url", ""))
            menu.addAction(self._icon, str(item.get("title") or url)[:60].replace("&", "&&"), lambda u=url: self._open(u))
        menu.exec(self.more.mapToGlobal(QPoint(0, self.more.height())))
        menu.deleteLater()

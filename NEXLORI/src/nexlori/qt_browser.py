"""Nexlori's Chromium-based browser UI.

The legacy renderer is kept for educational rendering tests; real pages are rendered by Qt WebEngine.
"""
from __future__ import annotations

import io
import json
import os
import platform
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from PySide6 import __version__ as PYSIDE_VERSION
from PySide6.QtCore import (
    QFile, QIODevice, QObject, QEventLoop, QEasingCurve, QEvent, QPoint, QPointF, QPropertyAnimation, QRect,
    QSize, QStringListModel, QThread, QTimer, QUrl, QUrlQuery, Qt, Signal, Slot, qVersion,
)
from PySide6.QtGui import (
    QAction, QActionGroup, QColor, QDesktopServices, QIcon, QKeySequence, QPainter, QPainterPath, QPalette, QPen,
    QPixmap, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QCompleter,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QGraphicsOpacityEffect,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QSystemTrayIcon,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtWebEngineCore import (
    QWebEngineDownloadRequest,
    QWebEnginePage,
    QWebEnginePermission,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebChannel import QWebChannel

from . import __version__
from .browser import compatible_webengine_user_agent, normalize_input
from .core.settings import Settings, canonical_search_url, default_settings_path
from .animations import (
    AccentLine, Motion, MotionButton, ShimmerBar, animate_progress, cascade_in, crossfade, ring_pixmap, slide_visible,
)
from .core.adblock import (
    FILTER_LISTS, AdBlocker, FilterListError, FilterListStore, build_cosmetic_script, download_filter_list, host_of,
)
from .core.builtin_addons import ADDONS, build_addons_script, is_enabled, reader_script
from .core.privacy import strip_tracking_params, tabs_to_sleep, upgrade_to_https
from .core.arcade import MESSAGE_PREFIX, SCORES_FILE, load_scores, record_score
from .core.single_instance import InstanceServer, notify_running_instance, server_name
from .core.session import SESSION_FILE, is_restorable, save_session, take_session
from .core.theme_shop import ShopError, ThemeStore, default_theme_dir
from .core.themes import (
    BUILTIN_THEMES, Theme, all_themes, combine_themes, get_theme, installed_theme_names, is_known_theme,
    is_light_theme, relative_luminance,
)
from .links import DISCORD_URL, FEEDBACK_EMAIL, REPOSITORY_URL
from .tabstrip import TabStrip
from .chrome_ui import BookmarksBar, StatusBubble
from .icons import icon as _ui_icon
from .toasts import ToastHost
from .titlebar import DialogThemer, ResizeFrame, TitleBar, apply_native_titlebar_colors
from .web_safety import addons_page_html, error_page_html, home_network_page_html, is_nsfw_url, normalize_home_target
from .extension_utils import (
    extension_key_from_info,
    extension_key_from_name,
    extension_name_from_info,
    is_builtin_extension,
  )
from .page_theme import build_page_theme_script
from .start_page import build_start_page as _start_page
from .game_page import game_page_html
from .update_ui import UpdateCenter
from .whats_new import whats_new_page_html
from .updater import (
    PERIODIC_CHECK_SECONDS, RELEASES_PAGE, RETRY_CHECK_SECONDS, can_self_update, describe_last_check,
    IDLE_INSTALL_SECONDS, installer_download_url, pending_update, read_update_state, start_windows_self_update, was_updated,
    write_update_state,
)

APP_NAME = "Nexlori"
APP_VERSION = __version__


SEARCH_PROVIDERS = {
    "DuckDuckGo": "https://duckduckgo.com/?q={}",
    "Google": "https://www.google.com/search?q={}",
    "Bing": "https://www.bing.com/search?q={}",
    "Ecosia": "https://www.ecosia.org/search?q={}",
}


def _qt_app_icon(theme: Theme | None = None) -> QIcon:
    """Create the application icon from the active theme palette."""
    from .icon import make_icon

    image = make_icon(256, theme=theme)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    pixmap = QPixmap()
    pixmap.loadFromData(buffer.getvalue(), "PNG")
    return QIcon(pixmap)


def _mix_hex(first: str, second: str, ratio: float) -> str:
    """Mischt zwei #RRGGBB-Farben (ratio=0 -> first, ratio=1 -> second)."""
    a, b = QColor(first), QColor(second)
    return "#{:02X}{:02X}{:02X}".format(
        round(a.red() + (b.red() - a.red()) * ratio),
        round(a.green() + (b.green() - a.green()) * ratio),
        round(a.blue() + (b.blue() - a.blue()) * ratio),
    )


def _theme_gradient(theme: Theme) -> str:
    colors = theme.stripes or (theme.accent,)
    if len(colors) < 2:
        colors = (colors[0], colors[0])  # Qt braucht mindestens zwei Stopps für einen Verlauf
    stops = []
    for index, color in enumerate(colors):
        position = index / max(1, len(colors) - 1)
        stops.append(f"stop:{position:.3f} {color}")
    return "qlineargradient(x1:0, y1:0, x2:1, y2:0, " + ", ".join(stops) + ")"


def _line_icon(kind: str, color: str) -> QIcon:
    """Kleine, selbst gezeichnete Symbole in Theme-Farbe (Schloss, Warnung, Nexlori-Punkt, Löschen)."""
    size = 32
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint = QColor(color)
    if kind in ("secure", "insecure"):
        painter.setPen(QPen(paint, 3))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRect(9 if kind == "secure" else 14, 3, 14, 18), 0, 180 * 16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(paint)
        painter.drawRoundedRect(QRect(6, 13, 20, 15), 3, 3)
    elif kind == "internal":
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(paint)
        painter.drawEllipse(QRect(9, 9, 14, 14))
    elif kind == "clear":
        painter.setPen(QPen(paint, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(10, 10, 22, 22)
        painter.drawLine(22, 10, 10, 22)
    elif kind in ("shield", "shield-off"):
        path = QPainterPath()
        path.moveTo(16, 3)
        path.lineTo(27, 7)
        path.cubicTo(27, 18, 23, 25, 16, 29)
        path.cubicTo(9, 25, 5, 18, 5, 7)
        path.closeSubpath()
        if kind == "shield":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(paint)
            painter.drawPath(path)
            painter.setPen(QPen(QColor("#FFFFFF" if paint.lightnessF() < 0.6 else "#111111"), 2.6,
                                Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPolyline([QPointF(11, 16), QPointF(15, 20), QPointF(21, 12)])
        else:
            painter.setPen(QPen(paint, 2.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)
            painter.drawLine(8, 26, 25, 6)
    elif kind == "update":
        painter.setPen(QPen(paint, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawLine(16, 26, 16, 7)
        painter.drawPolyline([QPointF(8, 14), QPointF(16, 6), QPointF(24, 14)])
    painter.end()
    return QIcon(pixmap)


def _security_kind(url_text: str) -> str | None:
    lowered = url_text.lower()
    if lowered.startswith("https://"):
        return "secure"
    if lowered.startswith("http://"):
        return "insecure"
    if lowered.startswith(("about:", "file:", "nexlori:")):
        return "internal"
    return None


class AddressBar(QLineEdit):
    """Such-/Adressleiste mit Sicherheitssymbol, Löschknopf in Theme-Farbe und Chrome-ähnlichem Markieren."""

    escapePressed = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self._icon_color = "#888888"
        self._security_kind: str | None = None
        self._security_action = self.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self._security_action.setVisible(False)
        self._clear_action = self.addAction(QIcon(), QLineEdit.ActionPosition.TrailingPosition)
        self._clear_action.setToolTip("Eingabe löschen")
        self._clear_action.setVisible(False)
        self._clear_action.triggered.connect(lambda _checked=False: (self.clear(), self.setFocus()))
        self.textChanged.connect(lambda text: self._clear_action.setVisible(bool(text)))

    def set_icon_color(self, color: str) -> None:
        self._icon_color = color
        self._clear_action.setIcon(_line_icon("clear", color))
        self.set_security(self._security_kind)

    def set_security(self, kind: str | None) -> None:
        self._security_kind = kind
        if kind is None:
            self._security_action.setVisible(False)
            return
        color = "#E8A33D" if kind == "insecure" else self._icon_color
        self._security_action.setIcon(_line_icon(kind, color))
        self._security_action.setToolTip({
            "secure": "Verbindung ist verschlüsselt (HTTPS)",
            "insecure": "Nicht verschlüsselt (HTTP) – gib hier keine Passwörter ein",
            "internal": "Interne Seite oder lokale Datei",
        }[kind])
        self._security_action.setVisible(True)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        was_focused = self.hasFocus()
        super().mousePressEvent(event)
        if not was_focused and event.button() == Qt.MouseButton.LeftButton:
            self.selectAll()  # erster Klick markiert alles, danach wird normal der Cursor gesetzt

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        if event.reason() != Qt.FocusReason.MouseFocusReason:
            QTimer.singleShot(0, self.selectAll)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.escapePressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class UpdateWorker(QThread):
    """Runs update network requests away from the browser UI thread."""

    progress = Signal(int)  # Prozent

    def __init__(self, task: str, *, release: dict | None = None, update_dir: Path | None = None, parent=None):
        super().__init__(parent)
        self.task = task
        self.release = release
        self.update_dir = update_dir
        self.result_data: dict = {"task": task}

    def run(self) -> None:
        try:
            from .updater import check_for_update, download_verified_update
            if self.task == "check":
                self.result_data["release"] = check_for_update(APP_VERSION)
            elif self.task == "download":
                if not self.release or self.update_dir is None:
                    raise RuntimeError("Update-Informationen fehlen.")
                self._percent = -1
                self.result_data["path"] = str(download_verified_update(
                    self.release, self.update_dir, progress=self._report, should_stop=self.isInterruptionRequested,
                ))
                self.result_data["release"] = self.release
            else:
                raise RuntimeError("Unbekannte Update-Aktion.")
        except Exception as exc:  # noqa: BLE001
            self.result_data["error"] = str(exc)

    def _report(self, done: int, total: int) -> None:
        percent = min(100, done * 100 // total) if total else 0
        if percent != self._percent:  # höchstens 100 Meldungen statt einer pro Datenblock
            self._percent = percent
            self.progress.emit(percent)


class ShieldInterceptor(QWebEngineUrlRequestInterceptor):
    """Nexlori Shield: blocks ad and tracker subresources before Chromium requests them."""

    def __init__(self, blocker: AdBlocker, parent=None):
        super().__init__(parent)
        self.blocker = blocker
        self._main_frame = QWebEngineUrlRequestInfo.ResourceType.ResourceTypeMainFrame

    def interceptRequest(self, info) -> None:  # noqa: N802
        try:
            if info.resourceType() == self._main_frame:
                return
            if self.blocker.should_block(info.requestUrl().toString(), info.firstPartyUrl().toString()):
                info.block(True)
        except Exception:  # noqa: BLE001 - a filter error must never break page loading
            return


_DETACHED_WORKERS: list[QThread] = []


class FilterListWorker(QThread):
    """Downloads Shield filter lists away from the UI thread and returns the merged domain set."""

    def __init__(self, refresh_ids: list[str], active_ids: list[str], store: FilterListStore, parent=None):
        super().__init__(parent)
        self.refresh_ids = list(refresh_ids)
        self.active_ids = list(active_ids)
        self.store = store
        self.result_data: dict = {"updated": [], "errors": [], "domains": set()}

    def run(self) -> None:
        for list_id in self.refresh_ids:
            if self.isInterruptionRequested():
                return
            try:
                self.store.store(list_id, download_filter_list(list_id, should_stop=self.isInterruptionRequested))
                self.result_data["updated"].append(list_id)
            except (FilterListError, OSError) as exc:
                self.result_data["errors"].append(str(exc))
        self.result_data["domains"] = self.store.domains(self.active_ids)


class CredentialCaptureBridge(QObject):
    """Small page-scoped bridge used only after a secure login form is submitted."""

    def __init__(self, owner: "NexloriWindow", view: QWebEngineView):
        super().__init__(view)
        self.owner = owner
        self.view = view

    @Slot(str, str)
    def offerCredentials(self, username: str, password: str) -> None:  # noqa: N802
        self.owner._offer_save_credentials(self.view, str(username), str(password))


class BrowserPage(QWebEnginePage):
    def __init__(self, profile: QWebEngineProfile, owner: "NexloriWindow", parent: QWidget):
        super().__init__(profile, parent)
        self.owner = owner
        self._https_origin: str | None = None  # ursprüngliche http-Adresse, solange der https-Versuch läuft
        self.permissionRequested.connect(owner._handle_site_permission)

    def javaScriptConsoleMessage(self, level, message, line, source) -> None:  # noqa: N802
        if message.startswith(MESSAGE_PREFIX):
            self.owner.save_arcade_score(self, message)
            return
        super().javaScriptConsoleMessage(level, message, line, source)

    def createWindow(self, _window_type):  # noqa: N802
        # Website popups can be blocked or opened in a Nexlori tab from Settings.
        if not self.owner.settings.allow_web_popups:
            self.owner.statusBar().showMessage("Ein Website-Popup wurde durch Nexlori blockiert.", 3500)
            return None
        view = self.owner.new_tab(start_page=False, activate=True)
        return view.page()

    def acceptNavigationRequest(self, url: QUrl, navigation_type, is_main_frame: bool) -> bool:  # noqa: N802
        if url.scheme().lower() in {"mailto", "tel"}:
            QDesktopServices.openUrl(url)
            return False
        if url.scheme().lower() in {"nexlori", "nexlor"}:
            # Interne Links der Startseite und der Nexlori-Seiten (Einstellungen, Add-ons, Heimnetz, Discord …)
            if is_main_frame:
                internal = QUrl(url)
                QTimer.singleShot(0, lambda: self.owner.handle_internal_url(self, internal))
            return False
        if is_main_frame and url.scheme().lower() in {"http", "https"}:
            if self.owner.settings.block_nsfw and is_nsfw_url(url.toString()):
                blocked = url.toString()
                QTimer.singleShot(0, lambda: self.owner.show_blocked_page(self, blocked))
                return False
            target = self.owner.rewrite_navigation(self, url, navigation_type)
            if target is not None:
                QTimer.singleShot(0, lambda: self.setUrl(QUrl(target)))
                return False
        return super().acceptNavigationRequest(url, navigation_type, is_main_frame)


class NexloriWindow(QMainWindow):
    def __init__(
        self,
        settings: Settings,
        settings_path: Path,
        start_url: str | None = None,
        *,
        self_test: bool = False,
    ):
        super().__init__()
        self.settings = settings
        # The adult-site block is a fixed safety default, not a user profile toggle.
        self.settings.block_nsfw = True
        self.settings.search_url = canonical_search_url(settings.search_url)
        self.settings_path = settings_path
        self.custom_titlebar = bool(settings.custom_titlebar)
        if self.custom_titlebar:
            # Rahmenloses Fenster: Titelleiste, Größenänderung und Verschieben übernimmt Nexlori (siehe titlebar.py).
            self.setWindowFlags(
                Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowMinMaxButtonsHint | Qt.WindowType.WindowSystemMenuHint
            )
        self.motion = Motion(settings.animations)
        self._existing_profile = settings_path.exists()
        self.session_path = settings_path.parent / SESSION_FILE
        self.arcade_path = settings_path.parent / SCORES_FILE
        self._relaunching = False
        self._hidden_since: float | None = None
        self._closed_tabs: list[dict[str, str]] = []
        self._active_downloads = 0
        self._hovered_link = ""
        self.theme_store = ThemeStore(default_theme_dir(settings_path))
        self.theme_store.load_into_registry()
        self._html_fullscreen = False
        self._http_allowed_hosts: set[str] = set()
        self._fullscreen_restore = "normal"
        self._first_show = True
        self._tab_activity: dict[QWebEngineView, float] = {}
        self._addons_script: QWebEngineScript | None = None
        self.storage_dir = settings_path.parent / "web-profile"
        self.cache_dir = self.storage_dir / "cache"
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.bookmarks_path = settings_path.parent / "bookmarks.json"
        self.bookmarks = self._load_bookmarks()
        self._closing = False
        self._force_exit = False
        self._credential_prompt_open = False
        self._devtools_window = None
        self._devtools_view = None
        self.tray_icon: QSystemTrayIcon | None = None
        self._self_test = self_test
        self._update_worker: UpdateWorker | None = None
        self._silent_update_check = True
        self._spotify_popup = None
        self.theme = combine_themes([settings.theme, *settings.theme_mix])

        self.profile = QWebEngineProfile("Nexlori", self)
        # Some websites reject embedded Qt WebEngine browsers even though Chromium is current.
        # Keep the actual Chromium version but do not advertise the QtWebEngine product token.
        self.profile.setHttpUserAgent(compatible_webengine_user_agent(self.profile.httpUserAgent()))
        self.profile.setPersistentStoragePath(str(self.storage_dir))
        self.profile.setCachePath(str(self.cache_dir))
        self.profile.setPersistentCookiesPolicy(
            QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies
        )
        self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.DiskHttpCache)
        self.profile.setHttpCacheMaximumSize(96 * 1024 * 1024)
        self.profile.downloadRequested.connect(self._download_requested)
        # Nexlori Shield arbeitet auf Netzwerkebene und braucht keine Erweiterung.
        self.filter_store = FilterListStore(settings_path.parent / "shield")
        self.adblock = AdBlocker(enabled=settings.adblock_enabled, allowlist=settings.adblock_allowlist)
        self._shield_interceptor = ShieldInterceptor(self.adblock, self)
        self.profile.setUrlRequestInterceptor(self._shield_interceptor)
        self._shield_script: QWebEngineScript | None = None
        self._filter_worker: FilterListWorker | None = None
        self._refresh_shield_script()
        self.update_dir = settings_path.parent / "updates"
        self._pending_update: dict | None = None
        self._applying_update = False
        self._update_view: dict = {"state": "idle"}
        self._update_center: UpdateCenter | None = None
        self._page_theme_script = None
        self._refresh_page_theme_script()
        self._refresh_addons_script()
        self._refresh_password_capture_script()
        try:
            self.extension_manager = self.profile.extensionManager()
            self.extension_manager.installFinished.connect(self._on_extension_installed)
            self.extension_manager.loadFinished.connect(lambda *_: self._sync_extension_states())
        except AttributeError:
            self.extension_manager = None

        self.setWindowTitle("Nexlori")
        self.setWindowIcon(_qt_app_icon(self.theme))
        self.resize(1240, 820)
        self.setMinimumSize(760, 480)
        self._build_ui()
        self._setup_tray()
        self._apply_browser_theme()
        self._bind_shortcuts()
        self._start_tab_sleep_timer()
        self._refresh_shield_button()
        restored = self._restore_session()
        if start_url or not restored:
            view = self.new_tab(start_page=start_url is None, activate=True)
            if start_url:
                self.navigate_view(view, start_url)
        # Netzwerk-/Erweiterungsarbeit verzögert starten, damit das Browserfenster zuerst bedienbar ist.
        QTimer.singleShot(1500, self._load_shield_lists)
        QTimer.singleShot(4000, self._restore_pending_update)
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(PERIODIC_CHECK_SECONDS * 1000)
        self._update_timer.timeout.connect(self._periodic_update_check)
        self._update_timer.start()
        self._shield_timer = QTimer(self)
        self._shield_timer.setInterval(1500)
        self._shield_timer.timeout.connect(self._refresh_shield_button)
        self._shield_timer.start()
        if self.settings.auto_update_check:
            QTimer.singleShot(10000, self._start_silent_update_check)
        if not self_test:
            QTimer.singleShot(1800, self._announce_new_version)
        self._idle_timer = QTimer(self)
        self._idle_timer.setInterval(20_000)
        self._idle_timer.timeout.connect(self._install_update_when_idle)
        self._idle_timer.start()

    def _render_start_page(self) -> str:
        """Build the start page with the latest saved bookmarks."""
        # Mit sichtbarer Lesezeichenleiste stünden dieselben Einträge sonst doppelt da.
        bookmarks = [] if self.settings.bookmarks_bar else self.bookmarks
        return _start_page(self.theme, self.settings.search_url, bookmarks=bookmarks, motion=self.motion.mode)

    def _setup_tray(self) -> None:
        """Keep Nexlori available from the Windows notification area while its window is hidden."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon = None
            return
        tray = QSystemTrayIcon(self.windowIcon(), self)
        tray.setToolTip(f"Nexlori {APP_VERSION}")
        menu = QMenu(self)
        menu.addAction("Nexlori öffnen", self._show_from_tray)
        menu.addAction("Neuer Tab", lambda: (self._show_from_tray(), self.new_tab()))
        menu.addSeparator()
        menu.addAction("Entwicklerwerkzeuge", self.show_developer_tools)
        menu.addAction("Browser-Informationen", self.show_browser_information)
        menu.addSeparator()
        menu.addAction("Beenden", self.quit_application)
        tray.setContextMenu(menu)
        tray.activated.connect(self._tray_activated)
        self.tray_icon = tray
        tray.show()

    def _tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_from_tray()

    def _show_from_tray(self) -> None:
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()
        view = self.current_view()
        if view is not None:
            view.setFocus()

    def quit_application(self) -> None:
        """Explicit tray-menu exit bypasses close-to-tray and stops the application."""
        self._force_exit = True
        if self.tray_icon is not None:
            self.tray_icon.hide()
        self.close()
        QApplication.quit()

    def _build_ui(self) -> None:
        self._icon_names: dict[QToolButton, str] = {}  # Symbole werden mit jedem Theme neu eingefärbt
        root = QWidget(self)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.title_bar: TitleBar | None = None
        if self.custom_titlebar:
            self.title_bar = TitleBar(self)
            self.title_bar.set_icon(self.windowIcon())
            outer.addWidget(self.title_bar)

        self.accent_line = AccentLine(root, 2)
        outer.addWidget(self.accent_line)

        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(7, 5, 7, 0)
        tab_row.setSpacing(6)
        # Klassische Reihenfolge: Tabs, direkt dahinter das Plus.
        self.new_tab_button = MotionButton(root)
        self._icon_names[self.new_tab_button] = "plus"
        self.new_tab_button.setToolTip("Neuer Tab (Strg+T)")
        self.new_tab_button.setObjectName("newTabButton")
        self.new_tab_button.clicked.connect(lambda: self.new_tab())
        # Tab-Leiste und Seitenstapel sind getrennt: Die Leiste sitzt hier oben, die Webseiten ganz unten
        # unter der Suchleiste (früher lag die Suchleiste dadurch unter der Webseite).
        self.tabs = TabStrip(self)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._on_current_changed)
        self.tabs.bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.bar.customContextMenuRequested.connect(self._show_tab_menu)
        self.tabs.bar.available_width = lambda: self.width() - 80
        tab_row.addWidget(self.tabs.bar)
        tab_row.addWidget(self.new_tab_button)
        tab_row.addStretch(1)
        self.tab_row_widget = QWidget(root)
        self.tab_row_widget.setLayout(tab_row)
        if self.title_bar is not None:
            tab_row.removeWidget(self.new_tab_button)
            tab_row.removeWidget(self.tabs.bar)
            self.title_bar.set_tab_widgets(self.new_tab_button, self.tabs.bar)
            # The old container is kept for fullscreen bookkeeping, but must never paint over the page.
            self.tab_row_widget.hide()
        else:
            outer.addWidget(self.tab_row_widget)

        self.tab_row_widget.setObjectName("tabRow")
        toolbar = QWidget(root)
        toolbar.setObjectName("toolbar")
        self.toolbar_widget = toolbar
        nav = QHBoxLayout(toolbar)
        nav.setContentsMargins(8, 5, 8, 5)
        nav.setSpacing(2)

        self.back_button = self._tool("back", "Zurück (Alt+Links)", self.go_back)
        self.forward_button = self._tool("forward", "Vorwärts (Alt+Rechts)", self.go_forward)
        self.reload_button = self._tool("reload", "Neu laden (F5)", self.reload_or_stop)
        self.home_button = self._tool("home", "Startseite", self.go_home)
        for button in (self.back_button, self.forward_button, self.reload_button, self.home_button):
            nav.addWidget(button)

        nav.addSpacing(4)
        self.address = AddressBar(toolbar)
        self.address.setObjectName("addressBar")
        self.address.setPlaceholderText("Suchen oder Webadresse eingeben")
        self.address.setMinimumHeight(36)
        self.address.setMinimumWidth(260)
        self.address.returnPressed.connect(self.navigate_address)
        self.address.escapePressed.connect(self._restore_address)
        # Standard ist die volle Breite; mit fester Breite sitzt die Leiste mittig (siehe _apply_toolbar_preferences).
        self._address_gap_left = QWidget(toolbar)
        self._address_gap_right = QWidget(toolbar)
        nav.addWidget(self._address_gap_left, 1)
        nav.addWidget(self.address, 100)
        nav.addWidget(self._address_gap_right, 1)
        nav.addSpacing(4)
        self._build_address_completer()

        self.bookmark_button = self._tool("star", "Lesezeichen hinzufügen/entfernen (Strg+D)", self.toggle_bookmark)
        nav.addWidget(self.bookmark_button)
        self.shield_button = MotionButton(toolbar)
        self.shield_button.setObjectName("shieldButton")
        self.shield_button.setToolTip("Nexlori Shield – Werbe- und Trackerblocker")
        self.shield_button.setAutoRaise(True)
        self.shield_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.shield_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.shield_button.clicked.connect(self.show_shield_menu)
        nav.addWidget(self.shield_button)
        self.music_button = self._tool("music", "Spotify Mini-Player", self.show_spotify_popup)
        nav.addWidget(self.music_button)
        self.page_theme_button = MotionButton(toolbar)
        self._icon_names[self.page_theme_button] = "text"
        self.page_theme_button.setToolTip("Webseite an das aktive Theme anpassen")
        self.page_theme_button.setCheckable(True)
        self.page_theme_button.setChecked(self.settings.adapt_page_theme)
        self.page_theme_button.toggled.connect(self.toggle_page_theme)
        self.page_theme_button.setObjectName("pageThemeButton")
        nav.addWidget(self.page_theme_button)

        self.theme_button = self._tool("palette", "Theme auswählen", self.show_theme_menu)
        nav.addWidget(self.theme_button)
        self.update_button = MotionButton(toolbar)
        self.update_button.setObjectName("updateButton")
        self.update_button.setAutoRaise(True)
        self.update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.update_button.setText("Update")
        self.update_button.clicked.connect(self._on_update_button)
        self.update_button.hide()
        nav.addWidget(self.update_button)
        self.more_button = self._tool("menu", "Nexlori-Menü", self.show_more_menu)
        nav.addWidget(self.more_button)
        self.toolbar_icons = {
            "home": self.home_button,
            "bookmark": self.bookmark_button,
            "shield": self.shield_button,
            "spotify": self.music_button,
            "page_theme": self.page_theme_button,
            "theme": self.theme_button,
        }
        outer.addWidget(toolbar)

        self.bookmarks_bar = BookmarksBar(
            root, self.open_bookmark, lambda url: self.new_tab(url, start_page=False, activate=False), self._remove_bookmark,
        )
        outer.addWidget(self.bookmarks_bar)
        self._refresh_bookmarks_bar()

        self.find_bar = QWidget(root)
        find_layout = QHBoxLayout(self.find_bar)
        find_layout.setContentsMargins(14, 2, 14, 7)
        find_layout.setSpacing(8)
        find_layout.addWidget(QLabel("Auf Seite suchen"))
        self.find_input = QLineEdit(self.find_bar)
        self.find_input.setPlaceholderText("Suchtext")
        self.find_input.returnPressed.connect(self.find_next)
        find_layout.addWidget(self.find_input, 1)
        prev_btn = self._tool("up", "Vorheriges Ergebnis", self.find_previous)
        next_btn = self._tool("down", "Nächstes Ergebnis", self.find_next)
        close_btn = self._tool("close", "Suche schließen", self.hide_find)
        find_layout.addWidget(prev_btn)
        find_layout.addWidget(next_btn)
        find_layout.addWidget(close_btn)
        self.find_bar.hide()
        outer.addWidget(self.find_bar)

        self.progress = ShimmerBar(root)
        self.progress.setObjectName("loadProgress")
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        self.progress.hide()
        outer.addWidget(self.progress)
        outer.addWidget(self.tabs.stack, 1)

        self._status_bar = StatusBubble(root, self.tabs.stack)

        self.resize_frame: ResizeFrame | None = None
        if self.custom_titlebar:
            self.resize_frame = ResizeFrame(self, root)
            self.setCentralWidget(self.resize_frame)
        else:
            self.setCentralWidget(root)
        self.toasts = ToastHost(self, self.tabs.stack)
        self._apply_toolbar_preferences()
        self._build_theme_menu()
        self._build_more_menu()

    def statusBar(self) -> StatusBubble:  # noqa: N802
        """Meldungen erscheinen als Blase unten links über der Seite statt in einer festen Leiste."""
        bar = getattr(self, "_status_bar", None)
        return bar if bar is not None else super().statusBar()

    def _tool(self, icon_name: str, tip: str, callback) -> QToolButton:
        button = MotionButton(self)
        self._icon_names[button] = icon_name
        button.setToolTip(tip)
        button.setAutoRaise(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(callback)
        return button

    def rebuild_theme_menu(self) -> None:
        """Nach Installation/Entfernen eines Shop-Themes das Menü neu aufbauen."""
        self.theme_menu.clear()
        self._build_theme_menu()

    def _build_theme_menu(self) -> None:
        if not hasattr(self, "theme_menu"):
            self.theme_menu = QMenu(self)
        self.theme_menu.setTitle("Theme")
        self.theme_actions: dict[str, QAction] = {}
        self.theme_action_group = QActionGroup(self)
        # A theme can occur in the three-favourites submenu and in the full list.
        # Let set_theme synchronise every copy rather than letting Qt uncheck duplicates.
        self.theme_action_group.setExclusive(False)
        self._theme_action_copies: dict[str, list[QAction]] = {}

        favourites = self.theme_menu.addMenu("Deine 3 Pride-Favoriten")
        chosen = [name for name in self.settings.pride_favorites if name in BUILTIN_THEMES]
        if not chosen:
            action = favourites.addAction("Noch keine Favoriten ausgewählt")
            action.setEnabled(False)
        for name in chosen:
            self._add_theme_action(favourites, name)
        favourites.addSeparator()
        favourites.addAction("Favoriten auswählen …", self.edit_pride_favorites)

        base_names = {"hell", "dunkel", "ruhig", "hochkontrast"}
        groups = (
            ("Basis", [n for n in ("hell", "dunkel", "ruhig", "hochkontrast") if n in BUILTIN_THEMES]),
            ("Alle Pride-Flaggen", [n for n in BUILTIN_THEMES if n.startswith("pride-")]),
            ("Helle Looks", [n for n, t in BUILTIN_THEMES.items() if n not in base_names and not n.startswith("pride-") and is_light_theme(t)]),
            ("Dunkle Looks", [n for n, t in BUILTIN_THEMES.items() if n not in base_names and not n.startswith("pride-") and not is_light_theme(t)]),
            ("Aus dem Theme-Shop", installed_theme_names()),
        )
        for label, names in groups:
            if not names:
                continue
            submenu = self.theme_menu.addMenu(label)
            for name in names:
                self._add_theme_action(submenu, name)
        self.theme_menu.addSeparator()
        self.theme_menu.addAction("Theme-Shop …", self.show_theme_shop)
        self.theme_menu.addAction("Themes kombinieren …", self.edit_theme_mix)
        self.theme_menu.addAction("Drei Pride-Favoriten auswählen …", self.edit_pride_favorites)

    def _add_theme_action(self, menu: QMenu, name: str) -> None:
        theme = get_theme(name)
        if theme is None:
            return
        # The same theme can appear in both favourites and the full collection.
        action = QAction(theme.label, self, checkable=True)
        action.setChecked(name == self.settings.theme)
        action.triggered.connect(lambda _checked=False, n=name: self.set_theme(n))
        menu.addAction(action)
        self.theme_action_group.addAction(action)
        self._theme_action_copies.setdefault(name, []).append(action)
        self.theme_actions.setdefault(name, action)

    def edit_theme_mix(self) -> None:
        """Let the user combine the base theme with up to seven additional palettes."""
        dialog = QDialog(self)
        dialog.setWindowTitle('Themes kombinieren')
        dialog.resize(500, 600)
        layout = QVBoxLayout(dialog)
        note = QLabel(
            'Das aktive Theme bleibt die Basis für Hintergrund und Text. '
            'Wähle bis zu sieben weitere Themes dazu. Alle gewählten Themes erscheinen '
            'gemeinsam im Farbstreifen; das Basis-Theme sorgt weiter für gut lesbaren Text.',
            dialog,
        )
        note.setWordWrap(True)
        layout.addWidget(note)

        scroll = QScrollArea(dialog)
        scroll.setWidgetResizable(True)
        content = QWidget(scroll)
        list_layout = QVBoxLayout(content)
        checks: dict[str, QCheckBox] = {}
        base_name = self.settings.theme
        selected_names = {base_name, *self.settings.theme_mix}
        count = QLabel('', dialog)

        def update_count() -> None:
            selected_count = sum(1 for checkbox in checks.values() if checkbox.isChecked())
            count.setText(f"{selected_count}/8 Themes ausgewählt")

        def changed(checked: bool, own_name: str) -> None:
            if checked and sum(1 for checkbox in checks.values() if checkbox.isChecked()) > 8:
                checks[own_name].blockSignals(True)
                checks[own_name].setChecked(False)
                checks[own_name].blockSignals(False)
                QMessageBox.information(
                    dialog, 'Maximal acht Themes',
                    'Du kannst die Basis mit höchstens sieben weiteren Themes kombinieren.',
                )
            update_count()

        for name, theme in all_themes().items():
            checkbox = QCheckBox(theme.label, content)
            checkbox.setChecked(name in selected_names)
            if name == base_name:
                checkbox.setEnabled(False)
                checkbox.setToolTip('Das aktive Theme bleibt die Basis für gut lesbaren Text.')
            checkbox.toggled.connect(lambda checked, n=name: changed(checked, n))
            checks[name] = checkbox
            list_layout.addWidget(checkbox)

        list_layout.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        layout.addWidget(count)
        update_count()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        self.settings.theme_mix = [
            name for name, checkbox in checks.items()
            if name != self.settings.theme and checkbox.isChecked()
        ]
        self.theme = combine_themes([self.settings.theme, *self.settings.theme_mix])
        self._refresh_page_theme_script()
        self._apply_browser_theme()
        for action_name, actions in self._theme_action_copies.items():
            for action in actions:
                action.setChecked(action_name == self.settings.theme)
        self._save_settings()
        for index in range(self.tabs.count()):
            view = self.tabs.widget(index)
            if isinstance(view, QWebEngineView):
                view.page().setBackgroundColor(self._qt_color(self.theme.bg))
                self.apply_page_theme(view)
                if getattr(view, '_nexlori_start', False):
                    view.setHtml(self._render_start_page(), QUrl('about:blank'))
        self.statusBar().showMessage(f"Themes kombiniert: {self.theme.label}", 3500)

    def edit_pride_favorites(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Deine drei Pride-Favoriten")
        dialog.resize(440, 520)
        layout = QVBoxLayout(dialog)
        note = QLabel("Wähle bis zu drei Pride-Flaggen für den Schnellzugriff im Theme-Menü.", dialog)
        note.setWordWrap(True)
        layout.addWidget(note)
        scroll = QScrollArea(dialog)
        scroll.setWidgetResizable(True)
        content = QWidget(scroll)
        list_layout = QVBoxLayout(content)
        pride_names = [name for name in BUILTIN_THEMES if name.startswith("pride-")]
        checks: dict[str, QCheckBox] = {}
        initial = set(self.settings.pride_favorites)
        count = QLabel("", dialog)

        def update_count() -> None:
            selected_count = sum(1 for checkbox in checks.values() if checkbox.isChecked())
            count.setText(f"{selected_count}/3 ausgewählt")

        def changed(checked: bool, own_name: str) -> None:
            if checked and sum(1 for checkbox in checks.values() if checkbox.isChecked()) > 3:
                checks[own_name].blockSignals(True)
                checks[own_name].setChecked(False)
                checks[own_name].blockSignals(False)
                QMessageBox.information(dialog, "Maximal drei", "Du kannst genau bis zu drei Pride-Favoriten speichern.")
            update_count()

        for name in pride_names:
            checkbox = QCheckBox(BUILTIN_THEMES[name].label, content)
            checkbox.setChecked(name in initial)
            checkbox.toggled.connect(lambda checked, n=name: changed(checked, n))
            checks[name] = checkbox
            list_layout.addWidget(checkbox)
        list_layout.addStretch(1)
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)
        layout.addWidget(count)
        update_count()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, parent=dialog)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.settings.pride_favorites = [name for name in pride_names if checks[name].isChecked()]
            self._save_settings()
            self._build_theme_menu()
            self.statusBar().showMessage("Pride-Favoriten gespeichert.", 2500)

    def _apply_toolbar_preferences(self) -> None:
        for name, button in self.toolbar_icons.items():
            button.setVisible(name in self.settings.toolbar_visible_icons)
        full = self.settings.address_full_width
        self.address.setMaximumWidth(16777215 if full else self.settings.toolbar_search_width)
        self.address.setMinimumWidth(min(220, self.settings.toolbar_search_width))
        self._address_gap_left.setVisible(not full)
        self._address_gap_right.setVisible(not full)
        self._refresh_bookmarks_bar()
        self._apply_browser_theme()

    def customize_toolbar(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Nexlori oben anpassen")
        dialog.setMinimumWidth(470)
        layout = QVBoxLayout(dialog)
        intro = QLabel(
            "Passe die Adressleiste, die Icon-Größe und die sichtbaren Schnellzugriffe an. "
            "Das Seiten-Theme-CSS bleibt davon unberührt.",
            dialog,
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        search_width = QSpinBox(dialog)
        search_width.setRange(360, 1000)
        search_width.setSingleStep(40)
        search_width.setSuffix(" px")
        search_width.setValue(self.settings.toolbar_search_width)
        full_width = QCheckBox("Über die ganze Breite", dialog)
        full_width.setChecked(self.settings.address_full_width)
        search_width.setDisabled(full_width.isChecked())
        full_width.toggled.connect(search_width.setDisabled)
        form.addRow("Adressleiste", full_width)
        form.addRow("Feste Breite", search_width)
        bookmarks_bar = QCheckBox("Unter der Adressleiste anzeigen", dialog)
        bookmarks_bar.setChecked(self.settings.bookmarks_bar)
        form.addRow("Lesezeichenleiste", bookmarks_bar)

        icon_size = QSpinBox(dialog)
        icon_size.setRange(14, 30)
        icon_size.setSuffix(" px")
        icon_size.setValue(self.settings.toolbar_icon_size)
        form.addRow("Icon-Größe", icon_size)

        search_engine = QComboBox(dialog)
        for label, url in SEARCH_PROVIDERS.items():
            search_engine.addItem(label, url)
        selected = search_engine.findData(self.settings.search_url)
        if selected < 0 and "duckduckgo" in self.settings.search_url.lower():
            selected = 0
        if selected >= 0:
            search_engine.setCurrentIndex(selected)
        form.addRow("Suchmaschine", search_engine)
        layout.addLayout(form)

        icon_group = QWidget(dialog)
        icon_layout = QVBoxLayout(icon_group)
        icon_layout.setContentsMargins(0, 0, 0, 0)
        icon_layout.addWidget(QLabel("Schnellzugriffe anzeigen", icon_group))
        labels = {
            "home": "Startseite",
            "bookmark": "Lesezeichen",
            "shield": "Nexlori Shield (Werbeblocker)",
            "spotify": "Spotify Mini-Player",
            "page_theme": "Website-Farben (Aa)",
            "theme": "Theme-Auswahl",
        }
        checks: dict[str, QCheckBox] = {}
        for name, label in labels.items():
            check = QCheckBox(label, icon_group)
            check.setChecked(name in self.settings.toolbar_visible_icons)
            checks[name] = check
            icon_layout.addWidget(check)
        layout.addWidget(icon_group)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        self.settings.toolbar_search_width = search_width.value()
        self.settings.address_full_width = full_width.isChecked()
        self.settings.bookmarks_bar = bookmarks_bar.isChecked()
        self.settings.toolbar_icon_size = icon_size.value()
        if search_engine.currentData():
            self.settings.search_url = str(search_engine.currentData())
        self.settings.toolbar_visible_icons = [
            name for name, check in checks.items() if check.isChecked()
        ]
        self._refresh_open_start_pages()
        self._save_settings()
        self._apply_toolbar_preferences()
        self.statusBar().showMessage("Deine Browserleiste wurde angepasst.", 3000)

    def open_feedback_email(self) -> None:
        QDesktopServices.openUrl(QUrl(f"mailto:{FEEDBACK_EMAIL}?subject=Nexlori%20-%20Anliegen%20oder%20Verbesserung"))

    def open_discord(self) -> None:
        QDesktopServices.openUrl(QUrl(DISCORD_URL))

    def open_feedback_github(self) -> None:
        QDesktopServices.openUrl(QUrl(f"{REPOSITORY_URL}/issues/new?title=Nexlori%20Feedback"))

    def _build_more_menu(self) -> None:
        self.more_menu = QMenu(self)
        self.more_menu.addAction("Neuer Tab", self.new_tab, QKeySequence("Ctrl+T"))
        self.more_menu.addAction("Geschlossenen Tab wieder öffnen", self.reopen_closed_tab, QKeySequence("Ctrl+Shift+T"))
        self.more_menu.addAction("Lesezeichen", self.show_bookmarks_menu, QKeySequence("Ctrl+Shift+B"))
        self.more_menu.addAction("Verlauf dieser Sitzung", self.show_history_menu)
        self.more_menu.addSeparator()
        self.more_menu.addAction("Spotify Mini-Player", self.show_spotify_popup, QKeySequence("Ctrl+Shift+M"))
        self.more_menu.addAction("Passwortmanager", self.show_password_manager, QKeySequence("Ctrl+Shift+P"))
        self.more_menu.addAction("Nexlori-Add-ons …", self.show_addons_center)
        self.more_menu.addAction("Nexlori Shield …", self.show_shield_menu)
        self.tools_menu = self.more_menu.addMenu("Werkzeuge")
        developer_menu = self.more_menu.addMenu("Entwickler")
        developer_menu.addAction("Entwicklerwerkzeuge (F12)", self.show_developer_tools)
        developer_menu.addAction("Browser-Informationen", self.show_browser_information)
        developer_menu.addAction("Nexlori-Datenordner öffnen", self.open_data_folder)
        self.more_menu.addAction("Theme-Shop …", self.show_theme_shop)
        self.more_menu.addAction("Als Standardbrowser festlegen …", self.set_as_default_browser)
        self.more_menu.addAction("Einstellungen", self.show_settings, QKeySequence("Ctrl+,"))
        self.more_menu.addAction("Browserleiste anpassen …", self.customize_toolbar)
        self.more_menu.addSeparator()
        self.more_menu.addAction("Downloads-Ordner öffnen", self.open_download_folder)
        self.more_menu.addAction("Webseite neu laden", self.reload_current, QKeySequence("F5"))
        self.more_menu.addAction("Theme auswählen", self.show_theme_menu)
        self.more_menu.addAction("Update-Center …", self.check_for_updates)
        self.install_update_action = self.more_menu.addAction("Update installieren und neu starten", lambda: self.apply_pending_update(relaunch=True))
        self.install_update_action.setVisible(False)
        self.more_menu.addSeparator()
        self.more_menu.addAction("💬 Discord-Community beitreten …", self.open_discord)
        self.more_menu.addAction("Feedback per E-Mail …", self.open_feedback_email)
        self.more_menu.addAction("Verbesserung auf GitHub melden …", self.open_feedback_github)
        self.more_menu.addSeparator()
        self.more_menu.addAction("Nexlori Arcade", self.show_arcade)
        self.more_menu.addAction("Was ist neu?", self.show_whats_new)
        self.more_menu.addAction("Über Nexlori", self.show_about)
        self.more_menu.addAction("Beenden", self.quit_application)
        self._refresh_tools_menu()

    def _bind_shortcuts(self) -> None:
        shortcuts = (
            ("Ctrl+T", lambda: self.new_tab()),
            ("Ctrl+W", lambda: self.close_tab(self.tabs.currentIndex())),
            ("Ctrl+Shift+T", self.reopen_closed_tab),
            ("Ctrl+Tab", lambda: self._cycle_tab(1)),
            ("Ctrl+Shift+Tab", lambda: self._cycle_tab(-1)),
            ("Ctrl+L", self.focus_address),
            ("Alt+D", self.focus_address),
            ("F6", self.focus_address),
            ("Ctrl+P", lambda: self._run_tool("pdf-export")),
            ("Ctrl+Alt+R", lambda: self._run_tool("reader")),
            ("Ctrl+Alt+S", lambda: self._run_tool("screenshot")),
            ("Ctrl+=", lambda: self.change_zoom(0.1)),
            ("Ctrl+R", self.reload_current),
            ("F5", self.reload_current),
            ("Alt+Left", self.go_back),
            ("Alt+Right", self.go_forward),
            ("Alt+Home", self.go_home),
            ("Ctrl+F", self.show_find),
            ("Ctrl+D", self.toggle_bookmark),
            ("Ctrl+Shift+M", self.show_spotify_popup),
            ("Ctrl+Shift+P", self.show_password_manager),
            ("F12", self.show_developer_tools),
            ("Ctrl+,", self.show_settings),
            ("Ctrl+Plus", lambda: self.change_zoom(0.1)),
            ("Ctrl+Minus", lambda: self.change_zoom(-0.1)),
            ("Ctrl+0", lambda: self.set_zoom(1.0)),
        )
        self._shortcuts = []
        for sequence, callback in shortcuts:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(callback)
            self._shortcuts.append(shortcut)

    def _apply_browser_theme(self) -> None:
        theme = self.theme
        icon_px = self.settings.toolbar_icon_size
        muted = _mix_hex(theme.fg, theme.surface, 0.45)
        edge = _mix_hex(theme.surface, theme.fg, 0.2)
        close_icons = self._write_tab_close_icons(theme)
        close_css = (
            f'QTabBar::close-button {{ image:url("{close_icons[0]}"); subcontrol-position:right; border-radius:7px; padding:3px; }}\n'
            f'QTabBar::close-button:hover {{ image:url("{close_icons[1]}"); background:{theme.surface}; }}\n'
            if close_icons else ""
        )
        self.setStyleSheet(close_css + f"""
QMainWindow, QWidget {{ background:{theme.bg}; color:{theme.fg}; }}
QWidget#toolbar {{ background:{theme.bg}; }}
QWidget#tabRow {{ background:{theme.surface}; }}
QWidget#titleBar {{ background:{theme.surface}; }}
QWidget#titleTabsHost {{ background:{theme.surface}; }}
QLabel#titleText {{ color:{theme.fg}; background:transparent; font-size:12px; }}
QToolButton#titleButton, QToolButton#titleCloseButton {{ background:transparent; color:{theme.fg}; border:0; border-radius:0;
 min-width:46px; max-width:46px; min-height:42px; max-height:42px; padding:0; font-size:13px; }}
QToolButton#titleButton:hover {{ background:{theme.bg}; color:{theme.accent}; }}
QToolButton#titleCloseButton:hover {{ background:#E81123; color:#FFFFFF; }}
QTabBar {{ background:{theme.surface}; }}
QTabBar::tab {{ background:{theme.surface}; color:{theme.fg}; border:1px solid transparent;
 border-top-left-radius:9px; border-top-right-radius:9px; padding:5px 9px; text-align:left; }}
QTabBar::tab:selected {{ background:{theme.bg}; border-color:{theme.surface}; }}
QTabBar::tab:hover:!selected {{ background:{_mix_hex(theme.surface, theme.bg, 0.5)}; }}
QToolButton {{ color:{theme.fg}; background:transparent; border:0; border-radius:8px; min-width:{icon_px + 16}px; min-height:{icon_px + 16}px; padding:3px; font-size:{icon_px}px; }}
QToolButton:hover {{ background:{theme.surface}; }}
QToolButton:pressed, QToolButton:checked {{ background:{theme.surface}; color:{theme.accent}; }}
MotionButton:hover, MotionButton:pressed, MotionButton:checked {{ background:transparent; }}
QToolButton#newTabButton {{ font-size:{icon_px + 3}px; min-width:{icon_px + 18}px; min-height:{icon_px + 12}px; }}
QLineEdit {{ background:{theme.surface}; color:{theme.fg}; selection-background-color:{theme.accent}; selection-color:{theme.bg}; border:1px solid {theme.surface}; border-radius:18px; padding:6px 13px; }}
QLineEdit:focus {{ border:1px solid {theme.accent}; }}
QLineEdit#addressBar {{ font-size:14px; }}
QMenu {{ background:{theme.surface}; color:{theme.fg}; border:1px solid {theme.accent}; padding:5px; }}
QMenu::item {{ padding:7px 26px 7px 12px; border-radius:7px; }}
QMenu::item:selected {{ background:{theme.bg}; color:{theme.accent}; }}
QMenu::item:disabled {{ color:{muted}; }}
QProgressBar#loadProgress {{ border:0; background:{theme.surface}; }}
QProgressBar#loadProgress::chunk {{ background:{theme.accent}; }}
QLabel {{ background:transparent; }}
QLabel#statusBubble {{ background:{theme.surface}; color:{theme.fg}; border:1px solid {edge}; border-left:0; border-bottom:0;
 border-top-right-radius:7px; padding:3px 11px 4px 9px; font-size:12px; }}
QWidget#bookmarksBar {{ background:{theme.bg}; }}
QToolButton#bookmarkButton {{ min-width:0; min-height:0; padding:4px 8px; border-radius:7px; font-size:12px; }}
QToolButton#bookmarkButton:hover {{ background:{theme.surface}; }}
QFrame#toast {{ background:{theme.surface}; border:1px solid {theme.accent}; border-radius:14px; }}
QLabel#toastTitle {{ font-weight:700; }}
QToolButton#toastClose {{ min-width:22px; min-height:22px; max-width:22px; max-height:22px; padding:0; font-size:15px; border-radius:11px; }}
QToolButton#toastClose:hover {{ background:{theme.bg}; }}
QFrame#toast QPushButton, QPushButton#primaryButton {{ background:{theme.accent}; color:{theme.bg}; border:0; padding:6px 14px; font-weight:700; }}
QPushButton#primaryButton {{ padding:7px 16px; }}
QLineEdit QToolButton {{ min-width:0; min-height:0; padding:0; background:transparent; }}
QTextBrowser {{ background:{theme.surface}; color:{theme.fg}; border:0; border-radius:12px; padding:8px; }}
QPushButton {{ background:{theme.surface}; color:{theme.fg}; border:1px solid {theme.surface}; border-radius:10px; padding:7px 16px; }}
QPushButton:hover {{ border-color:{theme.accent}; }}
QPushButton:pressed {{ background:{theme.bg}; }}
QPushButton:disabled {{ color:{muted}; }}
""")
        palette = QPalette()
        for role, color in (
            (QPalette.ColorRole.Window, theme.bg), (QPalette.ColorRole.WindowText, theme.fg),
            (QPalette.ColorRole.Base, theme.surface), (QPalette.ColorRole.AlternateBase, theme.bg),
            (QPalette.ColorRole.Text, theme.fg), (QPalette.ColorRole.Button, theme.surface),
            (QPalette.ColorRole.ButtonText, theme.fg), (QPalette.ColorRole.Highlight, theme.accent),
            (QPalette.ColorRole.HighlightedText, theme.bg), (QPalette.ColorRole.ToolTipBase, theme.surface),
            (QPalette.ColorRole.ToolTipText, theme.fg), (QPalette.ColorRole.PlaceholderText, muted),
            (QPalette.ColorRole.Link, theme.accent),
        ):
            palette.setColor(role, QColor(color))
        self.setPalette(palette)
        app = QApplication.instance()
        if app is not None:
            app.setPalette(palette)  # Dialoge und Menüs sind eigene Fenster und erben die Fensterpalette nicht
        self._apply_motion_look()
        self.accent_line.set_theme(theme)
        self.accent_line.setVisible(bool(theme.stripes) and not self._html_fullscreen)  # nur Themes mit Streifen
        self.accent_line.set_flow(self.motion.continuous and self.isVisible())
        self.address.set_icon_color(theme.fg)
        self._completer.popup().setStyleSheet(
            f"QListView {{ background:{theme.surface}; color:{theme.fg}; border:1px solid {theme.accent}; padding:4px; }}"
            f"QListView::item {{ padding:6px 10px; border-radius:6px; }}"
            f"QListView::item:selected {{ background:{theme.bg}; color:{theme.accent}; }}"
        )
        if self.resize_frame is not None:
            self.resize_frame.set_colors(theme.bg, edge)
        try:
            icon = _qt_app_icon(theme)
            self.setWindowIcon(icon)
            if self.title_bar is not None:
                self.title_bar.set_icon(icon)
            for index in range(self.tabs.count()):
                view = self.tabs.widget(index)
                if isinstance(view, QWebEngineView):
                    self._on_icon_changed(view, view.icon())
        except Exception:  # noqa: BLE001 - das Icon ist rein kosmetisch
            pass
        if not self.custom_titlebar and self.isVisible():
            apply_native_titlebar_colors(self, theme)

    def _apply_motion_look(self) -> None:
        """Gibt Theme-Farben und Animationsstufe an alle selbst gezeichneten Elemente weiter."""
        for button in self.findChildren(MotionButton):
            button.set_look(self.theme, self.motion)
            button.setIconSize(QSize(self.settings.toolbar_icon_size, self.settings.toolbar_icon_size))
        muted = _mix_hex(self.theme.fg, self.theme.bg, 0.62)
        for button, name in self._icon_names.items():
            color = self.theme.accent if name == "star-filled" else self.theme.fg
            button.setIcon(_ui_icon(name, color, disabled=muted))
        self.bookmarks_bar.set_icons(_ui_icon("globe", self.theme.fg), _ui_icon("more", self.theme.fg))
        if self.title_bar is not None:
            self.title_bar.set_look(self.theme)
        self.tabs.set_look(self.theme, self.motion)
        self.progress.set_look(self.theme, self.motion)
        self.toasts.set_look(self.theme, self.motion)
        if self._update_center is not None:
            self._update_center.set_look(self.theme, self.motion)
        if hasattr(self, "install_update_action"):  # beim Fensteraufbau entsteht das Menü erst danach
            self._show_update_view()

    def _write_tab_close_icons(self, theme: Theme) -> tuple[str, str] | None:
        """Zeichnet die Schließen-Symbole der Tabs in Theme-Farben und gibt (normal, hover) als Pfade zurück."""
        try:
            folder = self.settings_path.parent / "ui"
            folder.mkdir(parents=True, exist_ok=True)
            paths = []
            for name, color in (("tab-close", theme.fg), ("tab-close-hover", theme.accent)):
                target = folder / f"{name}.png"
                _line_icon("clear", color).pixmap(32, 32).save(str(target), "PNG")
                paths.append(target.as_posix())
            return paths[0], paths[1]
        except OSError:
            return None

    def _chrome_region(self) -> QRect:
        """Bereich über der Webseite (Titel, Tabs, Suchleiste) – nur dieser wird beim Theme-Wechsel überblendet."""
        top = self.tabs.stack.mapTo(self, QPoint(0, 0)).y()
        return QRect(0, 0, self.width(), max(0, top))

    def set_theme(self, name: str) -> None:
        if not is_known_theme(name):
            return
        self.settings.theme = name
        self.settings.theme_mix = []
        self.theme = combine_themes([self.settings.theme])
        # Update the profile-level stylesheet too, so pages opened later receive the new theme.
        self._refresh_page_theme_script()
        self._refresh_addons_script()
        crossfade(self, self._chrome_region(), self._apply_browser_theme, self.motion)
        for action_name, actions in self._theme_action_copies.items():
            for action in actions:
                action.setChecked(action_name == name)
        self._save_settings()
        for index in range(self.tabs.count()):
            view = self.tabs.widget(index)
            if isinstance(view, QWebEngineView):
                view.page().setBackgroundColor(self._qt_color(self.theme.bg))
                self.apply_page_theme(view)
                if getattr(view, "_nexlori_start", False):
                    view.setHtml(self._render_start_page(), QUrl("about:blank"))
                elif getattr(view, "_nexlori_internal", None):
                    self._show_internal_page(view, view._nexlori_internal)
        self.statusBar().showMessage(f"Theme: {self.theme.label}", 2500)

    @staticmethod
    def _qt_color(value: str):
        from PySide6.QtGui import QColor
        return QColor(value)

    def _build_page_theme_script(self, enabled: bool) -> str:
        return build_page_theme_script(self.theme, enabled)

    def _refresh_password_capture_script(self) -> None:
        """Install a form-submit watcher only on secure top-level pages."""
        scripts = self.profile.scripts()
        existing = getattr(self, "_password_capture_script", None)
        if existing is not None:
            try:
                scripts.remove(existing)
            except (RuntimeError, TypeError):
                pass
        resource = QFile(":/qtwebchannel/qwebchannel.js")
        if not resource.open(QIODevice.OpenModeFlag.ReadOnly):
            self._password_capture_script = None
            return
        try:
            channel_source = bytes(resource.readAll()).decode("utf-8", errors="replace")
        finally:
            resource.close()
        watcher = r"""
(function () {
  if (location.protocol !== "https:" || window.__nexloriPasswordCaptureInstalled) return;
  window.__nexloriPasswordCaptureInstalled = true;
  if (typeof QWebChannel !== "function" || !window.qt || !qt.webChannelTransport) return;
  new QWebChannel(qt.webChannelTransport, function (channel) {
    const bridge = channel.objects.nexloriCredentials;
    if (!bridge || typeof bridge.offerCredentials !== "function") return;
    document.addEventListener("submit", function (event) {
      if (window.__nexloriBypassLoginCapture) {
        window.__nexloriBypassLoginCapture = false;
        return;
      }
      const form = event.target;
      if (!(form instanceof HTMLFormElement)) return;
      const passwordFields = Array.from(form.querySelectorAll('input[type="password"]'));
      if (passwordFields.length !== 1) return;
      const passwordField = passwordFields[0];
      if (!passwordField.value) return;
      const userFields = Array.from(form.querySelectorAll(
        'input[autocomplete="username"], input[type="email"], input[name*="user" i], ' +
        'input[id*="user" i], input[name*="login" i], input[id*="login" i], ' +
        'input[name*="email" i], input[id*="email" i], input[type="text"]'
      ));
      const userField = userFields.find(function (field) {
        return field !== passwordField && field.value && field.value.trim();
      });
      if (!userField) return;
      let action;
      try { action = new URL(form.action || location.href, location.href); } catch (_) { return; }
      if (action.origin !== location.origin) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      window.__nexloriPendingForm = form;
      window.__nexloriPendingSubmitter = event.submitter || null;
      window.__nexloriResumePendingLogin = function () {
        const pending = window.__nexloriPendingForm;
        const submitter = window.__nexloriPendingSubmitter;
        window.__nexloriPendingForm = null;
        window.__nexloriPendingSubmitter = null;
        window.__nexloriResumePendingLogin = null;
        if (!pending) return;
        window.__nexloriBypassLoginCapture = true;
        try {
          if (submitter && submitter.form === pending) pending.requestSubmit(submitter);
          else pending.requestSubmit();
        } catch (_) {
          pending.submit();
        }
      };
      bridge.offerCredentials(String(userField.value).slice(0, 1024), String(passwordField.value).slice(0, 4096));
    }, true);
  });
})();
"""
        script = QWebEngineScript()
        script.setName("NexloriPasswordSavePrompt")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(channel_source + "\n" + watcher)
        scripts.insert(script)
        self._password_capture_script = script

    def _refresh_page_theme_script(self) -> None:
        """Apply the selected stylesheet automatically to each newly created page document."""
        scripts = self.profile.scripts()
        if self._page_theme_script is not None:
            try:
                scripts.remove(self._page_theme_script)
            except (RuntimeError, TypeError):
                pass
        script = QWebEngineScript()
        script.setName("NexloriWebsiteTheme")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentReady)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        # Pages often render their actual content in an iframe; theme those documents too.
        script.setRunsOnSubFrames(True)
        script.setSourceCode(self._build_page_theme_script(self.settings.adapt_page_theme))
        scripts.insert(script)
        self._page_theme_script = script

    def apply_page_theme(self, view: QWebEngineView) -> None:
        # The current page gets updated immediately; profile-level DocumentReady injection
        # applies the same stylesheet on future navigations as well.
        view.page().runJavaScript(self._build_page_theme_script(self.settings.adapt_page_theme))

    def toggle_page_theme(self, enabled: bool) -> None:
        self.settings.adapt_page_theme = bool(enabled)
        self._refresh_page_theme_script()
        self._save_settings()
        self.page_theme_button.setToolTip(
            "Webseiten-Theme ist an" if enabled else "Webseiten-Theme ist aus"
        )
        view = self.current_view()
        if view:
            self.apply_page_theme(view)

    def new_tab(
        self,
        url: str | None = None,
        *,
        start_page: bool = True,
        activate: bool = True,
    ) -> QWebEngineView:
        view = QWebEngineView(self.tabs.stack)
        page = BrowserPage(self.profile, self, view)
        view.setPage(page)
        channel = QWebChannel(page)
        credential_bridge = CredentialCaptureBridge(self, view)
        channel.registerObject("nexloriCredentials", credential_bridge)
        page.setWebChannel(channel)
        view._nexlori_webchannel = channel
        view._nexlori_credential_bridge = credential_bridge
        view.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        view.settings().setAttribute(QWebEngineSettings.WebAttribute.AutoLoadImages, True)
        view.settings().setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, True)
        view.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        view.settings().setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        view.setZoomFactor(self.settings.page_zoom)
        view.page().setBackgroundColor(self._qt_color(self.theme.bg))
        view.titleChanged.connect(lambda title, w=view: self._update_tab_title(w, title))
        view.urlChanged.connect(lambda url, w=view: self._on_url_changed(w, url))
        view.iconChanged.connect(lambda icon, w=view: self._on_icon_changed(w, icon))
        view.loadStarted.connect(lambda w=view: self._load_started(w))
        view.loadProgress.connect(lambda value, w=view: self._load_progress(w, value))
        view.loadFinished.connect(lambda ok, w=view: self._load_finished(w, ok))
        view.page().renderProcessTerminated.connect(
            lambda status, exit_code, w=view: self._on_render_process_terminated(w, status, exit_code)
        )
        view.page().linkHovered.connect(self._on_link_hovered)
        view.page().fullScreenRequested.connect(self._on_fullscreen_requested)
        view.page().pdfPrintingFinished.connect(self._on_pdf_finished)
        view._nexlori_loading = False
        self._tab_activity[view] = time.monotonic()
        index = self.tabs.addTab(view, "Neuer Tab")
        if activate:
            self.tabs.setCurrentIndex(index)
        if start_page:
            view._nexlori_start = True
            view.setHtml(self._render_start_page(), QUrl("about:blank"))
        elif url:
            view._nexlori_start = False
            view.setUrl(QUrl(url))
        else:
            view._nexlori_start = False
            view.setUrl(QUrl("about:blank"))
        if activate:
            self.focus_address()
        return view

    def _on_icon_changed(self, view: QWebEngineView, icon: QIcon) -> None:
        internal = getattr(view, "_nexlori_start", False) or getattr(view, "_nexlori_internal", None)
        self.tabs.set_page_icon(view, self.windowIcon() if internal or icon.isNull() else icon)

    def _tab_record(self, view: QWebEngineView) -> dict[str, str] | None:
        """Adresse und Titel eines Tabs, sofern er sich später wieder öffnen lässt."""
        url = getattr(view, "_nexlori_deferred", None) or getattr(view, "_nexlori_internal", None) or view.url().toString()
        if not is_restorable(url):
            return None
        title = getattr(view, "_nexlori_deferred_title", "") or view.title() or url
        return {"url": url, "title": title}

    def _open_record(self, record: dict[str, str], *, activate: bool) -> QWebEngineView:
        """Öffnet einen gemerkten Tab. Hintergrund-Tabs laden erst beim ersten Anklicken (spart RAM und Daten)."""
        view = self.new_tab(start_page=False, activate=False)
        view._nexlori_deferred = record["url"]
        view._nexlori_deferred_title = record["title"]
        title = record["title"] or record["url"]
        index = self.tabs.indexOf(view)
        self.tabs.setTabText(index, title[:26] + ("…" if len(title) > 26 else ""))
        if activate:
            self.tabs.setCurrentIndex(index)
            self._load_deferred(view)
        return view

    def _load_deferred(self, view: QWebEngineView) -> None:
        url = getattr(view, "_nexlori_deferred", None)
        if not url:
            return
        view._nexlori_deferred = None
        view._nexlori_deferred_title = ""
        if url.startswith("nexlori://"):
            self._show_internal_page(view, url)
        else:
            self.navigate_view(view, url)

    def _restore_session(self) -> bool:
        session = take_session(self.session_path)
        if session is None:
            return False
        views = [self._open_record(tab, activate=False) for tab in session["tabs"]]
        active = views[session["active"]]
        self.tabs.setCurrentIndex(self.tabs.indexOf(active))
        self._load_deferred(active)
        return True

    def _store_session(self) -> None:
        """Nach einem Update-Neustart immer, sonst nur auf Wunsch; andernfalls bleibt nichts zurück."""
        try:
            if not (self._relaunching or self.settings.restore_session):
                self.session_path.unlink(missing_ok=True)
                return
            records, active = [], 0
            for index in range(self.tabs.count()):
                view = self.tabs.widget(index)
                record = self._tab_record(view) if isinstance(view, QWebEngineView) else None
                if record is None:
                    continue
                if index == self.tabs.currentIndex():
                    active = len(records)
                records.append(record)
            save_session(self.session_path, records, active)
        except OSError:
            pass  # das Beenden darf daran nicht scheitern

    def reopen_closed_tab(self) -> None:
        if not self._closed_tabs:
            self.statusBar().showMessage("Es gibt keinen geschlossenen Tab zum Wiederherstellen.", 2500)
            return
        self._open_record(self._closed_tabs.pop(), activate=True)

    def _cycle_tab(self, step: int) -> None:
        count = self.tabs.count()
        if count > 1:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + step) % count)

    def current_view(self) -> QWebEngineView | None:
        view = self.tabs.currentWidget()
        return view if isinstance(view, QWebEngineView) else None

    def close_tab(self, index: int) -> None:
        if index < 0 or index >= self.tabs.count():
            return
        widget = self.tabs.widget(index)
        if self._html_fullscreen:
            self._set_html_fullscreen(False)
        record = self._tab_record(widget) if isinstance(widget, QWebEngineView) else None
        if record is not None:
            self._closed_tabs = [*self._closed_tabs, record][-20:]
        self.tabs.removeTab(index)
        if widget:
            self._tab_activity.pop(widget, None)
            if getattr(self, "_active_view", None) is widget:
                self._active_view = None
            widget.deleteLater()
        if self.tabs.count() == 0:
            self.new_tab()
        self._update_navigation_state()

    def _on_current_changed(self, _index: int) -> None:
        if self._html_fullscreen:
            self._set_html_fullscreen(False)
        now = time.monotonic()
        previous = getattr(self, "_active_view", None)
        if previous is not None and previous in self._tab_activity:
            self._tab_activity[previous] = now  # ab jetzt zählt die Zeit im Hintergrund
        view = self.current_view()
        self._active_view = view
        if view:
            self._tab_activity[view] = now
            self._wake_view(view)
            self._load_deferred(view)
            self._on_url_changed(view, view.url())
            self._update_bookmark_button()
            self.setWindowTitle(f"{view.title()} — Nexlori" if view.title() else "Nexlori")
        self._update_navigation_state()

    def _update_tab_title(self, view: QWebEngineView, title: str) -> None:
        index = self.tabs.indexOf(view)
        if index < 0 or getattr(view, "_nexlori_deferred", None):
            return  # wiederhergestellte Tabs behalten ihren Titel, bis sie wirklich laden
        title = title.strip() or ("Neuer Tab" if getattr(view, "_nexlori_start", False) else "Neuer Tab")
        self.tabs.setTabText(index, title[:26] + ("…" if len(title) > 26 else ""))
        if index == self.tabs.currentIndex():
            self.setWindowTitle(f"{title} — Nexlori")
            self._update_bookmark_button()

    def _on_url_changed(self, view: QWebEngineView, url: QUrl) -> None:
        url_text = url.toString()
        if url_text and url_text != "about:blank":
            # The start page may navigate through its own search form or links.
            view._nexlori_start = False
            view._nexlori_internal = None
        if view is self.current_view():
            internal = getattr(view, "_nexlori_internal", None)
            if getattr(view, "_nexlori_start", False) and url_text == "about:blank":
                self.address.clear()
                self.address.set_security(None)
            elif internal and url_text == "about:blank":
                self.address.setText(internal)
                self.address.setModified(False)
                self.address.set_security("internal")
            else:
                # Während der Nutzer gerade tippt, darf eine Weiterleitung den Text nicht überschreiben.
                if not (self.address.hasFocus() and self.address.isModified()):
                    self.address.setText(url_text)
                    self.address.setModified(False)
                self.address.set_security(_security_kind(url_text))
            self._update_navigation_state()
            self._update_bookmark_button()

    def _load_started(self, view: QWebEngineView) -> None:
        view._nexlori_loading = True
        self.tabs.set_loading(view, True)
        if view is self.current_view():
            self.progress.setValue(0)
            self.progress.show()
            self._update_reload_button()

    def _load_progress(self, view: QWebEngineView, value: int) -> None:
        if view is self.current_view():
            animate_progress(self.progress, value, self.motion)
            if value >= 100:
                QTimer.singleShot(self.motion.ms(220) + 40, self._hide_progress_if_done)

    def _hide_progress_if_done(self) -> None:
        if self.progress.value() >= 100:
            self.progress.hide()

    def _load_finished(self, view: QWebEngineView, ok: bool) -> None:
        view._nexlori_loading = False
        self.tabs.set_loading(view, False)
        self._on_icon_changed(view, view.icon())
        page = view.page()
        origin = getattr(page, "_https_origin", None)
        if origin and view.url().scheme().lower() == "https":
            page._https_origin = None
            if not ok:
                QTimer.singleShot(0, lambda: self._offer_http_fallback(view, origin))
        if ok:
            self._remember_visit(view)
        if view is self.current_view():
            self.progress.hide()
            self._update_reload_button()
            if not ok:
                self.statusBar().showMessage("Seite konnte nicht vollständig geladen werden", 3500)
        self.apply_page_theme(view)
        if getattr(view, "_nexlori_start", False) and view.url().toString() == "about:blank":
            index = self.tabs.indexOf(view)
            if index >= 0:
                self.tabs.setTabText(index, "Neuer Tab")

    def _on_render_process_terminated(self, view: QWebEngineView, status, exit_code: int) -> None:
        """Keep Nexlori open when a Chromium renderer process crashes or is killed."""
        if self.tabs.indexOf(view) < 0 or self._closing:
            return
        view._nexlori_loading = False
        self.tabs.set_loading(view, False)
        self.progress.hide()
        status_name = getattr(status, "name", str(status))
        self.statusBar().showMessage(
            f"Ein Tab wurde von Chromium beendet ({status_name}, Code {exit_code}). "
            "Nexlori bleibt geöffnet. Klicke auf „Neu laden“, um es erneut zu versuchen.",
            10000,
        )
        self.reload_button.setEnabled(True)

    def _on_link_hovered(self, url: str) -> None:
        if url:
            self._hovered_link = url
            self.statusBar().showMessage(url)
        elif self.statusBar().currentMessage() == self._hovered_link:
            self.statusBar().clearMessage()  # andere Meldungen nicht vorzeitig ausblenden

    def _update_navigation_state(self) -> None:
        view = self.current_view()
        enabled = view is not None
        self.back_button.setEnabled(enabled and view.history().canGoBack())
        self.forward_button.setEnabled(enabled and view.history().canGoForward())
        self.reload_button.setEnabled(enabled)
        self.home_button.setEnabled(enabled)
        self._update_reload_button()

    def navigate_address(self) -> None:
        text = self.address.text().strip()
        if not text:
            self.go_home()
            return
        target = normalize_input(text, self.settings.search_url)
        scheme = urlsplit(target).scheme.lower()
        if scheme in {"javascript", "data", "vbscript"}:
            self.statusBar().showMessage("Dieses Adressschema wird aus Sicherheitsgründen nicht direkt geöffnet.", 4500)
            return
        view = self.current_view()
        if view is not None:
            if scheme in {"nexlori", "nexlor"}:
                # Direkte Eingaben in der Adressleiste sind ausdrücklich vom Benutzer ausgelöst.
                # Sie dürfen auch von einer normalen Website aus interne Nexlori-Seiten öffnen.
                self.handle_internal_url(view.page(), QUrl(target), allow_from_address_bar=True)
                return
            self.navigate_view(view, target)

    def _refresh_open_start_pages(self) -> None:
        """Refresh already-open internal start pages after search-provider changes."""
        for index in range(self.tabs.count()):
            view = self.tabs.widget(index)
            if (
                isinstance(view, QWebEngineView)
                and getattr(view, "_nexlori_start", False)
                and view.url().toString() == "about:blank"
            ):
                view.setHtml(self._render_start_page(), QUrl("about:blank"))

    def navigate_view(self, view: QWebEngineView, url: str) -> None:
        if url.lower() in {"about:start", "nexlori:start"}:
            view._nexlori_start = True
            view.setHtml(self._render_start_page(), QUrl("about:blank"))
            return
        view._nexlori_start = False
        view._nexlori_internal = None
        view.setUrl(QUrl(url))

    def go_back(self) -> None:
        view = self.current_view()
        if view and view.history().canGoBack():
            view.back()

    def go_forward(self) -> None:
        view = self.current_view()
        if view and view.history().canGoForward():
            view.forward()

    def reload_or_stop(self) -> None:
        view = self.current_view()
        if view is not None and getattr(view, "_nexlori_loading", False):
            view.stop()
        else:
            self.reload_current()

    def _update_reload_button(self) -> None:
        """Während des Ladens wird aus „Neu laden“ ein Abbrechen-Knopf."""
        view = self.current_view()
        loading = view is not None and getattr(view, "_nexlori_loading", False)
        self._set_button_icon(self.reload_button, "stop" if loading else "reload")
        self.reload_button.setToolTip("Laden abbrechen" if loading else "Neu laden (F5)")

    def _show_tab_menu(self, position: QPoint) -> None:
        index = self.tabs.bar.tabAt(position)
        menu = QMenu(self)
        menu.addAction("Neuer Tab", lambda: self.new_tab())
        view = self.tabs.widget(index) if index >= 0 else None
        if isinstance(view, QWebEngineView):
            record = self._tab_record(view)
            menu.addSeparator()
            menu.addAction("Neu laden", lambda: (self.tabs.setCurrentIndex(self.tabs.indexOf(view)), self.reload_current()))
            duplicate = menu.addAction("Duplizieren", lambda: self._open_record(record, activate=True))
            duplicate.setEnabled(record is not None)
            menu.addSeparator()
            menu.addAction("Tab schließen", lambda: self.close_tab(self.tabs.indexOf(view)))
            others = menu.addAction("Andere Tabs schließen", lambda: self._close_other_tabs(view))
            others.setEnabled(self.tabs.count() > 1)
        reopen = menu.addAction("Geschlossenen Tab wieder öffnen", self.reopen_closed_tab)
        reopen.setEnabled(bool(self._closed_tabs))
        menu.exec(self.tabs.bar.mapToGlobal(position))
        menu.deleteLater()

    def _close_other_tabs(self, keep: QWebEngineView) -> None:
        for index in range(self.tabs.count() - 1, -1, -1):
            if self.tabs.widget(index) is not keep:
                self.close_tab(index)

    def reload_current(self) -> None:
        view = self.current_view()
        if view is None:
            return
        self.reload_button.spin()
        if getattr(view, "_nexlori_internal", None) and view.url().toString() == "about:blank":
            self._show_internal_page(view, view._nexlori_internal)
        elif getattr(view, "_nexlori_start", False) and view.url().toString() == "about:blank":
            view.setHtml(self._render_start_page(), QUrl("about:blank"))
        else:
            view.reload()

    def go_home(self) -> None:
        view = self.current_view()
        if view:
            view._nexlori_start = True
            view._nexlori_internal = None
            view.setHtml(self._render_start_page(), QUrl("about:blank"))
            index = self.tabs.indexOf(view)
            if index >= 0:
                self.tabs.setTabText(index, "Neuer Tab")

    def _restore_address(self) -> None:
        """Esc in der Adressleiste: Eingabe verwerfen und die aktuelle Adresse wieder anzeigen."""
        view = self.current_view()
        if view is None:
            return
        url_text = view.url().toString()
        is_start = getattr(view, "_nexlori_start", False) and url_text == "about:blank"
        internal = getattr(view, "_nexlori_internal", None)
        self.address.setText("" if is_start else (internal or url_text) if url_text == "about:blank" else url_text)
        self.address.setModified(False)
        view.setFocus()

    def _build_address_completer(self) -> None:
        self._visited: dict[str, str] = {}
        self._suggestion_model = QStringListModel(self)
        completer = QCompleter(self._suggestion_model, self.address)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setMaxVisibleItems(8)
        completer.activated[str].connect(self._suggestion_chosen)
        self.address.setCompleter(completer)
        self._completer = completer
        self._refresh_suggestions()

    def _refresh_suggestions(self) -> None:
        """Vorschläge: Lesezeichen und in dieser Sitzung besuchte Seiten (nur im Arbeitsspeicher)."""
        urls: list[str] = []
        for item in self.bookmarks:
            urls.append(str(item.get("url", "")))
        urls.extend(reversed(list(self._visited)))
        unique = list(dict.fromkeys(u for u in urls if u))
        self._suggestion_model.setStringList(unique[:400])

    def _remember_visit(self, view: QWebEngineView) -> None:
        url = view.url().toString()
        if not url.lower().startswith(("http://", "https://")):
            return
        self._visited.pop(url, None)
        self._visited[url] = view.title()
        while len(self._visited) > 300:
            self._visited.pop(next(iter(self._visited)))
        self._refresh_suggestions()

    def _suggestion_chosen(self, text: str) -> None:
        self.address.setText(text)
        self.navigate_address()

    def focus_address(self) -> None:
        self.address.setFocus()
        self.address.selectAll()

    def show_find(self) -> None:
        slide_visible(self.find_bar, True, self.motion)
        self.find_input.setFocus()
        self.find_input.selectAll()

    def hide_find(self) -> None:
        view = self.current_view()
        if view:
            view.findText("")
        slide_visible(self.find_bar, False, self.motion)
        if view:
            view.setFocus()

    def find_next(self) -> None:
        view = self.current_view()
        if view and self.find_input.text():
            view.findText(self.find_input.text())

    def find_previous(self) -> None:
        view = self.current_view()
        if view and self.find_input.text():
            view.findText(self.find_input.text(), QWebEnginePage.FindFlag.FindBackward)

    def set_zoom(self, value: float) -> None:
        self.settings.page_zoom = min(3.0, max(0.5, round(value, 2)))
        for index in range(self.tabs.count()):
            view = self.tabs.widget(index)
            if isinstance(view, QWebEngineView):
                view.setZoomFactor(self.settings.page_zoom)
        self._save_settings()
        self.statusBar().showMessage(f"Zoom: {self.settings.page_zoom:.0%}", 2200)

    def change_zoom(self, delta: float) -> None:
        self.set_zoom(self.settings.page_zoom + delta)

    def toggle_bookmark(self) -> None:
        view = self.current_view()
        if not view or getattr(view, "_nexlori_start", False):
            self.statusBar().showMessage("Die Startseite wird nicht als Lesezeichen gespeichert.", 2500)
            return
        url = view.url().toString()
        if not url or url == "about:blank":
            return
        match = next((item for item in self.bookmarks if item.get("url") == url), None)
        if match:
            self.bookmarks.remove(match)
            message = "Lesezeichen entfernt"
        else:
            self.bookmarks.append({"title": view.title() or url, "url": url})
            message = "Lesezeichen gespeichert"
        self._save_bookmarks()
        self._refresh_suggestions()
        self._refresh_open_start_pages()
        self._update_bookmark_button()
        self._refresh_bookmarks_bar()
        self.bookmark_button.pop()
        self.statusBar().showMessage(message, 2200)

    def _set_button_icon(self, button: QToolButton, name: str) -> None:
        if self._icon_names.get(button) == name:
            return
        self._icon_names[button] = name
        button.setIcon(_ui_icon(
            name, self.theme.accent if name == "star-filled" else self.theme.fg,
            disabled=_mix_hex(self.theme.fg, self.theme.bg, 0.62),
        ))

    def _refresh_bookmarks_bar(self) -> None:
        self.bookmarks_bar.set_bookmarks(self.bookmarks)
        self.bookmarks_bar.setVisible(
            self.settings.bookmarks_bar and bool(self.bookmarks) and not self._html_fullscreen
        )

    def _remove_bookmark(self, url: str) -> None:
        self.bookmarks = [item for item in self.bookmarks if item.get("url") != url]
        self._save_bookmarks()
        self._refresh_suggestions()
        self._refresh_open_start_pages()
        self._update_bookmark_button()
        # Der Knopf, dessen Menü gerade offen ist, darf erst danach verschwinden.
        QTimer.singleShot(0, self._refresh_bookmarks_bar)

    def _update_bookmark_button(self) -> None:
        view = self.current_view()
        url = view.url().toString() if view else ""
        saved = any(item.get("url") == url for item in self.bookmarks)
        self._set_button_icon(self.bookmark_button, "star-filled" if saved else "star")
        self.bookmark_button.setToolTip("Lesezeichen entfernen (Strg+D)" if saved else "Lesezeichen hinzufügen (Strg+D)")

    def _load_bookmarks(self) -> list[dict[str, str]]:
        try:
            data = json.loads(self.bookmarks_path.read_text(encoding="utf-8"))
            return [x for x in data if isinstance(x, dict) and x.get("url")]
        except (OSError, ValueError, TypeError):
            return []

    def _save_bookmarks(self) -> None:
        try:
            self.bookmarks_path.parent.mkdir(parents=True, exist_ok=True)
            self.bookmarks_path.write_text(json.dumps(self.bookmarks, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            self.statusBar().showMessage("Lesezeichen konnten nicht gespeichert werden.", 3500)

    def show_bookmarks_menu(self) -> None:
        menu = QMenu(self)
        if not self.bookmarks:
            action = menu.addAction("Noch keine Lesezeichen")
            action.setEnabled(False)
        else:
            for item in self.bookmarks:
                action = menu.addAction(item.get("title", item["url"]))
                action.setToolTip(item["url"])
                action.triggered.connect(lambda _checked=False, u=item["url"]: self.open_bookmark(u))
        menu.addSeparator()
        menu.addAction("Aktuelle Seite als Lesezeichen", self.toggle_bookmark)
        menu.exec(self.more_button.mapToGlobal(QPoint(0, self.more_button.height())))

    def show_history_menu(self) -> None:
        menu = QMenu(self)
        view = self.current_view()
        entries = []
        if view:
            history = view.history()
            items = history.items()
            entries = [(item.title() or item.url().toString(), item.url().toString()) for item in items[-20:]]
        if not entries:
            action = menu.addAction("Noch kein Verlauf")
            action.setEnabled(False)
        else:
            for title, url in reversed(entries):
                action = menu.addAction(title[:60])
                action.setToolTip(url)
                action.triggered.connect(lambda _checked=False, u=url: self.open_bookmark(u))
        menu.exec(self.more_button.mapToGlobal(QPoint(0, self.more_button.height())))

    def open_bookmark(self, url: str) -> None:
        view = self.current_view()
        if view:
            self.navigate_view(view, url)

    def show_theme_menu(self) -> None:
        self.theme_menu.exec(self.theme_button.mapToGlobal(QPoint(0, self.theme_button.height())))

    def show_more_menu(self) -> None:
        self.more_menu.exec(self.more_button.mapToGlobal(QPoint(0, self.more_button.height())))

    def _download_requested(self, download: QWebEngineDownloadRequest) -> None:
        suggested = download.suggestedFileName() or "download"
        initial = str(Path.home() / "Downloads" / suggested)
        filename, _ = QFileDialog.getSaveFileName(self, "Download speichern", initial)
        if not filename:
            download.cancel()
            return
        target = Path(filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        download.setDownloadDirectory(str(target.parent))
        download.setDownloadFileName(target.name)
        self._track_download(download, target)
        download.accept()

    def _track_download(self, download: QWebEngineDownloadRequest, target: Path) -> None:
        """Zeigt Fortschritt und Ergebnis eines Downloads als Hinweiskarte."""
        states = QWebEngineDownloadRequest.DownloadState
        card = {"toast": self.toasts.show(target.name, "Download gestartet …", progress=0, timeout_ms=0), "percent": -1}
        card["toast"].destroyed.connect(lambda: card.update(toast=None))

        self._active_downloads += 1

        def progressed() -> None:
            toast, total = card["toast"], download.totalBytes()
            if toast is None or toast.closing or download.state() != states.DownloadInProgress:
                return
            percent = int(download.receivedBytes() * 100 / total) if total > 0 else 0
            if percent == card["percent"] and total > 0:
                return
            card["percent"] = percent
            received = download.receivedBytes() / 1048576
            detail = f"{received:.1f} von {total / 1048576:.1f} MB" if total > 0 else f"{received:.1f} MB geladen"
            toast.set_content(
                target.name, detail.replace(".", ","), progress=percent, action=("Abbrechen", download.cancel), timeout_ms=0
            )

        def changed(state) -> None:
            if state == states.DownloadInProgress and card.get("ended"):  # nach einer Unterbrechung fortgesetzt
                card["ended"] = False
                self._active_downloads += 1
            if self._closing or state not in (states.DownloadCompleted, states.DownloadInterrupted, states.DownloadCancelled):
                return
            if not card.get("ended"):
                card["ended"] = True
                self._active_downloads -= 1
            if state == states.DownloadCompleted:
                content, options = "Download fertig", {
                    "action": ("Ordner öffnen", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))),
                    "timeout_ms": 8000,
                }
            elif state == states.DownloadCancelled:
                content, options = "Download abgebrochen", {"timeout_ms": 3500}
            else:
                content, options = f"Download fehlgeschlagen: {download.interruptReasonString()}", {"timeout_ms": 10000}
            toast = card["toast"]
            if toast is None or toast.closing:  # weggeklickt: das Ergebnis trotzdem melden
                self.toasts.show(target.name, content, **options)
            else:
                toast.set_content(target.name, content, **options)

        download.receivedBytesChanged.connect(progressed)
        download.stateChanged.connect(changed)

    def open_download_folder(self) -> None:
        path = Path.home() / "Downloads"
        path.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _on_extension_installed(self, extension) -> None:
        """Persist the requested state, then enable it after Qt leaves its install callback."""
        try:
            if not extension.isInstalled() or not extension.isLoaded():
                reason = str(extension.error() or "Erweiterung wurde nicht korrekt geladen.")
                self.statusBar().showMessage(f"Add-on-Installation fehlgeschlagen: {reason}", 8000)
                return
            name = extension_name_from_info(extension)
            key = extension_key_from_name(name)
            enabled = False if key == "ublock-origin-lite" else True
            self.settings.extensions_enabled[key] = enabled
            if key == "ublock-origin-lite":
                self.settings.ubol_enabled = enabled
            self._save_settings()
            QTimer.singleShot(
                0,
                lambda ext=extension, state=enabled, label=name: self._activate_installed_extension(
                    ext, state, label
                ),
            )
        except Exception as exc:  # noqa: BLE001
            self.statusBar().showMessage(f"Add-on konnte nicht vorbereitet werden: {exc}", 8000)

    def _activate_installed_extension(self, extension, enabled: bool, name: str) -> None:
        """Activate outside installFinished to avoid mutating Qt's manager during its callback."""
        try:
            if self.extension_manager is None or not extension.isLoaded():
                self.statusBar().showMessage(f"{name} ist geladen, aber noch nicht bereit.", 6000)
                return
            self.extension_manager.setExtensionEnabled(extension, bool(enabled))
            self.statusBar().showMessage(
                f"{name} wurde installiert und {'aktiviert' if enabled else 'deaktiviert'}.", 5000
            )
            QTimer.singleShot(200, self._sync_extension_states)
        except Exception as exc:  # noqa: BLE001
            self.statusBar().showMessage(f"{name} konnte nicht aktiviert werden: {exc}", 8000)

    def _sync_extension_states(self) -> None:
        """Restore each add-on's persisted enabled state; Qt loads installed extensions disabled."""
        if self.extension_manager is None:
            return
        try:
            for extension in self.extension_manager.extensions():
                if not extension.isLoaded():
                    continue
                extension_name = extension_name_from_info(extension)
                key = extension_key_from_name(extension_name)
                if not key or is_builtin_extension(extension_name):
                    continue
                if key == "ublock-origin-lite":
                    enabled = False
                else:
                    enabled = bool(self.settings.extensions_enabled.get(key, False))
                if bool(extension.isEnabled()) != enabled:
                    self.extension_manager.setExtensionEnabled(extension, enabled)
        except (AttributeError, RuntimeError):
            return

    def set_extension_enabled(self, extension, enabled: bool) -> None:
        if self.extension_manager is None:
            raise RuntimeError("Qt WebEngine unterstützt in diesem Build keine Erweiterungen.")
        name = extension_name_from_info(extension)
        key = extension_key_from_name(name)
        if key == "ublock-origin-lite":
            raise RuntimeError(
                "uBlock Origin Lite wird in dieser Nexlori-Version nicht als funktionsfähig unterstützt. "
                "Verwende den eingebauten Nexlori Shield."
            )
        self.extension_manager.setExtensionEnabled(extension, bool(enabled))
        self.settings.extensions_enabled[key] = bool(enabled)
        self._save_settings()
        self.statusBar().showMessage(f"{name}: {'aktiviert' if enabled else 'deaktiviert'}", 3000)

    def show_extensions_manager(self, initial: str | None = None) -> None:
        if self.extension_manager is None:
            QMessageBox.warning(
                self, "Add-ons nicht verfügbar",
                "Browser-Erweiterungen erfordern Qt WebEngine 6.10 oder neuer.",
            )
            return
        try:
            from .extensions_ui import ExtensionsDialog
            dialog = ExtensionsDialog(self, self)
            if initial == "zip":
                QTimer.singleShot(0, dialog.install_zip)
            elif initial == "folder":
                QTimer.singleShot(0, dialog.install_folder)
            dialog.exec()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Add-ons", f"Der Add-on-Manager konnte nicht geöffnet werden: {exc}")

    def show_settings(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Nexlori · Einstellungen")
        dialog.setMinimumWidth(560)
        root = QVBoxLayout(dialog)
        intro = QLabel(
            "Hier verwaltest du Datenschutz, Website-Darstellung, Updates und das Verhalten von Nexlori.",
            dialog,
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        form = QFormLayout()
        theme_css = QCheckBox("Website-Farbschema unterstützen (Website-CSS bleibt erhalten)", dialog)
        theme_css.setChecked(self.settings.adapt_page_theme)
        shield = QCheckBox("Nexlori Shield: Werbung und Tracker blockieren", dialog)
        shield.setChecked(self.settings.adblock_enabled)
        shield_cosmetic = QCheckBox("Werbeflächen ausblenden und YouTube-Werbung überspringen", dialog)
        shield_cosmetic.setChecked(self.settings.adblock_cosmetic)
        updates = QCheckBox("Automatisch nach Updates suchen (beim Start und alle 6 Stunden)", dialog)
        updates.setChecked(self.settings.auto_update_check)
        auto_install = QCheckBox("Updates automatisch herunterladen und beim Beenden installieren", dialog)
        auto_install.setChecked(self.settings.auto_update_install)
        auto_install.setEnabled(updates.isChecked())
        updates.toggled.connect(auto_install.setEnabled)
        update_center = QPushButton("Update-Center öffnen …", dialog)
        update_center.clicked.connect(lambda: (dialog.accept(), QTimer.singleShot(0, self.check_for_updates)))
        restore_session = QCheckBox("Offene Tabs beim nächsten Start wiederherstellen", dialog)
        restore_session.setChecked(self.settings.restore_session)
        restore_session.setToolTip("Nach einem Update-Neustart kommen deine Tabs immer zurück, auch ohne diese Option.")
        popups = QCheckBox("Website-Pop-ups und neue Fenster erlauben", dialog)
        popups.setChecked(self.settings.allow_web_popups)
        background = QCheckBox("Beim Schließen in den Infobereich minimieren (Nexlori bleibt aktiv)", dialog)
        background.setChecked(self.settings.background_on_close)
        background.setToolTip("Klicke im Nexlori-Symbol im Infobereich auf „Beenden“, um den Browser vollständig zu schließen.")

        zoom = QDoubleSpinBox(dialog)
        zoom.setRange(0.5, 3.0)
        zoom.setSingleStep(0.1)
        zoom.setSuffix("×")
        zoom.setValue(float(self.settings.page_zoom))

        memory_saver = QCheckBox("Inaktive Tabs automatisch entladen (spart RAM)", dialog)
        memory_saver.setChecked(self.settings.memory_saver)
        search_engine = QComboBox(dialog)
        providers = SEARCH_PROVIDERS
        for label, template in providers.items():
            search_engine.addItem(label, template)
        selected = search_engine.findData(self.settings.search_url)
        if selected < 0:
            selected = next(
                (
                    i for i in range(search_engine.count())
                    if self.settings.search_url.startswith(str(search_engine.itemData(i)).split("{")[0])
                ),
                0,
            )
        search_engine.setCurrentIndex(max(0, selected))

        animations = QComboBox(dialog)
        for label, value in (("Voll – fließende Farben und weiche Übergänge", "full"),
                             ("Reduziert – nur kurze Übergänge", "reduced"), ("Aus", "off")):
            animations.addItem(label, value)
        animations.setCurrentIndex(max(0, animations.findData(self.settings.animations)))
        titlebar = QCheckBox("Eigene Titelleiste in Theme-Farben (Neustart nötig)", dialog)
        titlebar.setChecked(self.settings.custom_titlebar)
        form.addRow("Animationen", animations)
        form.addRow("Speicher", memory_saver)
        form.addRow("Fenster", titlebar)
        form.addRow("Website-Farben", theme_css)
        form.addRow("Werbe- und Trackerschutz", shield)
        form.addRow("", shield_cosmetic)
        form.addRow("Updates", updates)
        form.addRow("", auto_install)
        form.addRow("", update_center)
        form.addRow("Sitzung", restore_session)
        form.addRow("Pop-ups", popups)
        form.addRow("Hintergrundbetrieb", background)
        form.addRow("Standard-Zoom", zoom)
        form.addRow("Suchmaschine", search_engine)
        root.addLayout(form)

        actions = QHBoxLayout()
        addons = QPushButton("Add-ons …", dialog)
        addons.clicked.connect(lambda: (dialog.accept(), QTimer.singleShot(0, self.show_addons_center)))
        shop = QPushButton("Theme-Shop …", dialog)
        shop.clicked.connect(lambda: (dialog.accept(), QTimer.singleShot(0, self.show_theme_shop)))
        toolbar = QPushButton("Browserleiste anpassen …", dialog)
        toolbar.clicked.connect(lambda: (dialog.accept(), QTimer.singleShot(0, self.customize_toolbar)))
        default_browser = QPushButton("Standardbrowser …", dialog)
        default_browser.clicked.connect(lambda: (dialog.accept(), QTimer.singleShot(0, self.set_as_default_browser)))
        actions.addWidget(addons)
        actions.addWidget(shop)
        actions.addWidget(toolbar)
        actions.addWidget(default_browser)
        root.addLayout(actions)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        root.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        self.settings.adapt_page_theme = theme_css.isChecked()
        self.settings.auto_update_check = updates.isChecked()
        self.settings.auto_update_install = auto_install.isChecked()
        self.settings.restore_session = restore_session.isChecked()
        shield_changed = (
            shield.isChecked() != self.settings.adblock_enabled
            or shield_cosmetic.isChecked() != self.settings.adblock_cosmetic
        )
        self.settings.adblock_enabled = shield.isChecked()
        self.settings.adblock_cosmetic = shield_cosmetic.isChecked()
        self.adblock.set_enabled(self.settings.adblock_enabled)
        self._refresh_shield_script()
        self._shield_state = None
        self._refresh_shield_button()
        if shield_changed:
            self.reload_current()
        self.settings.memory_saver = memory_saver.isChecked()
        self.settings.allow_web_popups = popups.isChecked()
        self.settings.background_on_close = background.isChecked()
        self.settings.page_zoom = float(zoom.value())
        self.settings.search_url = canonical_search_url(str(search_engine.currentData()))
        self.settings.animations = str(animations.currentData())
        self.motion = Motion(self.settings.animations)
        self._apply_motion_look()
        self.accent_line.set_flow(self.motion.continuous)
        titlebar_changed = titlebar.isChecked() != self.settings.custom_titlebar
        self.settings.custom_titlebar = titlebar.isChecked()
        self._refresh_page_theme_script()
        self._sync_extension_states()
        self._refresh_open_start_pages()
        self._save_settings()
        for index in range(self.tabs.count()):
            view = self.tabs.widget(index)
            if isinstance(view, QWebEngineView):
                view.setZoomFactor(self.settings.page_zoom)
                self.apply_page_theme(view)
        self.statusBar().showMessage("Einstellungen gespeichert.", 3000)
        if titlebar_changed:
            QMessageBox.information(
                self, "Titelleiste",
                "Die Änderung der Titelleiste wird nach dem nächsten Start von Nexlori wirksam.",
            )

    def set_as_default_browser(self) -> None:
        """Register Nexlori with Windows and open the system-controlled default-app chooser."""
        if os.name != "nt":
            QMessageBox.information(self, "Standardbrowser", "Diese Funktion wird derzeit nur unter Windows unterstützt.")
            return
        executable = sys.executable if getattr(sys, "frozen", False) else None
        try:
            from .default_browser import default_browser_settings_uri, register_windows_browser
            if not register_windows_browser(executable):
                QMessageBox.information(
                    self, "Standardbrowser",
                    "Bitte starte die installierte Nexlori-Windows-Version. Danach kannst du Nexlori hier als "
                    "Standardbrowser auswählen.",
                )
                return
            QDesktopServices.openUrl(QUrl(default_browser_settings_uri()))
            QMessageBox.information(
                self, "Standardbrowser",
                "Die Windows-Einstellungen wurden geöffnet. Wähle dort Nexlori für HTTP- und HTTPS-Links aus "
                "und bestätige die Auswahl. Windows muss die Änderung selbst bestätigen.",
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Standardbrowser", f"Nexlori konnte nicht registriert werden: {exc}")

    def _handle_site_permission(self, permission: QWebEnginePermission) -> None:
        """Ask before a website can use the microphone, camera or browser notifications."""
        try:
            if not permission.isValid():
                permission.deny()
                return
            origin = permission.origin()
            scheme = origin.scheme().lower()
            host = origin.host().lower()
            local_http = scheme == "http" and host in {"localhost", "127.0.0.1", "::1"}
            if scheme != "https" and not local_http:
                permission.deny()
                return

            permission_type = permission.permissionType()
            labels = {
                QWebEnginePermission.PermissionType.MediaAudioCapture: "Mikrofon",
                QWebEnginePermission.PermissionType.MediaVideoCapture: "Kamera",
                QWebEnginePermission.PermissionType.MediaAudioVideoCapture: "Mikrofon und Kamera",
                QWebEnginePermission.PermissionType.Notifications: "Browser-Benachrichtigungen",
            }
            label = labels.get(permission_type)
            if label is None:
                permission.deny()
                return

            answer = QMessageBox.question(
                self,
                "Website-Berechtigung",
                f"{origin.toString()} möchte Zugriff auf {label}.\n\n"
                "Nur erlauben, wenn du diese Website kennst und die Funktion gerade benötigst.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                permission.grant()
            else:
                permission.deny()
        except (AttributeError, RuntimeError):
            try:
                permission.deny()
            except RuntimeError:
                pass

    def _offer_save_credentials(self, view: QWebEngineView, username: str, password: str) -> None:
        """Ask before saving a password submitted through a secure, same-origin login form."""
        if self._credential_prompt_open or self.tabs.indexOf(view) < 0:
            self._resume_pending_login(view)
            return
        current = view.url()
        if current.scheme().lower() != "https" or not current.host() or not username.strip() or not password:
            self._resume_pending_login(view)
            return
        self._credential_prompt_open = True
        site = f"{current.scheme()}://{current.host()}"
        try:
            answer = QMessageBox.question(
                self, "Passwort sichern?",
                f"Nexlori hat eine Anmeldung bei {current.host()} erkannt.\n\n"
                "Möchtest du Benutzername und Passwort in deinem verschlüsselten lokalen Tresor speichern?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                from .password_vault_ui import save_login_credentials
                saved = save_login_credentials(
                    self, self.settings_path.parent / "password-vault.json",
                    site=site, username=username[:1024], password=password[:4096],
                )
                if saved:
                    self.statusBar().showMessage("Anmeldedaten wurden verschlüsselt gespeichert.", 4000)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Passwort-Tresor", f"Anmeldedaten konnten nicht gespeichert werden: {exc}")
        finally:
            self._credential_prompt_open = False
            self._resume_pending_login(view)

    def _resume_pending_login(self, view: QWebEngineView) -> None:
        """Continue the form submit after the save prompt, whether the user saves or skips."""
        if self.tabs.indexOf(view) < 0:
            return
        try:
            view.page().runJavaScript(
                "if (typeof window.__nexloriResumePendingLogin === 'function') "
                "window.__nexloriResumePendingLogin();"
            )
        except RuntimeError:
            pass

    def show_spotify_popup(self) -> None:
        try:
            from .spotify_popup import SpotifyPopup
            if self._spotify_popup is None:
                self._spotify_popup = SpotifyPopup(self.profile, self)
                self._spotify_popup.destroyed.connect(lambda: setattr(self, "_spotify_popup", None))
            self._spotify_popup.show()
            self._spotify_popup.raise_()
            self._spotify_popup.activateWindow()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Spotify Mini-Player", f"Der Mini-Player konnte nicht geöffnet werden: {exc}")

    def show_password_manager(self) -> None:
        try:
            from .password_vault_ui import open_password_manager
            view = self.current_view()
            site = ""
            if view:
                current = view.url()
                if current.scheme() in {"http", "https"} and current.host():
                    site = f"{current.scheme()}://{current.host()}"
            open_password_manager(self, self.settings_path.parent / "password-vault.json", default_site=site)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Passwortmanager", f"Der Passwortmanager konnte nicht geöffnet werden: {exc}")

    # ------------------------------------------------------------------ Nexlori Shield
    def _refresh_shield_script(self) -> None:
        """Kosmetischer Filter und YouTube-Werbung-Überspringen für jedes neue Dokument."""
        scripts = self.profile.scripts()
        if self._shield_script is not None:
            try:
                scripts.remove(self._shield_script)
            except (RuntimeError, TypeError):
                pass
            self._shield_script = None
        if not (self.settings.adblock_enabled and self.settings.adblock_cosmetic):
            return
        script = QWebEngineScript()
        script.setName("NexloriShield")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        # Eigene Welt: Websites können den Filter weder sehen noch abschalten.
        script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
        script.setRunsOnSubFrames(True)
        script.setSourceCode(build_cosmetic_script(allowlisted_hosts=self.settings.adblock_allowlist))
        scripts.insert(script)
        self._shield_script = script

    def _load_shield_lists(self) -> None:
        """Gespeicherte Filterlisten laden und veraltete im Hintergrund erneuern."""
        active = [item for item in self.settings.adblock_lists]
        try:
            self.adblock.set_extra_domains(self.filter_store.domains(active))
        except OSError:
            pass
        if self.settings.adblock_enabled:
            stale = self.filter_store.needs_refresh(active)
            if stale:
                self._start_filter_update(stale, interactive=False)

    def _start_filter_update(self, list_ids: list[str], *, interactive: bool) -> None:
        if self._filter_worker is not None and self._filter_worker.isRunning():
            return
        worker = FilterListWorker(list_ids, list(self.settings.adblock_lists), self.filter_store, self)
        worker.finished.connect(lambda w=worker, i=interactive: self._on_filter_update_finished(w, i))
        self._filter_worker = worker
        if interactive:
            self.statusBar().showMessage("Shield-Filterlisten werden aktualisiert …", 4000)
        worker.start()

    def _on_filter_update_finished(self, worker: FilterListWorker, interactive: bool) -> None:
        data = worker.result_data
        self._filter_worker = None
        worker.deleteLater()
        self.adblock.set_extra_domains(data.get("domains") or set())
        if interactive:
            if data["errors"]:
                QMessageBox.warning(self, "Nexlori Shield", "\n".join(data["errors"]))
            else:
                self.statusBar().showMessage(
                    f"Shield-Filterlisten aktualisiert · {self.adblock.domain_count:,} Domains".replace(",", "."), 5000
                )

    def _current_site(self) -> str:
        view = self.current_view()
        if view is None:
            return ""
        url = view.url()
        return host_of(url.toString()) if url.scheme() in {"http", "https"} else ""

    def _refresh_shield_button(self) -> None:
        if self._closing or not hasattr(self, "shield_button"):
            return
        site = self._current_site()
        paused = bool(site) and self.adblock.is_allowlisted(site)
        active = self.settings.adblock_enabled and not paused
        count = self.adblock.blocked_for_site(site) if site and active else 0
        color = self.theme.accent if active else _mix_hex(self.theme.fg, self.theme.surface, 0.45)
        key = (active, count, color)
        if getattr(self, "_shield_state", None) == key:
            return
        self._shield_state = key
        self.shield_button.setIcon(_line_icon("shield" if active else "shield-off", color))
        self.shield_button.setText(str(count) if count else "")
        if not self.settings.adblock_enabled:
            tip = "Nexlori Shield ist ausgeschaltet"
        elif paused:
            tip = f"Nexlori Shield pausiert auf {site}"
        else:
            tip = f"Nexlori Shield: {count} Werbe- und Tracker-Anfragen auf dieser Website blockiert"
        self.shield_button.setToolTip(tip)

    def show_shield_menu(self) -> None:
        site = self._current_site()
        menu = QMenu(self)
        header = menu.addAction(
            f"{self.adblock.blocked_total:,} Anfragen in dieser Sitzung blockiert".replace(",", ".")
        )
        header.setEnabled(False)
        if site:
            site_count = menu.addAction(f"{self.adblock.blocked_for_site(site)} auf {site}")
            site_count.setEnabled(False)
        menu.addSeparator()
        enabled = menu.addAction("Werbeblocker aktiv")
        enabled.setCheckable(True)
        enabled.setChecked(self.settings.adblock_enabled)
        enabled.toggled.connect(self.set_adblock_enabled)
        if site:
            paused = self.adblock.is_allowlisted(site)
            pause = menu.addAction(f"Auf {site} pausieren")
            pause.setCheckable(True)
            pause.setChecked(paused)
            pause.setEnabled(self.settings.adblock_enabled)
            pause.toggled.connect(lambda state, host=site: self.set_site_allowed(host, state))
        cosmetic = menu.addAction("Werbeflächen ausblenden und YouTube-Werbung überspringen")
        cosmetic.setCheckable(True)
        cosmetic.setChecked(self.settings.adblock_cosmetic)
        cosmetic.setEnabled(self.settings.adblock_enabled)
        cosmetic.toggled.connect(self.set_adblock_cosmetic)
        menu.addSeparator()
        lists_menu = menu.addMenu("Filterlisten")
        info = self.filter_store.info()
        for item in FILTER_LISTS:
            details = info.get(item.id, {})
            suffix = f" · {details.get('count', 0):,} Domains".replace(",", ".") if details.get("count") else ""
            action = lists_menu.addAction(item.label + suffix)
            action.setCheckable(True)
            action.setChecked(item.id in self.settings.adblock_lists)
            action.setToolTip(item.description)
            action.toggled.connect(lambda state, list_id=item.id: self.set_filter_list(list_id, state))
        lists_menu.addSeparator()
        lists_menu.addAction(
            "Jetzt aktualisieren",
            lambda: self._start_filter_update(list(self.settings.adblock_lists), interactive=True),
        )
        if self.settings.adblock_allowlist:
            allow_menu = menu.addMenu("Pausierte Websites")
            for host in sorted(self.settings.adblock_allowlist):
                allow_menu.addAction(f"{host} wieder schützen", lambda h=host: self.set_site_allowed(h, False))
        menu.addSeparator()
        menu.addAction("uBlock Origin Lite und weitere Add-ons …", self.show_extensions_manager)
        anchor = self.shield_button if self.shield_button.isVisible() else self.more_button
        menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))

    def set_adblock_enabled(self, enabled: bool) -> None:
        self.settings.adblock_enabled = bool(enabled)
        self.adblock.set_enabled(enabled)
        self._refresh_shield_script()
        self._save_settings()
        if enabled:
            self._load_shield_lists()
        self._shield_state = None
        self._refresh_shield_button()
        self.statusBar().showMessage(
            "Nexlori Shield ist aktiv." if enabled else "Nexlori Shield ist ausgeschaltet.", 3500
        )
        self.reload_current()

    def set_adblock_cosmetic(self, enabled: bool) -> None:
        self.settings.adblock_cosmetic = bool(enabled)
        self._refresh_shield_script()
        self._save_settings()
        self.reload_current()

    def set_site_allowed(self, host: str, allowed: bool) -> None:
        hosts = [h for h in self.settings.adblock_allowlist if h != host]
        if allowed:
            hosts.append(host)
        self.settings.adblock_allowlist = sorted(set(hosts))
        self.adblock.set_allowlist(self.settings.adblock_allowlist)
        self.adblock.reset_site(host)
        self._refresh_shield_script()
        self._save_settings()
        self._shield_state = None
        self._refresh_shield_button()
        if host == self._current_site():
            self.reload_current()

    def set_filter_list(self, list_id: str, enabled: bool) -> None:
        lists = [item for item in self.settings.adblock_lists if item != list_id]
        if enabled:
            lists.append(list_id)
        self.settings.adblock_lists = lists
        self._save_settings()
        self.adblock.set_extra_domains(self.filter_store.domains(lists))
        if enabled and self.filter_store.needs_refresh([list_id]):
            self._start_filter_update([list_id], interactive=True)

    def show_blocked_page(self, page: QWebEnginePage, url: str) -> None:
        view = QWebEngineView.forPage(page)
        if view is None or self.tabs.indexOf(view) < 0:
            return
        view._nexlori_start = False
        view._nexlori_internal = "nexlori://blocked"
        view.setHtml(error_page_html(self.theme, "blocked", url, animation=self.motion.enabled), QUrl("about:blank"))
        if view is self.current_view():
            self.address.setText(url)
            self.address.setModified(False)
            self.address.set_security("internal")

    # ------------------------------------------------------------------ Updates
    def _start_silent_update_check(self) -> None:
        if self._pending_update is not None:
            return  # ein geprüftes Update wartet bereits auf die Installation
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        self._silent_update_check = True
        self._start_update_worker("check")

    def _periodic_update_check(self) -> None:
        """Nexlori läuft oft tagelang im Infobereich – deshalb regelmäßig, nicht nur beim Start prüfen."""
        if self.settings.auto_update_check and not self._closing:
            self._start_silent_update_check()

    def show_update_center(self) -> None:
        if self._update_center is None:
            self._update_center = UpdateCenter(self)
            self._update_center.primary.connect(self._on_update_primary)
            self._update_center.whats_new.connect(lambda: (self._update_center.close(), self.show_whats_new()))
            self._update_center.set_look(self.theme, self.motion)
        self._show_update_view()
        self._update_center.show()
        self._update_center.raise_()
        self._update_center.activateWindow()

    def check_for_updates(self) -> None:
        """Öffnet das Update-Center und sucht, falls nicht schon etwas läuft oder bereitliegt."""
        self.show_update_center()
        if self._pending_update is not None or (self._update_worker is not None and self._update_worker.isRunning()):
            self._silent_update_check = False
            return
        self._silent_update_check = False
        self._start_update_worker("check")

    def _set_update_view(self, state: str, **values) -> None:
        self._update_view = {**self._update_view, "error": "", **values, "state": state}
        self._show_update_view()

    def _show_update_view(self) -> None:
        """Ein Zustand, zwei Anzeigen: Knopf in der Browserleiste und Update-Center."""
        view = self._update_view
        state, percent = view["state"], int(view.get("percent") or 0)
        version = str(view.get("version") or "")
        if state == "downloading":
            self.update_button.setIcon(QIcon(ring_pixmap(24, self.theme.accent, start=0, span=360 * percent / 100)))
            self.update_button.setText(f" {percent} %")
            self.update_button.setToolTip(f"Nexlori {version} wird im Hintergrund geladen")
        elif state in ("ready", "available"):
            self.update_button.setIcon(_line_icon("update", self.theme.accent))
            self.update_button.setText(f"Update {version}")
            self.update_button.setToolTip(
                f"Nexlori {version} ist heruntergeladen und geprüft. Klicken für den Neustart."
                if state == "ready" else f"Nexlori {version} ist verfügbar"
            )
        self.update_button.setVisible(state in ("downloading", "ready", "available"))
        self.install_update_action.setVisible(state == "ready")
        self.install_update_action.setText(f"Update {version} installieren und neu starten")
        if self._update_center is None:
            return
        on_exit = (
            " Sonst wird es installiert, sobald du das Fenster schließt." if self.settings.auto_update_install else ""
        )
        texts = {
            "idle": (f"Nexlori {APP_VERSION}", "Hier siehst du, ob eine neue Version bereitsteht.", "Nach Updates suchen"),
            "checking": ("Suche nach Updates …", f"Du verwendest Nexlori {APP_VERSION}.", ""),
            "current": ("Alles aktuell", f"Nexlori {APP_VERSION} ist die neueste Version.", "Erneut suchen"),
            "available": (f"Nexlori {version} ist da", str(view.get("hint") or ""), str(view.get("button") or "Herunterladen")),
            "downloading": (
                f"Nexlori {version} wird geladen", "Du kannst normal weitersurfen. Danach wird die SHA-256-Prüfsumme geprüft.", "",
            ),
            "ready": (
                f"Nexlori {version} ist bereit",
                "Heruntergeladen und geprüft. Nach dem Neustart sind deine Tabs wieder da; Eingaben in Formularen gehen verloren."
                + on_exit,
                "Jetzt neu starten",
            ),
            "error": ("Das hat nicht geklappt", str(view.get("error") or "Unbekannter Fehler."), "Erneut versuchen"),
        }
        heading, detail, button = texts[state]
        self._update_center.render_state(
            state, heading, detail, button=button, percent=percent, notes=str(view.get("notes") or ""),
            last_check=describe_last_check(read_update_state(self.update_dir).get("last_check", "")),
        )

    def _start_update_worker(self, task: str, release: dict | None = None) -> None:
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        worker = UpdateWorker(task, release=release, update_dir=self.update_dir, parent=self)
        worker.finished.connect(self._on_update_worker_finished)
        worker.progress.connect(lambda percent: self._set_update_view("downloading", percent=percent))
        self._update_worker = worker
        if task == "download":
            self._set_update_view(
                "downloading", percent=0, version=str((release or {}).get("version") or ""),
                notes=str((release or {}).get("body") or ""),
            )
        elif not self._silent_update_check:
            self._set_update_view("checking")
        worker.start()

    def _restore_pending_update(self) -> None:
        """Ein früher heruntergeladenes, geprüftes Update übernehmen (oder Reste aufräumen)."""
        if self._closing or (self._update_worker is not None and self._update_worker.isRunning()):
            return  # während eines laufenden Downloads nichts aufräumen
        try:
            pending = pending_update(self.update_dir, APP_VERSION)
        except OSError:
            pending = None
        if pending is not None and can_self_update():
            self._set_pending_update(pending, announce=True)

    def _set_pending_update(self, pending: dict, *, announce: bool) -> None:
        self._pending_update = pending
        version = pending.get("version", "")
        self._set_update_view("ready", version=version)
        self.update_button.pulse()
        if not announce:
            return
        later = "Sonst wird es installiert, sobald du das Fenster schließt." if self.settings.auto_update_install else ""
        if self.isVisible():
            self.toasts.show(
                f"Nexlori {version} ist bereit", later, action=("Jetzt neu starten", self.show_update_center),
                timeout_ms=15000,
            )
        elif self.tray_icon is not None and self.tray_icon.isVisible():
            self.tray_icon.showMessage(
                "Nexlori-Update bereit", f"Version {version}. {later}", QSystemTrayIcon.MessageIcon.Information, 5000,
            )

    def _on_update_button(self) -> None:
        self.show_update_center()

    def _on_update_primary(self) -> None:
        """Der Hauptknopf im Update-Center macht immer den nächsten sinnvollen Schritt."""
        state = self._update_view["state"]
        release = self._update_view.get("release")
        if state == "ready":
            self.apply_pending_update(relaunch=True)
        elif state == "available" and release:
            if can_self_update():
                self._silent_update_check = False
                self._start_update_worker("download", release)
            else:
                target = installer_download_url(release) if os.name == "nt" else None
                QDesktopServices.openUrl(QUrl(target or str(release.get("url") or RELEASES_PAGE)))
        elif self._pending_update is not None:
            self._set_update_view("ready", version=self._pending_update.get("version", ""))
        else:
            self._silent_update_check = False
            self._start_update_worker("check")

    def _install_update_when_idle(self) -> None:
        """Installiert ein geprüftes Update, während Nexlori unbenutzt im Infobereich liegt.

        Früher wartete es auf „Beenden“. Wer das Fenster nur schließt, blieb dadurch dauerhaft auf der alten Version.
        """
        if self.isVisible() or self._closing:
            self._hidden_since = None
            return
        now = time.monotonic()
        if self._hidden_since is None:
            self._hidden_since = now
        if (
            self._pending_update is None or self._applying_update or not self.settings.auto_update_install
            or now - self._hidden_since < IDLE_INSTALL_SECONDS or self._background_work_running()
        ):
            return
        failed = read_update_state(self.update_dir).get("idle_install", "")
        version = str(self._pending_update.get("version") or "")
        if failed == version:
            return  # schon einmal erfolglos versucht: keine Neustart-Schleife, der Knopf bleibt
        try:
            write_update_state(self.update_dir, idle_install=version)
        except OSError:
            return
        self.apply_pending_update(relaunch=True, background=True)

    def _background_work_running(self) -> bool:
        """Musik, Downloads und offene Hilfsfenster werden nicht durch einen Neustart unterbrochen."""
        if self._active_downloads or (self._spotify_popup is not None and self._spotify_popup.isVisible()):
            return True
        views = [self.tabs.widget(index) for index in range(self.tabs.count())]
        if self._spotify_popup is not None:
            views.extend(self._spotify_popup.findChildren(QWebEngineView))
        return any(isinstance(view, QWebEngineView) and view.page().recentlyAudible() for view in views)

    def open_from_other_instance(self, target: str) -> None:
        """Ein zweiter Start landet hier: Fenster zeigen und gegebenenfalls den Link öffnen."""
        self._show_from_tray()
        if target.strip():
            view = self.new_tab(start_page=False)
            self.navigate_view(view, normalize_input(target, self.settings.search_url))

    def apply_pending_update(self, *, relaunch: bool, background: bool = False) -> bool:
        """Startet den Austausch der EXE. Mit ``relaunch`` beendet sich Nexlori sofort und startet neu."""
        pending = self._pending_update
        if pending is None or self._applying_update:
            return False
        try:
            started = start_windows_self_update(
                pending["path"], pending.get("url") or RELEASES_PAGE, relaunch=relaunch,
                background=background,
            )
        except Exception as exc:  # noqa: BLE001
            if relaunch and not background:
                self._set_update_view("error", error=f"Der Updater konnte nicht gestartet werden: {exc}")
                self.show_update_center()
            return False
        if not started:
            if relaunch and not background:
                QDesktopServices.openUrl(QUrl(pending.get("url") or RELEASES_PAGE))
            return False
        self._applying_update = True
        if relaunch:
            self._relaunching = True  # closeEvent merkt sich dadurch die offenen Tabs
            self.quit_application()
        return True

    def _on_update_worker_finished(self) -> None:
        worker = self._update_worker
        if worker is None:
            return
        data = dict(worker.result_data)
        self._update_worker = None
        worker.deleteLater()
        if self._closing:
            return
        silent = self._silent_update_check
        if data.get("error"):
            self._set_update_view("error", error=str(data["error"]))
            if silent and self.settings.auto_update_check:
                QTimer.singleShot(RETRY_CHECK_SECONDS * 1000, self._periodic_update_check)
            return
        if data.get("task") == "check":
            try:
                write_update_state(self.update_dir, last_check=datetime.now().isoformat(timespec="seconds"))
            except OSError:
                pass
            release = data.get("release")
            if not release:
                self._set_update_view("current")
                return
            self._offer_release(release)
        elif data.get("task") == "download":
            release = data.get("release") or {}
            self._set_pending_update({
                "version": str(release.get("version") or ""),
                "path": str(data["path"]),
                "url": str(release.get("url") or RELEASES_PAGE),
            }, announce=not (self._update_center is not None and self._update_center.isVisible()))

    def _offer_release(self, release: dict) -> None:
        """Lädt eine neue Version selbst oder bietet den passenden Weg an, falls das hier nicht geht."""
        version = str(release.get("version") or "")
        if can_self_update() and self.settings.auto_update_install:
            self._start_update_worker("download", release)
            return
        if can_self_update():
            hint, button = f"Du verwendest Nexlori {APP_VERSION}.", "Herunterladen"
        elif os.name == "nt" and installer_download_url(release):
            hint, button = (
                "Nexlori läuft gerade über Python und kann sich so nicht selbst ersetzen. "
                "Der Windows-Installer bringt dich auf die neue Version."
            ), "Installer herunterladen"
        else:
            hint, button = "Diese Nexlori-Version kann sich nicht selbst ersetzen.", "Release-Seite öffnen"
        already_shown = self._update_view.get("announced") == version
        self._set_update_view(
            "available", version=version, notes=str(release.get("body") or ""), release=release,
            hint=hint, button=button, announced=version,
        )
        center_open = self._update_center is not None and self._update_center.isVisible()
        if not already_shown and not center_open and self.isVisible():
            self.toasts.show(
                f"Nexlori {version} ist da", "", action=("Ansehen", self.show_update_center), timeout_ms=12000
            )

    def _announce_new_version(self) -> None:
        """Beim ersten Start nach einem Update kurz melden, dass es geklappt hat."""
        if self._closing:
            return
        state = read_update_state(self.update_dir)
        previous = state.get("last_version", "")
        # Bis 1.5.1 wurde keine Version gemerkt: ein vorhandenes Profil ohne Eintrag kommt aus einer älteren Version.
        updated = was_updated(previous, APP_VERSION) if previous else self._existing_profile
        if previous != APP_VERSION:
            try:
                write_update_state(self.update_dir, last_version=APP_VERSION)
            except OSError:
                return
        if updated:
            self.toasts.show(
                f"Nexlori wurde auf {APP_VERSION} aktualisiert", "", action=("Was ist neu?", self.show_whats_new),
                timeout_ms=12000,
            )

    def show_arcade(self) -> None:
        view = self.new_tab(start_page=False)
        self._show_internal_page(view, "nexlori://game")

    def show_whats_new(self) -> None:
        view = self.new_tab(start_page=False)
        self._show_internal_page(view, "nexlori://whats-new")

    def show_developer_tools(self) -> None:
        """Open Chromium DevTools for the active tab: Elements, Console, Network and Performance."""
        view = self.current_view()
        if view is None:
            return
        if self._devtools_window is not None and self._devtools_window.isVisible():
            self._devtools_window.hide()
            return
        if self._devtools_window is None:
            window = QMainWindow(self, Qt.WindowType.Window)
            window.setWindowTitle("Nexlori · Entwicklerwerkzeuge")
            window.resize(1050, 720)
            dev_view = QWebEngineView(window)
            dev_page = QWebEnginePage(self.profile, dev_view)
            dev_view.setPage(dev_page)
            window.setCentralWidget(dev_view)
            self._devtools_window = window
            self._devtools_view = dev_view
        try:
            view.page().setDevToolsPage(self._devtools_view.page())
            self._devtools_window.setWindowTitle(
                f"Nexlori · Entwicklerwerkzeuge — {view.title() or view.url().host() or 'Tab'}"
            )
            self._devtools_window.show()
            self._devtools_window.raise_()
            self._devtools_window.activateWindow()
        except (AttributeError, RuntimeError) as exc:
            QMessageBox.warning(self, "Entwicklerwerkzeuge", f"DevTools konnten nicht geöffnet werden: {exc}")

    def show_browser_information(self) -> None:
        """Show useful runtime, profile, renderer and page diagnostics without secrets."""
        view = self.current_view()
        page = view.page() if view else None
        user_agent = self.profile.httpUserAgent()
        match = re.search(r"(?:Chrome|Chromium)/([^\s]+)", user_agent)
        try:
            process_id = (
                str(page.renderProcessPid())
                if page is not None and hasattr(page, "renderProcessPid")
                else "nicht verfügbar"
            )
        except (RuntimeError, TypeError):
            process_id = "nicht verfügbar"
        if view:
            page_url = view.url()
            if page_url.scheme().lower() in {"http", "https"}:
                current_url = f"{page_url.scheme()}://{page_url.host()}"
                explicit_port = page_url.port(-1)
                if explicit_port >= 0:
                    current_url += f":{explicit_port}"
                current_url += page_url.path()
            else:
                # Diagnostic exports omit query strings and fragments, which can contain session tokens.
                current_url = page_url.toString().split("?", 1)[0].split("#", 1)[0]
        else:
            current_url = "—"
        current_title = view.title() if view else "—"
        info = (
            f"Nexlori: {APP_VERSION}\n"
            f"Qt: {qVersion()}\nPySide6: {PYSIDE_VERSION}\nPython: {platform.python_version()}\n"
            f"Betriebssystem: {platform.platform()}\nArchitektur: {platform.machine()}\n"
            f"Chromium aus User-Agent: {match.group(1) if match else 'nicht eindeutig erkannt'}\n"
            f"Renderer-Prozess-ID: {process_id}\nTabs geöffnet: {self.tabs.count()}\n"
            f"Aktueller Titel: {current_title}\nAktuelle URL: {current_url}\n"
            f"Profilordner: {self.storage_dir}\nCache-Ordner: {self.cache_dir}\n"
            f"Einstellungen: {self.settings_path}\nLesezeichen: {len(self.bookmarks)}\n"
            f"Nexlori Shield aktiv: {'Ja' if self.settings.adblock_enabled else 'Nein'} "
            f"({self.adblock.domain_count} Filterdomains, {self.adblock.blocked_total} Anfragen blockiert)\n"
            f"Automatische Update-Installation: {'Ja' if self.settings.auto_update_install else 'Nein'}\n"
            f"uBlock Origin Lite aktiviert: {'Ja' if self.settings.ubol_enabled else 'Nein'}\n"
            f"Speichersparmodus: {'Ja' if self.settings.memory_saver else 'Nein'}\n"
            f"Hintergrundbetrieb beim Schließen: {'Ja' if self.settings.background_on_close else 'Nein'}\n"
            f"User-Agent: {user_agent}\n"
        )
        dialog = QDialog(self)
        dialog.setWindowTitle("Nexlori · Browser-Diagnose")
        dialog.resize(760, 560)
        layout = QVBoxLayout(dialog)
        intro = QLabel(
            "Technische Informationen für die Fehlersuche. Passwörter und Inhalte des Tresors werden nicht angezeigt.",
            dialog,
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        text = QPlainTextEdit(dialog)
        text.setReadOnly(True)
        text.setPlainText(info)
        layout.addWidget(text, 1)
        actions = QHBoxLayout()
        copy_button = QPushButton("Informationen kopieren", dialog)
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(info))
        folder_button = QPushButton("Datenordner öffnen", dialog)
        folder_button.clicked.connect(self.open_data_folder)
        close_button = QPushButton("Schließen", dialog)
        close_button.clicked.connect(dialog.accept)
        actions.addWidget(copy_button)
        actions.addWidget(folder_button)
        actions.addStretch(1)
        actions.addWidget(close_button)
        layout.addLayout(actions)
        dialog.exec()

    def open_data_folder(self) -> None:
        self.settings_path.parent.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.settings_path.parent)))

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "Über Nexlori",
            f"<h3>Nexlori {APP_VERSION}</h3><p>Dein Web. Dein Look.</p>"
            "<p>Chromium-WebEngine für moderne Websites, mit lokalen Themes, Spotify Mini-Player und einem verschlüsselten Passwortmanager.</p>"
            "<p>Updates werden von GitHub Releases bezogen und vor dem Ersetzen der EXE per SHA-256 geprüft.</p>"
            f'<p>💬 <a href="{DISCORD_URL}">Nexlori auf Discord</a></p>',
        )

    # ------------------------------------------------------------------ Interne nexlori://-Links
    def _internal_page_html(self, label: str) -> str | None:
        if label == "nexlori://game":
            return game_page_html(self.theme, load_scores(self.arcade_path), motion=self.motion.mode)
        if label == "nexlori://addons":
            return addons_page_html(self.theme, animation=self.motion.enabled)
        if label == "nexlori://home-network":
            return home_network_page_html(self.theme, animation=self.motion.enabled)
        if label == "nexlori://whats-new":
            return whats_new_page_html(self.theme, APP_VERSION, animation=self.motion.enabled)
        return None

    def _show_internal_page(self, view: QWebEngineView, label: str) -> None:
        html = self._internal_page_html(label)
        if html is None:
            return
        view._nexlori_start = False
        view._nexlori_internal = label
        view.setHtml(html, QUrl("about:blank"))
        if view is self.current_view():
            if label == "nexlori://game":
                view.setFocus()  # die Pfeiltasten sollen sofort das Spiel steuern
            self.address.setText(label)
            self.address.setModified(False)
            self.address.set_security("internal")

    def save_arcade_score(self, page: QWebEnginePage, message: str) -> None:
        """Rekorde nimmt Nexlori nur von der eigenen Spielseite an, nicht von Websites."""
        view = QWebEngineView.forPage(page)
        if view is None or getattr(view, "_nexlori_internal", None) != "nexlori://game":
            return
        if view.url().toString() not in ("", "about:blank"):
            return
        try:
            record_score(self.arcade_path, message)
        except OSError:
            self.statusBar().showMessage("Der Rekord konnte nicht gespeichert werden.", 3000)

    def handle_internal_url(
        self, page: QWebEnginePage, url: QUrl, *, allow_from_address_bar: bool = False
    ) -> None:
        """Verarbeitet interne Nexlori-Routen: Adressleisteneingaben und vertrauenswürdige Nexlori-Seiten sind erlaubt."""
        view = QWebEngineView.forPage(page)
        trusted = view is not None and (
            allow_from_address_bar
            or (
                (getattr(view, "_nexlori_start", False) or getattr(view, "_nexlori_internal", None))
                and view.url().toString() in ("", "about:blank")
            )
        )
        if not trusted:
            self.statusBar().showMessage("Interne Nexlori-Links funktionieren nur auf Nexlori-Seiten.", 4000)
            return
        route = (url.host() + url.path()).rstrip("/")
        query = QUrlQuery(url)
        if route == "settings":
            self.show_settings()
        elif route == "game":
            self._show_internal_page(view, "nexlori://game")
        elif route == "addons":
            self._show_internal_page(view, "nexlori://addons")
        elif route == "addons/builtin":
            self.show_addons_center()
        elif route in ("addons/manage", "addons/install-zip", "addons/install-folder"):
            self.show_extensions_manager({"addons/install-zip": "zip", "addons/install-folder": "folder"}.get(route))
        elif route == "whats-new":
            self._show_internal_page(view, "nexlori://whats-new")
        elif route == "home-network":
            self._show_internal_page(view, "nexlori://home-network")
        elif route == "home-network/open":
            try:
                target = normalize_home_target(query.queryItemValue("target", QUrl.ComponentFormattingOption.FullyDecoded))
            except ValueError as exc:
                self.statusBar().showMessage(str(exc), 6000)
                return
            self.navigate_view(view, target)
        elif route == "browser/home":
            self.go_home()
        elif route == "browser/retry":
            target = query.queryItemValue("url", QUrl.ComponentFormattingOption.FullyDecoded)
            if urlsplit(target).scheme.lower() in {"http", "https"}:
                self.navigate_view(view, target)
        elif route == "community/discord":
            self.open_discord()
        else:
            self.statusBar().showMessage("Unbekannter Nexlori-Link.", 4000)

    # ------------------------------------------------------------------ Navigation: Saubere Links & HTTPS bevorzugen
    def rewrite_navigation(self, page: QWebEnginePage, url: QUrl, navigation_type) -> str | None:
        """Gibt eine geänderte Zieladresse zurück, wenn ein Add-on (Saubere Links, HTTPS bevorzugen) eingreift."""
        kinds = QWebEnginePage.NavigationType
        if navigation_type not in (kinds.NavigationTypeLinkClicked, kinds.NavigationTypeTyped):
            return None
        text = url.toString()
        target = text
        addons = self.settings.builtin_addons
        if is_enabled(addons, "clean-urls"):
            target = strip_tracking_params(target)
        if (
            is_enabled(addons, "https-first")
            and url.scheme().lower() == "http"
            and (url.host() or "").lower() not in self._http_allowed_hosts
        ):
            upgraded = upgrade_to_https(target)
            if upgraded:
                page._https_origin = target
                target = upgraded
        return target if target != text else None

    def _offer_http_fallback(self, view: QWebEngineView, origin: str) -> None:
        if self.tabs.indexOf(view) < 0 or self._closing:
            return
        host = urlsplit(origin).hostname or origin
        answer = QMessageBox.question(
            self, "HTTPS nicht verfügbar",
            f"„{host}“ unterstützt kein HTTPS oder ist nicht erreichbar.\n\n"
            "Seite trotzdem unverschlüsselt (HTTP) öffnen? Eingaben auf dieser Seite könnten von Dritten mitgelesen werden.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._http_allowed_hosts.add(host.lower())
            view.setUrl(QUrl(origin))

    # ------------------------------------------------------------------ Eingebaute Add-ons
    def _refresh_addons_script(self) -> None:
        """Setzt das Skript aller aktiven Seiten-Add-ons neu (wird bei jedem neuen Dokument eingesetzt)."""
        scripts = self.profile.scripts()
        if self._addons_script is not None:
            try:
                scripts.remove(self._addons_script)
            except (RuntimeError, TypeError):
                pass
            self._addons_script = None
        source = build_addons_script(self.settings.builtin_addons, accent=self.theme.accent, bg=self.theme.bg)
        if not source:
            return
        script = QWebEngineScript()
        script.setName("NexloriAddons")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.ApplicationWorld)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(source)
        scripts.insert(script)
        self._addons_script = script

    def set_builtin_addon(self, addon_id: str, enabled: bool) -> None:
        self.settings.builtin_addons[addon_id] = bool(enabled)
        self._save_settings()
        self._refresh_addons_script()
        self._refresh_tools_menu()
        addon = next((a for a in ADDONS if a.id == addon_id), None)
        view = self.current_view()
        if addon is not None and addon.kind == "script" and view is not None and not getattr(view, "_nexlori_start", False):
            view.reload()
        if addon_id == "tab-sleep" and not enabled:
            for index in range(self.tabs.count()):
                widget = self.tabs.widget(index)
                if isinstance(widget, QWebEngineView):
                    self._wake_view(widget)

    def set_tab_sleep_minutes(self, minutes: int) -> None:
        self.settings.tab_sleep_minutes = int(minutes)
        self._save_settings()

    def show_addons_center(self) -> None:
        from .addons_ui import AddonsDialog
        AddonsDialog(self, self).exec()

    def _refresh_tools_menu(self) -> None:
        self.tools_menu.clear()
        labels = {"reader": "Lesemodus", "pdf-export": "Seite als PDF speichern …", "screenshot": "Screenshot speichern …"}
        shortcuts = {"reader": "Ctrl+Alt+R", "pdf-export": "Ctrl+P", "screenshot": "Ctrl+Alt+S"}
        added = 0
        for addon_id, label in labels.items():
            if is_enabled(self.settings.builtin_addons, addon_id):
                self.tools_menu.addAction(label, lambda a=addon_id: self._run_tool(a), QKeySequence(shortcuts[addon_id]))
                added += 1
        if not added:
            action = self.tools_menu.addAction("Keine Werkzeuge aktiv (siehe Nexlori-Add-ons)")
            action.setEnabled(False)

    def _run_tool(self, addon_id: str) -> None:
        if not is_enabled(self.settings.builtin_addons, addon_id):
            return
        {"reader": self.reader_mode, "pdf-export": self.save_page_pdf, "screenshot": self.save_screenshot}[addon_id]()

    def _tool_view(self) -> QWebEngineView | None:
        view = self.current_view()
        if view is None or getattr(view, "_nexlori_start", False) or view.url().toString() in ("", "about:blank"):
            self.statusBar().showMessage("Öffne zuerst eine Webseite.", 3000)
            return None
        return view

    def reader_mode(self) -> None:
        view = self._tool_view()
        if view is None:
            return
        script = reader_script(bg=self.theme.bg, fg=self.theme.fg, accent=self.theme.accent)
        view.page().runJavaScript(script, self._reader_result)

    def _reader_result(self, result) -> None:
        if result == "no-article":
            self.statusBar().showMessage("Auf dieser Seite wurde kein Artikel erkannt.", 3500)

    @staticmethod
    def _safe_file_stem(title: str, fallback: str) -> str:
        stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", title).strip(" ._")[:80]
        return stem or fallback

    def save_page_pdf(self) -> None:
        view = self._tool_view()
        if view is None:
            return
        stem = self._safe_file_stem(view.title(), "Seite")
        initial = str(Path.home() / "Downloads" / f"{stem}.pdf")
        filename, _ = QFileDialog.getSaveFileName(self, "Seite als PDF speichern", initial, "PDF-Dateien (*.pdf)")
        if not filename:
            return
        if not filename.lower().endswith(".pdf"):
            filename += ".pdf"
        view.page().printToPdf(filename)
        self.statusBar().showMessage("PDF wird erstellt …", 3000)

    def _on_pdf_finished(self, path: str, ok: bool) -> None:
        name = Path(path).name
        self.statusBar().showMessage(
            f"PDF gespeichert: {name}" if ok else "Das PDF konnte nicht erstellt werden.", 5000
        )

    def save_screenshot(self) -> None:
        view = self._tool_view()
        if view is None:
            return
        pixmap = view.grab()
        if pixmap.isNull():
            self.statusBar().showMessage("Der Screenshot konnte nicht erstellt werden.", 4000)
            return
        stem = self._safe_file_stem(view.title(), "Screenshot")
        initial = str(Path.home() / "Downloads" / f"{stem}.png")
        filename, _ = QFileDialog.getSaveFileName(self, "Screenshot speichern", initial, "PNG-Bilder (*.png)")
        if not filename:
            return
        if not filename.lower().endswith(".png"):
            filename += ".png"
        ok = pixmap.save(filename, "PNG")
        self.statusBar().showMessage(
            f"Screenshot gespeichert: {Path(filename).name}" if ok else "Der Screenshot konnte nicht gespeichert werden.", 5000
        )

    # ------------------------------------------------------------------ Tabs schlafen legen
    def _start_tab_sleep_timer(self) -> None:
        self._sleep_timer = QTimer(self)
        self._sleep_timer.setInterval(60_000)
        self._sleep_timer.timeout.connect(self._sleep_tick)
        self._sleep_timer.start()

    def _sleep_tick(self) -> None:
        now = time.monotonic()
        current = self.current_view()
        if current is not None:
            self._tab_activity[current] = now
        if not (self.settings.memory_saver or is_enabled(self.settings.builtin_addons, "tab-sleep")) or self._closing:
            return
        skip = {
            view for view in self._tab_activity
            if view is current or getattr(view, "_nexlori_start", False) or getattr(view, "_nexlori_deferred", None)
            or getattr(view, "_nexlori_loading", False)
            or self.tabs.indexOf(view) < 0 or view.page().recentlyAudible()
        }
        for view in tabs_to_sleep(self._tab_activity, now, self.settings.tab_sleep_minutes, skip):
            self._sleep_view(view)

    def _sleep_view(self, view: QWebEngineView) -> None:
        page = view.page()
        if page.lifecycleState() == QWebEnginePage.LifecycleState.Discarded:
            return
        page.setLifecycleState(QWebEnginePage.LifecycleState.Discarded)
        index = self.tabs.indexOf(view)
        if index >= 0 and not self.tabs.tabText(index).startswith("💤"):
            self.tabs.setTabText(index, "💤 " + self.tabs.tabText(index))

    def _wake_view(self, view: QWebEngineView) -> None:
        page = view.page()
        if page.lifecycleState() != QWebEnginePage.LifecycleState.Active:
            page.setLifecycleState(QWebEnginePage.LifecycleState.Active)
        index = self.tabs.indexOf(view)
        if index >= 0 and self.tabs.tabText(index).startswith("💤"):
            self._update_tab_title(view, view.title())

    # ------------------------------------------------------------------ Vollbild (z. B. YouTube-Videos)
    def _on_fullscreen_requested(self, request) -> None:
        request.accept()
        self._set_html_fullscreen(bool(request.toggleOn()))

    def _set_html_fullscreen(self, on: bool) -> None:
        if on == self._html_fullscreen:
            return
        self._html_fullscreen = on
        chrome = [
            self.title_bar, self.accent_line, self.tab_row_widget, self.toolbar_widget, self.bookmarks_bar, self.find_bar,
            self.progress, self._status_bar,
        ]
        if on:
            self._fullscreen_restore = "max" if self.isMaximized() else "normal"
            self._chrome_visibility = {id(w): w.isVisible() for w in chrome if w is not None}
            for widget in chrome:
                if widget is not None:
                    widget.hide()
            self.showFullScreen()
        else:
            for widget in chrome:
                if widget is not None and getattr(self, "_chrome_visibility", {}).get(id(widget), True):
                    widget.show()
            if self._fullscreen_restore == "max":
                self.showMaximized()
            else:
                self.showNormal()
        self._sync_window_state()

    # ------------------------------------------------------------------ Theme-Shop
    def show_theme_shop(self) -> None:
        from .theme_shop_ui import ThemeShopDialog
        ThemeShopDialog(self, self).exec()

    def remove_installed_theme(self, name: str) -> None:
        """Entfernt ein Shop-Theme; ist es aktiv oder Teil einer Kombination, wird vorher auf „Dunkel“ gewechselt."""
        if name == self.settings.theme or name in self.settings.theme_mix:
            self.set_theme("dunkel")
        self.theme_store.remove(name)
        self.settings.pride_favorites = [n for n in self.settings.pride_favorites if n != name]
        self.rebuild_theme_menu()
        self._save_settings()

    # ------------------------------------------------------------------ Fensterzustand
    def _sync_window_state(self) -> None:
        if not hasattr(self, "accent_line"):
            return
        if self.title_bar is not None:
            self.title_bar.set_maximized(self.isMaximized())
        if self.resize_frame is not None:
            self.resize_frame.set_resizable(not (self.isMaximized() or self.isFullScreen()))

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._sync_window_state()
        elif event.type() == QEvent.Type.ActivationChange and hasattr(self, "accent_line"):
            self.accent_line.pause(not self.isActiveWindow())

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._first_show:
            self._first_show = False
            self.accent_line.set_flow(self.motion.continuous)
            cascade_in([self.title_bar, self.tabs.bar if self.title_bar is not None else self.tab_row_widget, self.toolbar_widget], self.motion)
        if not self.custom_titlebar:
            apply_native_titlebar_colors(self, self.theme)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "toasts"):
            # Erst nach dem Layout-Durchlauf stimmen die Maße der Webseiten-Fläche.
            QTimer.singleShot(0, lambda: (self.toasts.layout_toasts(animated=False), self._status_bar.place()))

    def _stop_workers(self) -> None:
        """Laufende Downloads (Update, Filterlisten) beim Beenden abbrechen; sie laden beim nächsten Start neu.

        Ein Thread, der nicht rechtzeitig endet, wird vom Fenster gelöst. Würde er mit dem Fenster zerstört, solange
        er noch läuft, stürzte Nexlori beim Beenden ab.
        """
        for worker in (self._update_worker, self._filter_worker):
            if worker is None or not worker.isRunning():
                continue
            worker.requestInterruption()
            if not worker.wait(2000):
                worker.finished.disconnect()
                worker.setParent(None)
                _DETACHED_WORKERS.append(worker)

    def _release_web_views(self) -> None:
        """Seiten vor dem Profil freigeben (verhindert „Release of profile requested but WebEnginePage still not deleted“)."""
        for index in range(self.tabs.count() - 1, -1, -1):
            view = self.tabs.widget(index)
            self.tabs.removeTab(index)
            if isinstance(view, QWebEngineView):
                page = view.page()
                view.setPage(None)
                page.deleteLater()
                view.deleteLater()

    def closeEvent(self, event) -> None:  # noqa: N802
        if (
            not self._force_exit
            and self.settings.background_on_close
            and self.tray_icon is not None
            and self.tray_icon.isVisible()
        ):
            event.ignore()
            self.hide()
            if self._devtools_window is not None:
                self._devtools_window.hide()
            if self._spotify_popup is not None:
                self._spotify_popup.hide()
            self.tray_icon.showMessage(
                "Nexlori läuft im Hintergrund",
                "Klicke auf das Nexlori-Symbol im Infobereich, um den Browser zu öffnen oder zu beenden.",
                QSystemTrayIcon.MessageIcon.Information,
                3000,
            )
            return
        self._closing = True
        if self._pending_update is not None and not self._applying_update and self.settings.auto_update_install:
            # Geprüftes Update beim Beenden still installieren; der nächste Start ist schon die neue Version.
            self.apply_pending_update(relaunch=False)
        self._sleep_timer.stop()
        self._update_timer.stop()
        self._shield_timer.stop()
        self.accent_line.pause(True)
        if self.tray_icon is not None:
            self.tray_icon.hide()
        if self._devtools_window is not None:
            self._devtools_window.close()
        self._save_settings()
        self._save_bookmarks()
        self._store_session()
        self._stop_workers()
        self._release_web_views()
        super().closeEvent(event)

    def _save_settings(self) -> None:
        try:
            self.settings.save(self.settings_path)
        except (OSError, ValueError):
            self.statusBar().showMessage("Einstellungen konnten nicht gespeichert werden.", 3000)



def _selftest_webengine() -> tuple[bool, str]:
    """Run a tiny local-page and JavaScript check against the packaged WebEngine."""
    app = QApplication.instance() or QApplication(["Nexlori-selftest"])
    # An off-the-record profile keeps this packaging check isolated from the user's real profile.
    profile = QWebEngineProfile(app)
    page = QWebEnginePage(profile, app)
    loop = QEventLoop()
    result: dict[str, object] = {"ok": False, "title": ""}

    def on_loaded(ok: bool) -> None:
        if not ok:
            result["error"] = "local HTML did not load"
            loop.quit()
            return
        page.runJavaScript(
            "document.title + '|' + (typeof Promise) + '|' + document.querySelector('#works').textContent",
            lambda value: (result.update({"ok": value == "Nexlori Engine Test|function|works", "title": str(value)}), loop.quit()),
        )

    page.loadFinished.connect(on_loaded)
    QTimer.singleShot(15000, loop.quit)
    page.setHtml("<!doctype html><html><head><title>Nexlori Engine Test</title></head><body><p id='works'>works</p></body></html>")
    loop.exec()
    page.deleteLater()
    profile.deleteLater()
    app.processEvents()
    if not result.get("ok"):
        return False, str(result.get("error") or result.get("title") or "WebEngine JavaScript test timed out")
    return True, str(result["title"])


def _write_smoke_progress(stage: str) -> None:
    """Write GUI-startup checkpoints for the Windows packaging smoke test only."""
    progress_path = os.environ.get("NEXLORI_SMOKE_PROGRESS")
    if not progress_path:
        return
    try:
        with Path(progress_path).open("a", encoding="utf-8") as handle:
            handle.write(stage + "\\n")
    except OSError:
        pass


def run(argv: list[str] | None = None) -> int:
    _write_smoke_progress("entrypoint")
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--webengine-selftest"]:
        try:
            ok, detail = _selftest_webengine()
            print(("OK " if ok else "FEHLER ") + detail)
            return 0 if ok else 5
        except Exception as exc:  # noqa: BLE001
            print(f"FEHLER WebEngine: {type(exc).__name__}: {exc}")
            return 5

    _write_smoke_progress("before-settings")
    settings_path = default_settings_path()
    # Installierte Shop-Themes müssen bekannt sein, bevor die Einstellungen geprüft werden.
    ThemeStore(default_theme_dir(settings_path)).load_into_registry()
    _write_smoke_progress("themes-loaded")
    try:
        settings = Settings.load_lenient(settings_path)
    except (ValueError, OSError):
        settings = Settings()

    _write_smoke_progress("before-qapplication")
    app = QApplication.instance() or QApplication([APP_NAME])
    _write_smoke_progress("qapplication-created")
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("Nexlori")
    app.setWindowIcon(_qt_app_icon())
    app.setStyle("Fusion")
    _write_smoke_progress("application-configured")
    background = "--background" in argv  # stiller Neustart nach einem Update
    target = " ".join(arg for arg in argv if not arg.startswith("-")).strip()
    start_url = normalize_input(target, settings.search_url) if target else None
    instance = server_name(settings_path)
    if notify_running_instance(instance, target):
        return 0
    _write_smoke_progress("before-window-constructor")
    window = NexloriWindow(settings, settings_path, start_url)
    _write_smoke_progress("window-constructed")
    DialogThemer(lambda: window.theme, window, lambda: window.motion)
    server = InstanceServer(instance, window)
    server.opened.connect(window.open_from_other_instance)
    if not (background and window.tray_icon is not None and window.tray_icon.isVisible()):
        window.show()
    _write_smoke_progress("window-shown")
    # CI runners may not expose a native interactive desktop/window handle.
    # A marker lets the Windows smoke test verify that construction reached show().
    smoke_marker = os.environ.get("NEXLORI_SMOKE_MARKER")
    if smoke_marker:
        try:
            Path(smoke_marker).write_text(
                f"shown={window.isVisible()}\\ntitle={window.windowTitle()}\\nsize={window.width()}x{window.height()}\\n",
                encoding="utf-8",
            )
        except OSError as exc:
            print(f"Nexlori smoke marker could not be written: {exc}", file=sys.stderr)
    code = app.exec()
    if any(not worker.wait(1500) for worker in _DETACHED_WORKERS):
        # Einstellungen, Lesezeichen und Sitzung sind gespeichert. Ein noch wartender Netzwerk-Thread würde das normale
        # Beenden mit einem Absturz quittieren.
        sys.stdout and sys.stdout.flush()
        os._exit(code)
    return code

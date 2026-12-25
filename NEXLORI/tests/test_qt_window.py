"""Tests des kompletten Browserfensters (Chromium). Opt-in: NEXLORI_GUI_TESTS=1 python -m pytest tests/test_qt_window.py

Sie starten eine echte Qt-WebEngine-Instanz und brauchen die Chromium-Systembibliotheken; deshalb laufen sie nicht
automatisch in jeder Umgebung.
"""
import os
from pathlib import Path

import pytest

if os.environ.get("NEXLORI_GUI_TESTS") != "1":
    pytest.skip("GUI-Tests sind abgeschaltet (NEXLORI_GUI_TESTS=1 setzen)", allow_module_level=True)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")

from PySide6.QtCore import QEventLoop, QPoint, QTimer, QUrl  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEnginePermission  # noqa: E402
from PySide6.QtWidgets import QApplication, QTabWidget  # noqa: E402

from nexlori import qt_browser as qb  # noqa: E402
from nexlori.core import theme_shop  # noqa: E402
from nexlori.core.settings import Settings  # noqa: E402
from nexlori.core.themes import _INSTALLED_THEMES  # noqa: E402


def pump(ms=200):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication(["nexlori-test"])
    application.setStyle("Fusion")
    return application


@pytest.fixture(autouse=True)
def no_filter_downloads(monkeypatch):
    def offline(*_args, **_kwargs):
        raise qb.FilterListError("im Test ohne Internet")
    monkeypatch.setattr(qb, "download_filter_list", offline)


@pytest.fixture()
def window(app, tmp_path):
    _INSTALLED_THEMES.clear()
    settings = Settings()
    settings.auto_update_check = False
    settings.animations = "off"
    win = qb.NexloriWindow(settings, tmp_path / "settings.json", None, self_test=True)
    win.show()
    pump()
    yield win
    win.close()
    pump()
    _INSTALLED_THEMES.clear()


def pump_until(condition, timeout=8000):
    """Wartet auf ein Ergebnis statt auf eine feste Zeit (langsame Rechner)."""
    for _ in range(timeout // 50):
        if condition():
            return True
        pump(50)
    return condition()


def loaded(win):
    return pump_until(lambda: not any(
        getattr(win.tabs.widget(i), "_nexlori_loading", False) for i in range(win.tabs.count())))


def y_of(win, widget):
    return widget.mapTo(win, QPoint(0, 0)).y()


def test_tabs_and_search_bar_are_above_the_web_page(window):
    view = window.current_view()
    if window.title_bar is not None:
        assert window.tabs.bar.parentWidget() is window.title_bar.tabs_host
        assert not window.tab_row_widget.isVisible()
        assert y_of(window, window.title_bar) <= y_of(window, window.tabs.bar)
    else:
        assert y_of(window, window.tab_row_widget) < y_of(window, window.toolbar_widget)
    assert y_of(window, window.toolbar_widget) < y_of(window, view)
    assert not window.findChildren(QTabWidget)


def test_search_bar_uses_the_configured_width(window):
    toolbar = window.toolbar_widget
    assert window.address.width() > toolbar.width() * 0.65         # Standard: klassisch über die ganze Breite
    window.settings.address_full_width = False
    window._apply_toolbar_preferences()
    pump()
    assert window.address.width() == window.settings.toolbar_search_width
    window.resize(900, 700)
    pump()
    assert 260 <= window.address.width() <= window.settings.toolbar_search_width
    center = window.address.mapTo(toolbar, QPoint(0, 0)).x() + window.address.width() / 2
    assert abs(center - toolbar.width() / 2) < toolbar.width() * 0.1       # annähernd mittig


def test_status_bar_lives_inside_the_frame(window):
    assert window.statusBar() is window._status_bar
    assert window.statusBar().parentWidget() is not window


def test_typing_is_not_overwritten_by_url_changes(window):
    window.activateWindow()
    window.address.setFocus()
    pump()
    QTest.keyClicks(window.address, "wetter")
    assert window.address.hasFocus() and window.address.isModified()
    window._on_url_changed(window.current_view(), QUrl("https://example.org/weitergeleitet"))
    assert window.address.text() == "wetter"                      # Eingabe bleibt erhalten
    window.address.clearFocus()
    window._on_url_changed(window.current_view(), QUrl("https://example.org/weitergeleitet"))
    assert window.address.text() == "https://example.org/weitergeleitet"


def test_security_icon_follows_the_url(window):
    for url, kind in (("https://example.org/", "secure"), ("http://example.org/", "insecure"), ("file:///tmp/a.html", "internal")):
        window._on_url_changed(window.current_view(), QUrl(url))
        assert window.address._security_kind == kind


def test_escape_restores_the_address(window):
    view = window.current_view()
    view._nexlori_start = False
    window.address.setText("halb getippt")
    window._restore_address()
    assert window.address.text() == view.url().toString()


def test_theme_change_updates_title_bar_and_frame(window):
    window.set_theme("pride-trans")
    assert window.theme.name == "pride-trans"
    assert window.theme.surface in window.styleSheet() and "QWidget#titleBar" in window.styleSheet()
    assert window.resize_frame._fill.name().upper() == window.theme.bg.upper()
    assert window.accent_line._colors == tuple(window.theme.stripes)


def test_single_colour_theme_gradient_has_two_stops(window):
    assert qb._theme_gradient(window.theme).count("stop:") >= 2


def test_html_fullscreen_hides_and_restores_chrome(window):
    class Request:
        def __init__(self, on):
            self.on = on

        def accept(self):
            pass

        def toggleOn(self):
            return self.on

    window._on_fullscreen_requested(Request(True))
    pump()
    assert window.isFullScreen() and not window.toolbar_widget.isVisible() and not window.title_bar.isVisible()
    window._on_fullscreen_requested(Request(False))
    pump()
    assert not window.isFullScreen() and window.toolbar_widget.isVisible() and window.title_bar.isVisible()


def test_navigation_rewrite_addons(window):
    page = window.current_view().page()
    link, typed, redirect = (
        QWebEnginePage.NavigationType.NavigationTypeLinkClicked,
        QWebEnginePage.NavigationType.NavigationTypeTyped,
        QWebEnginePage.NavigationType.NavigationTypeRedirect,
    )
    window.settings.builtin_addons.update({"clean-urls": True, "https-first": False})
    assert window.rewrite_navigation(page, QUrl("https://example.org/a?utm_source=x&id=7"), link) == "https://example.org/a?id=7"
    assert window.rewrite_navigation(page, QUrl("http://example.org/"), typed) is None
    window.settings.builtin_addons.update({"clean-urls": False, "https-first": True})
    assert window.rewrite_navigation(page, QUrl("http://example.org/a"), typed) == "https://example.org/a"
    assert page._https_origin == "http://example.org/a"
    assert window.rewrite_navigation(page, QUrl("http://192.168.0.2/"), typed) is None
    assert window.rewrite_navigation(page, QUrl("http://example.org/"), redirect) is None
    window._http_allowed_hosts.add("example.org")
    assert window.rewrite_navigation(page, QUrl("http://example.org/b"), typed) is None


def test_addon_toggle_updates_script_and_tools_menu(window):
    assert window._addons_script is None
    window.set_builtin_addon("night-light", True)
    assert window._addons_script is not None and "night-light" in window._addons_script.sourceCode()
    window.set_builtin_addon("night-light", False)
    assert window._addons_script is None
    window.set_builtin_addon("reader", False)
    assert all(not a.isEnabled() for a in window.tools_menu.actions() if "PDF" not in a.text() and "Screenshot" not in a.text())


def test_tab_sleep_marks_and_wakes_tabs(window):
    first = window.current_view()
    first._nexlori_start = False                 # Startseiten werden nie schlafen gelegt
    window.new_tab(start_page=False, url="about:blank")
    pump()
    assert loaded(window)
    window.settings.builtin_addons["tab-sleep"] = True
    window.settings.tab_sleep_minutes = 2
    window._tab_activity[first] = -1e9           # sehr lange nicht benutzt
    window._sleep_tick()
    pump()
    assert first.page().lifecycleState() == QWebEnginePage.LifecycleState.Discarded
    assert window.tabs.tabText(window.tabs.indexOf(first)).startswith("💤")
    window.tabs.setCurrentIndex(window.tabs.indexOf(first))
    pump()
    assert first.page().lifecycleState() == QWebEnginePage.LifecycleState.Active
    assert not window.tabs.tabText(window.tabs.indexOf(first)).startswith("💤")


def test_memory_saver_spares_current_tab_and_can_sleep_background_tabs(window):
    first = window.current_view()
    first._nexlori_start = False
    window._tab_activity[first] = -1e9
    window.settings.memory_saver = True
    window._sleep_tick()                         # der aktive Tab bleibt trotz Speichersparmodus wach
    assert first.page().lifecycleState() == QWebEnginePage.LifecycleState.Active
    second = window.new_tab(start_page=False, url="about:blank")
    pump()
    assert loaded(window)
    window._tab_activity[first] = -1e9
    window._tab_activity[second] = __import__("time").monotonic()
    window._sleep_tick()                         # der alte Hintergrund-Tab wird entladen
    assert first.page().lifecycleState() == QWebEnginePage.LifecycleState.Discarded
    assert second.page().lifecycleState() == QWebEnginePage.LifecycleState.Active


def test_theme_shop_dialog_install_apply_remove(window, tmp_path, monkeypatch):
    from nexlori import theme_shop_ui
    catalog = Path(__file__).resolve().parent.parent / "themes" / "catalog.json"
    themes, skipped = theme_shop.parse_catalog(catalog.read_bytes())
    monkeypatch.setattr(theme_shop_ui, "fetch_catalog", lambda: (themes, skipped))
    monkeypatch.setattr(qb.QMessageBox, "question", staticmethod(lambda *a, **k: qb.QMessageBox.StandardButton.Yes))
    dialog = theme_shop_ui.ThemeShopDialog(window, window)
    dialog.show()
    pump(600)
    assert dialog.list.count() == len(themes) >= 40
    dialog.search.setText("nord")
    pump()
    assert dialog.current_name() == "nord"
    dialog.install_selected()
    assert "nord" in window.theme_store.installed()
    assert "nord" in window.theme_actions                 # Menü wurde neu aufgebaut
    dialog.apply_selected()
    assert window.settings.theme == "nord"
    dialog.remove_selected()
    assert window.settings.theme == "dunkel" and window.theme_store.installed() == {}
    dialog.close()


def test_closing_window_releases_pages_before_profile(window, capfd):
    window.new_tab(start_page=False, url="about:blank")
    pump()
    window.close()
    pump(300)
    captured = capfd.readouterr()
    assert "WebEnginePage still not deleted" not in captured.out + captured.err


# ------------------------------------------------------------------ Startseite, Discord-Button, interne Links
import json  # noqa: E402

from PySide6.QtCore import Qt  # noqa: E402

from nexlori.links import DISCORD_URL  # noqa: E402


def click_selector(window, selector: str) -> None:
    """Klickt mit der echten Maus auf ein Element (Chromium blockiert Navigationen auf eigene Schemata ohne Nutzergeste)."""
    view = window.current_view()
    box = []
    js = ("(()=>{const e=document.querySelector(\"%s\");e.scrollIntoView({block:'center'});"
          "const r=e.getBoundingClientRect();return JSON.stringify([r.x+r.width/2,r.y+r.height/2]);})()") % selector
    view.page().runJavaScript(js, box.append)
    pump(300)
    x, y = json.loads(box[0])
    QTest.mouseClick(view.focusProxy() or view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(int(x), int(y)))
    pump(600)


@pytest.fixture()
def start_window(window):
    pump(2500)  # Startseite fertig laden lassen
    return window


def test_start_page_has_discord_button_that_opens_the_invite(start_window, monkeypatch):
    visible = []
    start_window.current_view().page().runJavaScript(
        "(()=>{const r=document.querySelector('a.cta').getBoundingClientRect();return r.bottom <= innerHeight;})()", visible.append)
    pump(300)
    assert visible == [True]                      # Button ist ohne Scrollen sichtbar
    opened = []
    monkeypatch.setattr(qb.QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString()) or True))
    click_selector(start_window, "a.cta")
    assert opened == [DISCORD_URL]


def test_discord_entry_in_menu(window, monkeypatch):
    opened = []
    monkeypatch.setattr(qb.QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toString()) or True))
    entry = [a for a in window.more_menu.actions() if "Discord" in a.text()]
    assert len(entry) == 1
    entry[0].trigger()
    assert opened == [DISCORD_URL]


def test_start_page_tiles_work(start_window, monkeypatch):
    window = start_window
    called = []
    monkeypatch.setattr(window, "show_settings", lambda: called.append("settings"))
    click_selector(window, "a[href='nexlori://settings']")
    assert called == ["settings"]
    click_selector(window, "a[href='nexlori://addons']")
    assert window.address.text() == "nexlori://addons"
    assert window.current_view()._nexlori_internal == "nexlori://addons"
    title = []
    window.current_view().page().runJavaScript("document.body.innerText", title.append)
    pump(300)
    assert "Nexlori-Add-ons" in title[0]
    window.go_home()
    pump(1500)
    click_selector(window, "a[href='nexlori://home-network']")
    assert window.address.text() == "nexlori://home-network"


def test_game_route_opens_the_builtin_game_from_the_address_bar(window):
    window.address.setText("nexlori://game")
    window.address.setModified(True)
    window.navigate_address()
    pump(700)
    view = window.current_view()
    assert view._nexlori_internal == "nexlori://game"
    assert window.address.text() == "nexlori://game"
    html = []
    view.page().runJavaScript("document.body.innerText", html.append)
    pump(250)
    assert html and "Snake" in html[0] and "Arcade" in html[0]


def test_nexlor_game_alias_opens_from_address_bar_after_external_navigation(window):
    view = window.current_view()
    view._nexlori_start = False
    view._nexlori_internal = None
    window.navigate_view(view, "https://example.invalid/")
    window.address.setText("nexlor://game")
    window.address.setModified(True)
    window.navigate_address()
    pump(700)
    assert view._nexlori_internal == "nexlori://game"
    assert window.address.text() == "nexlori://game"
    html = []
    view.page().runJavaScript("document.body.innerText", html.append)
    pump(250)
    assert html and "Snake" in html[0] and "Arcade" in html[0]

def test_internal_pages_survive_theme_change_and_reload(start_window):
    window = start_window
    view = window.current_view()
    window._show_internal_page(view, "nexlori://addons")
    pump(800)
    window.set_theme("hell")
    pump(800)
    window.reload_current()
    pump(800)
    assert view._nexlori_internal == "nexlori://addons" and window.address.text() == "nexlori://addons"


def test_websites_cannot_trigger_internal_links(window):
    called = []
    window.show_settings = lambda: called.append(1)
    view = window.current_view()
    view._nexlori_start = False
    view._nexlori_internal = None
    window.handle_internal_url(view.page(), QUrl("nexlori://settings"))
    window.handle_internal_url(view.page(), QUrl("nexlori://community/discord"))
    assert called == []
    assert "nur auf Nexlori-Seiten" in window.statusBar().currentMessage()


def test_home_network_open_validates_targets(window):
    view = window.current_view()
    view._nexlori_start = True
    window.handle_internal_url(view.page(), QUrl("nexlori://home-network/open?target=http%3A%2F%2Fevil.example%2F"))
    assert "lokal" in window.statusBar().currentMessage().lower() or "Heimnetz" in window.statusBar().currentMessage() \
        or "erlaubt" in window.statusBar().currentMessage().lower()
    window.handle_internal_url(view.page(), QUrl("nexlori://browser/retry?url=javascript%3Aalert(1)"))
    assert view._nexlori_start is True  # wurde nicht navigiert



def test_site_microphone_permission_requires_explicit_consent(window, monkeypatch):
    class Permission:
        def __init__(self):
            self.result = None

        def isValid(self):
            return True

        def origin(self):
            return QUrl("https://meet.example/")

        def permissionType(self):
            return QWebEnginePermission.PermissionType.MediaAudioCapture

        def grant(self):
            self.result = "granted"

        def deny(self):
            self.result = "denied"

    request = Permission()
    monkeypatch.setattr(
        qb.QMessageBox, "question",
        staticmethod(lambda *args, **kwargs: qb.QMessageBox.StandardButton.Yes),
    )
    window._handle_site_permission(request)
    assert request.result == "granted"


def test_site_geolocation_permission_is_denied_by_default(window, monkeypatch):
    class Permission:
        def __init__(self):
            self.result = None

        def isValid(self):
            return True

        def origin(self):
            return QUrl("https://example.test/")

        def permissionType(self):
            return QWebEnginePermission.PermissionType.Geolocation

        def grant(self):
            self.result = "granted"

        def deny(self):
            self.result = "denied"

    request = Permission()
    monkeypatch.setattr(
        qb.QMessageBox, "question",
        staticmethod(lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("Unexpected permission prompt"))),
    )
    window._handle_site_permission(request)
    assert request.result == "denied"


# ------------------------------------------------------------------ 1.6: Update-Center, Sitzung, Animationen
def _fake_updates(monkeypatch, release, *, fail=None):
    from nexlori import updater
    monkeypatch.setattr(qb, "can_self_update", lambda *_a: True)
    monkeypatch.setattr(updater, "check_for_update", lambda _v: release)

    def download(rel, directory, *, progress, should_stop):
        if fail:
            raise updater.UpdateError(fail)
        for done in (10, 55, 100):
            progress(done, 100)
        staged = Path(directory) / "Nexlori.exe.pending"
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_bytes(b"MZ")
        return staged

    monkeypatch.setattr(updater, "download_verified_update", download)


RELEASE = {"version": "99.0.0", "tag": "v99.0.0", "url": "https://example.test/r", "body": "- neu", "assets": []}


def test_update_runs_from_check_to_restart_and_keeps_tabs(window, monkeypatch):
    _fake_updates(monkeypatch, RELEASE)
    percents = []
    original = window._set_update_view
    monkeypatch.setattr(window, "_set_update_view", lambda state, **kw: (percents.append(kw.get("percent")), original(state, **kw)))
    window.check_for_updates()
    assert pump_until(lambda: window._update_view["state"] == "ready")
    assert {10, 55, 100} <= set(percents)
    assert window.update_button.isVisible() and "99.0.0" in window.update_button.text()
    assert window._update_center.button.text() == "Jetzt neu starten"

    started = []
    monkeypatch.setattr(qb, "start_windows_self_update", lambda path, url, relaunch, background: started.append(relaunch) or True)
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: None))
    game = window.new_tab(start_page=False)
    window._show_internal_page(game, "nexlori://game")
    window._update_center.button.click()
    assert started == [True] and window._closing
    from nexlori.core.session import take_session
    assert [t["url"] for t in take_session(window.session_path)["tabs"]] == ["nexlori://game"]


def test_failed_update_is_shown_and_silent_failures_stay_quiet(window, monkeypatch):
    _fake_updates(monkeypatch, RELEASE, fail="Prüfsumme falsch")
    window._start_silent_update_check()
    assert pump_until(lambda: window._update_view["state"] == "error")
    assert window._update_center is None and not window.update_button.isVisible()
    window.check_for_updates()
    assert pump_until(lambda: window._update_view["state"] == "error" and window._update_worker is None)
    assert window._update_center.detail.text() == "Prüfsumme falsch"


def test_manual_install_mode_only_announces_the_update(window, monkeypatch):
    _fake_updates(monkeypatch, RELEASE)
    window.settings.auto_update_install = False
    window._start_silent_update_check()
    assert pump_until(lambda: window._update_view["state"] == "available")
    assert window._pending_update is None and len(window.toasts.toasts) == 1
    window._start_silent_update_check()
    pump(300)
    assert len(window.toasts.toasts) == 1       # dieselbe Version wird nicht alle sechs Stunden neu gemeldet
    window._on_update_primary()
    assert pump_until(lambda: window._update_view["state"] == "ready")


def test_session_restore_loads_background_tabs_lazily(app, tmp_path):
    from nexlori.core.session import save_session
    save_session(tmp_path / "session.json", [
        {"url": "nexlori://game", "title": "Arcade"}, {"url": "nexlori://addons", "title": "Meine Add-ons"}], 0)
    settings = Settings()
    settings.auto_update_check = False
    settings.animations = "off"
    settings.restore_session = True
    win = qb.NexloriWindow(settings, tmp_path / "settings.json", None, self_test=True)
    win.show()
    pump(600)
    try:
        assert win.tabs.count() == 2
        assert win.current_view()._nexlori_internal == "nexlori://game"
        second = win.tabs.widget(1)
        assert second._nexlori_deferred == "nexlori://addons" and win.tabs.tabText(1) == "Meine Add-ons"
        win.tabs.setCurrentIndex(1)
        pump()
        assert second._nexlori_deferred is None and second._nexlori_internal == "nexlori://addons"
        win.tabs.setCurrentIndex(0)
    finally:
        win.close()
        pump()
    assert (tmp_path / "session.json").exists()     # Option an: wieder gespeichert


def test_session_is_not_kept_without_the_option(window):
    window._show_internal_page(window.current_view(), "nexlori://game")
    window._store_session()
    assert not window.session_path.exists()


def test_closed_tab_can_be_reopened(window):
    view = window.new_tab(start_page=False)
    window._show_internal_page(view, "nexlori://game")
    pump()
    window.close_tab(window.tabs.indexOf(view))
    assert window.tabs.count() == 1
    window.reopen_closed_tab()
    assert window.tabs.count() == 2 and window.current_view()._nexlori_internal == "nexlori://game"
    window.reopen_closed_tab()
    assert window.tabs.count() == 2


def test_whats_new_page_opens_from_the_address_bar(window):
    window.address.setText("nexlori://whats-new")
    window.navigate_address()
    assert loaded(window)
    assert window.current_view()._nexlori_internal == "nexlori://whats-new"


def test_new_version_is_announced_once(window):
    from nexlori.updater import read_update_state, write_update_state
    write_update_state(window.update_dir, last_version="1.0.0")
    window._announce_new_version()
    assert len(window.toasts.toasts) == 1
    assert read_update_state(window.update_dir)["last_version"] == qb.APP_VERSION
    window._announce_new_version()
    assert len(window.toasts.toasts) == 1


def test_download_card_reports_progress_and_result(window, tmp_path):
    from PySide6.QtCore import QObject, Signal
    states = qb.QWebEngineDownloadRequest.DownloadState

    class FakeDownload(QObject):
        receivedBytesChanged = Signal()
        stateChanged = Signal(object)
        received, current = 0, states.DownloadInProgress

        def totalBytes(self):
            return 4 * 1048576

        def receivedBytes(self):
            return self.received

        def state(self):
            return self.current

        def cancel(self):
            pass

    download = FakeDownload()
    window._track_download(download, tmp_path / "datei.zip")
    toast = window.toasts.toasts[0]
    download.received = 1048576
    download.receivedBytesChanged.emit()
    assert toast.bar.value() == 25 and toast.detail.text() == "1,0 von 4,0 MB"
    download.current = states.DownloadCompleted
    download.stateChanged.emit(states.DownloadCompleted)
    assert toast.detail.text() == "Download fertig" and toast.action.text() == "Ordner öffnen"


def test_all_animations_run_with_dialogs_and_menus_without_crashing(app, tmp_path):
    """Der frühere App-weite Ereignisfilter brachte Chromium beim Start zum Absturz."""
    settings = Settings()
    settings.auto_update_check = False
    win = qb.NexloriWindow(settings, tmp_path / "settings.json", None, self_test=True)
    qb.DialogThemer(lambda: win.theme, win, lambda: win.motion)
    win.show()
    pump(800)
    menu = win.more_menu
    menu.popup(win.mapToGlobal(QPoint(200, 200)))
    pump(250)
    assert getattr(menu, "_fade_animation", None) is not None
    menu.close()
    win.show_update_center()
    win.show_find()
    win.set_theme("pride-trans")
    win.reload_current()
    win.new_tab()
    pump(700)
    win.hide_find()
    pump(300)
    assert not win.find_bar.isVisible()
    assert getattr(win._update_center, "_fade_animation", None) is not None
    win.close()
    pump()


# ------------------------------------------------------------------ Klassische Oberfläche
def test_plus_follows_the_tabs_and_tabs_shrink(window):
    pump()
    bar, plus = window.tabs.bar, window.new_tab_button

    def gap():
        return plus.mapTo(window, QPoint(0, 0)).x() - bar.mapTo(window, QPoint(0, 0)).x() - bar.width()

    assert 0 <= gap() <= 12 and bar.tabRect(0).width() == 220
    window.new_tab()
    pump()
    assert 0 <= gap() <= 12 and bar.tabRect(1).left() == 220
    for _ in range(7):
        window.new_tab()
    pump()
    assert 72 <= bar.tabRect(0).width() < 220
    assert plus.mapTo(window, QPoint(plus.width(), 0)).x() <= window.title_bar.min_button.mapTo(window, QPoint(0, 0)).x()


def test_bookmarks_bar_appears_overflows_and_removes(window):
    assert not window.bookmarks_bar.isVisible()
    window.bookmarks = [{"title": f"Lesezeichen Nummer {i}", "url": f"https://b{i}.example/"} for i in range(20)]
    window._refresh_bookmarks_bar()
    pump()
    bar = window.bookmarks_bar
    assert bar.isVisible() and bar.more.isVisible() and 0 < len(bar.hidden_items()) < 20
    assert y_of(window, window.toolbar_widget) < y_of(window, bar) < y_of(window, window.current_view())
    bar.buttons[0].middleClicked.emit()
    assert window.tabs.count() == 2 and window.tabs.currentIndex() == 0
    window._remove_bookmark("https://b0.example/")
    pump()
    assert len(window.bookmarks) == 19 and bar.buttons[0].toolTip() == "https://b1.example/"
    window._set_html_fullscreen(True)
    assert not bar.isVisible()
    window._set_html_fullscreen(False)
    window.settings.bookmarks_bar = False
    window._apply_toolbar_preferences()
    assert not bar.isVisible()


def test_status_bubble_only_shows_when_needed(window):
    bubble = window.statusBar()
    bubble.clearMessage()
    assert not bubble.isVisible()
    window._on_link_hovered("https://example.org/" + "x" * 900)
    assert bubble.isVisible() and bubble.width() < window.width()
    window._on_link_hovered("")
    assert not bubble.isVisible()
    bubble.showMessage("Gespeichert", 60)
    window._on_link_hovered("")
    assert bubble.isVisible()
    pump(150)
    assert not bubble.isVisible()


def test_reload_button_stops_loading_and_tab_menu_closes_others(window):
    assert loaded(window)
    window.current_view()._nexlori_loading = True
    window._update_reload_button()
    assert window._icon_names[window.reload_button] == "stop"
    window.current_view()._nexlori_loading = False
    window._update_reload_button()
    assert window._icon_names[window.reload_button] == "reload"
    keep = window.new_tab()
    window.new_tab()
    window._close_other_tabs(keep)
    assert window.tabs.count() == 1 and window.current_view() is keep


# ------------------------------------------------------------------ 1.7: Arcade, stille Updates, eine Instanz
def run_js(window, code):
    box = []
    window.current_view().page().runJavaScript(code, box.append)
    pump_until(lambda: bool(box), 3000)
    return box[0] if box else None


BOT = """(()=>{const A=window.nexloriArcade,K=(c)=>document.dispatchEvent(new KeyboardEvent('keydown',{code:c}));
window._bot=setInterval(()=>{if(A.state!=='play')return;const h=A.snake[0],f=A.food,free=(x,y)=>x>=0&&y>=0&&x<26&&y<16&&!A.snake.some(s=>s.x===x&&s.y===y);
const o=[['ArrowRight',1,0],['ArrowLeft',-1,0],['ArrowDown',0,1],['ArrowUp',0,-1]].filter(d=>free(h.x+d[1],h.y+d[2]))
.sort((a,b)=>Math.abs(h.x+a[1]-f.x)+Math.abs(h.y+a[2]-f.y)-Math.abs(h.x+b[1]-f.x)-Math.abs(h.y+b[2]-f.y));if(o[0])K(o[0][0])},15)})()"""


def test_arcade_can_be_played_and_saves_the_record(window):
    from nexlori.core.arcade import load_scores
    window._show_internal_page(window.current_view(), "nexlori://game")
    assert loaded(window)
    pump(300)
    assert run_js(window, "nexloriArcade.state") == "menu"
    run_js(window, "document.querySelector('[data-mode=turbo]').click();document.getElementById('start').click();1")
    run_js(window, BOT + ";1")
    assert pump_until(lambda: (run_js(window, "nexloriArcade.score") or 0) >= 40, 40000)
    assert run_js(window, "nexloriArcade.snake.length") > 4
    run_js(window, "clearInterval(_bot);document.getElementById('pause').click();1")
    before = run_js(window, "JSON.stringify(nexloriArcade.snake)")
    pump(400)
    assert run_js(window, "nexloriArcade.state") == "pause" and run_js(window, "JSON.stringify(nexloriArcade.snake)") == before
    run_js(window, "document.getElementById('resume').click();1")
    assert pump_until(lambda: run_js(window, "nexloriArcade.state") == "over", 15000)     # ohne Steuerung: Wand
    score = int(run_js(window, "nexloriArcade.score"))
    assert pump_until(lambda: load_scores(window.arcade_path) == {"turbo": score}, 3000)
    assert f'"turbo": {score}' in window._internal_page_html("nexlori://game")


def test_websites_cannot_write_arcade_records(window):
    from nexlori.core.arcade import MESSAGE_PREFIX
    view = window.new_tab(start_page=False)
    view.setHtml("<p>x</p>", QUrl("https://example.org/"))
    pump(400)
    record = MESSAGE_PREFIX + json.dumps({"mode": "classic", "score": 999})
    view.page().runJavaScript(f"console.log({json.dumps(record)})")
    pump(300)
    assert not window.arcade_path.exists()


def test_update_installs_itself_while_nexlori_rests_in_the_tray(window, monkeypatch):
    started = []
    monkeypatch.setattr(qb, "start_windows_self_update", lambda p, u, relaunch, background: started.append(background) or False)
    window._pending_update = {"version": "99.0.0", "path": "x", "url": "https://example.test/"}
    window._install_update_when_idle()
    assert started == []                                    # Fenster offen: nie ungefragt neu starten
    window.hide()
    window._install_update_when_idle()
    assert started == []                                    # gerade erst geschlossen
    window._hidden_since -= 61
    window._active_downloads = 1
    window._install_update_when_idle()
    assert started == []                                    # Download läuft noch
    window._active_downloads = 0
    window._install_update_when_idle()
    window._install_update_when_idle()
    assert started == [True]                                # genau ein Versuch, keine Schleife
    window._pending_update = None


def test_second_start_hands_over_to_the_running_window(window, tmp_path):
    import subprocess
    import sys
    from nexlori.core.single_instance import InstanceServer, notify_running_instance, server_name
    name = server_name(tmp_path / "andere.json")
    assert not notify_running_instance(name, "", 100)
    server = InstanceServer(name, window)
    assert server.active
    server.opened.connect(window.open_from_other_instance)
    window.hide()
    code = ("import sys;from PySide6.QtCore import QCoreApplication as A;a=A([]);"
            "from nexlori.core.single_instance import notify_running_instance as n;sys.exit(0 if n(sys.argv[1],sys.argv[2]) else 9)")
    process = subprocess.Popen([sys.executable, "-c", code, name, "nexlori-testwort suche"])
    assert pump_until(lambda: process.poll() is not None, 10000)
    assert process.returncode == 0 and window.isVisible() and window.tabs.count() == 2
    server.close()

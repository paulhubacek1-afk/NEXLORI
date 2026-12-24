"""Tests für die Oberflächen-Bausteine ohne Webengine (laufen offscreen; werden übersprungen, wenn Qt fehlt)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# Auf Rechnern ohne Qt-Systembibliotheken (z. B. libEGL auf manchen CI-Runnern) schlägt schon der Import fehl.
# Neuere pytest-Versionen überspringen bei pytest.importorskip nur noch ModuleNotFoundError, deshalb hier von Hand.
try:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QApplication, QLabel, QWidget

    from nexlori.animations import AccentLine, Motion
    from nexlori.tabstrip import TabStrip
    from nexlori.titlebar import RESIZE_MARGIN, ResizeFrame, TitleBar, apply_native_titlebar_colors, colorref
except ImportError as exc:  # pragma: no cover - hängt von der Umgebung ab
    pytest.skip(f"Qt-Oberfläche nicht verfügbar: {exc}", allow_module_level=True)

from nexlori.core.themes import BUILTIN_THEMES


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def page(name: str) -> QWidget:
    widget = QLabel(name)
    widget.setObjectName(name)
    return widget


# ------------------------------------------------------------------ TabStrip
def test_tabstrip_keeps_bar_and_stack_in_sync(app):
    tabs = TabStrip()
    seen = []
    tabs.currentChanged.connect(seen.append)
    pages = [page(n) for n in ("a", "b", "c")]
    for p in pages:
        tabs.addTab(p, p.objectName())
    assert tabs.count() == 3 and tabs.stack.count() == 3
    assert tabs.currentWidget() is pages[0] and seen[0] == 0
    tabs.setCurrentIndex(2)
    assert tabs.currentWidget() is pages[2] and tabs.stack.currentWidget() is pages[2]
    assert [tabs.indexOf(p) for p in pages] == [0, 1, 2]


def test_tabstrip_reorders_stack_when_tab_is_dragged(app):
    tabs = TabStrip()
    pages = [page(n) for n in ("a", "b", "c")]
    for p in pages:
        tabs.addTab(p, p.objectName())
    tabs.setCurrentIndex(0)
    tabs.bar.moveTab(0, 2)
    assert [tabs.widget(i).objectName() for i in range(3)] == ["b", "c", "a"]
    assert tabs.currentWidget() is pages[0]                  # aktiver Tab bleibt aktiv
    assert tabs.bar.tabText(2) == "a"


def test_tabstrip_remove_selects_neighbour_and_keeps_order(app):
    tabs = TabStrip()
    pages = [page(n) for n in ("a", "b", "c")]
    for p in pages:
        tabs.addTab(p, p.objectName())
    tabs.setCurrentIndex(1)
    tabs.removeTab(1)
    assert tabs.count() == 2 and tabs.stack.count() == 2
    assert tabs.currentWidget() in (pages[0], pages[2])
    assert tabs.currentIndex() == tabs.stack.currentIndex()
    tabs.removeTab(0)
    tabs.removeTab(0)
    assert tabs.count() == 0 and tabs.currentWidget() is None


def test_tabstrip_text_and_close_signal(app):
    tabs = TabStrip()
    closed = []
    tabs.tabCloseRequested.connect(closed.append)
    tabs.addTab(page("a"), "Titel")
    tabs.setTabText(0, "Neu")
    assert tabs.tabText(0) == "Neu"
    tabs.bar.tabCloseRequested.emit(0)
    assert closed == [0]


# ------------------------------------------------------------------ Titelleiste & Größenänderung
def test_titlebar_state_and_elided_title(app):
    host = QWidget()
    bar = TitleBar(host)
    bar.resize(500, 38)
    bar.set_title("x" * 300)
    assert len(bar.title_label.text()) < 300 and bar.title_label.toolTip() == "x" * 300
    bar.set_maximized(True)
    assert bar.max_button.text() == "❐"
    bar.set_maximized(False)
    assert bar.max_button.text() == "☐"
    assert {b.objectName() for b in (bar.min_button, bar.max_button, bar.close_button)} == {"titleButton", "titleCloseButton"}


def test_resize_frame_edges_and_cursors(app):
    host = QWidget()
    frame = ResizeFrame(host, QWidget())
    frame.resize(800, 600)
    m = RESIZE_MARGIN
    assert frame._edges_at(400, 300) == Qt.Edge(0)                                   # Mitte: nichts
    assert frame._edges_at(1, 300) == Qt.Edge.LeftEdge
    assert frame._edges_at(799, 300) == Qt.Edge.RightEdge
    assert frame._edges_at(400, 1) == Qt.Edge.TopEdge
    assert frame._edges_at(400, 599) == Qt.Edge.BottomEdge
    assert frame._edges_at(1, 1) == Qt.Edge.LeftEdge | Qt.Edge.TopEdge
    assert frame._edges_at(799, 599) == Qt.Edge.RightEdge | Qt.Edge.BottomEdge
    assert frame._edges_at(m * 2, 1) == Qt.Edge.LeftEdge | Qt.Edge.TopEdge           # großzügige Ecke
    assert frame.cursor_for(Qt.Edge.LeftEdge) == Qt.CursorShape.SizeHorCursor
    assert frame.cursor_for(Qt.Edge.TopEdge) == Qt.CursorShape.SizeVerCursor
    assert frame.cursor_for(Qt.Edge.LeftEdge | Qt.Edge.TopEdge) == Qt.CursorShape.SizeFDiagCursor
    assert frame.cursor_for(Qt.Edge.RightEdge | Qt.Edge.TopEdge) == Qt.CursorShape.SizeBDiagCursor
    assert frame.cursor_for(Qt.Edge(0)) is None


def test_resize_frame_is_not_resizable_when_maximized(app):
    host = QWidget()
    frame = ResizeFrame(host, QWidget())
    frame.resize(800, 600)
    frame.set_resizable(False)
    assert frame._edges_at(1, 1) == Qt.Edge(0)
    margins = frame.layout().contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (0, 0, 0, 0)
    frame.set_resizable(True)
    assert frame.layout().contentsMargins().left() == RESIZE_MARGIN


def test_colorref_and_native_titlebar_noop_on_other_platforms(app):
    assert colorref("#FF0000") == 0x0000FF          # Windows erwartet 0x00BBGGRR
    assert colorref("#00FF00") == 0x00FF00
    assert colorref("#0000FF") == 0xFF0000
    import sys
    if sys.platform != "win32":
        assert apply_native_titlebar_colors(QWidget(), BUILTIN_THEMES["dunkel"]) is False


# ------------------------------------------------------------------ Animationen
def test_motion_levels():
    assert Motion("full").ms(200) == 200 and Motion("full").continuous
    assert Motion("reduced").ms(200) == 100 and not Motion("reduced").continuous and Motion("reduced").enabled
    assert Motion("off").ms(200) == 0 and not Motion("off").enabled
    assert Motion("unsinn").mode == "full"


def _pixel(line: AccentLine, x: int):
    image = QImage(line.size(), QImage.Format.Format_ARGB32)
    line.render(image)
    return image.pixelColor(x, 1)


def _close(color, hex_value, tolerance=8):
    expected = QColor(hex_value)
    return all(abs(a - b) <= tolerance for a, b in (
        (color.red(), expected.red()), (color.green(), expected.green()), (color.blue(), expected.blue())))


def test_accent_line_draws_theme_colours_and_flows(app):
    theme = BUILTIN_THEMES["pride-trans"]
    line = AccentLine(None, 4)
    line.resize(500, 4)
    line.set_theme(theme)
    first = _pixel(line, 0)
    assert _close(first, theme.stripes[0])             # linker Rand = erste Streifenfarbe
    line.set_flow(True)
    line._phase = 0.5
    moved = _pixel(line, 0)
    assert not _close(moved, theme.stripes[0])         # Verlauf ist verschoben
    line.set_flow(False)
    assert _close(_pixel(line, 0), theme.stripes[0])   # ohne Bewegung wieder Grundzustand
    line.pause(True)
    line.pause(False)


def test_single_colour_theme_does_not_crash(app):
    line = AccentLine(None, 4)
    line.resize(200, 4)
    line.set_theme(BUILTIN_THEMES["dunkel"])           # keine Streifen
    line.set_flow(True)
    assert _close(_pixel(line, 100), BUILTIN_THEMES["dunkel"].accent)


def test_accent_line_timer_follows_visibility_and_pause(app):
    line = AccentLine(None, 4)
    line.resize(300, 4)
    line.set_theme(BUILTIN_THEMES["pride-trans"])
    line.set_flow(True)
    assert not line._timer.isActive()          # unsichtbar: kein Timer, kein Stromverbrauch
    line.show()
    assert line._timer.isActive()
    line.pause(True)                           # Fenster im Hintergrund
    assert not line._timer.isActive()
    line.set_flow(True)
    assert not line._timer.isActive()          # Pause bleibt bestehen
    line.pause(False)
    assert line._timer.isActive()
    line.set_flow(False)
    assert not line._timer.isActive()
    line.hide()


# ------------------------------------------------------------------ Animationen und Hinweise (1.6)
def _wait(ms):
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_tab_indicator_glides_and_spinner_only_runs_while_loading(app):
    strip = TabStrip()
    pages = [QWidget(), QWidget()]
    for page in pages:
        strip.addTab(page, "Tab")
    strip.set_look(BUILTIN_THEMES["dunkel"], Motion("full"))
    strip.bar.resize(500, 40)
    strip.bar.show()
    _wait(60)
    start = strip.bar.indicator_rect().left()
    strip.setCurrentIndex(1)
    _wait(60)
    target = strip.bar.tabRect(1).left()
    assert start < strip.bar.indicator_rect().left() < target
    _wait(400)
    assert strip.bar.indicator_rect().left() == target

    assert not strip._spinner.isActive()
    strip.set_loading(pages[0], True)
    assert strip._spinner.isActive() and not strip.bar.tabIcon(0).isNull()
    strip.removeTab(0)                         # ein ladender Tab wird geschlossen
    assert not strip._spinner.isActive() and not strip._loading
    strip.set_look(BUILTIN_THEMES["dunkel"], Motion("reduced"))
    strip.set_loading(pages[1], True)
    assert not strip._spinner.isActive()       # reduziert: ruhender Ring statt Dauerbewegung
    strip.bar.close()


def test_motion_button_effects_end_in_rest_state(app):
    from nexlori.animations import MotionButton
    button = MotionButton()
    button.setText("⟳")
    button.resize(40, 40)
    button.show()
    button.set_look(BUILTIN_THEMES["dunkel"], Motion("full"))
    button.spin()
    button.pop()
    button.pulse()
    _wait(80)
    assert button._angle > 0 and button._scale > 1
    button.grab()
    button.set_look(BUILTIN_THEMES["dunkel"], Motion("off"))
    button.spin()
    button.pop()
    button.pulse()
    assert button._angle == 0 and abs(button._scale - 1) < 1e-6 and button._pulse < 1e-6
    button.close()


def test_slide_visible_leaves_no_height_limit(app):
    from PySide6.QtWidgets import QLabel, QVBoxLayout
    from nexlori.animations import slide_visible
    root = QWidget()
    layout = QVBoxLayout(root)
    bar = QLabel("Suche")
    layout.addWidget(bar)
    layout.addWidget(QLabel("Rest"), 1)
    bar.hide()
    root.show()
    slide_visible(bar, True, Motion("full"))
    slide_visible(bar, False, Motion("full"))  # schnell hintereinander
    slide_visible(bar, True, Motion("full"))
    _wait(400)
    assert bar.isVisible() and bar.maximumHeight() == 16777215
    slide_visible(bar, False, Motion("off"))
    assert not bar.isVisible()
    root.close()


def test_toasts_stack_update_and_expire(app):
    from nexlori.toasts import MAX_TOASTS, ToastHost
    window = QWidget()
    window.resize(900, 700)
    anchor = QWidget(window)
    anchor.setGeometry(0, 100, 900, 600)
    window.show()
    host = ToastHost(window, anchor)
    host.set_look(BUILTIN_THEMES["dunkel"], Motion("off"))
    clicked = []
    first = host.show("<b>datei</b>.zip", "lädt", progress=10, timeout_ms=0)
    second = host.show("Fertig", action=("Öffnen", lambda: clicked.append(1)), timeout_ms=60)
    assert first.title.textFormat().name == "PlainText"
    assert first.geometry().bottom() < second.geometry().top()
    assert window.rect().contains(first.geometry()) and window.rect().contains(second.geometry())
    second.action.click()
    assert clicked == [1] and host.toasts == [first]
    host.show("Kurz", timeout_ms=40)
    _wait(120)
    assert host.toasts == [first]
    for index in range(MAX_TOASTS + 2):
        host.show(str(index), timeout_ms=0)
    assert len(host.toasts) == MAX_TOASTS
    window.close()


def test_update_center_offers_the_right_step(app):
    from nexlori.update_ui import STATES, UpdateCenter
    center = UpdateCenter()
    center.set_look(BUILTIN_THEMES["dunkel"], Motion("full"))
    center.show()
    for state in STATES:
        center.render_state(state, state, "", button="" if state in ("checking", "downloading") else "Weiter",
                            percent=40, notes="- neu")
        center.grab()
        assert center.button.isVisible() == (state not in ("checking", "downloading"))
        assert center.notes.isVisible() == (state in ("available", "downloading", "ready"))
        assert center.ring._timer.isActive() == (state == "checking")
    center.close()

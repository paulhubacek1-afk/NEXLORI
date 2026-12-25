from nexlori.core.themes import BUILTIN_THEMES
from nexlori.web_safety import error_page_html, is_nsfw_url


def test_nsfw_filter_runs_without_errors_on_normal_urls():
    # Bis 1.3 überschrieb eine zweite, kaputte Definition die Funktion (NameError bei jedem Aufruf).
    for url in ("https://example.com/", "https://de.wikipedia.org/wiki/Browser", "http://192.168.0.1", "not a url", ""):
        assert is_nsfw_url(url) is False


def test_blocked_page_is_rendered():
    page = error_page_html(BUILTIN_THEMES["dunkel"], "blocked", "https://blocked.example/")
    assert "Nexlori hat diese Adresse blockiert" in page
    assert "nexlori://browser/home" in page


def test_internal_pages_share_the_start_page_look():
    from nexlori.start_page import build_start_page, logo_svg
    from nexlori.web_safety import addons_page_html, home_network_page_html
    from nexlori.whats_new import whats_new_page_html
    for theme in BUILTIN_THEMES.values():
        for page in (addons_page_html(theme), home_network_page_html(theme), whats_new_page_html(theme, "1.0.0"),
                     error_page_html(theme, "offline", "https://a.example/<x>"), build_start_page(theme, "https://x.example/?q={}")):
            assert logo_svg(theme) in page and "{{" not in page
            assert 'class="eyebrow"' not in page and 'class="top"' not in page        # alter Look
    assert r"/\s|@|" in home_network_page_html(theme)
    assert "nexlori://game" in error_page_html(theme, "offline", "https://a.example/")

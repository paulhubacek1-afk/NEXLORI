import importlib.util
from pathlib import Path

from nexlori import __version__
from nexlori.core.themes import BUILTIN_THEMES
from nexlori.start_page import build_start_page
from nexlori.whats_new import load_changelog, parse_changelog, whats_new_page_html

THEME = BUILTIN_THEMES["dunkel"]
ROOT = Path(__file__).resolve().parent.parent


def test_changelog_documents_the_current_version_first():
    versions = parse_changelog(load_changelog())
    assert versions[0]["version"] == __version__.split("-")[0]
    assert versions[0]["sections"] and all(s["items"] for s in versions[0]["sections"])
    assert f'version = "{versions[0]["version"]}"' in (ROOT / "pyproject.toml").read_text(encoding="utf-8")


def test_page_formats_and_escapes_the_changelog():
    page = whats_new_page_html(THEME, "9.0.0", changelog="## 9.0.0 – Neu\n- **Fett** `code` <script>x</script>\n")
    assert "<strong>Fett</strong>" in page and "<code>code</code>" in page
    assert "<script>x</script>" not in page and "&lt;script&gt;" in page
    assert "nicht enthalten" in whats_new_page_html(THEME, "9.0.0", changelog="")


def test_animation_setting_reaches_internal_pages():
    kill = "animation:none !important; transition:none !important; }"
    assert "class=\"aurora\"" in build_start_page(THEME, "https://x.example/?q={}")
    off = build_start_page(THEME, "https://x.example/?q={}", motion="off")
    assert "class=\"aurora\"" not in off and "\n*,*::before,*::after { " + kill in off
    assert "class=\"aurora\"" not in build_start_page(THEME, "https://x.example/?q={}", motion="reduced")
    assert "\n*,*::before,*::after { " + kill in whats_new_page_html(THEME, "1.0.0", animation=False, changelog="").replace("\n\n", "\n")


def test_release_notes_use_the_section_of_the_base_version():
    spec = importlib.util.spec_from_file_location("release_notes", ROOT / "packaging" / "release_notes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    text = "# Titel\n\n## 1.6.0 – A\n\n- neu\n\n## 1.5.0 – B\n- alt\n"
    assert module.section(text, "1.6.0-build.142") == "- neu"
    assert module.section(text, "v1.5.0") == "- alt"
    assert module.section(text, "2.0.0") == ""

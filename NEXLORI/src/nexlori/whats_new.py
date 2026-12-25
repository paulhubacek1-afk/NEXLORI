"""Seite nexlori://whats-new: zeigt das mitgelieferte Änderungsprotokoll in Theme-Farben (ohne Internet)."""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path

from .links import REPOSITORY_URL
from .web_safety import _shell

_HEADING = re.compile(r"^## +(\d+\.\d+\.\d+)\s*(?:[–-]\s*(.*))?$")


def load_changelog() -> str:
    """In der EXE liegt die Datei im PyInstaller-Ordner, beim Start aus dem Quellcode im Projektordner."""
    here = Path(__file__).resolve()
    candidates = [here.parent / "CHANGELOG.md", here.parents[2] / "CHANGELOG.md"]
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        candidates.insert(0, Path(bundle) / "nexlori" / "CHANGELOG.md")
    for path in candidates:
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
    return ""


def parse_changelog(text: str, limit: int = 4) -> list[dict]:
    """Zerlegt das Änderungsprotokoll in Versionen mit Abschnitten und Stichpunkten."""
    versions: list[dict] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        match = _HEADING.match(line)
        if match:
            if len(versions) >= limit:
                break
            versions.append({"version": match.group(1), "title": match.group(2) or "", "sections": []})
        elif not versions:
            continue
        elif line.startswith("### "):
            versions[-1]["sections"].append({"title": line[4:].strip(), "items": []})
        elif line.startswith("- "):
            if not versions[-1]["sections"]:
                versions[-1]["sections"].append({"title": "", "items": []})
            versions[-1]["sections"][-1]["items"].append(line[2:].strip())
    return versions


def _inline(text: str) -> str:
    safe = html.escape(text)
    safe = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", safe)


def whats_new_page_html(theme, current: str, *, animation: bool = True, changelog: str | None = None) -> str:
    versions = parse_changelog(load_changelog() if changelog is None else changelog)
    cards = []
    for index, version in enumerate(versions):
        sections = "".join(
            (f"<h3>{_inline(section['title'])}</h3>" if section["title"] else "")
            + "<ul>" + "".join(f"<li>{_inline(item)}</li>" for item in section["items"]) + "</ul>"
            for section in version["sections"] if section["items"]
        )
        cards.append(
            f'<details class="card" style="animation-delay:{index * 70}ms"{" open" if index == 0 else ""}>'
            f'<summary><strong>{html.escape(version["version"])}</strong> {_inline(version["title"])}</summary>{sections}</details>'
        )
    if not cards:
        cards.append('<div class="card">Das Änderungsprotokoll ist in dieser Version nicht enthalten.</div>')
    body = f"""<style>
.card {{ margin-top:12px; }} summary {{ cursor:pointer; font-size:17px; font-weight:600; }} summary strong {{ color:{theme.accent}; margin-right:6px; }}
h3 {{ font-size:15px; margin:18px 0 6px; }} li {{ margin:7px 0; line-height:1.6; }} ul {{ padding-left:20px; margin:0; }}
code {{ background:{theme.bg}; border-radius:6px; padding:1px 6px; }}
</style>
<h1>Was ist neu?</h1><p class="lead">Du verwendest Nexlori {html.escape(current)}.</p>{''.join(cards)}

<div class="row"><a class="button" href="nexlori://browser/home">Zur Startseite</a>
<a class="button secondary" href="{REPOSITORY_URL}/releases">Alle Versionen auf GitHub</a></div>"""
    return _shell(theme, "Was ist neu", body, animation=animation)

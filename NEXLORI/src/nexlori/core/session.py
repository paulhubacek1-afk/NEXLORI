"""Offene Tabs für den nächsten Start merken (nach einem Update-Neustart oder auf Wunsch immer).

Die Datei bleibt lokal, enthält nur Titel und Adressen und wird beim Einlesen gelöscht.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

SESSION_FILE = "session.json"
MAX_TABS = 60
MAX_URL = 4096
INTERNAL_PAGES = ("nexlori://game", "nexlori://addons", "nexlori://home-network", "nexlori://whats-new")


def is_restorable(url: object) -> bool:
    if not isinstance(url, str) or not url or len(url) > MAX_URL:
        return False
    if url in INTERNAL_PAGES:
        return True
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)


def save_session(path: str | Path, tabs: list[dict[str, str]], active: int) -> bool:
    """Speichert die Tabs; ohne wiederherstellbare Tabs wird eine alte Datei entfernt."""
    path = Path(path)
    kept, active_kept = [], 0
    for index, tab in enumerate(tabs):
        if not is_restorable(tab.get("url")) or len(kept) >= MAX_TABS:
            continue
        if index == active:
            active_kept = len(kept)
        kept.append({"url": tab["url"], "title": str(tab.get("title") or "")[:200]})
    if not kept:
        path.unlink(missing_ok=True)
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"tabs": kept, "active": active_kept}, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    return True


def take_session(path: str | Path) -> dict | None:
    """Liest die gemerkten Tabs genau einmal: So kann eine Seite, die abstürzt, keine Startschleife auslösen."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    try:
        path.unlink(missing_ok=True)
    except OSError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("tabs"), list):
        return None
    tabs = [
        {"url": tab["url"], "title": str(tab.get("title") or "")[:200]}
        for tab in data["tabs"][:MAX_TABS]
        if isinstance(tab, dict) and is_restorable(tab.get("url"))
    ]
    if not tabs:
        return None
    active = data.get("active")
    if not isinstance(active, int) or isinstance(active, bool) or not 0 <= active < len(tabs):
        active = 0
    return {"tabs": tabs, "active": active}

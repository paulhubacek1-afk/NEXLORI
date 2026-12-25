"""Rekorde von Nexlori Arcade, lokal gespeichert."""
from __future__ import annotations

import json
import os
from pathlib import Path

MODES = ("classic", "endless", "turbo")
MESSAGE_PREFIX = "NEXLORI_ARCADE:"
SCORES_FILE = "arcade.json"
MAX_SCORE = 1_000_000


def _clean(data: object) -> dict[str, int]:
    if not isinstance(data, dict):
        return {}
    return {
        mode: data[mode] for mode in MODES
        if isinstance(data.get(mode), int) and not isinstance(data.get(mode), bool) and 0 < data[mode] <= MAX_SCORE
    }


def load_scores(path: str | Path) -> dict[str, int]:
    try:
        return _clean(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def record_score(path: str | Path, message: str) -> bool:
    """Verarbeitet eine Meldung der Spielseite. Nur gültige, höhere Werte werden gespeichert."""
    if not message.startswith(MESSAGE_PREFIX) or len(message) > 200:
        return False
    try:
        data = json.loads(message[len(MESSAGE_PREFIX):])
        entry = _clean({data["mode"]: data["score"]})
    except (ValueError, KeyError, TypeError):
        return False
    scores = load_scores(path)
    better = {mode: score for mode, score in entry.items() if score > scores.get(mode, 0)}
    if not better:
        return False
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({**scores, **better}), encoding="utf-8")
    os.replace(tmp, path)
    return True

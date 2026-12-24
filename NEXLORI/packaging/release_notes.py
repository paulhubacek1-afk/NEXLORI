"""Schreibt den Abschnitt einer Version aus CHANGELOG.md in eine Datei (für GitHub-Releases und das Update-Center).

Aufruf: python packaging/release_notes.py 1.6.0-build.142 notes.md
"""
import re
import sys
from pathlib import Path


def section(changelog: str, version: str) -> str:
    base = re.split(r"[-+]", version.removeprefix("v"))[0]
    match = re.search(rf"^## {re.escape(base)}\b.*?$(.*?)(?=^## |\Z)", changelog, re.MULTILINE | re.DOTALL)
    return match.group(1).strip() if match else ""


if __name__ == "__main__":
    text = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    notes = section(text, sys.argv[1]) or f"Nexlori {sys.argv[1]}"
    Path(sys.argv[2]).write_text(notes + "\n", encoding="utf-8")

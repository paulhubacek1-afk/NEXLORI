"""Nur ein Nexlori pro Benutzerprofil: Ein zweiter Start holt das vorhandene Fenster nach vorn oder öffnet dort den Link.

Ohne diese Sperre lief nach dem Schließen (Infobereich) ein altes Nexlori weiter, während ein zweites startete. Beide
teilten sich ein Profil, und ein geladenes Update konnte die benutzte Programmdatei nicht sauber ersetzen.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

MAX_MESSAGE = 16_384


def server_name(settings_path: str | Path) -> str:
    return "nexlori-" + hashlib.sha256(str(Path(settings_path).absolute()).lower().encode()).hexdigest()[:20]


def notify_running_instance(name: str, target: str = "", timeout_ms: int = 700) -> bool:
    """Meldet sich beim laufenden Nexlori. ``True`` heißt: übernommen, dieser Start kann enden."""
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(timeout_ms):
        return False
    if os.name == "nt":
        try:  # sonst darf das andere Fenster unter Windows nicht in den Vordergrund
            import ctypes

            ctypes.windll.user32.AllowSetForegroundWindow(-1)
        except (OSError, AttributeError):
            pass
    socket.write(json.dumps({"open": target[:8000]}).encode("utf-8") + b"\n")
    socket.flush()
    # Erst die Antwort zählt: Ein hängendes Nexlori darf den neuen Start nicht verschlucken.
    if not socket.waitForReadyRead(3000):
        return False
    return bytes(socket.readAll().data()).startswith(b"ok")


class InstanceServer(QObject):
    opened = Signal(str)

    def __init__(self, name: str, parent: QObject | None = None):
        super().__init__(parent)
        self._sockets: list[QLocalSocket] = []
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._accept)
        if not self._server.listen(name):
            QLocalServer.removeServer(name)  # Rest eines abgestürzten Nexlori
            self._server.listen(name)

    @property
    def active(self) -> bool:
        return self._server.isListening()

    def close(self) -> None:
        self._server.close()

    def _accept(self) -> None:
        while (socket := self._server.nextPendingConnection()) is not None:
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(lambda s=socket: self._forget(s))
            self._sockets.append(socket)
            if socket.bytesAvailable():
                self._read(socket)

    def _forget(self, socket: QLocalSocket) -> None:
        if socket in self._sockets:
            self._sockets.remove(socket)
            socket.deleteLater()

    def _read(self, socket: QLocalSocket) -> None:
        if socket.bytesAvailable() > MAX_MESSAGE:
            socket.abort()
            return
        if not socket.canReadLine():
            return
        try:
            data = json.loads(bytes(socket.readLine().data()).decode("utf-8"))
            target = data["open"]
        except (ValueError, KeyError, TypeError):
            socket.abort()
            return
        if not isinstance(target, str):
            socket.abort()
            return
        socket.write(b"ok\n")
        socket.flush()
        self.opened.emit(target)

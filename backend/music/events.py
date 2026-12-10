"""Journal des dernières erreurs, affiché dans le diagnostic (jamais de contenu sensible)."""

from __future__ import annotations

import re
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

_URL = re.compile(r"(https?://[^\s?#]+)[?#][^\s]*")
_PROFILE = re.compile(r"([A-Za-z]:\\Users\\)[^\\/\s]+", re.IGNORECASE)


def redact(text: str) -> str:
    """Retire ce qui pourrait identifier l'utilisateur : paramètres d'URL (jetons), chemins personnels."""
    text = _URL.sub(r"\1", text or "")
    for path, label in ((tempfile.gettempdir(), "<temp>"), (str(Path.home()), "~")):
        text = re.sub(re.escape(path), lambda _m, label=label: label, text, flags=re.IGNORECASE)
    return _PROFILE.sub(lambda m: m.group(1) + "…", text)


class RecentErrors:
    def __init__(self, size: int = 20) -> None:
        self._items: deque[dict[str, Any]] = deque(maxlen=size)
        self._lock = threading.Lock()

    def record(self, context: str, message: str) -> None:
        with self._lock:
            self._items.appendleft({"time": time.time(), "context": redact(context)[:300], "message": redact(message)[:500]})

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._items)


recent_errors = RecentErrors()

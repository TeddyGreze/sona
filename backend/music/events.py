"""Journal des dernières erreurs, affiché dans le diagnostic (jamais de contenu sensible)."""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any


class RecentErrors:
    def __init__(self, size: int = 20) -> None:
        self._items: deque[dict[str, Any]] = deque(maxlen=size)
        self._lock = threading.Lock()

    def record(self, context: str, message: str) -> None:
        with self._lock:
            self._items.appendleft({"time": time.time(), "context": context[:300], "message": message[:500]})

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._items)


recent_errors = RecentErrors()

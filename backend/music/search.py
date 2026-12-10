"""Recherche texte : validation, cache court et file dédiée (indépendante des téléchargements)."""

from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from . import extract
from .validation import InvalidInput

MAX_QUERY = 200
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")


def clean_query(raw: str) -> str:
    query = re.sub(r"\s+", " ", _CONTROL.sub(" ", raw or "")).strip()
    if not query:
        raise InvalidInput("Tapez quelques mots ou collez un lien.")
    if len(query) > MAX_QUERY:
        raise InvalidInput("Recherche trop longue.")
    return query


class SearchService:
    def __init__(
        self,
        ttl_s: float = 600,
        max_entries: int = 64,
        concurrency: int = 2,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_s = ttl_s
        self.max_entries = max_entries
        self.clock = clock
        self._cache: OrderedDict[str, tuple[float, list[dict[str, Any]]]] = OrderedDict()
        self._lock = threading.Lock()
        # Les recherches ne patientent jamais derrière les téléchargements, mais restent bornées.
        self._slots = threading.BoundedSemaphore(concurrency)

    def search(self, raw: str, limit: int = 8) -> list[dict[str, Any]]:
        query = clean_query(raw)
        key = f"{limit}:{query.casefold()}"
        now = self.clock()
        with self._lock:
            hit = self._cache.get(key)
            if hit and now - hit[0] < self.ttl_s:
                self._cache.move_to_end(key)
                return hit[1]
        with self._slots:
            results = extract.search(query, limit=limit)
        # YouTube renvoie parfois une page dégradée sans les chaînes : on l'affiche sans la garder.
        if results and not any(r.get("uploader") for r in results):
            return results
        with self._lock:
            self._cache[key] = (self.clock(), results)
            self._cache.move_to_end(key)
            while len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)
        return results

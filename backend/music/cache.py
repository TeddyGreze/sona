"""Dossier temporaire par piste, purgé par ancienneté et par taille totale."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

_POSIX = os.name != "nt"


class Cache:
    def __init__(self, root: Path, ttl_s: int, max_bytes: int) -> None:
        self.root = root
        self.ttl_s = ttl_s
        self.max_bytes = max_bytes

    def new_dir(self, name: str) -> Path:
        path = self.root / name
        path.mkdir(parents=True, exist_ok=True)
        if _POSIX:  # Windows : le dossier temporaire est déjà propre à l'utilisateur
            os.chmod(self.root, 0o700)
            os.chmod(path, 0o700)
        return path

    def touch(self, name: str) -> None:
        path = self.root / name
        if path.is_dir():
            os.utime(path)

    @staticmethod
    def _size(path: Path) -> int:
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())

    def size(self) -> int:
        if not self.root.is_dir():
            return 0
        return sum(self._size(p) for p in self.root.iterdir() if p.is_dir())

    def clear(self, protected: set[str] | frozenset[str] = frozenset()) -> tuple[set[str], int]:
        """Supprime tout sauf les dossiers des tâches en cours. Renvoie (dossiers supprimés, octets libérés)."""
        if not self.root.is_dir():
            return set(), 0
        removed, freed = set(), 0
        for path in self.root.iterdir():
            if path.is_dir() and path.name not in protected:
                size = self._size(path)
                shutil.rmtree(path, ignore_errors=True)
                if not path.exists():
                    removed.add(path.name)
                    freed += size
        return removed, freed

    def purge(self, protected: set[str] | frozenset[str] = frozenset(), now: float | None = None) -> set[str]:
        """Supprime les dossiers expirés, puis les plus anciens tant que le plafond est dépassé."""
        if not self.root.is_dir():
            return set()
        now = now or time.time()
        entries = [
            (p.stat().st_mtime, p)
            for p in self.root.iterdir()
            if p.is_dir() and p.name not in protected
        ]
        entries.sort()
        removed: set[str] = set()
        keep: list[tuple[float, Path]] = []
        for mtime, path in entries:
            if now - mtime > self.ttl_s:
                shutil.rmtree(path, ignore_errors=True)
                removed.add(path.name)
            else:
                keep.append((mtime, path))

        total = sum(self._size(p) for p in self.root.iterdir() if p.is_dir())
        for _mtime, path in keep:
            if total <= self.max_bytes:
                break
            size = self._size(path)
            shutil.rmtree(path, ignore_errors=True)
            removed.add(path.name)
            total -= size
        return removed

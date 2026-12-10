"""Annulation coopérative : un jeton par tâche, qui tue aussi les sous-processus enregistrés."""

from __future__ import annotations

import subprocess
import threading


class Cancelled(Exception):
    """La tâche a été annulée par l'utilisateur."""


class CancelToken:
    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._procs: set[subprocess.Popen] = set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            procs = list(self._procs)
        for proc in procs:
            _kill(proc)

    def check(self) -> None:
        if self._event.is_set():
            raise Cancelled()

    def register(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._procs.add(proc)
        if self._event.is_set():
            _kill(proc)

    def unregister(self, proc: subprocess.Popen) -> None:
        with self._lock:
            self._procs.discard(proc)

    def wait_slot(self, slots: threading.Semaphore, poll: float = 0.2) -> None:
        """Attend une place libre dans `slots`, en abandonnant dès que le jeton est annulé."""
        while not slots.acquire(timeout=poll):
            self.check()
        if self._event.is_set():
            slots.release()
            raise Cancelled()


def _kill(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass

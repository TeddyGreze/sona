"""Registre en mémoire des tâches et diffusion de leurs événements (SSE).

Les workers tournent dans des threads ; `publish` est donc thread-safe et
renvoie les événements vers la boucle asyncio de chaque abonné.
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Job:
    kind: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    created: float = field(default_factory=time.time)
    payload: Any = None
    last_event: dict | None = None
    finished: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue]] = field(default_factory=list, repr=False)

    def publish(self, event: dict, final: bool = False) -> None:
        with self._lock:
            if self.finished:
                return
            self.last_event = event
            self.finished = final
            subscribers = list(self._subscribers)
        for loop, queue in subscribers:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, (event, final))
            except RuntimeError:  # boucle fermée : abonné parti
                pass


class JobStore:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def create(self, kind: str, payload: Any = None) -> Job:
        job = Job(kind=kind, payload=payload)
        with self._lock:
            self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> Job | None:
        return self._jobs.get(job_id)

    def active_ids(self) -> set[str]:
        return {j.id for j in list(self._jobs.values()) if not j.finished}

    def cancel_all(self) -> None:
        """Annule toutes les tâches (et tue leurs sous-processus) avant un arrêt du serveur."""
        for job in list(self._jobs.values()):
            token = getattr(job.payload, "token", None)
            if token is not None:
                token.cancel()

    def forget(self, job_ids: set[str]) -> None:
        with self._lock:
            for job_id in job_ids:
                self._jobs.pop(job_id, None)

    async def subscribe(self, job_id: str) -> AsyncIterator[dict]:
        job = self.get(job_id)
        if job is None:
            return
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        with job._lock:
            snapshot, finished = job.last_event, job.finished
            if not finished:
                job._subscribers.append((loop, queue))
        if snapshot is not None:
            yield snapshot
        if finished:
            return
        try:
            while True:
                event, final = await queue.get()
                yield event
                if final:
                    return
        finally:
            with job._lock:
                if (loop, queue) in job._subscribers:
                    job._subscribers.remove((loop, queue))

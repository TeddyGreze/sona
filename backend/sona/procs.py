"""Lancement des sous-processus : liste d'arguments (jamais de shell), exécutable résolu par `binaries`,
aucune entrée standard et, sous Windows, aucune fenêtre de console qui clignote."""

from __future__ import annotations

import subprocess
import sys
from typing import Any

from . import binaries

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _prepare(args: list[str], kwargs: dict[str, Any]) -> list[str]:
    exe = binaries.find(args[0])
    if exe is None:
        raise FileNotFoundError(args[0])
    kwargs.setdefault("stdin", subprocess.DEVNULL)
    kwargs["creationflags"] = kwargs.get("creationflags", 0) | NO_WINDOW
    return [exe, *args[1:]]


def popen(args: list[str], **kwargs: Any) -> subprocess.Popen:
    return subprocess.Popen(_prepare(args, kwargs), **kwargs)


def run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
    return subprocess.run(_prepare(args, kwargs), **kwargs)

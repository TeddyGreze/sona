"""Enregistrement natif de l'application de bureau.

Les WebViews ne gèrent pas toutes les téléchargements ni `showDirectoryPicker` : l'enveloppe de bureau ouvre la
boîte de dialogue système, puis transmet le chemin choisi avec le jeton secret du lancement. Le chemin ne passe
jamais par la page ; ces routes n'existent pas en dehors de l'application de bureau.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from .validation import InvalidInput

TOKEN_HEADER = "x-sona-token"


def free_name(directory: Path, name: str) -> str:
    """Nom libre dans le dossier : « x.mp3 », sinon « x (2).mp3 »… On n'écrase jamais un fichier existant."""
    stem, dot, ext = name.rpartition(".")
    if not stem:
        stem, dot, ext = name, "", ""
    candidate, n = name, 2
    while (directory / candidate).exists():
        candidate = f"{stem} ({n}){dot}{ext}"
        n += 1
    return candidate


def target_file(value: str) -> Path:
    """Chemin de fichier choisi dans la boîte « Enregistrer » : absolu, dans un dossier existant."""
    path = Path(value)
    if not path.is_absolute() or not path.name:
        raise InvalidInput("Emplacement d'enregistrement invalide.")
    if not path.parent.is_dir():
        raise InvalidInput("Le dossier choisi n'existe plus.")
    if path.is_dir():
        raise InvalidInput("Choisissez un nom de fichier, pas un dossier.")
    return path


def target_dir(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or not path.is_dir():
        raise InvalidInput("Le dossier choisi n'existe plus.")
    return path


def copy_atomic(src: Path, dest: Path) -> None:
    """Copie complète ou rien : un fichier temporaire à côté de la destination, puis renommage."""
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".sona-", suffix=".part")
    os.close(fd)
    try:
        shutil.copyfile(src, tmp)
        os.replace(tmp, dest)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise

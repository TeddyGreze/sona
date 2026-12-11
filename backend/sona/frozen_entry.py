"""Point d'entrée du backend figé (PyInstaller), lancé par l'application de bureau.

Ordre impératif : sortie redirigée vers un journal (pas de console), puis activation de la copie de yt-dlp
(mise à jour en tête de `sys.path`), et seulement ensuite le serveur, qui importe yt-dlp.

Modes :
- (aucun argument)                        serveur, piloté par l'enveloppe (variables SONA_*) ;
- --ytdlp-selftest <dossier> <résultat>    auto-test d'une mise à jour de yt-dlp, dans un processus neuf ;
- --ytdlp-install <version> <résultat>     maintenance : installe une version précise de yt-dlp (mêmes vérifications) ;
- --self-check <résultat>                  auto-contrôle hors ligne (tests de fumée du CI).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

LOG_MAX_BYTES = 1_000_000


def _redirect_output() -> None:
    """Application fenêtrée : sys.stdout et sys.stderr n'existent pas ; on écrit dans un journal tournant."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    from .userdata import prepare_data_dir

    logs = prepare_data_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / "backend.log"
    if log.exists() and log.stat().st_size > LOG_MAX_BYTES:
        log.replace(logs / "backend.log.1")
    stream = open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 - ouvert pour toute la vie du processus
    sys.stdout = sys.stderr = stream


def _install(version: str, result_file: Path) -> int:
    from .ytdlp_runtime import RuntimeStore, RuntimeUpdater, UpdateError

    try:
        RuntimeUpdater(RuntimeStore.default(), running_version="0").install(version)
        result: dict[str, object] = {"ok": True, "version": version}
    except UpdateError as exc:
        result = {"ok": False, "error": str(exc)}
    result_file.write_text(json.dumps(result), encoding="utf-8")
    return 0 if result["ok"] else 1


def _self_check(result_file: Path) -> int:
    import tempfile

    from . import self_check
    from .ytdlp_runtime import RuntimeStore, activate

    activation = activate(RuntimeStore.default())
    result = self_check.run(Path(tempfile.mkdtemp(prefix="sona-self-check-")))
    result["ytdlp"] = activation
    result_file.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if result["ok"] else 1


def main(argv: list[str] | None = None) -> None:
    args = sys.argv[1:] if argv is None else argv
    if args[:1] == ["--ytdlp-selftest"] and len(args) == 3:
        from .ytdlp_runtime import selftest_main

        sys.exit(selftest_main(Path(args[1]), Path(args[2])))

    if args[:1] == ["--ytdlp-install"] and len(args) == 3:
        sys.exit(_install(args[1], Path(args[2])))

    if args[:1] == ["--self-check"] and len(args) == 2:
        sys.exit(_self_check(Path(args[1])))

    _redirect_output()
    from .ytdlp_runtime import RuntimeStore, activate

    activate(RuntimeStore.default())
    from .main import serve

    serve()


if __name__ == "__main__":
    main()

#!/usr/bin/env bash
# Lance une étape du CI ; en cas d'échec, publie la fin de sa sortie en annotation GitHub (lisible sans
# authentification, contrairement aux journaux bruts).   Usage : ci_step.sh "Titre" commande [arguments…]
title="$1"; shift
log="$(mktemp)"
set -o pipefail
"$@" 2>&1 | tee "$log"
code=${PIPESTATUS[0]}
if [ "$code" -ne 0 ]; then
  # GitHub tronque une annotation vers 4 Ko : on ne garde que la fin, là où se trouve l'erreur.
  tail_text="$(tail -n 40 "$log" | tail -c 3000 | sed -e 's/%/%25/g' -e 's/\r/%0D/g' | awk '{printf "%s%%0A", $0}')"
  echo "::error title=${title} (code ${code})::${tail_text}"
fi
rm -f "$log"
exit "$code"

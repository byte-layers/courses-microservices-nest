#!/bin/sh
# Rattrapage : copie dans votre projet l'état complet du code à la fin d'une étape.
# Usage : sh catch-up.sh 00   Vos fichiers modifiés sont écrasés : committez avant.
# Le script peut être relancé sans danger. Compatible sh et Git Bash (pas de rsync).
set -eu
STEP=${1:-}
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/solutions/$STEP"
DEST=${HOPLA_DIR:-$HOME/byte-layers/microservices/hopla}
[ -n "$STEP" ] && [ -d "$SRC" ] || { echo "Étape inconnue : « $STEP ». Étapes disponibles : $(ls "$HERE/solutions" | tr '\n' ' ')"; exit 1; }
mkdir -p "$DEST"
cp -R "$SRC/." "$DEST/"
(cd "$DEST" && npm install --no-audit --no-fund >/dev/null && npm run build -w @hopla/contracts >/dev/null)
echo "État de fin d'étape $STEP copié dans $DEST, dépendances installées, contrat construit. Relisez git status, puis committez."

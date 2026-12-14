#!/usr/bin/env bash
# Cosecha clasificada local: guarda la cola del día en la bóveda, sin pasar
# por GitHub y sin publicar nada.
#
#   scripts/cosecha-diaria.sh
#   COSECHA_DESTINO=~/otra/carpeta scripts/cosecha-diaria.sh
#
# Para ejecutarlo cada mañana, agrega a `crontab -e`:
#   30 8 * * * cd ~/Repositorios/porlaanarquia && scripts/cosecha-diaria.sh

set -euo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$raiz"

destino="${COSECHA_DESTINO:-$HOME/Documentos/Antarquia/PorLaAnarquia/Cosecha}"
mkdir -p "$destino"

fecha="$(date +%F)"
base="$destino/$fecha"

python3 scripts/cosecha.py --salida "$base"
cp "$base.md" "$destino/Última cosecha.md"

printf 'Cosecha del %s: %s\n' "$fecha" "$base.md"

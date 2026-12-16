#!/usr/bin/env bash
# Cosecha automática: se queda con fuentes o textos anarquistas y agrega a
# datos/ solo un extracto de la fuente, con su crédito y enlace.
#
# No escribe texto propio y no publica por su cuenta: deja los JSON listos
# para `scripts/publicar.sh`. Para publicar en la misma corrida:
#
#   PUBLICAR=1 scripts/cosecha-automatica.sh
#
# Para usar otro índice de vistos (pruebas):
#
#   COSECHA_VISTOS=/tmp/vistos.json scripts/cosecha-automatica.sh

set -euo pipefail

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$raiz"

destino="${COSECHA_DESTINO:-$HOME/Documentos/Antarquia/PorLaAnarquia/Cosecha}"
vistos="${COSECHA_VISTOS:-$raiz/bandeja/vistos.json}"
cache="${COSECHA_CACHE:-$raiz/bandeja/cache}"
mkdir -p "$destino"

fecha="$(date +%F)"
base="$destino/$fecha"

python3 scripts/cosecha.py --solo-anarquistas --solo-chile --solo-espanol \
  --vistos "$vistos" --cache "$cache" --salida "$base"
python3 scripts/importar.py --automatico --json "$base.json"

if [[ "${PUBLICAR:-0}" == "1" ]]; then
  if git diff --quiet -- datos/; then
    printf 'Sin cambios en datos/: no se publica.\n'
  else
    scripts/publicar.sh "cosecha: extractos anarquistas del $fecha"
  fi
fi

printf 'Cosecha automática del %s: %s\n' "$fecha" "$base.md"

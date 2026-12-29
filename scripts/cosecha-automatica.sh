#!/usr/bin/env bash
# Cosecha automática: se queda con fuentes o textos anarquistas y agrega a
# datos/ solo un extracto de la fuente, con su crédito y enlace.
#
# No escribe texto propio: por defecto deja los JSON listos para revisarlos y
# publicarlos con `scripts/publicar.sh`. Para publicar solo la cosecha en
# producción (sin arrastrar el resto de develop), usa `PUBLICAR=1`; esa vía
# llama a `scripts/publicar-cosecha.sh`:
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

python3 scripts/cosecha.py --regla-editorial \
  --vistos "$vistos" --cache "$cache" --salida "$base"
python3 scripts/importar.py --automatico --json "$base.json"

if [[ "${PUBLICAR:-0}" == "1" ]]; then
  if git diff --quiet -- datos/noticias.json datos/recortes.json datos/comunicados.json; then
    printf 'Sin cambios en datos/: no se publica.\n'
  else
    scripts/publicar-cosecha.sh "cosecha: extractos anarquistas del $fecha"
  fi
fi

printf 'Cosecha automática del %s: %s\n' "$fecha" "$base.md"

#!/usr/bin/env bash
# Genera las páginas WebP de un número de Zarpazo a partir de su PDF.
#
# Uso: scripts/zarpazo-paginas.sh RUTA.pdf nombre-base [ancho]
# Ejemplo: scripts/zarpazo-paginas.sh ~/Documentos/Editorial/Zarpazo/Pasquin-planas-2026-12-22.pdf zarpazo-00-agua
#
# Escribe assets/zarpazo/<nombre-base>-1.webp, -2.webp, ... (1320 px de ancho).
# Requiere pdftoppm (poppler-utils) e ImageMagick (magick).

set -euo pipefail

pdf="${1:?falta la ruta del PDF}"
base="${2:?falta el nombre base, por ejemplo zarpazo-00-agua}"
ancho="${3:-1320}"

for bin in pdftoppm magick; do
  command -v "$bin" >/dev/null || { echo "falta $bin en el PATH" >&2; exit 1; }
done

[[ -f "$pdf" ]] || { echo "no existe el PDF: $pdf" >&2; exit 1; }

raiz="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
destino="$raiz/assets/zarpazo"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

mkdir -p "$destino"
pdftoppm -png -scale-to-x "$ancho" -scale-to-y -1 "$pdf" "$tmp/pagina"

i=0
for img in "$tmp"/pagina-*.png; do
  i=$((i + 1))
  magick "$img" -quality 82 "$destino/$base-$i.webp"
  echo "assets/zarpazo/$base-$i.webp"
done

echo "$i página(s) generadas."

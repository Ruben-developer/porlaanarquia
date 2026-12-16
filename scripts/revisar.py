#!/usr/bin/env python3
"""Revisa que lo publicado cumpla la regla editorial por sección.

- Noticias, Eventos y Comunicados: de Chile o relacionadas con Chile, y en español.
- Lecturas y Efemérides: en español; pueden ser de otros contextos.
- Todo lo cosechado automáticamente (id `cos-`): además debe ser anarquista.

Uso:
  python3 scripts/revisar.py                  # informe de todo el archivo
  python3 scripts/revisar.py --solo-nuevos    # solo lo cosechado (id cos-)
  python3 scripts/revisar.py --aplicar        # elimina lo que no cumple

No toca la cosecha ni publica. Si `--aplicar` deja los datos inválidos,
restaura los archivos y sale con error.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))

import importar  # noqa: E402

# archivo -> True si la sección exige relación con Chile
ARCHIVOS = {
    "noticias.json": True,
    "recortes.json": False,
    "comunicados.json": True,
    "agenda.json": True,
    "efemerides.json": False,
}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Audita el contenido publicado según la regla editorial.")
    parser.add_argument("--aplicar", action="store_true",
                        help="eliminar los registros que no cumplen")
    parser.add_argument("--solo-nuevos", action="store_true",
                        help="revisar solo los registros cosechados (id cos-)")
    parser.add_argument("--json", type=Path,
                        help="guardar el informe en un archivo JSON")
    args = parser.parse_args()

    fuentes = importar.fuentes_de()
    tipos = importar.tipos_de_fuente()
    informe: dict[str, list[dict]] = {}
    cambios: dict[str, tuple[Path, str, list[dict]]] = {}
    revisados = 0
    fuera_total = 0

    for archivo, exige_chile in ARCHIVOS.items():
        ruta = RAIZ / "datos" / archivo
        datos = importar.leer_json(ruta)
        quedan, fuera = [], []
        for registro in datos:
            if args.solo_nuevos and not str(registro.get("id", "")).startswith("cos-"):
                quedan.append(registro)
                continue
            revisados += 1
            motivos = []
            motivos_chile: list[str] = []
            motivo_idioma = ""
            if exige_chile:
                chile, motivos_chile = importar.es_chile(registro, fuentes)
                if not chile:
                    motivos.append("no es de Chile")
            espanol, motivo_idioma = importar.es_espanol(registro, fuentes)
            if not espanol:
                motivos.append("no está en español")
            if str(registro.get("id", "")).startswith("cos-"):
                anarquista, motivos_anar = importar.es_anarquista(registro, tipos)
                if not anarquista:
                    motivos.append("no es anarquista")
            else:
                motivos_anar = []
            if not motivos:
                quedan.append(registro)
                continue
            fuera.append({
                "id": registro.get("id", ""),
                "titulo": registro.get("titulo", ""),
                "motivos": motivos,
                "chile": motivos_chile,
                "idioma": motivo_idioma,
                "anarquista": motivos_anar,
            })
        if fuera:
            informe[archivo] = fuera
            fuera_total += len(fuera)
            print(f"\n## {archivo} ({len(fuera)} de {len(datos)})")
            for registro in fuera:
                print(f"  ✗ {registro['id'][:14]:14} {registro['titulo'][:72]}")
                print(f"    - {' · '.join(registro['motivos'])}")
                if exige_chile and not registro["chile"]:
                    print(f"      Chile: {', '.join(registro['chile']) or 'sin señales'}")
                print(f"      Idioma: {registro['idioma']}")
            if args.aplicar:
                cambios[archivo] = (ruta, ruta.read_text(encoding="utf-8"), quedan)

    print(f"\nRevisados: {revisados} · fuera de la regla: {fuera_total}")

    if args.json:
        args.json.write_text(
            json.dumps(informe, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        print(f"Informe: {args.json}")

    if not args.aplicar:
        if fuera_total:
            print("\n(--aplicar: elimina estos registros)")
        return 0

    if not cambios:
        print("\nNada que eliminar.")
        return 0

    for ruta, _, quedan in cambios.values():
        importar.escribir_json(ruta, quedan)

    resultado = subprocess.run(
        ["node", "scripts/validar.mjs"], cwd=RAIZ, text=True,
        capture_output=True)
    if resultado.returncode != 0:
        print("\n✗ La validación falló; se restauran los datos.")
        print(resultado.stdout.strip())
        print(resultado.stderr.strip())
        for ruta, original, _ in cambios.values():
            ruta.write_text(original, encoding="utf-8")
        return 1

    print(f"\n{resultado.stdout.strip()}")
    print("Eliminados los registros que no cumplen. Revisa el diff y publica.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

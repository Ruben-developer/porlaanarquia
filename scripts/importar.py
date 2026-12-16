#!/usr/bin/env python3
"""Convierte la cola revisada en fichas y las inserta en datos/.

Flujo:
  1. Revisa `bandeja/cosecha.md` y marca con [x] lo que sirva.
  2. `python3 scripts/importar.py --borradores`
     Crea una ficha editable por cada titular marcado en `bandeja/borradores/`.
  3. Completa en cada ficha los campos editoriales (lugar, bajada, cuerpo...).
  4. `python3 scripts/importar.py --aplicar --solo-ver`
     Muestra qué se insertaría y qué falta.
  5. `python3 scripts/importar.py --aplicar`
     Inserta en `datos/*.json`, valida el esquema y revierte si algo falla.

No publica: después se usa `scripts/publicar.sh` como siempre.
Sin dependencias externas.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import unicodedata
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

DESTINOS = {
    "Noticia": {
        "archivo": "noticias.json",
        "requeridos": ["titulo", "categoria", "fecha", "lugar"],
        "campos": ["titulo", "categoria", "fecha", "lugar", "bajada",
                   "cuerpo", "imagen", "id"],
        "secciones": ["Bajada", "Cuerpo"],
        "atribuir": "cuerpo",
        "ayuda": "Escribe una bajada propia y el cuerpo de la nota. No copies "
                 "el artículo completo: enlaza la fuente.",
    },
    "Lectura": {
        "archivo": "recortes.json",
        "requeridos": ["titulo", "tipo", "texto"],
        "campos": ["tipo", "titulo", "texto", "cuerpo", "autor", "fuente",
                   "imagen", "id"],
        "secciones": ["Texto", "Cuerpo"],
        "atribuir": "texto",
        "ayuda": "El primer párrafo va en «Texto»; el resto, si lo hay, en "
                 "«Cuerpo».",
    },
    "Evento": {
        "archivo": "agenda.json",
        "requeridos": ["titulo", "inicio", "lugar", "ciudad", "descripcion"],
        "campos": ["titulo", "inicio", "hora", "hora_fin", "fin", "lugar",
                   "ciudad", "descripcion", "afiche", "id"],
        "secciones": ["Descripción"],
        "atribuir": "descripcion",
        "ayuda": "Indica lugar, ciudad y hora. La descripción puede ser la "
                 "convocatoria de la fuente, con enlace.",
    },
    "Comunicado": {
        "archivo": "comunicados.json",
        "requeridos": ["titulo", "fecha", "texto"],
        "campos": ["titulo", "fecha", "texto", "imagen", "id"],
        "secciones": ["Texto"],
        "atribuir": "texto",
        "ayuda": "Pega solo lo necesario y añade quién firma o de dónde viene.",
    },
    "Efeméride": {
        "archivo": "efemerides.json",
        "requeridos": ["titulo", "dia", "mes", "anio", "texto"],
        "campos": ["titulo", "dia", "mes", "anio", "texto", "detalle",
                   "imagen", "id"],
        "secciones": ["Texto", "Detalle"],
        "atribuir": "",
        "ayuda": "Completa día, mes y año del hecho histórico, no de la "
                 "publicación.",
    },
}

CABECERA = re.compile(r"^-\s*([a-zA-Z_]+)\s*:\s*(.*)$")
SECCION = re.compile(r"^##\s+(.+?)\s*$")
CASILLA = re.compile(r"^\s*-\s*\[([ xX])\]\s*\[(.+?)\]\((\S+?)\)")
COMENTARIO = re.compile(r"<!--.*?-->", re.S)


def clave(texto: str) -> str:
    """Minúsculas y sin tildes, para emparejar nombres de sección."""
    plano = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in plano if not unicodedata.combining(c)).lower().strip()


def id_de(enlace: str, titulo: str) -> str:
    base = enlace or titulo
    return "cos-" + hashlib.sha1(base.encode("utf-8")).hexdigest()[:10]


def leer_json(ruta: Path):
    return json.loads(ruta.read_text(encoding="utf-8"))


def escribir_json(ruta: Path, datos) -> None:
    ruta.write_text(
        json.dumps(datos, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def cargar_cola(ruta: Path) -> dict[str, dict]:
    if not ruta.exists():
        raise SystemExit(f"No existe la cola: {ruta}")
    datos = leer_json(ruta)
    items = datos.get("items", datos) if isinstance(datos, dict) else datos
    return {item.get("enlace", ""): item for item in items if item.get("enlace")}


def marcados(ruta: Path) -> list[tuple[str, str]]:
    """Devuelve (url, título) de cada casilla [x] del Markdown."""
    if not ruta.exists():
        raise SystemExit(f"No existe la cola revisada: {ruta}")
    salida = []
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        m = CASILLA.match(linea)
        if m and m.group(1).lower() == "x":
            salida.append((m.group(3), m.group(2)))
    return salida


def plantilla(item: dict) -> str:
    destino = item.get("destino", "Noticia")
    conf = DESTINOS.get(destino)
    if not conf:
        raise SystemExit(f"Destino desconocido en la cola: {destino}")

    ident = id_de(item.get("enlace", ""), item.get("titulo", ""))
    fila = {
        "id": ident,
        "destino": destino,
        "titulo": item.get("titulo", ""),
    }
    fecha = item.get("fecha", "")
    if destino == "Noticia":
        fila["categoria"] = item.get("categoria") or "Actualidad"
        fila["fecha"] = fecha
        fila["lugar"] = ""
    elif destino == "Lectura":
        fila["tipo"] = item.get("tipo_lectura") or "Artículo"
        fila["autor"] = ""
    elif destino == "Evento":
        fila["inicio"] = fecha
        fila["hora"] = ""
        fila["hora_fin"] = ""
        fila["lugar"] = ""
        fila["ciudad"] = ""
    elif destino == "Comunicado":
        fila["fecha"] = fecha
    elif destino == "Efeméride":
        fila["dia"] = ""
        fila["mes"] = ""
        fila["anio"] = ""

    fila["fuente"] = item.get("fuente", "")
    fila["enlace"] = item.get("enlace", "")
    clave_imagen = "afiche" if destino == "Evento" else "imagen"
    fila[clave_imagen] = ""

    lineas = [
        f"# {item.get('titulo', '')}",
        "",
        "<!-- Ficha de revisión. Completa los campos y las secciones; el",
        "     importador ignora los comentarios y te dirá qué falta.",
        f"     {conf['ayuda']} -->",
        "",
    ]
    for clave, valor in fila.items():
        lineas.append(f"- {clave}: {valor}")
    lineas.append("")
    for seccion in conf["secciones"]:
        lineas += [f"## {seccion}", ""]

    extracto = re.sub(r"\s+", " ", item.get("extracto") or "").strip()
    if extracto:
        lineas += ["<!-- Extracto de la fuente (no se importa):", f"     {extracto[:500]}", "-->", ""]
    return "\n".join(lineas).rstrip() + "\n"


def crear_borradores(args) -> int:
    cola = cargar_cola(args.json)
    seleccion = marcados(args.cola)
    if not seleccion:
        print("No hay casillas marcadas en la cola. Nada que hacer.")
        return 0

    args.borradores_dir.mkdir(parents=True, exist_ok=True)
    creados = omitidos = sin_datos = 0
    for enlace, titulo in seleccion:
        item = cola.get(enlace)
        if not item:
            print(f"  aviso: no está en el JSON de la cola: {titulo} <{enlace}>")
            sin_datos += 1
            continue
        ident = id_de(item.get("enlace", ""), item.get("titulo", ""))
        ruta = args.borradores_dir / f"{ident}.md"
        if ruta.exists() and not args.forzar:
            omitidos += 1
            continue
        ruta.write_text(plantilla(item), encoding="utf-8")
        creados += 1
        print(f"  {ruta}")

    print(f"\nBorradores: {creados} creados · {omitidos} ya existían · "
          f"{sin_datos} sin datos")
    if omitidos and not args.forzar:
        print("Usa --forzar solo si quieres pisar borradores ya editados.")
    if creados:
        print(f"Complétalos en {args.borradores_dir} y luego corre --aplicar.")
    return 0


def parsear_borrador(ruta: Path) -> tuple[dict, dict]:
    cabecera: dict[str, str] = {}
    secciones: dict[str, str] = {}
    seccion_actual = None
    buffer: list[str] = []

    for linea in ruta.read_text(encoding="utf-8").splitlines():
        m_sec = SECCION.match(linea)
        if m_sec:
            if seccion_actual:
                secciones[seccion_actual] = "\n".join(buffer).strip()
            seccion_actual = clave(m_sec.group(1))
            buffer = []
            continue
        if seccion_actual:
            buffer.append(linea)
            continue
        m_cab = CABECERA.match(linea)
        if m_cab:
            cabecera[m_cab.group(1).lower()] = m_cab.group(2).strip()

    if seccion_actual:
        secciones[seccion_actual] = "\n".join(buffer).strip()

    limpiar = lambda t: COMENTARIO.sub("", t or "").strip()
    secciones = {k: limpiar(v) for k, v in secciones.items()}
    return cabecera, secciones


def con_fuente(texto: str, fuente: str, enlace: str,
               prefijo: str = "Fuente:") -> str:
    texto = (texto or "").strip()
    if not texto or not enlace or enlace in texto:
        return texto
    credito = f"[{fuente}]({enlace})" if fuente else enlace
    return f"{texto}\n\n{prefijo} {credito}."


def construir(cab: dict, sec: dict, conf: dict) -> tuple[dict, list[str]]:
    registro: dict = {}
    faltan: list[str] = []

    for campo in conf["campos"]:
        if campo in ("id",):
            valor = cab.get("id", "").strip()
        else:
            valor = sec.get(campo, "") if campo in sec else cab.get(campo, "")
            valor = (valor or "").strip()
        if valor:
            registro[campo] = valor

    # Las secciones con tilde se normalizan en el parseo; se mapean aquí.
    for campo in conf["campos"]:
        if campo in registro:
            continue
        valor = sec.get(campo, "").strip()
        if valor:
            registro[campo] = valor

    if conf["atribuir"]:
        campo = conf["atribuir"]
        registro[campo] = con_fuente(
            registro.get(campo, ""), cab.get("fuente", ""), cab.get("enlace", "")
        )
        if not registro[campo]:
            registro.pop(campo, None)

    for campo in ("dia", "mes", "anio"):
        if campo in registro:
            try:
                registro[campo] = int(registro[campo])
            except ValueError:
                faltan.append(f"{campo} (debe ser un número)")

    if not registro.get("id"):
        registro["id"] = id_de(cab.get("enlace", ""), cab.get("titulo", ""))

    return registro, faltan


def revisar(registro: dict, conf: dict) -> list[str]:
    problemas = []
    for campo in conf["requeridos"]:
        if not str(registro.get(campo, "")).strip():
            problemas.append(f"falta «{campo}»")
    if conf["archivo"] == "noticias.json":
        if not registro.get("cuerpo") and not registro.get("imagen"):
            problemas.append("falta «cuerpo» o «imagen»")
    return problemas


def misma_entrada(registro: dict, otro: dict, archivo: str) -> bool:
    if registro.get("id") and registro.get("id") == otro.get("id"):
        return True
    if archivo == "agenda.json":
        return (registro.get("titulo") == otro.get("titulo")
                and registro.get("inicio") == otro.get("inicio"))
    if archivo == "efemerides.json":
        return (registro.get("titulo") == otro.get("titulo")
                and registro.get("anio") == otro.get("anio"))
    if archivo == "recortes.json":
        return registro.get("titulo") == otro.get("titulo")
    return (registro.get("titulo") == otro.get("titulo")
            and registro.get("fecha") == otro.get("fecha"))


TIPOS_ANARQUISTAS = {"anarquista", "anarcosindicalista", "archivo"}
TERMINOS_FUERTES = {
    "anarquismo", "anarquista", "anarquistas", "anarquica", "anarquico",
    "anarcosindicalismo", "anarcosindicalista", "anarcosindicalistas",
    "acrata", "acratas", "acracia", "cnt",
}
TERMINOS_AFINES = {
    "libertario", "libertaria", "libertarios", "libertarias",
    "autogestion", "autogestionario", "autogestionaria",
    "antiautoritario", "antiautoritaria", "antifascista", "antifascismo",
    "fai", "fora", "asambleario", "asamblearia", "comunal", "comunalidad",
}
TERMINOS_CHILE = {
    "chile", "chileno", "chilena", "chilenos", "chilenas",
    "santiago", "valparaiso", "vina del mar", "concepcion", "temuco",
    "valdivia", "puerto montt", "punta arenas", "arica", "iquique",
    "antofagasta", "calama", "tocopilla", "copiapo", "la serena",
    "coquimbo", "rancagua", "talca", "chillan", "osorno", "coyhaique",
    "puerto aysen", "puerto natales", "wallmapu", "mapuche", "mapuches",
    "araucania", "carabineros", "pdi", "gendarmeria", "la moneda",
    "estallido social", "18 de octubre", "convencion constitucional",
    "pudahuel", "maipu", "la florida", "recoleta", "independencia",
    "san bernardo", "la pintana", "puente alto", "cerro navia", "lo espejo",
    "estacion central", "plaza italia", "plaza dignidad", "nunoa",
    "providencia", "las condes", "quilicura", "renca", "conchali",
    "el bosque", "san miguel", "san joaquin", "pedro aguirre cerda",
    "pinochet", "allende", "boric", "kast", "bachelet", "pinera",
    "los rios", "la cisterna", "kallfuko",
    "monica caballero", "francisco solar", "nataly casanova",
    "juan flores", "javier recabarren", "claudio valenzuela",
    "franco contreras", "revista la brecha", "anarquismo sin adjetivos",
}
TERMINOS_RELEVANTES = {
    "paro general", "huelga general", "paro nacional", "huelga nacional",
    "paro internacional", "huelga internacional", "paro de mujeres",
    "huelga feminista",
}
DESTINOS_LOCALES = {"Noticia", "Evento", "Comunicado"}
IDIOMAS_PAIS = {"US": "en", "GB": "en", "CL": "es", "ES": "es",
                "AR": "es", "BO": "es", "BR": "pt", "CO": "es",
                "EC": "es", "MX": "es", "PE": "es", "PY": "es",
                "UY": "es", "VE": "es", "FR": "fr", "IT": "it",
                "DE": "de"}
ES_STOPWORDS = set("""
el la los las un una unos unas de del al a en y o u que por para con sin
sobre entre se su sus es son fue fueron como pero mas le les lo ya muy
tambien desde hasta cuando donde porque este esta estos estas ese esa esos
esas hay han ha ser estar tiene tienen hace hacen contra tras durante nos
nuestro nuestra nuestros nuestras os me te mi tu mis tus nada nadie todo
todos toda todas otro otra otros otras mismo misma solo aqui asi ahora
siempre nunca tampoco ademas aunque mientras luego entonces pues sino cada
cual cuales quien quienes algo alguien algun alguna alguno algunos algunas
mucho mucha muchos muchas poco poca pocos pocas tan tanto tanta
""".split())
EN_STOPWORDS = set("""
the and of to in for with on that this from was were is are by at it its
his her their they we you not have has had will would can could about
after before over under between during into through out up down off again
further then once here there when where why how all any both each few more
most other some such nor only own same than too very just now also been
being do does did doing if because until while against above below should
""".split())


def fuentes_de() -> dict[str, dict]:
    datos = leer_json(RAIZ / "datos" / "fuentes.json")
    return {f.get("nombre", ""): f for f in datos.get("fuentes", [])}


def tipos_de_fuente() -> dict[str, str]:
    return {nombre: (fuente.get("tipo") or "").lower()
            for nombre, fuente in fuentes_de().items()}


def texto_de(item: dict) -> str:
    return " ".join(str(item.get(k) or "") for k in (
        "titulo", "bajada", "cuerpo", "texto", "descripcion", "resumen",
        "extracto", "muestra"))


def es_chile(item: dict, fuentes: dict[str, dict]) -> tuple[bool, list[str]]:
    """Usa la marca de la cosecha; si falta, la recalcula."""
    if "chile" in item:
        return bool(item["chile"]), item.get("senales_chile", [])
    motivos = []
    if (item.get("pais") or "").upper() == "CL":
        motivos.append("fuente Chile")
    fuente = fuentes.get(item.get("fuente", ""), {})
    if (fuente.get("pais") or "").upper() == "CL":
        motivos.append("fuente Chile")
    for campo in ("lugar", "ciudad"):
        valor = clave(item.get(campo, ""))
        if not valor:
            continue
        encontrados_lugar = sorted(
            t for t in TERMINOS_CHILE
            if re.search(rf"\b{re.escape(t)}\b", valor)
        )
        if encontrados_lugar:
            motivos.append(f"{campo} Chile: " + ", ".join(encontrados_lugar[:3]))
    plano = clave(texto_de(item))
    encontrados = sorted(
        t for t in TERMINOS_CHILE if re.search(rf"\b{re.escape(t)}\b", plano)
    )
    if encontrados:
        motivos.append("menciona Chile: " + ", ".join(encontrados[:4]))
    relevantes = sorted(
        t for t in TERMINOS_RELEVANTES
        if re.search(rf"\b{re.escape(t)}\b", plano)
    )
    if relevantes:
        motivos.append("tema relevante: " + ", ".join(relevantes[:3]))
    if (re.search(r"\bmonica\b", plano)
            and re.search(r"\bfrancisco\b", plano)):
        motivos.append("caso Mónica y Francisco")
    return bool(motivos), motivos


def es_espanol(item: dict, fuentes: dict[str, dict]) -> tuple[bool, str]:
    """Usa la marca de la cosecha; si falta, la recalcula."""
    if "espanol" in item:
        return bool(item["espanol"]), item.get("senal_idioma", "")
    tokens = re.findall(r"[a-z0-9]+", clave(texto_de(item)))
    es = sum(1 for t in tokens if t in ES_STOPWORDS)
    en = sum(1 for t in tokens if t in EN_STOPWORDS)
    if es >= 3 and es > en:
        return True, f"español ({es} señales)"
    if en >= 3 and en > es:
        return False, f"inglés ({en} señales)"
    if es and not en:
        return True, f"español ({es} señales)"
    if en and not es:
        return False, f"inglés ({en} señales)"
    fuente = fuentes.get(item.get("fuente", ""), {})
    idioma = (item.get("idioma") or fuente.get("idioma")
              or IDIOMAS_PAIS.get((item.get("pais") or "").upper())
              or IDIOMAS_PAIS.get((fuente.get("pais") or "").upper()))
    if not idioma:
        lugar = clave(item.get("lugar", ""))
        idioma = "en" if any(x in lugar for x in (
            "estados unidos", "reino unido", "inglaterra", "eeuu")) else "es"
    return idioma == "es", f"idioma de la fuente ({idioma})"


def es_anarquista(item: dict, tipos: dict[str, str]) -> tuple[bool, list[str]]:
    """Usa la marca de la cosecha; si falta, la recalcula."""
    if "anarquista" in item:
        return bool(item["anarquista"]), item.get("senales_anarquistas", [])
    motivos = []
    tipo = tipos.get(item.get("fuente", ""), "")
    texto = texto_de(item)
    if tipo not in TIPOS_ANARQUISTAS:
        enlace_fuente = re.search(r"Extracto de \[([^\]]+)\]", texto)
        if enlace_fuente:
            tipo = tipos.get(enlace_fuente.group(1).strip(), tipo)
    if tipo in TIPOS_ANARQUISTAS:
        motivos.append(f"fuente {tipo}")
    tokens = set(re.findall(r"[a-z0-9]+", clave(texto)))
    fuertes = sorted(tokens & TERMINOS_FUERTES)
    afines = sorted(tokens & TERMINOS_AFINES)
    if fuertes:
        motivos.append("términos: " + ", ".join(fuertes[:4]))
    elif len(afines) >= 2:
        motivos.append("términos afines: " + ", ".join(afines[:4]))
    return bool(motivos), motivos


def limpiar_extracto(texto: str, maximo: int) -> str:
    texto = re.sub(r"\s+", " ", texto or "").strip()
    texto = re.sub(r"…+$", "", texto).strip()
    texto = re.sub(r"^(?:[#>*\-–—]+\s*)+", "", texto)
    texto = re.sub(r"\s+([,.;:!?])", r"\1", texto)
    if len(texto) <= maximo:
        return texto
    corte = maximo
    for marca in (". ", "! ", "? ", "; "):
        pos = texto.rfind(marca, 0, maximo)
        if pos >= int(maximo * 0.45):
            corte = pos + 1
            break
    else:
        pos = texto.rfind(" ", 0, maximo)
        if pos > 0:
            corte = pos
    fragmento = texto[:corte].rstrip(" ,;:-")
    if fragmento.endswith((".", "!", "?")):
        return fragmento
    return fragmento + "…"


def primera_frase(texto: str, maximo: int = 200) -> str:
    texto = limpiar_extracto(texto, maximo)
    m = re.search(r"[.!?](?:\s|$)", texto)
    if m and m.end() >= 60:
        return texto[:m.end()].strip()
    return texto


def registro_automatico(item: dict, max_extracto: int) -> tuple[dict | None, str]:
    """Arma una ficha con solo el extracto de la fuente y su crédito."""
    destino = item.get("destino", "")
    conf = DESTINOS.get(destino)
    if not conf:
        return None, "destino desconocido"
    if destino in ("Evento", "Efeméride"):
        return None, "requiere lugar o fecha histórica"

    texto = (item.get("muestra") or item.get("extracto")
             or item.get("resumen") or "")
    extracto = limpiar_extracto(texto, max_extracto)
    if len(extracto) < 60:
        return None, "extracto demasiado corto"

    fuente = item.get("fuente", "")
    enlace = item.get("enlace", "")
    registro = {
        "id": id_de(enlace, item.get("titulo", "")),
        "titulo": (item.get("titulo") or "").strip(),
    }
    if destino == "Noticia":
        registro.update({
            "categoria": item.get("categoria") or "Actualidad",
            "fecha": item.get("fecha", ""),
            "lugar": "Chile",
            "bajada": primera_frase(extracto),
            "cuerpo": con_fuente(extracto, fuente, enlace, "Extracto de"),
        })
    elif destino == "Lectura":
        registro.update({
            "tipo": item.get("tipo_lectura") or "Artículo",
            "texto": con_fuente(extracto, fuente, enlace, "Extracto de"),
            "fuente": fuente,
        })
    elif destino == "Comunicado":
        registro.update({
            "fecha": item.get("fecha", ""),
            "texto": con_fuente(extracto, fuente, enlace, "Extracto de"),
        })

    problemas = revisar(registro, conf)
    if problemas:
        return None, "; ".join(problemas)
    return registro, ""


def insertar(registros: list[dict], args) -> int:
    cambios: dict[str, list[dict]] = {}
    for entrada in registros:
        registro = entrada["registro"]
        conf = DESTINOS[entrada["destino"]]
        archivo = conf["archivo"]
        actual = leer_json(RAIZ / "datos" / archivo)
        existente = next(
            (x for x in actual if misma_entrada(registro, x, archivo)), None
        )
        if existente and not args.actualizar:
            print(f"· ya está en {archivo}: {registro.get('titulo')}")
            continue
        if existente:
            print(f"· se actualizará en {archivo}: {registro.get('titulo')}")
        cambios.setdefault(archivo, [])
        cambios[archivo].append({"registro": registro, "viejo": existente})

    if not cambios:
        print("\nNada que insertar.")
        return 0

    total = sum(len(v) for v in cambios.values())
    print(f"\nListos para insertar: {total}")
    for archivo, entradas in cambios.items():
        print(f"  {archivo}: {len(entradas)}")
        for e in entradas:
            print(f"    - {e['registro'].get('titulo')}")

    if args.solo_ver:
        print("\n(--solo-ver: no se escribió nada)")
        return 0

    rutas = {archivo: RAIZ / "datos" / archivo for archivo in cambios}
    respaldo = {a: p.read_text(encoding="utf-8") for a, p in rutas.items()}
    for archivo, entradas in cambios.items():
        lista = leer_json(rutas[archivo])
        nuevas = [e["registro"] for e in entradas if e["viejo"] is None]
        for e in entradas:
            if e["viejo"] is not None:
                indice = lista.index(e["viejo"])
                lista[indice] = e["registro"]
        if archivo == "recortes.json":
            lista = nuevas + lista
        else:
            lista.extend(nuevas)
        escribir_json(rutas[archivo], lista)

    node = shutil.which("node")
    if not node:
        print("\n✗ No encuentro node; restauro los datos para no dejarlos sin validar.")
        for archivo, texto in respaldo.items():
            rutas[archivo].write_text(texto, encoding="utf-8")
        return 1

    resultado = subprocess.run(
        [node, "scripts/validar.mjs"], cwd=RAIZ, text=True,
        capture_output=True,
    )
    if resultado.returncode != 0:
        print("\n✗ La validación falló; se restauran los datos.")
        print(resultado.stdout.strip())
        print(resultado.stderr.strip())
        for archivo, texto in respaldo.items():
            rutas[archivo].write_text(texto, encoding="utf-8")
        return 1

    print(f"\n{resultado.stdout.strip()}")
    print("Revisa el diff y publica con scripts/publicar.sh.")
    return 0


def aplicar(args) -> int:
    borradores = sorted(args.borradores_dir.glob("*.md"))
    if not borradores:
        print(f"No hay borradores en {args.borradores_dir}.")
        return 0

    registros = []
    errores = 0
    for ruta in borradores:
        cab, sec = parsear_borrador(ruta)
        destino = cab.get("destino", "")
        conf = DESTINOS.get(destino)
        if not conf:
            print(f"✗ {ruta.name}: destino desconocido «{destino}»")
            errores += 1
            continue
        registro, faltan = construir(cab, sec, conf)
        problemas = revisar(registro, conf)
        if faltan or problemas:
            print(f"· {ruta.name} ({destino}): sin completar")
            for p in dict.fromkeys(faltan + problemas):
                print(f"    - {p}")
            continue
        registros.append({"destino": destino, "registro": registro})

    if not registros:
        print("\nNada que insertar.")
        return 1 if errores else 0
    return insertar(registros, args)


def automatico(args) -> int:
    if not args.json.exists():
        print(f"No existe la cola: {args.json}")
        return 1
    datos = leer_json(args.json)
    items = datos.get("items", datos) if isinstance(datos, dict) else datos
    fuentes = fuentes_de()
    tipos = tipos_de_fuente()

    registros = []
    omitidos: dict[str, int] = {}
    for item in items:
        if item.get("estado") != "nuevo":
            omitidos["ya conocido o duplicado"] = omitidos.get("ya conocido o duplicado", 0) + 1
            continue
        anarquista, _ = es_anarquista(item, tipos)
        if not anarquista:
            omitidos["no anarquista"] = omitidos.get("no anarquista", 0) + 1
            continue
        espanol, _ = es_espanol(item, fuentes)
        if not espanol:
            omitidos["no está en español"] = omitidos.get("no está en español", 0) + 1
            continue
        if item.get("destino") in DESTINOS_LOCALES:
            chile, _ = es_chile(item, fuentes)
            if not chile:
                omitidos["no es de Chile"] = omitidos.get("no es de Chile", 0) + 1
                continue
        registro, motivo = registro_automatico(item, args.max_extracto)
        if not registro:
            omitidos[motivo] = omitidos.get(motivo, 0) + 1
            continue
        registros.append({"destino": item["destino"], "registro": registro})
        if len(registros) >= args.maximo:
            break

    print(f"Seleccionados: {len(registros)} de {len(items)} titulares")
    for motivo, cuenta in sorted(omitidos.items(), key=lambda x: -x[1]):
        print(f"  omitidos · {motivo}: {cuenta}")
    if not registros:
        return 0
    return insertar(registros, args)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Crea borradores desde la cola revisada y los inserta en datos/."
    )
    accion = parser.add_mutually_exclusive_group(required=True)
    accion.add_argument("--borradores", action="store_true",
                        help="crear fichas desde las casillas marcadas")
    accion.add_argument("--aplicar", action="store_true",
                        help="insertar los borradores completos en datos/")
    accion.add_argument("--automatico", action="store_true",
                        help="insertar sin revisión solo lo anarquista, con extracto")
    parser.add_argument("--cola", type=Path, default=RAIZ / "bandeja" / "cosecha.md",
                        help="Markdown revisado (por defecto bandeja/cosecha.md)")
    parser.add_argument("--json", type=Path, default=RAIZ / "bandeja" / "cosecha.json",
                        help="JSON de la cosecha (por defecto bandeja/cosecha.json)")
    parser.add_argument("--borradores-dir", type=Path,
                        default=RAIZ / "bandeja" / "borradores",
                        help="carpeta de fichas (por defecto bandeja/borradores)")
    parser.add_argument("--forzar", action="store_true",
                        help="pisar borradores existentes")
    parser.add_argument("--actualizar", action="store_true",
                        help="reemplazar en datos/ la ficha con el mismo id")
    parser.add_argument("--solo-ver", action="store_true",
                        help="mostrar qué se insertaría sin escribir")
    parser.add_argument("--max-extracto", type=int, default=420,
                        help="caracteres de extracto por ficha (por defecto 420)")
    parser.add_argument("--maximo", type=int, default=20,
                        help="máximo de fichas por corrida automática (por defecto 20)")
    args = parser.parse_args()

    if args.borradores:
        return crear_borradores(args)
    if args.automatico:
        return automatico(args)
    return aplicar(args)


if __name__ == "__main__":
    sys.exit(main())

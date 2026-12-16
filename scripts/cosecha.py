#!/usr/bin/env python3
"""Cosecha clasificada y deduplicada para Por la Anarquía.

Toma los feeds de `datos/fuentes.json`, descarga cada nota, la clasifica en la
sección y categoría que le corresponden dentro del portal y la compara con lo
ya publicado y con lo cosechado en corridas anteriores. No publica nada: deja
una cola de revisión en Markdown y JSON.

Secciones y categorías del portal
---------------------------------
- Noticia    → Solidaridad · Propaganda por los hechos · Liberación Animal.
               El portal genera categorías nuevas solo (ver README), así que si
               ninguna encaja se propone una y se marca `categoria_nueva`.
- Lectura    → Artículo · Biografía · Documento · Entrevista · Historia.
- Evento     → sin categoría (va a `agenda.json`).
- Comunicado → sin categoría.
- Efeméride  → sin categoría.

Capas de deduplicación
----------------------
1. URL canónica idéntica.
2. Huella exacta del texto normalizado (SHA-1).
3. Casi duplicado por similitud de fragmentos de 5 palabras (Jaccard).
4. Huella SimHash de 64 bits contra lo visto en otras corridas.
5. Posible mismo evento: título parecido, entidades compartidas y fechas
   próximas (±3 días).

Uso
---
    python3 scripts/cosecha.py                     # 7 días, con texto completo
    python3 scripts/cosecha.py --horas 36 --pais CL
    python3 scripts/cosecha.py --sin-texto         # rápido, solo el feed
    python3 scripts/cosecha.py --stdout            # imprime y no escribe

Salidas por defecto (dentro de `bandeja/`, que está en `.gitignore`):

    bandeja/cosecha.md       cola de revisión para leer y marcar
    bandeja/cosecha.json     la misma cola, para procesarla
    bandeja/vistos.json      índice de lo ya cosechado
    bandeja/cache/           páginas descargadas y su texto extraído

Sin dependencias: solo la biblioteca estándar.
"""

from __future__ import annotations

import sys

# No escribir .pyc: `scripts/__pycache__/bandeja...pyc` está versionado y no
# queremos que una simple importación lo modifique.
sys.dont_write_bytecode = True

import argparse
import hashlib
import html
import json
import re
import time
import unicodedata
import urllib.error
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import bandeja  # noqa: E402  (reutiliza descarga, parseo y normalización)

DATOS = RAIZ / "datos"
SALIDA = RAIZ / "bandeja"
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
ORDEN_DESTINOS = ["Noticia", "Lectura", "Evento", "Comunicado", "Efeméride"]
PRIORIDAD_ESTADO = {"nuevo": 0, "mismo evento": 1, "casi duplicado": 2, "repetido": 3}
UMBRAL_CASI = 0.55
UMBRAL_REPETIDO = 0.85
DIAS_EVENTO = 3

VACIAS = set("""
a al algo algun alguna algunas alguno algunos ante antes aquel aquella aquellas
aquello aquellos aqui asi aun aunque cada como con contra cual cuales cuando de
del desde donde dos el ella ellas ello ellos en entre era eran eres es esa esas
ese eso esos esta estaba estado estan estar estas este esto estos estoy fue
fueron ha habia han hasta hay la las le les lo los mas me mi mis mucho muchos
muy nada ni no nos nosotros o os otra otras otro otros para pero poco por
porque que quien quienes se sea segun ser si sin sobre solo son su sus tambien
tan tanto te tiene tienen todo todos tu tus un una unas uno unos usted ustedes
y ya
""".split())

TERMINOS_EVENTO = {
    "protesta", "marcha", "concentracion", "huelga", "charla", "taller",
    "talleres", "festival", "cine", "asamblea", "acto", "jornada",
    "convocatoria", "encuentro", "feria", "exposicion", "presentacion",
    "proyeccion", "movilizacion", "concierto", "seminario", "conversatorio",
    "conversatorio", "encuentro", "jornada", "manifestacion", "cacerolazo",
}
MESES_EVENTO = {"enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                "agosto", "septiembre", "octubre", "noviembre", "diciembre"}


# ---------------------------------------------------------------------------
# Normalización y huellas
# ---------------------------------------------------------------------------

def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, sin URL ni puntuación."""
    texto = bandeja.sin_tildes(texto or "")
    texto = re.sub(r"https?://\S+|www\.\S+", " ", texto)
    texto = re.sub(r"[^a-z0-9]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def palabras(texto: str, minimo: int = 3) -> list[str]:
    return [p for p in normalizar(texto).split() if len(p) >= minimo and p not in VACIAS]


def shingles(tokens: list[str], tamano: int = 5) -> set[str]:
    if not tokens:
        return set()
    if len(tokens) < tamano:
        return {" ".join(tokens)}
    return {" ".join(tokens[i:i + tamano]) for i in range(len(tokens) - tamano + 1)}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def hash_texto(normalizado: str) -> str:
    return hashlib.sha1(normalizado.encode("utf-8")).hexdigest()[:16]


def simhash(tokens: list[str]) -> int:
    if not tokens:
        return 0
    pesos: dict[str, int] = {}
    for token in tokens:
        pesos[token] = pesos.get(token, 0) + 1
    vector = [0] * 64
    for token, peso in pesos.items():
        huella = int.from_bytes(hashlib.md5(token.encode("utf-8")).digest()[:8], "big")
        for i in range(64):
            vector[i] += peso if (huella >> i) & 1 else -peso
    valor = 0
    for i in range(64):
        if vector[i] > 0:
            valor |= 1 << i
    return valor


def distancia_hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def entidades(texto: str) -> set[str]:
    """Nombres propios, siglas y años, en minúsculas y sin tildes."""
    propios = re.findall(r"\b[A-ZÁÉÍÓÚÑ][a-záéíóúñ]{2,}\b", texto or "")
    siglas = re.findall(r"\b[A-ZÁÉÍÓÚÑ]{3,6}\b", texto or "")
    anios = re.findall(r"\b(?:18|19|20)\d{2}\b", texto or "")
    relevantes = {
        bandeja.sin_tildes(p.lower()) for p in propios + siglas
        if bandeja.sin_tildes(p.lower()) not in VACIAS
        and bandeja.sin_tildes(p.lower()) not in TERMINOS_EVENTO
        and bandeja.sin_tildes(p.lower()) not in MESES_EVENTO
    }
    return relevantes | set(anios)


def a_fecha(valor) -> date | None:
    if valor is None:
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        fecha = bandeja.fecha_de(valor)
        return fecha.date() if fecha else None
    return None


def dias_entre(a: date | None, b: date | None) -> int | None:
    if not a or not b:
        return None
    return abs((a - b).days)


def limpiar_enlace(enlace: str) -> str:
    """Algunos feeds meten HTML o lo codifican dos veces dentro de <link>."""
    enlace = html.unescape((enlace or "").strip())
    if "%3c" in enlace.lower() or "<a " in enlace.lower():
        enlace = unquote(enlace)
        encontrado = re.search(r"href=[\"']([^\"']+)", enlace, re.I)
        if encontrado:
            enlace = encontrado.group(1)
    enlace = html.unescape(enlace.strip())
    if enlace.lower().startswith(("mailto:", "javascript:")):
        return ""
    return enlace


# ---------------------------------------------------------------------------
# Extracción de texto desde HTML
# ---------------------------------------------------------------------------

class ExtractoHTML(HTMLParser):
    """Junta párrafos del artículo, evitando navegación y adornos."""

    SALTAR = {"script", "style", "noscript", "svg", "nav", "footer", "header",
              "aside", "form", "button", "iframe", "template", "figure"}
    BLOQUES = {"p", "h1", "h2", "h3", "h4", "blockquote", "li"}

    def __init__(self, titulo: str = "") -> None:
        super().__init__(convert_charrefs=True)
        self.saltar = 0
        self.capturando: str | None = None
        self.buffer: list[str] = []
        self.articulo: list[str] = []
        self.cuerpo: list[str] = []
        self.en_articulo = 0
        self.en_principal = 0
        self.articulo_cerrado = False
        self.principal_cerrado = False
        self.hay_articulo = False
        self.en_titulo = False
        self.titulo = ""
        self.descripcion = ""
        self.vistos: set[str] = set()
        self.clave_titulo = normalizar(titulo)
        self.cortado = False

    def _guardar(self, texto: str) -> None:
        texto = re.sub(r"\s+", " ", texto).strip()
        if self.cortado or len(texto) < 30 or es_ruido(texto):
            return
        clave = normalizar(texto)
        if not clave or clave in self.vistos or clave == self.clave_titulo:
            return
        if CORTE_TEXTO.match(clave):
            self.cortado = True
            return
        self.vistos.add(clave)
        if self.en_articulo or (self.en_principal and not self.hay_articulo):
            self.articulo.append(texto)
        self.cuerpo.append(texto)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in self.SALTAR:
            self.saltar += 1
            return
        if tag == "article" and not self.articulo_cerrado:
            self.en_articulo += 1
            self.hay_articulo = True
        elif tag == "main" and not self.principal_cerrado:
            self.en_principal += 1
        elif tag == "title":
            self.en_titulo = True
        elif tag == "meta":
            datos = {k.lower(): (v or "") for k, v in attrs}
            clave = (datos.get("property") or datos.get("name") or "").lower()
            if clave in ("og:description", "description") and not self.descripcion:
                self.descripcion = datos.get("content", "")
        if tag in self.BLOQUES and not self.saltar:
            self.capturando = tag
            self.buffer = []

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.SALTAR:
            self.saltar = max(0, self.saltar - 1)
            return
        if tag in self.BLOQUES and self.capturando == tag:
            self._guardar(" ".join(self.buffer))
            self.capturando = None
            self.buffer = []
        elif tag == "article" and self.en_articulo:
            self.en_articulo -= 1
            if self.en_articulo == 0:
                self.articulo_cerrado = True
        elif tag == "main" and self.en_principal:
            self.en_principal -= 1
            if self.en_principal == 0:
                self.principal_cerrado = True
        elif tag == "title":
            self.en_titulo = False

    def handle_data(self, data):
        if self.en_titulo:
            self.titulo += data
        if self.capturando and not self.saltar:
            self.buffer.append(data)


RUIDO_TEXTO = re.compile(
    r"^(previous|next) (post|article|entry)\b"
    r"|^la entrada .{0,160} se publico primero"
    r"|^(estamos donde tu estas|siguenos|se uno de|apoya|suscript|suscrib|"
    r"comparte|compartir|publicado en|entrada publicada|deja un comentario|"
    r"articulos relacionados|te puede interesar|lee tambien|"
    r"tags|categorias|navegacion|volver al inicio|iniciar sesion|"
    r"solicitar una nueva contrasena|buscar|menu|publicidad|patrocinado|"
    r"politica de privacidad|aceptar cookies|usamos cookies)"
    r"|(campana de suscripciones|suscriptores nuevos|hazte socio|"
    r"apoya nuestro periodismo|periodismo de \w+ es mas necesario|"
    r"todos los derechos reservados)"
    r"|(\.(png|jpe?g|gif|webp|svg)\b)"
)

CORTE_TEXTO = re.compile(
    r"^(articulos relacionados|noticias relacionadas|te puede interesar|"
    r"lee tambien|mas noticias|comentarios|deja un comentario|"
    r"comparte esta nota|sigue leyendo)"
)


def es_ruido(texto: str) -> bool:
    crudo = (texto or "").lower()
    if "©" in crudo or "todos los derechos reservados" in crudo:
        return True
    if re.search(r"\.(png|jpe?g|gif|webp|svg)\b", crudo):
        return True
    return bool(RUIDO_TEXTO.search(normalizar(texto)))


def decodificar(contenido: bytes) -> str:
    muestra = contenido[:4096]
    encontrado = re.search(rb"charset=[\"']?([a-zA-Z0-9_-]+)", muestra)
    codificaciones = []
    if encontrado:
        codificaciones.append(encontrado.group(1).decode("ascii", "ignore"))
    codificaciones += ["utf-8", "cp1252", "latin-1"]
    for codificacion in codificaciones:
        try:
            return contenido.decode(codificacion)
        except (UnicodeDecodeError, LookupError):
            continue
    return contenido.decode("utf-8", "ignore")


def texto_de_pagina(contenido: bytes, titulo: str = "") -> str:
    extractor = ExtractoHTML(titulo)
    try:
        extractor.feed(decodificar(contenido))
    except Exception:  # HTML roto: nos quedamos con lo que haya
        pass
    articulo = " ".join(extractor.articulo).strip()
    cuerpo = " ".join(extractor.cuerpo).strip()
    texto = articulo if len(articulo) >= 400 else cuerpo
    if len(texto) < 200 and extractor.descripcion:
        texto = (texto + " " + extractor.descripcion).strip()
    texto = re.sub(r"\s+", " ", html.unescape(texto)).strip()
    # Algunos gestores de contenido dejan el nombre del archivo de la imagen
    # como primer nodo de texto; no aporta nada al extracto.
    texto = re.sub(
        r"^(?:\S+\.(?:png|jpe?g|gif|webp|svg)\s+)+", "", texto, flags=re.I
    )
    # Selectores de idioma y títulos repetidos al inicio del artículo.
    texto = re.sub(
        r"^(?:castellano|catala|catalan|euskara|galego|english|espanol|"
        r"francais)\s*[:\-–]?\s*", "", texto, flags=re.I
    )
    palabras_titulo = re.findall(r"\w+", titulo or "")
    if palabras_titulo:
        patron = r"^\s*" + r"[\W_]+".join(
            re.escape(p) for p in palabras_titulo) + r"[\W_]*"
        texto = re.sub(patron, "", texto, count=1, flags=re.I)
    texto = re.sub(r"\s+([,.;:!?])", r"\1", texto)
    return texto.strip()


# ---------------------------------------------------------------------------
# Clasificación editorial
# ---------------------------------------------------------------------------

SENALES = {
    "Evento": [
        (r"\bconvocatoria\b", 8, "convocatoria"),
        (r"\bconvocamos\b", 8, "convocamos"),
        (r"\binvitamos\b", 7, "invitamos"),
        (r"\binvita\b", 2, "invita"),
        (r"\bactividades?\b", 2, "actividad"),
        (r"\binscripcion(es)?\b", 7, "inscripción"),
        (r"\binscribete\b", 7, "inscríbete"),
        (r"\bentrada liberada\b", 8, "entrada liberada"),
        (r"\bproyeccion\b", 3, "proyección"),
        (r"\bpelicula\b", 3, "película"),
        (r"\bdocumental\b", 3, "documental"),
        (r"\bcine\b", 4, "cine"),
        (r"\bcharla\b", 5, "charla"),
        (r"\btaller(es)?\b", 5, "taller"),
        (r"\bcurso\b", 4, "curso"),
        (r"\bseminario\b", 5, "seminario"),
        (r"\bconversatorio\b", 5, "conversatorio"),
        (r"\bexposicion\b", 4, "exposición"),
        (r"\binauguracion\b", 5, "inauguración"),
        (r"\bencuentro\b", 3, "encuentro"),
        (r"\bferia\b", 3, "feria"),
        (r"\bfestival\b", 3, "festival"),
        (r"\bconcentracion\b", 3, "concentración"),
        (r"\bmarcha\b", 2, "marcha"),
        (r"\bpresentacion\b", 4, "presentación"),
        (r"\bformacion\b", 3, "formación"),
        (r"\b(hablemos|debate|mesa redonda)\b", 2, "debate"),
        (r"\bacto\b", 2, "acto"),
        (r"\bjornada\b", 2, "jornada"),
        (r"\b(nos vemos|os esperamos|te esperamos|les esperamos)\b", 7, "invitación directa"),
        (r"\b(moviliz\w*)\b", 2, "movilización"),
        (r"\btendra lugar\b", 7, "tendrá lugar"),
        (r"\bse realizara\b", 7, "se realizará"),
        (r"\b(sera|es) el\b", 1, "será el"),
        (r"\ba las \d{1,2}\b", 5, "a las N"),
        (r"\bdesde las \d{1,2}\b", 6, "hora"),
        (r"\b\d{1,2}:\d{2}\s*h?\b", 6, "hora"),
        (r"\b\d{1,2}[.]\d{2}\s*(?:h|horas)\b", 6, "hora"),
        (r"\bhoras\b", 1, "horas"),
        (r"\bhorario\b", 2, "horario"),
        (r"\borganiza\b", 2, "organiza"),
        (r"\b(sabado|domingo|viernes|lunes)\b", 2, "día"),
        (r"\blugar\b", 1, "lugar"),
        (r"\bsede\b", 2, "sede"),
        (r"\bcalle\b", 1, "calle"),
        (r"\bplaza\b", 2, "plaza"),
        (r"\bmetros?\b", 1, "metro"),
        (r"\basistir\b", 3, "asistir"),
        (r"\bparticipa\b", 2, "participa"),
    ],
    "Comunicado": [
        (r"\bcomunicado\b", 8, "comunicado"),
        (r"\bdeclaracion(es)?\b", 6, "declaración"),
        (r"\bpronunciamiento\b", 8, "pronunciamiento"),
        (r"\bexigimos\b", 5, "exigimos"),
        (r"\bdenunciamos\b", 5, "denunciamos"),
        (r"\bresponsabilizamos\b", 6, "responsabilizamos"),
        (r"\bsolidaridad con\b", 4, "solidaridad con"),
        (r"\bsolidaridad de clase\b", 4, "solidaridad de clase"),
        (r"\bconvocatoria internacionalista\b", 5, "convocatoria internacionalista"),
        (r"\bante (los hechos|la situacion|el fallo)\b", 5, "ante los hechos"),
        (r"\bfirmamos\b", 5, "firmamos"),
        (r"\badherimos\b", 5, "adherimos"),
        (r"\bnos dirigimos\b", 6, "nos dirigimos"),
        (r"\bcomo (colectivo|organizacion|asamblea)\b", 4, "como organización"),
    ],
    "Efeméride": [
        (r"\baniversario\b", 6, "aniversario"),
        (r"\ba \d{1,3} anos\b", 7, "a N años"),
        (r"\bun dia como hoy\b", 8, "un día como hoy"),
        (r"\bse cumplen? \d", 7, "se cumplen"),
        (r"\b(fallecio|murio|muere|nacio|nace|ejecutad|asesinad|fusilad)\w*\b", 4, "hecho histórico"),
        (r"\b(18|19)\d{2}\b", 3, "año histórico"),
        (r"\bhistoria\b", 3, "historia"),
        (r"\bmemoria\b", 2, "memoria"),
        (r"\barchivo\b", 2, "archivo"),
    ],
    "Lectura": [
        (r"\bentrevista\b", 8, "entrevista"),
        (r"\bbiografia\b", 8, "biografía"),
        (r"\bquien fue\b", 6, "quién fue"),
        (r"\b(documento|manifiesto|carta|folleto|transcripcion)\b", 5, "documento"),
        (r"\b(libro|ensayo|articulo)\b", 4, "libro o artículo"),
        (r"\bautor(a)?\b", 3, "autor"),
        (r"\btexto (de|completo|inedito)\b", 4, "texto"),
        (r"\bhistoria\b", 3, "historia"),
        (r"\barchivo\b", 3, "archivo"),
    ],
    "Noticia": [
        (r"\b(hoy|ayer|esta semana|ultima hora)\b", 3, "actualidad"),
        (r"\bdenuncia\b", 2, "denuncia"),
        (r"\binforme\b", 2, "informe"),
        (r"\bconflicto\b", 2, "conflicto"),
        (r"\bcomunidad\b", 1, "comunidad"),
        (r"\bradar de\b", 9, "radar de noticias"),
        (r"\bresumen\b", 4, "resumen"),
        (r"\bseleccion de (las )?noticias\b", 8, "selección de noticias"),
        (r"\bultima jornada\b", 5, "última jornada"),
        (r"\b(marcharon|protestaron|denunciaron|informaron)\b", 4, "relato en pasado"),
        (r"\bse (realizo|llevo a cabo)\b", 4, "relato en pasado"),
        (r"\bfueron detenid\w*\b", 4, "detención consumada"),
    ],
}

CATEGORIAS_NOTICIA = {
    "Liberación Animal": [
        (r"\banimal(es)?\b", 4, "animales"),
        (r"\bvegan\w*\b", 5, "veganismo"),
        (r"\bespecis\w*\b", 6, "especismo"),
        (r"\bmatadero\b", 6, "matadero"),
        (r"\btauromaquia\b", 6, "tauromaquia"),
        (r"\bzoo(logico)?\b", 5, "zoológico"),
        (r"\bgranja\b", 4, "granja"),
        (r"\bcaza\b", 4, "caza"),
        (r"\bliberacion animal\b", 7, "liberación animal"),
    ],
    "Solidaridad": [
        (r"\bpres[oa]s?\b", 4, "presos"),
        (r"\bdetenid\w*\b", 6, "detenidos"),
        (r"\brepres\w*\b", 4, "represión"),
        (r"\bcarcel\b", 4, "cárcel"),
        (r"\btortura\w*\b", 6, "tortura"),
        (r"\bextradic\w*\b", 6, "extradición"),
        (r"\bjuicio\b", 3, "juicio"),
        (r"\bsolidaridad con\b", 4, "solidaridad con"),
        (r"\blibertad para\b", 6, "libertad para"),
        (r"\bhuelga de hambre\b", 6, "huelga de hambre"),
        (r"\bgendarmeria\b", 5, "gendarmería"),
        (r"\ballanamiento\b", 5, "allanamiento"),
        (r"\bimputad\w*\b", 4, "imputados"),
        (r"\bvictima\w*\b", 3, "víctimas"),
    ],
    "Propaganda por los hechos": [
        (r"\baccion directa\b", 7, "acción directa"),
        (r"\bsabotaje\b", 7, "sabotaje"),
        (r"\batentado\b", 7, "atentado"),
        (r"\bbarricada\b", 6, "barricada"),
        (r"\bocupacion\b", 4, "ocupación"),
        (r"\bbloqueo\b", 5, "bloqueo"),
        (r"\bquema\b", 4, "quema"),
        (r"\bincendio\b", 4, "incendio"),
        (r"\bexplosivo\b", 6, "explosivo"),
        (r"\bpanflet\w*\b", 5, "panfletos"),
        (r"\bpintad\w*\b", 4, "pintadas"),
        (r"\bprotesta\b", 3, "protesta"),
        (r"\bmarcha\b", 3, "marcha"),
    ],
    "Cultura": [
        (r"\bcultura\b", 5, "cultura"),
        (r"\b(libro|poesia|poema|novela)\b", 4, "libro o poesía"),
        (r"\b(musica|concierto|banda)\b", 4, "música"),
        (r"\b(cine|pelicula|documental)\b", 4, "cine"),
        (r"\b(teatro|obra|exposicion|mural)\b", 4, "teatro o exposición"),
        (r"\b(arte|artista|fanzine)\b", 4, "arte"),
    ],
}

TIPOS_LECTURA = {
    "Entrevista": [(r"\bentrevista\b", 8, "entrevista"), (r"\bconversamos\b", 6, "conversación")],
    "Biografía": [(r"\bbiografia\b", 8, "biografía"), (r"\bquien fue\b", 6, "quién fue"),
                  (r"\bvida de\b", 4, "vida de")],
    "Documento": [(r"\b(documento|manifiesto|carta|folleto|transcripcion)\b", 6, "documento"),
                  (r"\btexto completo\b", 5, "texto completo")],
    "Historia": [(r"\bhistoria\b", 5, "historia"), (r"\bmemoria\b", 3, "memoria"),
                 (r"\barchivo\b", 4, "archivo"), (r"\b(18|19)\d{2}\b", 4, "año histórico"),
                 (r"\b(aniversario|se cumplen?)\b", 4, "aniversario")],
}
UMBRAL_DESTINO = {"Evento": 9, "Comunicado": 9, "Efeméride": 9, "Lectura": 7, "Noticia": 0}
ANCLA_HISTORICA = re.compile(r"\b(aniversario|un dia como hoy|se cumplen?|a \d{1,3} anos)\b")
MARCADOR_EVENTO = re.compile(
    r"\b(convocatoria|convocamos|invitamos|inscrib|entrada liberada|"
    r"tendra lugar|se realizara|nos vemos|os esperamos|te esperamos|"
    r"desde las \d{1,2}|taller(es)?|charla|seminario|conversatorio|"
    r"presentacion|exposicion|inauguracion|cine)\b|\b\d{1,2}:\d{2}\s*h?\b"
)
FECHA_EN_TITULO = re.compile(
    r"\b\d{1,2} de (enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|"
    r"octubre|noviembre|diciembre)\b"
)
LUGAR_EVENTO = re.compile(
    r"\b(lugar|sede|calle|plaza|metro|auditorio|ateneo|ateneu|centro social|"
    r"local|sala|universidad|direccion|espacio|virtual|parque|cancha)\b"
)
NO_EVENTO = re.compile(
    r"\b(presupuesto|analisis|investigacion|reportaje|editorial|columna|"
    r"opinion|cronica|balance|informe anual)\b"
)
NEWS_TITLE = re.compile(
    r"\b(nace|anuncia|presenta|denuncia|rechaza|exige|convoca|firma|"
    r"inaugura|informa|advierte|acusa|celebra)\b"
)
HORA_TEXTO = re.compile(r"\b\d{1,2}[:.]\d{2}\s*(?:h|hrs|horas)?\b", re.I)
LLAMADO_EVENTO = re.compile(
    r"\b(convocatoria|convocamos|invitamos|inscrib|entrada liberada|"
    r"tendra lugar|se realizara|nos vemos|os esperamos|te esperamos|"
    r"presentacion|charla|taller(es)?|seminario|conversatorio|"
    r"exposicion|inauguracion|cine)\b"
)

# Filtro editorial: ¿la fuente o el texto hablan de anarquismo?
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


def detectar_anarquista(titulo: str, texto: str, fuente: dict) -> tuple[bool, list[str]]:
    """Marca si la nota viene de una fuente anarquista o lo dice el texto."""
    motivos = []
    tipo = (fuente.get("tipo") or "").lower()
    if tipo in TIPOS_ANARQUISTAS:
        motivos.append(f"fuente {tipo}")

    tokens = set(palabras(f"{titulo} {texto[:4000]}"))
    fuertes = sorted(tokens & TERMINOS_FUERTES)
    afines = sorted(tokens & TERMINOS_AFINES)
    if fuertes:
        motivos.append("términos: " + ", ".join(fuertes[:4]))
    elif len(afines) >= 2:
        motivos.append("términos afines: " + ", ".join(afines[:4]))

    return bool(motivos), motivos


# Filtro editorial: Chile y español.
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


def detectar_chile(titulo: str, texto: str, fuente: dict) -> tuple[bool, list[str]]:
    """Marca si la nota es de una fuente chilena o menciona Chile."""
    motivos = []
    if (fuente.get("pais") or "").upper() == "CL":
        motivos.append("fuente Chile")
    plano = normalizar(f"{titulo} {texto[:6000]}")
    encontrados = sorted(
        t for t in TERMINOS_CHILE if re.search(rf"\b{re.escape(t)}\b", plano)
    )
    if encontrados:
        motivos.append("menciona Chile: " + ", ".join(encontrados[:4]))
    relevantes = sorted(
        t for t in TERMINOS_RELEVANTES if re.search(rf"\b{re.escape(t)}\b", plano)
    )
    if relevantes:
        motivos.append("tema relevante: " + ", ".join(relevantes[:3]))
    if (re.search(r"\bmonica\b", plano)
            and re.search(r"\bfrancisco\b", plano)):
        motivos.append("caso Mónica y Francisco")
    return bool(motivos), motivos


def detectar_espanol(texto: str, fuente: dict) -> tuple[bool, str]:
    """Separa el español del inglés con palabras funcionales."""
    tokens = normalizar(texto).split()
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
    idioma = IDIOMAS_PAIS.get((fuente.get("pais") or "").upper(), "es")
    return idioma == "es", f"idioma de la fuente ({idioma})"


def puntuar(senales: dict, plano: str) -> tuple[int, list[str]]:
    total, pistas = 0, []
    for patron, peso, etiqueta in senales:
        if re.search(patron, plano):
            total += peso
            pistas.append(etiqueta)
    return total, pistas


def clasificar(titulo: str, texto: str, fuente: dict, fecha: date | None) -> dict:
    plano = normalizar(f"{titulo}. {texto[:2500]}")
    plano_evento = normalizar(f"{titulo}. {texto[:900]}")
    plano_titulo = normalizar(titulo)
    puntos = {destino: 0 for destino in ORDEN_DESTINOS}
    pistas = {destino: [] for destino in ORDEN_DESTINOS}

    for destino, senales in SENALES.items():
        base = plano_evento if destino == "Evento" else plano
        total, encontradas = puntuar(senales, base)
        puntos[destino] += total
        pistas[destino] += encontradas

    if FECHA_EN_TITULO.search(plano_titulo):
        puntos["Evento"] += 5
        pistas["Evento"].append("fecha en el título")
    if HORA_TEXTO.search(f"{titulo} {texto[:900]}"):
        puntos["Evento"] += 6
        pistas["Evento"].append("hora exacta")
    if NO_EVENTO.search(plano_titulo):
        puntos["Evento"] -= 8

    if re.search(r"\b(editorial|columna|opinion|ensayo|entrevista|biografia|"
                 r"documento|manifiesto|cronica)\b", plano_titulo):
        puntos["Lectura"] += 8
        pistas["Lectura"].append("género en el título")
    if NEWS_TITLE.search(plano_titulo):
        puntos["Noticia"] += 3
        pistas["Noticia"].append("verbo de noticia en el título")

    comunicado_titulo = bool(re.search(
        r"\b(comunicado|declaracion publica|pronunciamiento)\b", plano_titulo))
    if comunicado_titulo:
        puntos["Comunicado"] += 3
        pistas["Comunicado"].append("comunicado en el título")

    # Prioris por tipo de medio y por longitud del texto.
    tipo_fuente = fuente.get("tipo", "")
    if tipo_fuente == "archivo":
        puntos["Lectura"] += 5
        pistas["Lectura"].append("fuente de archivo")
    elif tipo_fuente in ("anarquista", "anarcosindicalista", "pueblo mapuche",
                         "contrainformacion", "investigacion"):
        puntos["Noticia"] += 2
        pistas["Noticia"].append("medio de prensa")

    if len(texto) > 2500 and tipo_fuente in (
            "anarquista", "anarcosindicalista", "archivo", "pueblo mapuche") \
            and not NEWS_TITLE.search(plano_titulo):
        puntos["Lectura"] += 4
        pistas["Lectura"].append("texto largo sin verbo de noticia")
    elif len(texto) < 600:
        puntos["Noticia"] += 2
        pistas["Noticia"].append("texto breve")

    tiene_ancla = bool(ANCLA_HISTORICA.search(plano))
    if not tiene_ancla and re.search(r"\b(18|19)\d{2}\b", plano):
        puntos["Lectura"] += 3
        pistas["Lectura"].append("año histórico sin aniversario")

    orden = sorted(puntos.items(), key=lambda kv: kv[1], reverse=True)
    destino, puntaje = "Noticia", puntos["Noticia"]
    for candidato, valor in orden:
        if valor < UMBRAL_DESTINO[candidato]:
            continue
        if candidato == "Evento":
            tiene_fecha = bool(FECHA_EN_TITULO.search(plano_titulo))
            tiene_hora = bool(HORA_TEXTO.search(f"{titulo} {texto[:900]}"))
            tiene_lugar = bool(LUGAR_EVENTO.search(plano_evento))
            llamado = bool(LLAMADO_EVENTO.search(plano_evento))
            if not (llamado or tiene_fecha):
                if not (tiene_hora and tiene_lugar and len(texto) < 1500):
                    continue
            if not (MARCADOR_EVENTO.search(plano_evento) or tiene_fecha or tiene_hora):
                continue
            if not tiene_fecha and not tiene_lugar:
                continue
            if valor < puntos["Noticia"] + 3:
                continue
        if candidato == "Efeméride":
            if not (ANCLA_HISTORICA.search(plano_titulo) and re.search(r"\b(18|19|20)\d{2}\b", plano)):
                continue
        if candidato == "Comunicado" and len(pistas[candidato]) < 2 and not comunicado_titulo:
            continue
        if candidato == "Efeméride" and len(pistas[candidato]) < 2:
            continue
        destino, puntaje = candidato, valor
        break

    segundo = next((v for d, v in orden if d != destino), 0)
    margen = puntaje - segundo
    if puntaje >= 10 and margen >= 4:
        confianza = "alta"
    elif puntaje >= 6 and margen >= 1:
        confianza = "media"
    else:
        confianza = "baja"

    categoria, categoria_noticia = "", ""
    tipo_lectura = ""
    motivos = pistas[destino][:6]

    if destino == "Noticia":
        categoria, categoria_noticia = categoria_de_noticia(plano, fuente)
        motivos += [f"categoría: {categoria}"]
    elif destino == "Lectura":
        tipo_lectura = tipo_de_lectura(plano, plano_titulo, normalizar(texto[:700]))
        categoria = tipo_lectura
        motivos += [f"tipo: {tipo_lectura}"]

    return {
        "destino": destino,
        "categoria": categoria,
        "categoria_noticia": categoria_noticia,
        "tipo_lectura": tipo_lectura,
        "confianza": confianza,
        "puntaje": puntaje,
        "motivos": motivos,
    }


def categoria_de_noticia(plano: str, fuente: dict) -> tuple[str, str]:
    puntajes = {}
    for categoria, senales in CATEGORIAS_NOTICIA.items():
        puntajes[categoria] = puntuar(senales, plano)[0]
    if fuente.get("tipo") == "pueblo mapuche":
        puntajes["Solidaridad"] = puntajes.get("Solidaridad", 0) + 1
    mejor = max(puntajes, key=puntajes.get)
    if puntajes[mejor] >= 5:
        return mejor, mejor
    return "Actualidad", "Actualidad"


def tipo_de_lectura(plano: str, plano_titulo: str, inicio: str) -> str:
    if re.search(r"\bentrevista\b", plano_titulo):
        return "Entrevista"
    if re.search(r"\b(biografia|quien fue|vida de)\b", plano_titulo):
        return "Biografía"
    if re.search(r"\b(documento|manifiesto|carta|folleto|transcripcion)\b", plano_titulo):
        return "Documento"
    if re.search(r"\b(historia|memoria|archivo)\b", plano_titulo) or \
            re.search(r"\b(18|19)\d{2}\b", plano_titulo):
        return "Historia"
    if re.search(r"\b(entrevista|conversamos con|conversacion con|entrevista por)\b", inicio):
        return "Entrevista"
    if re.search(r"\b(18|19)\d{2}\b", inicio) and re.search(
            r"\b(murio|nacio|fallecio|ejecutad|fusilad|asesinad)\w*\b", inicio):
        return "Historia"
    puntajes = {tipo: puntuar(senales, plano)[0] for tipo, senales in TIPOS_LECTURA.items()}
    mejor = max(puntajes, key=puntajes.get)
    return mejor if puntajes[mejor] >= 6 else "Artículo"


# ---------------------------------------------------------------------------
# Carga de material existente y del índice de vistos
# ---------------------------------------------------------------------------

def cargar_json(nombre: str) -> list[dict]:
    ruta = DATOS / nombre
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return datos if isinstance(datos, list) else []


def corpus_portal() -> list[dict]:
    registros = []

    def agregar(archivo, indice, titulo, texto, destino="", categoria="", fecha=None):
        registros.append({
            "origen": f"{archivo}[{indice}]",
            "archivo": archivo,
            "enlace": "",
            "fuente": archivo.replace(".json", ""),
            "titulo": titulo or "",
            "texto": texto or "",
            "fecha": fecha,
            "destino": destino,
            "categoria": categoria,
        })

    for i, n in enumerate(cargar_json("noticias.json")):
        agregar("noticias.json", i, n.get("titulo", ""),
                " ".join(filter(None, [n.get("bajada", ""), n.get("cuerpo", "")])),
                "Noticia", n.get("categoria", ""), n.get("fecha"))
    for i, r in enumerate(cargar_json("recortes.json")):
        agregar("recortes.json", i, r.get("titulo", ""),
                " ".join(filter(None, [r.get("texto", ""), r.get("cuerpo", "")])),
                "Lectura", r.get("tipo", ""), r.get("fecha"))
    for i, c in enumerate(cargar_json("comunicados.json")):
        agregar("comunicados.json", i, c.get("titulo", ""), c.get("texto", ""),
                "Comunicado", "", c.get("fecha"))
    for i, e in enumerate(cargar_json("agenda.json")):
        agregar("agenda.json", i, e.get("titulo", ""), e.get("descripcion", ""),
                "Evento", "", e.get("inicio") or e.get("fecha"))
    for i, e in enumerate(cargar_json("efemerides.json")):
        agregar("efemerides.json", i, e.get("titulo", ""),
                " ".join(filter(None, [e.get("texto", ""), e.get("detalle", "")])),
                "Efeméride", "", None)
    return registros


def cargar_vistos(ruta: Path) -> list[dict]:
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = datos.get("items", []) if isinstance(datos, dict) else datos
    return [i for i in items if isinstance(i, dict) and i.get("enlace")]


def preparar(registro: dict) -> dict:
    texto = f"{registro.get('titulo', '')} {registro.get('texto', '')}"
    registro["_normalizado"] = normalizar(texto)
    registro["_tokens"] = palabras(texto)
    registro["_unigramas"] = set(registro["_tokens"])
    registro["_shingles"] = shingles(registro["_tokens"])
    registro["_hash"] = hash_texto(registro["_normalizado"])
    registro["_simhash"] = simhash(registro["_tokens"])
    registro["_titulo_tokens"] = set(palabras(registro.get("titulo", "")))
    registro["_entidades"] = entidades(texto)
    registro["_eventos"] = set(registro["_tokens"]) & TERMINOS_EVENTO
    registro["_fecha"] = a_fecha(registro.get("fecha"))
    return registro


def publico(registro: dict) -> dict:
    return {k: v for k, v in registro.items() if not k.startswith("_")}


# ---------------------------------------------------------------------------
# Deduplicación
# ---------------------------------------------------------------------------

def similitud_texto(a: dict, b: dict) -> float:
    """Mezcla n-gramas (estructura) y palabras sueltas (vocabulario).

    Los 5-gramas son estables en textos largos; las palabras sueltas evitan
    que una edición pequeña hunda la similitud en notas cortas.
    """
    j5 = jaccard(a["_shingles"], b["_shingles"])
    j1 = jaccard(a["_unigramas"], b["_unigramas"])
    if min(len(a["_tokens"]), len(b["_tokens"])) < 20:
        return max(j5, 0.5 * j5 + 0.5 * j1, 0.9 * j1)
    return 0.7 * j5 + 0.3 * j1


def comparar(a: dict, b: dict) -> tuple[str, float, str] | None:
    if a.get("enlace") and a.get("enlace") == b.get("enlace"):
        return "repetido", 1.0, "mismo enlace"

    if a["_hash"] and a["_hash"] == b["_hash"]:
        return "repetido", 1.0, "mismo texto normalizado"

    j_texto = similitud_texto(a, b)
    j5 = jaccard(a["_shingles"], b["_shingles"])
    j_titulo = jaccard(a["_titulo_tokens"], b["_titulo_tokens"])
    cercania = dias_entre(a["_fecha"], b["_fecha"])
    entidades_comunes = a["_entidades"] & b["_entidades"]
    eventos_comunes = a["_eventos"] & b["_eventos"]

    # Un mismo titular con cuerpo distinto suele ser otra cobertura del mismo
    # hecho, no una copia. Se decide antes de mirar la similitud del texto,
    # que en notas cortas se infla por las palabras del título.
    if cercania is not None and cercania <= DIAS_EVENTO \
            and j_titulo >= 0.85 and j5 < 0.45:
        return "mismo evento", j_titulo, "mismo título con texto distinto"

    if j_texto >= UMBRAL_REPETIDO:
        return "repetido", j_texto, "texto prácticamente idéntico"
    if j_texto >= UMBRAL_CASI:
        return "casi duplicado", j_texto, "texto muy parecido"

    if len(a["_tokens"]) >= 60 and len(b["_tokens"]) >= 60:
        distancia = distancia_hamming(a["_simhash"], b["_simhash"])
        if distancia <= 4:
            return "casi duplicado", 1 - distancia / 64, f"huella casi igual (distancia {distancia})"

    mismo_periodo = cercania is not None and cercania <= DIAS_EVENTO
    if mismo_periodo and j_titulo >= 0.6 and entidades_comunes:
        return ("mismo evento", j_titulo,
                f"título parecido y {len(entidades_comunes)} entidad(es) en común")
    if mismo_periodo and j_titulo >= 0.7:
        return "mismo evento", j_titulo, "título casi igual en fechas próximas"
    if mismo_periodo and j_texto >= 0.35 and j_titulo >= 0.35:
        return "mismo evento", max(j_texto, j_titulo), "texto y título parcialmente coincidentes"
    if mismo_periodo and len(entidades_comunes) >= 3 and eventos_comunes:
        fuerza = min(0.9, 0.4 + 0.1 * len(entidades_comunes) + 0.1 * len(eventos_comunes))
        return ("mismo evento", fuerza,
                f"{len(entidades_comunes)} entidades y el tipo de actividad coinciden")

    # Texto clásico republicado mucho después: sigue siendo casi duplicado.
    if not mismo_periodo and j_texto >= 0.45:
        return "casi duplicado", j_texto, "texto parecido aunque en otra fecha"

    return None


def referencia(registro: dict) -> dict:
    return {
        "titulo": registro.get("titulo", ""),
        "origen": registro.get("origen", ""),
        "enlace": registro.get("enlace", ""),
        "fuente": registro.get("fuente", ""),
        "fecha": str(registro.get("fecha") or ""),
    }


def deduplicar(items: list[dict], portal: list[dict], vistos: list[dict]) -> None:
    for item in items:
        item["estado"] = "nuevo"
        item["coincidencias"] = []
        for otro, ambito in [(p, "portal") for p in portal] + [(v, "vistos") for v in vistos]:
            resultado = comparar(item, otro)
            if not resultado:
                continue
            estado, similitud, motivo = resultado
            item["coincidencias"].append({
                "estado": estado,
                "ambito": ambito,
                "similitud": round(similitud, 3),
                "motivo": motivo,
                **referencia(otro),
            })
            if PRIORIDAD_ESTADO[estado] > PRIORIDAD_ESTADO[item["estado"]]:
                item["estado"] = estado

    # El mismo evento puede venir en dos fuentes del mismo lote.
    for i, item in enumerate(items):
        for otro in items[:i]:
            resultado = comparar(item, otro)
            if not resultado:
                continue
            estado, similitud, motivo = resultado
            item["coincidencias"].append({
                "estado": estado,
                "ambito": "lote",
                "similitud": round(similitud, 3),
                "motivo": motivo,
                **referencia(otro),
            })
            if PRIORIDAD_ESTADO[estado] > PRIORIDAD_ESTADO[item["estado"]]:
                item["estado"] = estado

    for item in items:
        item["coincidencias"].sort(key=lambda c: (-PRIORIDAD_ESTADO[c["estado"]], -c["similitud"]))
        item["coincidencias"] = item["coincidencias"][:4]


# ---------------------------------------------------------------------------
# Cosecha
# ---------------------------------------------------------------------------

def leer_entradas(fuente: dict, horas: int, maximo: int, palabras_clave: list[str]) -> tuple[list[dict], str | None]:
    limite = datetime.now(timezone.utc) - timedelta(hours=horas)
    try:
        contenido = bandeja.descargar(fuente["url"])
        entradas = bandeja.leer_feed(contenido)
    except (urllib.error.URLError, ET.ParseError, TimeoutError, OSError) as error:
        return [], str(error)[:140]

    elegidas, vistos_enlaces, vistos_titulos = [], set(), set()
    for entrada in entradas:
        if not entrada.get("titulo") or not entrada.get("enlace"):
            continue
        fecha = entrada.get("fecha")
        if fecha is None:
            continue
        if fecha.tzinfo is None:
            fecha = fecha.replace(tzinfo=timezone.utc)
        if fecha < limite:
            continue
        if fuente.get("filtrar") and not bandeja.relevante(
                entrada["titulo"] + " " + entrada["resumen"], palabras_clave):
            continue
        enlace = bandeja.canonical(urljoin(fuente["url"], limpiar_enlace(entrada["enlace"])))
        if not enlace:
            continue
        llave_titulo = re.sub(r"\W+", " ", bandeja.sin_tildes(entrada["titulo"])).strip()
        if enlace in vistos_enlaces or llave_titulo in vistos_titulos:
            continue
        vistos_enlaces.add(enlace)
        vistos_titulos.add(llave_titulo)
        elegidas.append({
            "titulo": entrada["titulo"],
            "enlace": enlace,
            "resumen": entrada["resumen"],
            "fecha": fecha,
            "fuente": fuente["nombre"],
            "pais": fuente.get("pais", ""),
            "tipo_fuente": fuente.get("tipo", ""),
        })

    elegidas.sort(key=lambda e: e["fecha"], reverse=True)
    return elegidas[:maximo], None


def leer_pagina(url: str, cache: Path, timeout: int, refrescar: bool, pausa: float,
                titulo: str = "") -> tuple[str, bool, str]:
    clave = hashlib.sha1(url.encode("utf-8")).hexdigest()
    archivo = cache / f"{clave}.json"
    if archivo.exists() and not refrescar:
        try:
            datos = json.loads(archivo.read_text(encoding="utf-8"))
            return datos.get("texto", ""), bool(datos.get("ok")), datos.get("error", "")
        except (OSError, json.JSONDecodeError):
            pass

    error = ""
    try:
        contenido = bandeja.descargar(url, timeout=timeout)
        texto = texto_de_pagina(contenido, titulo)
        ok = bool(texto)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        texto, ok, error = "", False, str(exc)[:140]

    cache.mkdir(parents=True, exist_ok=True)
    archivo.write_text(json.dumps({"texto": texto, "ok": ok, "error": error}, ensure_ascii=False))
    if pausa:
        time.sleep(pausa)
    return texto, ok, error


def cosechar(args) -> tuple[list[dict], list[tuple[str, str]], list[str]]:
    palabras_clave, fuentes = bandeja.carga_fuentes(RAIZ / "datos" / "fuentes.json")
    items, errores, vacias = [], [], []
    tope = args.tope

    for fuente in fuentes:
        if not fuente.get("activa", True):
            continue
        if args.pais and fuente.get("pais") != args.pais:
            continue
        if len(items) >= tope:
            break
        entradas, error = leer_entradas(fuente, args.horas, args.maximo, palabras_clave)
        if error:
            errores.append((fuente["nombre"], error))
            continue
        if not entradas:
            vacias.append(fuente["nombre"])
            continue

        for entrada in entradas:
            if len(items) >= tope:
                break
            texto, completo, error_pagina = entrada["resumen"], False, ""
            if not args.sin_texto:
                texto, completo, error_pagina = leer_pagina(
                    entrada["enlace"], args.cache, args.timeout, args.refrescar,
                    args.pausa, entrada["titulo"])
                if not texto:
                    texto = entrada["resumen"]
            clasificacion = clasificar(entrada["titulo"], texto, fuente, entrada["fecha"].date())
            anarquista, senales_anarquistas = detectar_anarquista(
                entrada["titulo"], texto, fuente)
            chile, senales_chile = detectar_chile(
                entrada["titulo"], texto, fuente)
            espanol, senal_idioma = detectar_espanol(
                f"{entrada['titulo']} {texto}", fuente)
            item = {
                "titulo": entrada["titulo"],
                "enlace": entrada["enlace"],
                "fuente": entrada["fuente"],
                "pais": entrada["pais"],
                "fecha": entrada["fecha"].date().isoformat(),
                "resumen": entrada["resumen"],
                "extracto": texto[:320] + ("…" if len(texto) > 320 else ""),
                "muestra": texto[:1200] + ("…" if len(texto) > 1200 else ""),
                "texto_completo": completo,
                "caracteres": len(texto),
                "error_pagina": error_pagina,
                "anarquista": anarquista,
                "senales_anarquistas": senales_anarquistas,
                "chile": chile,
                "senales_chile": senales_chile,
                "espanol": espanol,
                "senal_idioma": senal_idioma,
                **clasificacion,
            }
            items.append(preparar(item))

    return items, errores, vacias


# ---------------------------------------------------------------------------
# Salidas
# ---------------------------------------------------------------------------

def enlace_md(titulo: str, url: str) -> str:
    titulo = (titulo or "sin título").replace("[", "\\[").replace("]", "\\]")
    return f"[{titulo}]({url})" if url else titulo


def armar_markdown(items: list[dict], errores, vacias, args, portal_total: int) -> str:
    hoy = datetime.now().astimezone()
    cuenta = {estado: 0 for estado in PRIORIDAD_ESTADO}
    for item in items:
        cuenta[item["estado"]] += 1
    con_texto = sum(1 for item in items if item["texto_completo"])
    try:
        ruta_vistos = args.vistos.relative_to(RAIZ)
    except ValueError:
        ruta_vistos = args.vistos

    lineas = [
        f"# Cosecha clasificada — {hoy.day} de {MESES[hoy.month - 1]} de {hoy.year}",
        "",
        f"**{len(items)} titulares** · ventana de {args.horas} h · "
        f"**{cuenta['nuevo']} nuevos** · **{cuenta['casi duplicado']} casi duplicados** · "
        f"**{cuenta['repetido']} repetidos** · **{cuenta['mismo evento']} posibles mismos eventos**"
        + (" · **solo anarquistas**" if args.solo_anarquistas else "")
        + (" · **solo Chile**" if args.solo_chile else "")
        + (" · **solo español**" if args.solo_espanol else "")
        + (" · **regla editorial**" if args.regla_editorial else ""),
        "",
        *(["Regla editorial: todo debe estar en español y ser anarquista; Chile "
           "solo se exige a Noticias, Eventos y Comunicados.", ""]
          if args.regla_editorial else []),
        f"Comparado con **{portal_total} registros** del portal y con el índice "
        f"`{ruta_vistos}`. Texto completo leído en {con_texto} de {len(items)}.",
        "",
        "Marca lo que sirva. La clasificación es una sugerencia: el destino y la "
        "categoría se deciden al publicar. No copies el artículo completo; escribe "
        "una bajada propia y enlaza la fuente.",
        "",
        "Estados: `nuevo` · `casi duplicado` (mismo texto con cambios) · "
        "`repetido` (ya está en el portal o en la cosecha) · "
        "`mismo evento` (otra fuente cubre el mismo hecho).",
        "",
        "---",
        "",
    ]

    for destino in ORDEN_DESTINOS:
        del_destino = [i for i in items if i["destino"] == destino]
        if not del_destino:
            continue
        del_destino.sort(key=lambda i: (-PRIORIDAD_ESTADO[i["estado"]], i["fecha"]), reverse=False)
        lineas += [f"## {destino} ({len(del_destino)})", ""]

        categorias = {}
        for item in del_destino:
            categorias.setdefault(item["categoria"] or "Sin categoría", []).append(item)
        for categoria, grupo in categorias.items():
            if destino in ("Noticia", "Lectura"):
                lineas += [f"### {categoria}", ""]
            for item in grupo:
                nueva = ""
                if destino == "Noticia" and categoria not in args.categorias_existentes:
                    nueva = " · **categoría propuesta**"
                lineas.append(
                    f"- [ ] {enlace_md(item['titulo'], item['enlace'])} · "
                    f"{item['fuente']} · {item['fecha']}"
                )
                lineas.append(
                    f"  - Estado: `{item['estado']}` · Clasificación: "
                    f"{item['destino']} → {item['categoria'] or '—'} "
                    f"(confianza {item['confianza']}){nueva}"
                )
                if item["motivos"]:
                    lineas.append(f"  - Señales: {', '.join(item['motivos'])}")
                if item.get("senales_anarquistas"):
                    lineas.append(
                        f"  - Anarquista: {', '.join(item['senales_anarquistas'])}")
                for coincidencia in item["coincidencias"]:
                    destino_match = (
                        f" · {coincidencia['fuente']}" if coincidencia["fuente"] else ""
                    )
                    if coincidencia["enlace"]:
                        referencia_txt = enlace_md(coincidencia["titulo"], coincidencia["enlace"])
                    else:
                        referencia_txt = coincidencia["titulo"] or coincidencia["origen"]
                    lineas.append(
                        f"  - Coincide con: `{coincidencia['estado']}` "
                        f"({coincidencia['similitud']:.2f}) {referencia_txt}"
                        f"{destino_match} — {coincidencia['motivo']}"
                    )
                if item["extracto"]:
                    lineas.append(f"  - Extracto: {item['extracto']}")
                if item["error_pagina"]:
                    lineas.append(f"  - Aviso: no se pudo leer la página ({item['error_pagina']})")
                lineas.append("")
        lineas.append("")

    if vacias:
        lineas += [f"Sin novedades en la ventana: {', '.join(vacias)}.", ""]
    if errores:
        lineas += ["## Feeds con problemas", ""]
        lineas += [f"- {nombre}: {detalle}" for nombre, detalle in errores]
        lineas.append("")

    lineas += [
        "---",
        "",
        "El índice de vistos evita volver a proponer lo mismo mañana. Para "
        "revisarlo desde cero, borra `bandeja/vistos.json` o usa `--refrescar`.",
    ]
    return "\n".join(lineas) + "\n"


def guardar(items: list[dict], args, portal_total: int) -> None:
    publicos = [publico(i) for i in items]
    resumen = {estado: 0 for estado in PRIORIDAD_ESTADO}
    for item in publicos:
        resumen[item["estado"]] += 1
    datos = {
        "generado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "ventana_horas": args.horas,
        "portal_registros": portal_total,
        "resumen": resumen,
        "items": publicos,
    }
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    (args.salida.with_suffix(".json")).write_text(
        json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.salida.with_suffix(".md")).write_text(
        args.markdown, encoding="utf-8")


def actualizar_vistos(items: list[dict], ruta: Path, purgar_dias: int) -> int:
    vistos = cargar_vistos(ruta)
    por_enlace = {v["enlace"]: v for v in vistos}
    ahora = datetime.now(timezone.utc)
    for item in items:
        por_enlace[item["enlace"]] = {
            "enlace": item["enlace"],
            "titulo": item["titulo"],
            "fuente": item["fuente"],
            "fecha": item["fecha"],
            "hash": item["_hash"],
            "simhash": f"{item['_simhash']:016x}",
            "texto": item["_normalizado"][:1500],
            "destino": item["destino"],
            "categoria": item["categoria"],
            "estado": item["estado"],
            "visto": ahora.isoformat(timespec="seconds"),
        }

    limite = ahora - timedelta(days=purgar_dias)
    conservados = []
    for registro in por_enlace.values():
        try:
            visto = datetime.fromisoformat(registro.get("visto", ""))
        except ValueError:
            visto = ahora
        if visto >= limite:
            conservados.append(registro)
    conservados.sort(key=lambda r: r.get("visto", ""), reverse=True)
    conservados = conservados[:5000]

    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps({
        "version": 1,
        "actualizado": ahora.isoformat(timespec="seconds"),
        "items": conservados,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(conservados)


def categorias_existentes() -> set[str]:
    return {
        n.get("categoria", "") for n in cargar_json("noticias.json") if n.get("categoria")
    } | {
        r.get("tipo", "") for r in cargar_json("recortes.json") if r.get("tipo")
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Cosecha, clasifica y deduplica titulares para Por la Anarquía.")
    parser.add_argument("--horas", type=int, default=168, help="ventana en horas (por defecto 168)")
    parser.add_argument("--pais", help="filtrar por país, por ejemplo CL")
    parser.add_argument("--maximo", type=int, default=10, help="titulares por fuente (por defecto 10)")
    parser.add_argument("--tope", type=int, default=120, help="máximo total de titulares (por defecto 120)")
    parser.add_argument("--sin-texto", action="store_true",
                        help="no descargar cada nota; usar solo el resumen del feed")
    parser.add_argument("--refrescar", action="store_true", help="ignorar la caché de páginas")
    parser.add_argument("--timeout", type=int, default=20, help="segundos por descarga (por defecto 20)")
    parser.add_argument("--pausa", type=float, default=0.25,
                        help="segundos entre descargas nuevas (por defecto 0,25)")
    parser.add_argument("--purgar-dias", type=int, default=365,
                        help="días que se conservan en el índice de vistos (por defecto 365)")
    parser.add_argument("--salida", type=Path, default=SALIDA / "cosecha",
                        help="ruta base de salida sin extensión (por defecto bandeja/cosecha)")
    parser.add_argument("--vistos", type=Path, default=SALIDA / "vistos.json",
                        help="índice de lo ya cosechado (por defecto bandeja/vistos.json)")
    parser.add_argument("--cache", type=Path, default=SALIDA / "cache",
                        help="caché de páginas (por defecto bandeja/cache)")
    parser.add_argument("--sin-guardar", action="store_true",
                        help="no escribir la cola ni actualizar el índice de vistos")
    parser.add_argument("--solo-nuevos", action="store_true",
                        help="ocultar lo repetido y lo casi duplicado")
    parser.add_argument("--solo-anarquistas", action="store_true",
                        help="mostrar solo fuente o contenido anarquista")
    parser.add_argument("--solo-chile", action="store_true",
                        help="mostrar solo fuente o contenido relacionado con Chile")
    parser.add_argument("--solo-espanol", action="store_true",
                        help="mostrar solo textos en español")
    parser.add_argument("--regla-editorial", action="store_true",
                        help="anarquista y español para todo; Chile solo para "
                             "Noticia, Evento y Comunicado")
    parser.add_argument("--stdout", action="store_true", help="imprimir el Markdown y no escribir archivos")
    args = parser.parse_args()

    args.categorias_existentes = categorias_existentes()

    items, errores, vacias = cosechar(args)
    if args.solo_anarquistas:
        items = [i for i in items if i.get("anarquista")]
    if args.solo_chile:
        items = [i for i in items if i.get("chile")]
    if args.solo_espanol:
        items = [i for i in items if i.get("espanol")]
    if args.regla_editorial:
        items = [
            i for i in items
            if i.get("anarquista") and i.get("espanol")
            and (i.get("destino") not in DESTINOS_LOCALES or i.get("chile"))
        ]
    portal = [preparar(r) for r in corpus_portal()]
    vistos = []
    for registro in cargar_vistos(args.vistos):
        registro.setdefault("texto", "")
        simhash_guardado = int(registro.get("simhash", "0"), 16)
        registro = preparar(registro)
        if simhash_guardado:
            registro["_simhash"] = simhash_guardado
        vistos.append(registro)
    deduplicar(items, portal, vistos)

    if args.solo_nuevos:
        items = [i for i in items if i["estado"] == "nuevo"]

    args.markdown = armar_markdown(items, errores, vacias, args, len(portal))

    if args.stdout:
        sys.stdout.write(args.markdown)
    else:
        guardar(items, args, len(portal))
        print(f"Cola escrita en {args.salida.with_suffix('.md')} y "
              f"{args.salida.with_suffix('.json')}", file=sys.stderr)

    if not args.sin_guardar:
        total = actualizar_vistos(items, args.vistos, args.purgar_dias)
        print(f"Índice de vistos: {total} enlaces", file=sys.stderr)

    print(f"{len(items)} titulares · {len(portal)} registros del portal comparados",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

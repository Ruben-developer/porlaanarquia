#!/usr/bin/env python3
"""Bot de Telegram de Por la Anarquía.

Envía solo lo nuevo publicado en `datos/*.json` (lecturas, eventos,
efemérides, noticias y comunicados) y atiende instrucciones por Telegram.

Configuración (fuera de git, permisos 600):
  ~/.config/porlaanarquia/telegram.token
  ~/.config/porlaanarquia/telegram.chat_id
También acepta TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID en el entorno.

Estado:
  ~/.local/state/porlaanarquia/telegram-estado.json
  ~/.local/state/porlaanarquia/telegram.lock

Uso:
  python3 scripts/telegram.py inicializar  # marca lo actual como visto, sin enviar
  python3 scripts/telegram.py enviar       # envía novedades (cron diario)
  python3 scripts/telegram.py escuchar     # atiende instrucciones (cron periódico)
  python3 scripts/telegram.py estado       # muestra el estado por pantalla
  python3 scripts/telegram.py enviar --simular  # arma el mensaje sin enviarlo

Sin dependencias: solo la biblioteca estándar.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DATOS = RAIZ / "datos"
SITIO = os.environ.get("PORLAANARQUIA_SITIO", "https://porlaanarquia.antarquia.cl").rstrip("/")
CONFIG_DIR = Path(os.environ.get(
    "PORLAANARQUIA_TELEGRAM_CONFIG", Path.home() / ".config" / "porlaanarquia"))
ESTADO_DIR = Path(os.environ.get(
    "PORLAANARQUIA_ESTADO", Path.home() / ".local" / "state" / "porlaanarquia"))
ESTADO_ARCHIVO = Path(os.environ.get(
    "PORLAANARQUIA_TELEGRAM_ESTADO", ESTADO_DIR / "telegram-estado.json"))
LOCK_ARCHIVO = ESTADO_ARCHIVO.parent / (ESTADO_ARCHIVO.stem + ".lock")
LIMITE_TELEGRAM = 3900  # margen bajo los 4096 caracteres de Telegram
DIAS_EFEMERIDES_HOY = 60

SECCIONES = {
    "lecturas": {
        "archivo": "recortes.json", "nombre": "Lecturas", "emoji": "📚",
        "ruta": "/recortes", "prefijo": "rec",
    },
    "eventos": {
        "archivo": "agenda.json", "nombre": "Eventos", "emoji": "📅",
        "ruta": "/agenda", "prefijo": "age",
    },
    "efemerides": {
        "archivo": "efemerides.json", "nombre": "Efemérides", "emoji": "🕯️",
        "ruta": "/efemerides", "prefijo": "efe",
    },
    "noticias": {
        "archivo": "noticias.json", "nombre": "Noticias", "emoji": "📰",
        "ruta": "/noticias", "prefijo": "not",
    },
    "comunicados": {
        "archivo": "comunicados.json", "nombre": "Comunicados", "emoji": "📣",
        "ruta": "/comunicados", "prefijo": "com",
    },
}
ORDEN = ["lecturas", "eventos", "efemerides", "noticias", "comunicados"]
ALIAS_SECCIONES = {
    "lectura": "lecturas", "lecturas": "lecturas", "recortes": "lecturas",
    "recorte": "lecturas",
    "evento": "eventos", "eventos": "eventos", "agenda": "eventos",
    "efemeride": "efemerides", "efemerides": "efemerides", "efeméride": "efemerides",
    "efemérides": "efemerides",
    "noticia": "noticias", "noticias": "noticias",
    "comunicado": "comunicados", "comunicados": "comunicados",
}
MESES = [
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


class TelegramError(Exception):
    """Error de configuración o de la API, sin exponer el token."""


# --- Configuración y API ---------------------------------------------------

def leer_texto(ruta: Path) -> str:
    try:
        return ruta.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def configuracion() -> tuple[str, str]:
    token = (os.environ.get("TELEGRAM_BOT_TOKEN") or leer_texto(CONFIG_DIR / "telegram.token")).strip()
    chat_id = (os.environ.get("TELEGRAM_CHAT_ID") or leer_texto(CONFIG_DIR / "telegram.chat_id")).strip()
    if not token:
        raise TelegramError(f"falta el token del bot ({CONFIG_DIR / 'telegram.token'})")
    if not chat_id:
        raise TelegramError(f"falta el chat_id ({CONFIG_DIR / 'telegram.chat_id'})")
    return token, chat_id


def api(metodo: str, datos: dict | None = None, timeout: int = 20):
    """Llama a la API de Telegram sin exponer jamás el token en errores."""
    token, _ = configuracion()
    url = f"https://api.telegram.org/bot{token}/{metodo}"
    cuerpo = json.dumps(datos or {}).encode("utf-8")
    peticion = urllib.request.Request(
        url, data=cuerpo, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(peticion, timeout=timeout) as respuesta:
            resultado = json.load(respuesta)
    except urllib.error.HTTPError as error:
        descripcion = ""
        try:
            descripcion = json.load(error).get("description", "")
        except Exception:
            descripcion = str(getattr(error, "reason", "") or "")
        detalle = f": {descripcion}" if descripcion else ""
        raise TelegramError(f"{metodo}: HTTP {error.code}{detalle}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise TelegramError(f"{metodo}: error de red ({type(error).__name__})") from None
    except json.JSONDecodeError:
        raise TelegramError(f"{metodo}: respuesta inválida de Telegram") from None
    if not isinstance(resultado, dict) or not resultado.get("ok"):
        descripcion = resultado.get("description", "error") if isinstance(resultado, dict) else "error"
        raise TelegramError(f"{metodo}: {descripcion}")
    return resultado.get("result")


def enviar_texto(texto: str, chat_id: str | None = None) -> None:
    _, chat = configuracion()
    destino = chat_id or chat
    if len(texto) > 4096:
        raise TelegramError("el mensaje supera el límite de Telegram")
    api("sendMessage", {
        "chat_id": destino,
        "text": texto,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    })


# --- Datos y estado --------------------------------------------------------

def leer_json(nombre: str) -> list[dict]:
    ruta = DATOS / nombre
    try:
        with ruta.open(encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except (OSError, json.JSONDecodeError) as error:
        raise TelegramError(f"no se pudo leer {nombre}: {type(error).__name__}") from None
    return datos if isinstance(datos, list) else []


def cargar_datos() -> dict[str, list[dict]]:
    return {sec: leer_json(conf["archivo"]) for sec, conf in SECCIONES.items()}


def normalizar(texto: object) -> str:
    return re.sub(r"\s+", " ", str(texto or "")).strip().casefold()


def clave(seccion: str, item: dict) -> str:
    """Identificador estable de una ficha; un cambio menor de texto no la reenvía."""
    identificador = str(item.get("id") or "").strip()
    if identificador:
        return identificador
    if seccion == "efemerides":
        base = f"{item.get('anio')}-{item.get('mes')}-{item.get('dia')}-{normalizar(item.get('titulo'))}"
    elif seccion == "eventos":
        base = f"{item.get('inicio') or item.get('fecha')}-{normalizar(item.get('titulo'))}"
    elif seccion in ("noticias", "comunicados"):
        base = f"{item.get('fecha')}-{normalizar(item.get('titulo'))}"
    else:
        base = f"{item.get('tipo')}-{normalizar(item.get('titulo'))}"
    resumen = hashlib.sha1(base.encode("utf-8")).hexdigest()[:10]
    return f"{SECCIONES[seccion]['prefijo']}-{resumen}"


def estado_nuevo(datos: dict[str, list[dict]]) -> dict:
    ahora = datetime.now().astimezone().isoformat(timespec="seconds")
    return {
        "version": 1,
        "inicializado": ahora,
        "vistos": {sec: sorted({clave(sec, x) for x in datos[sec]}) for sec in ORDEN},
        "efemerides_hoy": [],
        "secciones": {sec: True for sec in ORDEN},
        "pausado": False,
        "ultimo_update_id": 0,
        "ultimo_envio": None,
        "ultimo_chequeo": ahora,
    }


def completar_estado(estado: dict, datos: dict[str, list[dict]]) -> dict:
    estado.setdefault("version", 1)
    estado.setdefault("inicializado", None)
    vistos = estado.get("vistos")
    if not isinstance(vistos, dict):
        vistos = {}
    estado["vistos"] = {sec: list(vistos.get(sec) or []) for sec in ORDEN}
    if not isinstance(estado.get("efemerides_hoy"), list):
        estado["efemerides_hoy"] = []
    secciones = estado.get("secciones")
    if not isinstance(secciones, dict):
        secciones = {}
    estado["secciones"] = {sec: bool(secciones.get(sec, True)) for sec in ORDEN}
    estado.setdefault("pausado", False)
    estado.setdefault("ultimo_update_id", 0)
    estado.setdefault("ultimo_envio", None)
    estado.setdefault("ultimo_chequeo", None)
    return estado


def cargar_estado(datos: dict[str, list[dict]]) -> dict:
    if not ESTADO_ARCHIVO.exists():
        estado = estado_nuevo(datos)
        guardar_estado(estado)
        return estado
    try:
        with ESTADO_ARCHIVO.open(encoding="utf-8") as archivo:
            estado = json.load(archivo)
    except (OSError, json.JSONDecodeError) as error:
        raise TelegramError(f"estado ilegible: {type(error).__name__}") from None
    if not isinstance(estado, dict):
        raise TelegramError("estado ilegible: se esperaba un objeto")
    return completar_estado(estado, datos)


def guardar_estado(estado: dict) -> None:
    ESTADO_ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
    temporal = ESTADO_ARCHIVO.with_suffix(ESTADO_ARCHIVO.suffix + ".tmp")
    with temporal.open("w", encoding="utf-8") as archivo:
        json.dump(estado, archivo, ensure_ascii=False, indent=2, sort_keys=True)
        archivo.write("\n")
    os.chmod(temporal, 0o600)
    os.replace(temporal, ESTADO_ARCHIVO)


@contextmanager
def candado():
    ESTADO_ARCHIVO.parent.mkdir(parents=True, exist_ok=True)
    with LOCK_ARCHIVO.open("w", encoding="utf-8") as archivo:
        fcntl.flock(archivo, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(archivo, fcntl.LOCK_UN)


# --- Formato de los mensajes ----------------------------------------------

def esc(texto: object) -> str:
    return html.escape(str(texto or ""), quote=True)


def sin_markdown(texto: object, maximo: int = 220) -> str:
    t = str(texto or "")
    # Quita el párrafo final de crédito: ya se muestra aparte.
    t = re.sub(r"\n+\s*(?:Extracto de|Fuente:)\s*.*$", "", t, flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    t = re.sub(r"\[([^\]]+)\]\((?:https?://)[^)]+\)", r"\1", t)
    t = re.sub(r"^\s{0,3}(?:#{1,6}|>|[-*+]|\d+\.)\s+", "", t, flags=re.M)
    t = re.sub(r"[*_`~]+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > maximo:
        corte = t[:maximo]
        espacio = corte.rfind(" ")
        if espacio >= int(maximo * 0.6):
            corte = corte[:espacio]
        t = corte.rstrip(" ,;:-") + "…"
    return t


def extraer_fuente(*textos: object) -> tuple[str, str]:
    """Devuelve (nombre, enlace) del crédito incrustado en un texto Markdown."""
    for texto in textos:
        if not texto:
            continue
        cadena = str(texto)
        patrones = (
            r"(?:Extracto de|Fuente:)\s*\[([^\]]+)\]\((https?://[^)\s]+)\)",
            r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
        )
        for patron in patrones:
            coincidencia = re.search(patron, cadena)
            if coincidencia:
                return coincidencia.group(1).strip(), coincidencia.group(2).strip()
    return "", ""


def enlace_seccion(seccion: str) -> str:
    return f"{SITIO}{SECCIONES[seccion]['ruta']}"


def fecha_corta(iso: object) -> str:
    texto = str(iso or "").strip()
    try:
        fecha = date.fromisoformat(texto[:10])
    except ValueError:
        return texto
    return f"{fecha.day} {MESES[fecha.month][:3]} {fecha.year}"


def fecha_larga(iso: object) -> str:
    texto = str(iso or "").strip()
    try:
        fecha = date.fromisoformat(texto[:10])
    except ValueError:
        return texto
    return f"{fecha.day} de {MESES[fecha.month]} de {fecha.year}"


def evento_vigente(item: dict, hoy: date) -> bool:
    """Descarta eventos ya pasados que llegan tarde a la cosecha."""
    repeticion = item.get("repeticion") if isinstance(item.get("repeticion"), dict) else {}
    hasta = str(repeticion.get("hasta") or "")[:10]
    if hasta:
        try:
            if date.fromisoformat(hasta) >= hoy:
                return True
        except ValueError:
            pass
    fechas = [str(f) for f in (item.get("fechas") or []) if f]
    candidatas = [str(item.get("inicio") or item.get("fecha") or "")[:10], str(item.get("fin") or "")[:10]]
    candidatas += [f[:10] for f in fechas]
    validas = []
    for valor in candidatas:
        try:
            validas.append(date.fromisoformat(valor))
        except ValueError:
            continue
    return not validas or max(validas) >= hoy


def datos_item(seccion: str, item: dict) -> dict:
    enlace = enlace_seccion(seccion)
    fuente_nombre, fuente_url = extraer_fuente(
        item.get("cuerpo"), item.get("texto"), item.get("descripcion"), item.get("detalle"))
    if fuente_url:
        enlace = fuente_url
    return {
        "titulo": str(item.get("titulo") or "").strip(),
        "enlace": enlace,
        "fuente_nombre": (str(item.get("fuente") or "").strip() or fuente_nombre),
        "fuente_url": fuente_url,
    }


def bloque_item(seccion: str, item: dict) -> str:
    base = datos_item(seccion, item)
    titulo = f'<a href="{esc(base["enlace"])}">{esc(base["titulo"])}</a>'
    if seccion == "lecturas":
        meta = [str(item.get("tipo") or "").strip()]
        if base["fuente_nombre"]:
            meta.append(f'Fuente: {esc(base["fuente_nombre"])}')
        linea_meta = " · ".join(m for m in meta if m)
        extracto = sin_markdown(item.get("texto"))
        partes = [f"• {titulo}"]
        if linea_meta:
            partes.append(f"  <i>{linea_meta}</i>")
        if extracto:
            partes.append(f"  {esc(extracto)}")
        return "\n".join(partes)

    if seccion == "eventos":
        inicio = item.get("inicio") or item.get("fecha")
        cuando = fecha_corta(inicio)
        if item.get("fin"):
            cuando += f" al {fecha_corta(item.get('fin'))}"
        if item.get("hora"):
            cuando += f", {item.get('hora')}"
        lugar = ", ".join(x for x in (
            str(item.get("lugar") or "").strip(), str(item.get("ciudad") or "").strip()) if x)
        partes = [f"• {titulo}"]
        if cuando:
            partes.append(f"  <b>{esc(cuando)}</b>")
        if lugar:
            partes.append(f"  {esc(lugar)}")
        extracto = sin_markdown(item.get("descripcion"), 180)
        if extracto:
            partes.append(f"  {esc(extracto)}")
        return "\n".join(partes)

    if seccion == "efemerides":
        dia = item.get("dia")
        mes = item.get("mes")
        anio = item.get("anio")
        try:
            fecha_txt = f"{int(dia)} de {MESES[int(mes)]} de {int(anio)}"
        except (TypeError, ValueError, IndexError):
            fecha_txt = ""
        partes = [f"• <b>{esc(fecha_txt)}</b> — {titulo}" if fecha_txt else f"• {titulo}"]
        extracto = sin_markdown(item.get("texto"), 220)
        if extracto:
            partes.append(f"  {esc(extracto)}")
        return "\n".join(partes)

    if seccion == "noticias":
        meta = []
        if str(item.get("categoria") or "").strip():
            meta.append(f"<b>{esc(item['categoria'])}</b>")
        if item.get("fecha"):
            meta.append(esc(fecha_corta(item.get("fecha"))))
        if str(item.get("lugar") or "").strip():
            meta.append(esc(item["lugar"]))
        extracto = sin_markdown(item.get("bajada") or item.get("cuerpo"))
        partes = [f"• {titulo}"]
        if meta:
            partes.append("  " + " · ".join(meta))
        if extracto:
            partes.append(f"  {esc(extracto)}")
        return "\n".join(partes)

    # comunicados
    partes = [f"• {titulo}"]
    if item.get("fecha"):
        partes.append(f"  <b>{esc(fecha_corta(item.get('fecha')))}</b>")
    extracto = sin_markdown(item.get("texto"))
    if extracto:
        partes.append(f"  {esc(extracto)}")
    return "\n".join(partes)


def armar_mensajes(cabecera: str, bloques: list[tuple[str, str]]) -> list[str]:
    """Agrupa bloques (sección, texto) en mensajes bajo el límite de Telegram."""
    mensajes: list[str] = []
    actual = cabecera
    secciones_msg: set[str] = set()
    for seccion, texto in bloques:
        prefijo = f"{SECCIONES[seccion]['emoji']} <b>{SECCIONES[seccion]['nombre']}</b>"
        cuerpo = f"{prefijo}\n{texto}" if seccion not in secciones_msg else texto
        candidato = actual + "\n\n" + cuerpo if actual else cabecera + "\n\n" + cuerpo
        if len(candidato) > LIMITE_TELEGRAM and actual != cabecera:
            mensajes.append(actual)
            actual = cabecera + "\n\n" + f"{prefijo}\n{texto}"
            secciones_msg = {seccion}
        elif len(candidato) > LIMITE_TELEGRAM:
            raise TelegramError(f"un bloque de {seccion} supera el límite de Telegram")
        else:
            actual = candidato
            secciones_msg.add(seccion)
    if actual and actual != cabecera:
        mensajes.append(actual)
    return mensajes


def cabecera_del_dia(hoy: date) -> str:
    return f"🗞️ <b>Por la Anarquía — novedades del {hoy.day:02d}-{hoy.month:02d}-{hoy.year}</b>"


def efemerides_de_hoy(datos: dict[str, list[dict]], hoy: date) -> list[dict]:
    resultado = []
    for item in datos.get("efemerides", []):
        try:
            if int(item.get("dia")) == hoy.day and int(item.get("mes")) == hoy.month:
                resultado.append(item)
        except (TypeError, ValueError):
            continue
    return resultado


def claves_vistas(estado: dict, seccion: str) -> set[str]:
    return set(estado["vistos"].get(seccion) or [])


def efemerides_hoy_pendientes(estado: dict, datos: dict[str, list[dict]], hoy: date) -> list[dict]:
    marcadas = set(estado.get("efemerides_hoy") or [])
    pendientes = []
    for item in efemerides_de_hoy(datos, hoy):
        marca = f"{hoy.isoformat()}|{clave('efemerides', item)}"
        if marca not in marcadas:
            pendientes.append(item)
    return pendientes


def calcular_novedades(estado: dict, datos: dict[str, list[dict]], hoy: date) -> dict:
    """Devuelve las fichas nuevas por sección y las efemérides de hoy pendientes."""
    novedades: dict[str, list[dict]] = {}
    for seccion in ORDEN:
        vistas = claves_vistas(estado, seccion)
        nuevas = []
        for item in datos.get(seccion, []):
            if clave(seccion, item) not in vistas:
                nuevas.append(item)
        novedades[seccion] = nuevas
    ef_hoy = efemerides_hoy_pendientes(estado, datos, hoy)
    return {"secciones": novedades, "efemerides_hoy": ef_hoy}


def construir_digest(estado: dict, datos: dict[str, list[dict]], hoy: date,
                     novedades: dict | None = None, ignorar_secciones: bool = False
                     ) -> tuple[list[str], dict[str, list[dict]], list[dict]]:
    """Arma los mensajes del boletín y devuelve (mensajes, nuevas, ef_hoy)."""
    if novedades is None:
        novedades = calcular_novedades(estado, datos, hoy)
    nuevas = novedades["secciones"]
    ef_hoy = novedades["efemerides_hoy"]
    bloques: list[tuple[str, str]] = []
    incluidas_hoy: set[str] = set()

    for seccion in ORDEN:
        activa = estado["secciones"].get(seccion, True) or ignorar_secciones
        if not activa:
            continue
        items = nuevas.get(seccion, [])
        if seccion == "eventos":
            items = [x for x in items if evento_vigente(x, hoy)]
        if seccion == "efemerides":
            # Primero las de hoy, luego las efemérides nuevas de otras fechas.
            for item in ef_hoy:
                bloques.append((seccion, bloque_item(seccion, item)))
                incluidas_hoy.add(clave(seccion, item))
            for item in items:
                if clave(seccion, item) in incluidas_hoy:
                    # Si es de hoy ya se mostró; si es de otra fecha, se muestra.
                    try:
                        es_hoy = int(item.get("dia")) == hoy.day and int(item.get("mes")) == hoy.month
                    except (TypeError, ValueError):
                        es_hoy = False
                    if es_hoy:
                        continue
                bloques.append((seccion, bloque_item(seccion, item)))
        else:
            for item in items:
                bloques.append((seccion, bloque_item(seccion, item)))

    if not bloques:
        return [], nuevas, ef_hoy
    return armar_mensajes(cabecera_del_dia(hoy), bloques), nuevas, ef_hoy


def marcar_vistos(estado: dict, nuevas: dict[str, list[dict]], ef_hoy: list[dict],
                  hoy: date) -> None:
    for seccion in ORDEN:
        vistas = set(estado["vistos"].get(seccion) or [])
        vistas.update(clave(seccion, item) for item in nuevas.get(seccion, []))
        estado["vistos"][seccion] = sorted(vistas)
    if ef_hoy:
        marcas = set(estado.get("efemerides_hoy") or [])
        for item in ef_hoy:
            marcas.add(f"{hoy.isoformat()}|{clave('efemerides', item)}")
        limite = (hoy - timedelta(days=DIAS_EFEMERIDES_HOY)).isoformat()
        estado["efemerides_hoy"] = sorted(
            marca for marca in marcas if marca.split("|", 1)[0] >= limite)
    estado["ultimo_chequeo"] = datetime.now().astimezone().isoformat(timespec="seconds")


def ejecutar_envio(estado: dict, datos: dict[str, list[dict]], hoy: date,
                   manual: bool = False, simular: bool = False) -> int:
    """Envía el boletín de novedades. Devuelve la cantidad de mensajes."""
    novedades = calcular_novedades(estado, datos, hoy)
    mensajes, nuevas, ef_hoy = construir_digest(estado, datos, hoy, novedades)
    if not estado["secciones"].get("efemerides", True):
        ef_hoy = []  # sección desactivada: no marcar como vista
    if not manual and estado.get("pausado"):
        print("Boletín pausado: no se envía nada.")
        return 0
    total_nuevas = sum(len(v) for v in nuevas.values())
    if simular:
        if mensajes:
            print("\n\n---\n\n".join(mensajes))
        else:
            print("Sin novedades para enviar.")
        return len(mensajes)
    if not mensajes:
        # Aunque no haya nada que enviar, lo que está en secciones
        # desactivadas se marca como visto para no acumular un aluvión.
        for seccion in ORDEN:
            if not estado["secciones"].get(seccion, True):
                vistas = set(estado["vistos"].get(seccion) or [])
                vistas.update(clave(seccion, item) for item in nuevas.get(seccion, []))
                estado["vistos"][seccion] = sorted(vistas)
        estado["ultimo_chequeo"] = datetime.now().astimezone().isoformat(timespec="seconds")
        guardar_estado(estado)
        print("Sin novedades que enviar.")
        return 0
    for mensaje in mensajes:
        enviar_texto(mensaje)
    marcar_vistos(estado, nuevas, ef_hoy, hoy)
    # Las secciones desactivadas se dan por vistas en silencio.
    for seccion in ORDEN:
        if not estado["secciones"].get(seccion, True):
            vistas = set(estado["vistos"].get(seccion) or [])
            vistas.update(clave(seccion, item) for item in nuevas.get(seccion, []))
            estado["vistos"][seccion] = sorted(vistas)
    estado["ultimo_envio"] = datetime.now().astimezone().isoformat(timespec="seconds")
    guardar_estado(estado)
    print(f"Enviados {len(mensajes)} mensaje(s) con {total_nuevas} ficha(s) nueva(s).")
    return len(mensajes)


# --- Instrucciones por Telegram -------------------------------------------

def texto_ayuda() -> str:
    return (
        "🤖 <b>Bot de Por la Anarquía</b>\n"
        "Envía solo lo nuevo del portal: lecturas, eventos, efemérides, noticias y comunicados.\n\n"
        "<b>Comandos</b>\n"
        "/estado — resumen y novedades pendientes\n"
        "/nuevo — enviar ahora las novedades pendientes\n"
        "/hoy — efemérides de hoy\n"
        "/secciones — ver secciones activas\n"
        "/activar &lt;sección&gt; — activar una sección\n"
        "/desactivar &lt;sección&gt; — desactivar una sección\n"
        "/pausar — pausar el boletín automático\n"
        "/reanudar — reanudar el boletín\n"
        "/ayuda — esta lista\n\n"
        "<b>Secciones</b>: lecturas, eventos, efemerides, noticias, comunicados."
    )


def texto_estado(estado: dict, datos: dict[str, list[dict]], hoy: date) -> str:
    novedades = calcular_novedades(estado, datos, hoy)
    activas = [SECCIONES[s]["nombre"] for s in ORDEN if estado["secciones"].get(s, True)]
    inactivas = [SECCIONES[s]["nombre"] for s in ORDEN if not estado["secciones"].get(s, True)]
    partes = ["📊 <b>Estado del bot</b>"]
    partes.append("• Secciones activas: " + (", ".join(activas) if activas else "ninguna"))
    if inactivas:
        partes.append("• Secciones desactivadas: " + ", ".join(inactivas))
    partes.append("• Boletín automático: " + ("pausado" if estado.get("pausado") else "activo"))
    partes.append(f"• Último envío: {esc(estado.get('ultimo_envio') or 'todavía no hay')}")
    partes.append(f"• Último chequeo: {esc(estado.get('ultimo_chequeo') or '—')}")
    conteo = " · ".join(
        f"{SECCIONES[s]['nombre']}: {len(novedades['secciones'].get(s, []))}" for s in ORDEN
        if estado["secciones"].get(s, True))
    pendientes = sum(len(novedades["secciones"].get(s, [])) for s in ORDEN
                     if estado["secciones"].get(s, True))
    if estado["secciones"].get("efemerides", True):
        pendientes += len(novedades["efemerides_hoy"])
    partes.append(f"• Pendientes de enviar: {pendientes}" + (f" ({conteo})" if conteo else ""))
    partes.append("• En el portal: " + " · ".join(
        f"{len(datos.get(s, []))} {SECCIONES[s]['nombre'].lower()}" for s in ORDEN))
    return "\n".join(partes)


def texto_secciones(estado: dict, datos: dict[str, list[dict]]) -> str:
    lineas = ["⚙️ <b>Secciones</b>"]
    for seccion in ORDEN:
        activa = estado["secciones"].get(seccion, True)
        icono = "✅" if activa else "❌"
        lineas.append(
            f"{icono} {SECCIONES[seccion]['emoji']} {SECCIONES[seccion]['nombre']} "
            f"({len(datos.get(seccion, []))})")
    lineas.append("\nUsa /activar o /desactivar seguido del nombre.")
    return "\n".join(lineas)


def texto_hoy(datos: dict[str, list[dict]], hoy: date) -> str:
    items = efemerides_de_hoy(datos, hoy)
    if not items:
        return f"Hoy, {fecha_larga(hoy.isoformat())}, no hay efemérides en el portal."
    bloques = [bloque_item("efemerides", item) for item in items]
    return f"🕯️ <b>Efemérides del {fecha_larga(hoy.isoformat())}</b>\n\n" + "\n\n".join(bloques)


def responder(chat_id: str, texto: str) -> None:
    try:
        enviar_texto(texto, chat_id=chat_id)
    except TelegramError as error:
        print(f"Error respondiendo: {error}", file=sys.stderr)


def procesar_comando(texto: str, chat_id: str, estado: dict,
                     datos: dict[str, list[dict]], hoy: date) -> None:
    partes = texto.strip().split()
    if not partes:
        return
    comando = partes[0].split("@", 1)[0].lower()
    argumentos = partes[1:]

    if comando in ("/start", "/ayuda", "/help", "/comandos"):
        responder(chat_id, texto_ayuda())
    elif comando in ("/estado", "/status"):
        responder(chat_id, texto_estado(estado, datos, hoy))
    elif comando in ("/secciones", "/seccion"):
        responder(chat_id, texto_secciones(estado, datos))
    elif comando in ("/hoy", "/efemerides", "/efemérides"):
        responder(chat_id, texto_hoy(datos, hoy))
    elif comando in ("/nuevo", "/enviar", "/novedades"):
        enviados = ejecutar_envio(estado, datos, hoy, manual=True)
        if not enviados:
            responder(chat_id, "No hay novedades nuevas para enviar.")
    elif comando in ("/activar", "/desactivar"):
        if not argumentos:
            responder(chat_id, "Indica la sección: lecturas, eventos, efemerides, noticias o comunicados.")
            return
        nombre = argumentos[0].strip().lower()
        seccion = ALIAS_SECCIONES.get(nombre)
        if not seccion:
            responder(chat_id, "Sección no reconocida. Usa: lecturas, eventos, efemerides, noticias o comunicados.")
            return
        activar = comando == "/activar"
        estado["secciones"][seccion] = activar
        guardar_estado(estado)
        if activar:
            responder(chat_id, f"✅ Sección activada: {SECCIONES[seccion]['nombre']}.")
        else:
            # Marca lo pendiente como visto para no reenviarlo al reactivar.
            vistas = set(estado["vistos"].get(seccion) or [])
            vistas.update(clave(seccion, item) for item in datos.get(seccion, []))
            estado["vistos"][seccion] = sorted(vistas)
            guardar_estado(estado)
            responder(chat_id, f"❌ Sección desactivada: {SECCIONES[seccion]['nombre']}.")
    elif comando in ("/pausar", "/pausa"):
        estado["pausado"] = True
        guardar_estado(estado)
        responder(chat_id, "⏸️ Boletín automático pausado. Las novedades quedarán pendientes hasta /reanudar.")
    elif comando in ("/reanudar", "/activar-boletin"):
        estado["pausado"] = False
        guardar_estado(estado)
        responder(chat_id, "▶️ Boletín automático reanudado. Enviaré las novedades pendientes en el próximo ciclo o con /nuevo.")
    else:
        responder(chat_id, "Comando no reconocido. Usa /ayuda para ver las instrucciones disponibles.")


def escuchar(estado: dict, datos: dict[str, list[dict]], hoy: date) -> int:
    """Procesa actualizaciones pendientes de Telegram y responde instrucciones."""
    _, chat_autorizado = configuracion()
    offset = int(estado.get("ultimo_update_id") or 0)
    consulta = {"timeout": 0, "allowed_updates": ["message"]}
    if offset:
        consulta["offset"] = offset + 1
    actualizaciones = api("getUpdates", consulta, timeout=25)
    if not isinstance(actualizaciones, list):
        return 0
    procesadas = 0
    for actualizacion in actualizaciones:
        update_id = actualizacion.get("update_id")
        if isinstance(update_id, int) and update_id > int(estado.get("ultimo_update_id") or 0):
            estado["ultimo_update_id"] = update_id
        mensaje = actualizacion.get("message") if isinstance(actualizacion, dict) else None
        if not isinstance(mensaje, dict):
            guardar_estado(estado)
            continue
        chat = mensaje.get("chat") if isinstance(mensaje.get("chat"), dict) else {}
        chat_id = str(chat.get("id") or "")
        texto = mensaje.get("text")
        # Solo obedece al chat configurado; ignora cualquier otro sin responder.
        if chat_id == str(chat_autorizado) and isinstance(texto, str) and texto.strip():
            try:
                procesar_comando(texto.strip(), chat_id, estado, datos, hoy)
            except TelegramError as error:
                print(f"Error procesando instrucción: {error}", file=sys.stderr)
            procesadas += 1
        guardar_estado(estado)
    return procesadas


# --- Entrada -----------------------------------------------------------------

def main() -> int:
    analizador = argparse.ArgumentParser(
        description="Bot de Telegram de Por la Anarquía (solo novedades).")
    analizador.add_argument(
        "modo", nargs="?", default="enviar",
        choices=["enviar", "escuchar", "inicializar", "estado"])
    analizador.add_argument(
        "--simular", action="store_true",
        help="arma el boletín y lo imprime sin enviarlo ni modificar el estado")
    argumentos = analizador.parse_args()

    hoy = date.today()
    try:
        with candado():
            datos = cargar_datos()
            existed = ESTADO_ARCHIVO.exists()
            if argumentos.modo == "enviar" and argumentos.simular and not existed:
                estado = estado_nuevo(datos)
            else:
                estado = cargar_estado(datos)
            if argumentos.modo == "inicializar":
                if existed:
                    print("El estado de Telegram ya existe; no se modificó.")
                else:
                    print("Estado inicial de Telegram creado: lo actual queda marcado como visto.")
                return 0
            if argumentos.modo == "estado":
                print(texto_estado(estado, datos, hoy).replace("<b>", "").replace("</b>", ""))
                return 0
            if argumentos.modo == "enviar":
                ejecutar_envio(estado, datos, hoy, simular=argumentos.simular)
                return 0
            if argumentos.modo == "escuchar":
                escuchar(estado, datos, hoy)
                return 0
    except TelegramError as error:
        print(f"Telegram: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

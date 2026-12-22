"""Buscar dentro de una copia. Solo lee los .eml: no guarda ningún índice en disco
y nunca enseña el HTML de un correo, solo su texto."""
import email
import email.policy
import html
import json
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import copia_correo as cc

_CABECERAS = {}  # ruta -> (mtime, datos); solo mientras la app está abierta


def _plano(texto):
    sin = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in sin if not unicodedata.combining(c))


def _campo(mensaje, nombre):
    try:
        return " ".join(str(mensaje.get(nombre, "")).split())
    except Exception:  # hay cabeceras tan rotas que el analizador falla
        return ""


def _cabecera(ruta):
    mtime = ruta.stat().st_mtime_ns
    visto = _CABECERAS.get(str(ruta))
    if visto and visto[0] == mtime:
        return visto[1]
    with ruta.open("rb") as archivo:
        crudo = re.split(rb"\r?\n\r?\n", archivo.read(128 * 1024), maxsplit=1)[0]
    m = email.message_from_bytes(crudo + b"\r\n\r\n", policy=email.policy.default)
    datos = {"de": _campo(m, "From"), "para": _campo(m, "To"), "copia": _campo(m, "Cc"),
             "asunto": _campo(m, "Subject")}
    datos["_texto"] = _plano(" ".join(datos.values()))
    _CABECERAS[str(ruta)] = (mtime, datos)
    return datos


def _o_nada(ruta):
    try:
        return _cabecera(ruta)
    except OSError:
        return None


def _nombre(meta):
    try:
        nombre = cc.utf7_imap(json.loads(meta.read_text(encoding="utf-8"))["nombre_imap"])
    except (OSError, ValueError, KeyError, TypeError):
        nombre = meta.parent.name
    return "Entrada" if nombre.upper() == "INBOX" else re.sub(r"(?i)^INBOX[./]", "", nombre)


def _cuando(ficha):
    momento = cc.instante(str(ficha.get("fecha", "")))
    return momento if isinstance(momento, float) else 0.0


def buscar(origen, texto="", carpeta="", borrados=False, limite=100):
    """Los correos cuyo remitente, destinatario o asunto tienen todas las palabras."""
    with ThreadPoolExecutor(16) as hilos:  # abrir es lo lento: el antivirus mira cada archivo
        return _buscar(origen, texto, carpeta, borrados, limite, hilos)


def _buscar(origen, texto, carpeta, borrados, limite, hilos):
    palabras = _plano(texto).split()
    hallados, carpetas = [], []
    for meta in sorted(origen.glob("*/carpeta.json")):
        directorio, nombre = meta.parent.name, _nombre(meta)
        indice = cc.leer_indice(meta.parent)
        carpetas.append({"id": directorio, "nombre": nombre, "n": len(indice)})
        if carpeta and carpeta != directorio:
            continue
        try:
            presentes = set(json.loads((meta.parent / "presentes.json").read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            presentes = None
        mirar = [(clave, ficha, presentes is not None and clave not in presentes)
                 for clave, ficha in indice.items()]
        if borrados:
            mirar = [m for m in mirar if m[2]]
        cabeceras = hilos.map(_o_nada, [meta.parent / f"{m[0]}.eml" for m in mirar])
        for (clave, ficha, borrado), datos in zip(mirar, cabeceras):
            if datos and all(p in datos["_texto"] for p in palabras):
                hallados.append((_cuando(ficha), directorio, nombre, clave, borrado, datos))
    hallados.sort(key=lambda h: h[0], reverse=True)
    return {"total": len(hallados), "carpetas": carpetas, "correos": [
        {"dir": directorio, "carpeta": nombre, "clave": clave, "borrado": borrado,
         "fecha": datetime.fromtimestamp(momento).isoformat(timespec="minutes") if momento > 0 else "",
         "de": datos["de"], "asunto": datos["asunto"]}
        for momento, directorio, nombre, clave, borrado, datos in hallados[:limite]]}


def archivo(origen, carpeta, clave):
    """El .eml de ese correo, solo si la copia lo tiene anotado; si no, None."""
    if carpeta not in {m.parent.name for m in origen.glob("*/carpeta.json")}:
        return None
    if clave not in cc.leer_indice(origen / carpeta):
        return None
    ruta = origen / carpeta / f"{clave}.eml"
    return ruta if ruta.is_file() else None


def leer(origen, carpeta, clave):
    ruta = archivo(origen, carpeta, clave)
    if not ruta:
        return None
    m = email.message_from_bytes(ruta.read_bytes(), policy=email.policy.default)
    texto, adjuntos = "", []
    try:
        cuerpo = m.get_body(preferencelist=("plain", "html"))
        if cuerpo is not None:
            texto = cuerpo.get_content()
            if cuerpo.get_content_subtype() == "html":
                texto = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", "", texto)
                texto = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", texto)
                texto = html.unescape(re.sub(r"<[^>]*>", "", texto))
        adjuntos = [p.get_filename() or "sin nombre" for p in m.iter_attachments()]
    except Exception:
        texto = "No se puede mostrar este correo. Ábrelo con «Abrir archivo»."
    return {"de": _campo(m, "From"), "para": _campo(m, "To"), "asunto": _campo(m, "Subject"),
            "fecha": _campo(m, "Date"), "adjuntos": adjuntos,
            "texto": re.sub(r"\n\s*\n\s*\n+", "\n\n", texto).strip()[:20000]}

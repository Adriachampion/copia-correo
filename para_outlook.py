"""Deja una copia lista para meterla en Outlook, sin tocar la copia.

Outlook clásica: un .msg por correo (formato MS-OXMSG, escrito con el almacenamiento
compuesto de Windows, así no hace falta tener Outlook). La nueva Outlook importa
.eml, pero solo los que estén sueltos en la carpeta elegida: por eso van sin anidar.
"""
import ctypes as C
import datetime as dt
import email
import json
import re
import shutil
import struct
import time
import uuid
from email import policy
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

import buscar
import copia_correo as cc

TOPE_NUEVA = 14 * 1024 * 1024  # lo máximo que admite su importador
_CREAR = 0x1012  # STGM_CREATE | STGM_READWRITE | STGM_SHARE_EXCLUSIVE
_CLSID_MSG = "00020d0b-0000-0000-c000-000000000046"

LEEME = {
    "msg": """Cómo pasar estos correos a la Outlook clásica (la de siempre)

1. En Outlook, crea una carpeta para el correo antiguo (clic derecho > Nueva carpeta).
2. Aquí, abre una de las carpetas. Haz clic en el primer correo, baja hasta el último y haz clic
   con la tecla Mayúsculas pulsada. Arrastra lo marcado a la carpeta de Outlook.
3. Repite con las demás carpetas.

Cada correo conserva su fecha, su remitente y sus adjuntos.
""",
    "eml": """Cómo pasar estos correos a la nueva Outlook

1. En Outlook: Configuración > Archivos > Importar.
2. Elige UNA de estas carpetas (no la de fuera) y la carpeta de Outlook de destino.
3. Repite con las demás.

La nueva Outlook no importa correos de más de 14 MB.
""",
}


LARGO_MAXIMO = 255  # más allá, ni Outlook ni el Explorador abren el archivo


class RutaLarga(OSError):
    pass


def _metodo(obj, n, *tipos):
    tabla = C.cast(C.cast(obj, C.POINTER(C.c_void_p))[0], C.POINTER(C.c_void_p))
    return C.WINFUNCTYPE(C.HRESULT, C.c_void_p, *tipos)(tabla[n])


def _soltar(obj):
    _metodo(obj, 2)(obj)


class _Almacen:
    def __init__(self, puntero):
        self.p = puntero

    def carpeta(self, nombre):
        hijo = C.c_void_p()
        _metodo(self.p, 5, C.c_wchar_p, C.c_ulong, C.c_ulong, C.c_ulong, C.c_void_p)(
            self.p, nombre, _CREAR, 0, 0, C.byref(hijo))
        return _Almacen(hijo)

    def flujo(self, nombre, datos):
        hijo, escrito = C.c_void_p(), C.c_ulong()
        _metodo(self.p, 3, C.c_wchar_p, C.c_ulong, C.c_ulong, C.c_ulong, C.c_void_p)(
            self.p, nombre, _CREAR, 0, 0, C.byref(hijo))
        try:
            if datos:
                _metodo(hijo, 4, C.c_char_p, C.c_ulong, C.c_void_p)(hijo, datos, len(datos), C.byref(escrito))
        finally:
            _soltar(hijo)
        if escrito.value != len(datos):
            raise OSError("No se ha podido escribir el archivo entero.")

    def propiedades(self, cabecera, pares):
        """Las de tamaño fijo van en la tabla; las demás, en un flujo cada una."""
        tabla = [cabecera]
        for etiqueta, valor in pares:
            tipo = etiqueta & 0xFFFF
            if tipo in (0x001F, 0x0102):
                datos = valor.encode("utf-16-le", "replace") if tipo == 0x001F else valor
                self.flujo(f"__substg1.0_{etiqueta:08X}", datos)
                valor = len(datos) + (2 if tipo == 0x001F else 0)
            tabla.append(struct.pack("<IIQ", etiqueta, 6, valor))
        self.flujo("__properties_version1.0", b"".join(tabla))

    def cerrar(self):
        _soltar(self.p)


def _filetime(momento):
    return int((momento + 11644473600) * 10_000_000)


def _cabecera(m, nombre):
    try:
        return str(m[nombre] or "")
    except Exception:  # cabeceras estropeadas: mejor vacía que perder el correo
        return ""


def _gente(m, nombre):
    try:
        return [(n, c) for n, c in getaddresses([str(v) for v in m.get_all(nombre, [])]) if n or c]
    except Exception:
        return []


def _texto(parte):
    try:
        return parte.get_content()
    except Exception:  # juego de caracteres desconocido
        return (parte.get_payload(decode=True) or b"").decode("latin-1")


def _hojas(parte):
    """Las partes finales. Un correo adjunto es una sola: no se entra en él."""
    if parte.get_content_maintype() == "multipart":
        for hija in parte.get_payload():
            yield from _hojas(hija)
    else:
        yield parte


def _adjunto(parte):
    """(nombre, tipo, bytes, cid) de una parte que no es el texto del correo."""
    tipo = parte.get_content_type()
    cid = str(parte.get("Content-ID", "")).strip(" <>")
    try:
        nombre = parte.get_filename()
    except Exception:
        nombre = None
    if tipo == "message/rfc822":
        dentro = parte.get_payload()[0]
        datos = dentro.as_bytes(policy=policy.compat32)
        nombre = nombre or f"{_cabecera(dentro, 'Subject') or 'correo'}.eml"
    else:
        datos = parte.get_payload(decode=True) or b""
    if not nombre:
        extension = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif",
                     "text/calendar": ".ics", "text/plain": ".txt", "text/html": ".html"}.get(tipo, ".dat")
        nombre = ("imagen" if tipo.startswith("image/") else "adjunto") + extension
    return nombre.replace("\r", " ").replace("\n", " ")[:200], tipo, datos, cid


def _partes(crudo):
    """(mensaje, texto, html, adjuntos). Si no se entiende, el original va adjunto."""
    try:
        m = email.message_from_bytes(crudo, policy=policy.default)
        texto, html = m.get_body(("plain",)), m.get_body(("html",))
        adjuntos = [_adjunto(p) for p in _hojas(m) if p is not texto and p is not html]
        return (m, _texto(texto) if texto else "",
                _texto(html).encode("utf-8", "replace") if html else b"", adjuntos)
    except Exception:
        m = cc.cabecera_segura(crudo)
        return m, "Este correo no se ha podido convertir: va adjunto tal como estaba.", b"", [
            ("original.eml", "message/rfc822", crudo, "")]


def _momento(m, llegada):
    """La fecha del correo; si no se entiende, la de llegada al servidor."""
    try:
        return parsedate_to_datetime(_cabecera(m, "Date")).timestamp()
    except Exception:
        return llegada


def escribir_msg(crudo, ruta, marcas, momento):
    m, texto, html, adjuntos = _partes(crudo)
    marcas = str(marcas).lower().split()
    momento = _momento(m, momento)
    fecha = _filetime(max(momento, 0))
    asunto = _cabecera(m, "Subject")
    nombre, de = (_gente(m, "From") or [("", "")])[0]
    destinos = [(tipo, n or c, c) for campo, tipo in (("To", 1), ("Cc", 2), ("Bcc", 3))
                for n, c in _gente(m, campo)]
    try:
        cabeceras = "".join(f"{k}: {v}\r\n" for k, v in m.items())
    except Exception:
        cabeceras = ""
    pares = [(0x001A001F, "IPM.Note"), (0x340D0003, 0x00040000), (0x3FDE0003, 65001),
             (0x0E070003, (1 if "\\seen" in marcas else 0) | (0x10 if adjuntos else 0)),
             (0x0E1B000B, 1 if adjuntos else 0), (0x0037001F, asunto), (0x0E1D001F, asunto),
             (0x00390040, fecha), (0x0E060040, fecha), (0x30070040, fecha), (0x30080040, fecha),
             (0x0C1A001F, nombre or de), (0x0C1E001F, "SMTP"), (0x0C1F001F, de),
             (0x0042001F, nombre or de), (0x0064001F, "SMTP"), (0x0065001F, de),
             (0x007D001F, cabeceras), (0x1035001F, _cabecera(m, "Message-ID")),
             (0x1000001F, texto),
             (0x0E04001F, "; ".join(n for t, n, _ in destinos if t == 1)),
             (0x0E03001F, "; ".join(n for t, n, _ in destinos if t == 2))]
    if html:
        pares.append((0x10130102, html))
    if "\\flagged" in marcas:
        pares.append((0x10900003, 2))

    ole = C.OleDLL("ole32")
    puntero = C.c_void_p()
    ole.StgCreateDocfile(str(ruta), _CREAR, 0, C.byref(puntero))
    raiz = _Almacen(puntero)
    try:
        ole.WriteClassStg(puntero, (C.c_byte * 16).from_buffer_copy(uuid.UUID(_CLSID_MSG).bytes_le))
        nombres = raiz.carpeta("__nameid_version1.0")
        for flujo in ("00020102", "00030102", "00040102"):
            nombres.flujo(f"__substg1.0_{flujo}", b"")
        nombres.cerrar()
        for i, (tipo, quien, correo) in enumerate(destinos[:2048]):
            r = raiz.carpeta(f"__recip_version1.0_#{i:08X}")
            r.propiedades(bytes(8), [(0x30000003, i), (0x0C150003, tipo), (0x0FFE0003, 6), (0x3001001F, quien),
                                     (0x3002001F, "SMTP"), (0x3003001F, correo), (0x39FE001F, correo)])
            r.cerrar()
        for i, (archivo, tipo, datos, cid) in enumerate(adjuntos[:2048]):
            a = raiz.carpeta(f"__attach_version1.0_#{i:08X}")
            extras_ = [(0x3712001F, cid), (0x37140003, 4)] if cid else []
            if cid and f"cid:{cid}".encode() in html:
                extras_.append((0x7FFE000B, 1))  # se ve en el texto: no se lista aparte
            a.propiedades(bytes(8), [(0x0E210003, i), (0x37050003, 1), (0x370B0003, 0xFFFFFFFF),
                                     (0x3707001F, archivo), (0x3704001F, archivo), (0x370E001F, tipo),
                                     (0x37010102, datos), *extras_])
            a.cerrar()
        n_dest, n_adj = min(len(destinos), 2048), min(len(adjuntos), 2048)
        raiz.propiedades(struct.pack("<8xIIII8x", n_dest, n_adj, n_dest, n_adj), pares)
    finally:
        raiz.cerrar()


def _seguro(nombre, largo):
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", nombre)
    return re.sub(r"\s+", " ", nombre).strip(" .")[:largo].strip(" .")


def _libre(carpeta, nombre, extension=""):
    """Nunca se pisa nada que ya estuviera."""
    ruta, n = carpeta / f"{nombre}{extension}", 1
    while ruta.exists():
        n += 1
        ruta = carpeta / f"{nombre} ({n}){extension}"
    return ruta


def preparar(origen, destino, tipo, carpeta="", correo="", progreso=lambda hechos, total: None):
    """Sale lo mismo que se ve al buscar, en una carpeta nueva dentro de «destino»."""
    tareas = []
    for meta, _, mirar, _ in buscar._leer_carpetas(origen):
        if carpeta and meta.parent.name != carpeta:
            continue
        try:
            marcas = dict(json.loads((meta.parent / "marcas.json").read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            marcas = {}
        correos = [(k, str(marcas.get(k, f.get("flags", ""))), f["_cuando"]) for k, f, _ in mirar]
        if correos:
            nombre = buscar.nombre_de_carpeta(meta).replace("/", " - ")
            tareas.append((meta.parent, _seguro(nombre, 60) or "carpeta", sorted(correos, key=lambda c: c[2])))
    destino = Path(str(destino).removeprefix("\\\\?\\"))  # el almacenamiento compuesto no admite el prefijo
    final = _libre(destino, _seguro(f"Para Outlook {correo}", 60))
    montando = _libre(destino, final.name, ".a-medias")
    # lo que queda para el asunto, contando «AAAA-MM-DD », « (99999)» y la extensión
    hueco = LARGO_MAXIMO - len(str(montando.absolute())) - max((len(t[1]) for t in tareas), default=0) - 26
    if hueco < 8:
        raise RutaLarga("La ruta de esa carpeta es demasiado larga.")
    montando.mkdir()
    try:
        fallos, grandes = _escribir(montando, tareas, tipo, min(hueco, 60), progreso)
        (montando / "Cómo pasarlo a Outlook.txt").write_text(LEEME[tipo], encoding="utf-8-sig", newline="\r\n")
        final = _renombrar(montando, final)
    except BaseException:  # no se deja a medias: es una carpeta recién creada por nosotros
        shutil.rmtree(montando, ignore_errors=True)
        raise
    total = sum(len(t[2]) for t in tareas)
    return {"destino": str(final), "correos": total - fallos, "carpetas": len(tareas),
            "fallos": fallos, "grandes": grandes}


def _renombrar(montando, final):
    """El antivirus retiene a veces lo recién escrito. Si no suelta, se entrega con
    el nombre provisional: está completa y rehacerla costaría mucho."""
    for _ in range(20):
        try:
            montando.rename(final)
            return final
        except PermissionError:
            time.sleep(0.5)
    return montando


def _dia(momento):
    try:
        return time.strftime("%Y-%m-%d", time.localtime(momento)) if momento > 0 else "sin fecha"
    except (OverflowError, OSError, ValueError):
        return "sin fecha"


def _escribir(montando, tareas, tipo, largo, progreso):
    total = sum(len(t[2]) for t in tareas)
    hechos, fallos, grandes = 0, 0, 0
    for directorio, nombre, correos in tareas:
        salida = _libre(montando, nombre)
        salida.mkdir()
        for clave, flags, momento in correos:
            try:
                crudo = (directorio / f"{clave}.eml").read_bytes()
            except OSError:
                fallos += 1
            else:
                cabeza = cc.cabecera_segura(crudo)
                asunto = _seguro(_cabecera(cabeza, "Subject"), largo) or "sin asunto"
                ruta = _libre(salida, f"{_dia(_momento(cabeza, momento))} {asunto}", f".{tipo}")
                # lo que falle al escribir (disco lleno) detiene todo: no se entrega a medias
                if tipo != "msg":
                    ruta.write_bytes(crudo)
                    grandes += len(crudo) > TOPE_NUEVA
                else:
                    try:
                        escribir_msg(crudo, ruta, flags, momento)
                    except OSError:
                        raise
                    except Exception:  # un correo que no se deja convertir no para los demás
                        ruta.unlink(missing_ok=True)
                        fallos += 1
            hechos += 1
            progreso(hechos, total)
    return fallos, grandes

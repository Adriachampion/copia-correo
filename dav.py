"""Contactos (CardDAV) y calendarios (CalDAV): descargar a la copia y volver a subirlos.

Reglas de seguridad: solo HTTPS; la contraseña solo viaja al servidor del propio correo, al de
su proveedor o a la dirección que haya escrito el usuario; al restaurar no se sobrescribe ni se
borra nada."""
import base64
import hashlib
import json
import os
import re
import ssl
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, unquote, urljoin, urlsplit
from xml.sax.saxutils import escape

from registro import log

CARPETA = "_agenda"
TIPOS = {"contactos": ("carddav", "urn:ietf:params:xml:ns:carddav", "addressbook", ".vcf", "text/vcard"),
         "calendarios": ("caldav", "urn:ietf:params:xml:ns:caldav", "calendar", ".ics", "text/calendar")}
MAXIMO_RESPUESTA = 30 * 1024 * 1024
ESPERA = 30


class ErrorDav(Exception):
    def __init__(self, texto, codigo=0):
        super().__init__(texto)
        self.codigo = codigo


class _SinSaltos(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_abridor = urllib.request.build_opener(
    urllib.request.HTTPSHandler(context=ssl.create_default_context()), _SinSaltos)


def pedir(metodo, url, cabeceras, cuerpo=None):
    """Una petición. Devuelve (código, cabeceras, cuerpo); no sigue redirecciones."""
    peticion = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method=metodo)
    try:
        with _abridor.open(peticion, timeout=ESPERA) as r:
            datos = r.read(MAXIMO_RESPUESTA + 1)
            codigo, cabs = r.status, r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.headers, b""
    if len(datos) > MAXIMO_RESPUESTA:
        raise ErrorDav("respuesta demasiado grande")
    return codigo, cabs, datos


class Cliente:
    def __init__(self, usuario, clave, permitidos, pedir=pedir):
        self.permitidos = {p.lower() for p in permitidos}
        self._pedir = pedir
        self._auth = "Basic " + base64.b64encode(f"{usuario}:{clave}".encode()).decode()

    def __call__(self, metodo, url, cuerpo=None, cabeceras=None):
        for _ in range(5):
            partes = urlsplit(url)
            if partes.scheme != "https" or (partes.hostname or "").lower() not in self.permitidos:
                raise ErrorDav("dirección no permitida")
            codigo, cabs, datos = self._pedir(
                metodo, url, {"Authorization": self._auth, "User-Agent": "CopiaCorreo",
                              **(cabeceras or {})}, cuerpo)
            if codigo in (301, 302, 307, 308) and cabs.get("Location"):
                url = urljoin(url, cabs["Location"])
                continue
            return codigo, url, datos
        raise ErrorDav("demasiadas redirecciones")

    def propfind(self, url, propiedades, profundidad=0):
        cuerpo = ('<?xml version="1.0" encoding="utf-8"?><d:propfind xmlns:d="DAV:" '
                  'xmlns:card="urn:ietf:params:xml:ns:carddav" '
                  'xmlns:cal="urn:ietf:params:xml:ns:caldav"><d:prop>'
                  + "".join(f"<{p}/>" for p in propiedades) + "</d:prop></d:propfind>").encode()
        codigo, final, datos = self("PROPFIND", url, cuerpo,
                                    {"Depth": str(profundidad),
                                     "Content-Type": "application/xml; charset=utf-8"})
        if codigo != 207:
            raise ErrorDav(f"el servidor ha respondido {codigo}", codigo)
        # con bytes nulos (UTF-16/32) el filtro de abajo no vería nada: no se admite
        if b"\x00" in datos or b"<!DOCTYPE" in datos or b"<!ENTITY" in datos:
            raise ErrorDav("respuesta no admitida")
        try:
            raiz = ET.fromstring(datos)
        except ET.ParseError:
            raise ErrorDav("respuesta ilegible") from None
        salida = []
        for r in raiz.findall("{DAV:}response"):
            href = r.findtext("{DAV:}href", "").strip()
            if href:
                salida.append((urljoin(final, href), r))
        return final, salida


def permitidos_para(correo, servidor, escrita=""):
    """A qué servidores puede ir la contraseña de este buzón."""
    hosts = {servidor.lower()}
    if servidor.lower().endswith(".dinaserver.com"):
        hosts |= {"dinahosting.email", "webmail.gestiondecorreo.com"}
    if escrita:
        hosts.add((urlsplit(escrita).hostname or "").lower())
    return hosts - {""}


def puntos_de_partida(tipo, correo, servidor, escrita=""):
    if escrita:
        return [escrita]
    dav = TIPOS[tipo][0]
    persona = quote(correo, safe="@")
    lista = []
    if servidor.lower().endswith(".dinaserver.com"):
        ruta = "addressbooks" if dav == "carddav" else "calendars"
        lista += [f"https://{h}/remote/{dav}/{ruta}/{persona}/"
                  for h in ("dinahosting.email", "webmail.gestiondecorreo.com")]
    return lista + [f"https://{servidor}/.well-known/{dav}"]


def _colecciones_en(cliente, tipo, url):
    _, espacio, clase, _, _ = TIPOS[tipo]
    _, filas = cliente.propfind(url, ["d:resourcetype", "d:displayname"], 1)
    salida = []
    for href, r in filas:
        if r.find(f".//{{DAV:}}resourcetype/{{{espacio}}}{clase}") is not None:
            nombre = (r.findtext(".//{DAV:}displayname") or "").strip()
            salida.append((href, nombre or unquote(href.rstrip("/").rsplit("/", 1)[-1])))
    return salida


def _enlace(cliente, url, propiedad, etiqueta):
    final, filas = cliente.propfind(url, [propiedad])
    for _, r in filas:
        nodo = r.find(f".//{etiqueta}/{{DAV:}}href")
        if nodo is not None and nodo.text:
            return urljoin(final, nodo.text.strip())
    return None


def buscar_colecciones(cliente, tipo, partidas):
    """Devuelve [(url, nombre)], o None si el servidor no ofrece este servicio.
    ErrorDav con código 401 si lo ofrece pero rechaza la contraseña."""
    _, espacio, clase, _, _ = TIPOS[tipo]
    casa = "card:addressbook-home-set" if tipo == "contactos" else "cal:calendar-home-set"
    etiqueta = f"{{{espacio}}}{'addressbook' if tipo == 'contactos' else 'calendar'}-home-set"
    rechazo = None
    for url in partidas:
        try:
            directas = _colecciones_en(cliente, tipo, url)
            if directas:
                return directas
            principal = _enlace(cliente, url, "d:current-user-principal",
                                "{DAV:}current-user-principal")
            if principal:
                hogar = _enlace(cliente, principal, casa, etiqueta)
                if hogar:
                    return _colecciones_en(cliente, tipo, hogar)
        except ErrorDav as e:
            if e.codigo in (401, 403):
                rechazo = e
        except (OSError, ValueError):
            continue
    if rechazo:
        raise rechazo
    return None


def _elementos(cliente, url, extension):
    _, filas = cliente.propfind(url, ["d:resourcetype", "d:getcontenttype"], 1)
    return [href for href, r in filas
            if href.rstrip("/") != url.rstrip("/")
            and r.find(".//{DAV:}resourcetype/{DAV:}collection") is None]


def _escribir(ruta, datos):
    temporal = ruta.with_name(ruta.name + ".tmp")
    with temporal.open("wb") as f:
        f.write(datos)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporal, ruta)


def leer_indice(carpeta):
    try:
        indice = json.loads((carpeta / CARPETA / "agenda.json").read_text(encoding="utf-8"))
        return indice if isinstance(indice, dict) else {}
    except (OSError, ValueError):
        return {}


def _juntar(tipo, contenidos):
    """Un solo archivo que se puede importar a mano en cualquier otro programa."""
    if tipo == "contactos":
        return b"".join(c.rstrip(b"\r\n") + b"\r\n" for c in contenidos)
    zonas, resto = {}, []
    patron = re.compile(rb"^BEGIN:(VEVENT|VTODO|VJOURNAL|VTIMEZONE)\r?$.*?^END:\1\r?$",
                        re.M | re.S)
    for contenido in contenidos:
        for trozo in patron.finditer(contenido):
            bloque = trozo.group(0).rstrip(b"\r")
            if trozo.group(1) == b"VTIMEZONE":
                zona = re.search(rb"^TZID[^:\r\n]*:(.*)$", bloque, re.M)
                zonas[zona.group(1).strip() if zona else bloque] = bloque
            else:
                resto.append(bloque)
    return (b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Thebits//Thebits Mail Backup//ES\r\n"
            + b"".join(b + b"\r\n" for b in [*zonas.values(), *resto]) + b"END:VCALENDAR\r\n")


def _desaparecidos(destino, anterior, actuales):
    """Lo que estaba en la copia y ya no está en el servidor: se conserva, en su última versión."""
    def uid(fichero):
        try:
            return _uid((destino / fichero).read_bytes()) or fichero
        except OSError:
            return None

    vistos = {uid(f) for f in actuales}
    guardados = []
    for fichero in (anterior or {}).get("elementos", []):
        clave = uid(os.path.basename(fichero))
        if clave is not None and clave not in vistos:
            vistos.add(clave)
            guardados.append(os.path.basename(fichero))
    return guardados


def copiar(cliente, carpeta, correo, servidor, escritas=None, parar=None):
    """Descarga contactos y calendarios. Devuelve {tipo: número o None si no lo hay, problemas}."""
    escritas = escritas or {}
    anterior = leer_indice(carpeta)
    indice, resultado, problemas = dict(anterior), {}, []
    for tipo, (_, _, _, extension, _) in TIPOS.items():
        resultado[tipo] = None
        try:
            colecciones = buscar_colecciones(
                cliente, tipo, puntos_de_partida(tipo, correo, servidor, escritas.get(tipo, "")))
            if colecciones is None:
                if anterior.get(tipo) or escritas.get(tipo):
                    problemas.append(f"No se han podido leer los {tipo}.")
                continue
            nuevas, total, malos = [], 0, 0
            antes = {c.get("dir"): c for c in anterior.get(tipo, [])}
            for url, nombre in colecciones:
                if parar and parar():
                    raise ErrorDav("parado")
                directorio = hashlib.sha1(url.encode()).hexdigest()[:12]
                destino = carpeta / CARPETA / tipo / directorio
                destino.mkdir(parents=True, exist_ok=True)

                def bajar(href):
                    try:
                        codigo, _, datos = cliente("GET", href)
                    except (OSError, ErrorDav):
                        return ""
                    if codigo == 404:
                        return None
                    if codigo in (401, 403):
                        raise ErrorDav(f"el servidor ha respondido {codigo}", codigo)
                    if codigo != 200 or b"BEGIN:V" not in datos[:200]:
                        return ""
                    huella = hashlib.sha256(datos).hexdigest()
                    fichero = huella[:32] + extension
                    if not (destino / fichero).exists():
                        _escribir(destino / fichero, datos)
                    return fichero

                with ThreadPoolExecutor(4) as grupo:
                    bajados = list(grupo.map(bajar, _elementos(cliente, url, extension)))
                ficheros = [f for f in bajados if f]
                malos += bajados.count("")
                total += len(ficheros)
                ficheros += _desaparecidos(destino, antes.get(directorio), ficheros)
                _escribir(destino.parent / f"{directorio}{extension}",
                          _juntar(tipo, [(destino / f).read_bytes() for f in ficheros]))
                nuevas.append({"nombre": nombre, "dir": directorio, "elementos": ficheros})
            # una libreta que ya no está en el servidor se conserva
            hay = {c["dir"] for c in nuevas}
            nuevas += [c for d, c in antes.items() if d not in hay]
            indice[tipo], resultado[tipo] = nuevas, total
            if malos:
                problemas.append(f"{malos} {tipo} no se han podido leer.")
        except ErrorDav as e:
            log.warning("%s: %s", tipo, e)
            problemas.append(f"No se han podido copiar los {tipo}"
                             + (": el servidor no acepta la contraseña." if e.codigo in (401, 403)
                                else "."))
        except OSError:
            log.exception("agenda")
            problemas.append(f"No se han podido copiar los {tipo}.")
    if indice:
        (carpeta / CARPETA).mkdir(parents=True, exist_ok=True)
        _escribir(carpeta / CARPETA / "agenda.json",
                  json.dumps(indice, ensure_ascii=False).encode("utf-8"))
    resultado["problemas"] = problemas
    return resultado


def sin_avisos_a_invitados(datos):
    """Al volver a subir una cita, que el servidor no mande invitaciones a nadie."""
    return re.sub(rb"^(ORGANIZER|ATTENDEE)(?![^\r\n]*SCHEDULE-AGENT)(?=[;:])",
                  rb"\1;SCHEDULE-AGENT=CLIENT", datos, flags=re.M | re.I)


def _uid(datos):
    encontrado = re.search(rb"^UID[^:\r\n]*:(.*?)\r?$", re.sub(rb"\r?\n[ \t]", b"", datos), re.M)
    return encontrado.group(1).strip() if encontrado else None


def _uids_de(cliente, url, extension):
    """Lo que ya hay en el destino, aunque se llame de otra manera."""
    def uno(href):
        codigo, _, datos = cliente("GET", href)
        return _uid(datos) if codigo == 200 else None

    with ThreadPoolExecutor(4) as grupo:
        return set(grupo.map(uno, _elementos(cliente, url, extension))) - {None}


def restaurar(cliente, carpeta, correo, servidor, escritas=None, parar=None):
    """Sube lo que falte. Lo que ya está se deja como está."""
    escritas = escritas or {}
    indice = leer_indice(carpeta)
    resultado, problemas = {}, []
    for tipo, (_, _, _, extension, mime) in TIPOS.items():
        origen = [c for c in indice.get(tipo, []) if c.get("elementos")]
        if not origen:
            continue
        subidos = fallos = 0
        try:
            destinos = buscar_colecciones(
                cliente, tipo, puntos_de_partida(tipo, correo, servidor, escritas.get(tipo, "")))
            if not destinos:
                problemas.append(f"El buzón de destino no admite {tipo}: quedan en la copia.")
                continue
            for coleccion in origen:
                url = next((u for u, n in destinos if n == coleccion["nombre"]), None)
                if not url:
                    url = destinos[0][0]
                    problemas.append(f"«{coleccion['nombre']}» no existe en el destino: se ha "
                                     f"subido a «{destinos[0][1]}».")
                ya = _uids_de(cliente, url, extension)
                for fichero in coleccion["elementos"]:
                    if parar and parar():
                        return {**resultado, "problemas": problemas}
                    nombre = os.path.basename(fichero)
                    try:
                        datos = (carpeta / CARPETA / tipo / os.path.basename(coleccion["dir"])
                                 / nombre).read_bytes()
                        if _uid(datos) in ya:
                            continue
                        if tipo == "calendarios":
                            datos = sin_avisos_a_invitados(datos)
                        codigo, _, _ = cliente("PUT", url.rstrip("/") + "/" + nombre, datos,
                                               {"Content-Type": mime + "; charset=utf-8",
                                                "If-None-Match": "*"})
                    except (OSError, ErrorDav):
                        codigo = 0
                    if codigo in (200, 201, 204):
                        subidos += 1
                    elif codigo != 412:  # 412: ya estaba
                        fallos += 1
        except ErrorDav as e:
            log.warning("restaurar %s: %s", tipo, e)
            problemas.append(f"No se han podido restaurar los {tipo}.")
            continue
        resultado[tipo] = subidos
        if fallos:
            problemas.append(f"{fallos} {tipo} no se han podido subir.")
    return {**resultado, "problemas": problemas}

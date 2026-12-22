#!/usr/bin/env python3
"""Copia de buzones por IMAP a archivos .eml, verificación y restauración.

Solo biblioteca estándar. Las contraseñas se piden al arrancar, ocultas. Solo se
guardan con la orden "claves", en el Administrador de credenciales de Windows.

    python copia_correo.py generar   --cuentas cuentas.txt --archivo claves.txt
    python copia_correo.py claves    --servidor S --cuentas cuentas.txt [--desde claves.txt]
    python copia_correo.py olvidar   --servidor S --cuentas cuentas.txt
    python copia_correo.py contar    --servidor S --cuentas cuentas.txt
    python copia_correo.py copiar    --servidor S --cuentas cuentas.txt --destino D
    python copia_correo.py verificar --destino D
    python copia_correo.py restaurar --servidor S --origen D\\buzon@dominio --cuenta otro@dominio

La copia usa EXAMINE y BODY.PEEK: no modifica nada en el servidor.
Lo que se borre en el servidor después se conserva en la copia.
"""
import argparse
import base64
import errno
import email.parser
import getpass
import hashlib
import imaplib
import json
import os
import threading
import re
import secrets
import ssl
import string
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import almacen

imaplib._MAXLINE = 50_000_000  # un SEARCH de un buzón grande es una línea muy larga

CORTES = (imaplib.IMAP4.abort, OSError, EOFError)
FALLOS_SEGUIDOS = 5  # correos que fallan uno tras otro antes de dejar la carpeta
LIMITE = re.compile(r"\[LIMIT\]|\[UNAVAILABLE\]|too many", re.I)
SIN_SESION = "sin sesión"
CLAVE = re.compile(r"\d+-\d+")
MARCA = re.compile(r"\\?[^\s\\(){%*\"\]\x00-\x1f\x7f]+")
FECHA_IMAP = re.compile(r" ?\d{1,2}-[A-Za-z]{3}-\d{4} \d\d:\d\d:\d\d [+-]\d{4}")
CONEXIONES = 4  # descargas y subidas a la vez
LOTE_MENSAJES, LOTE_BYTES = 200, 8_000_000
USOS = ("\\sent", "\\drafts", "\\trash", "\\junk", "\\archive", "\\all")


class ErrorDisco(Exception):
    """No se puede escribir en el destino: no tiene sentido seguir."""


class BuzonLleno(Exception):
    """El destino no admite más correo."""


class Cancelado(Exception):
    """El usuario ha parado la copia o la restauración."""


def conectar(servidor, puerto):
    return imaplib.IMAP4_SSL(servidor, puerto, timeout=120,
                             ssl_context=ssl.create_default_context())


def comillas(nombre):
    if any(c in nombre for c in "\r\n\0"):  # colaría otra orden al servidor
        raise RuntimeError("nombre de carpeta no válido")
    return '"' + nombre.replace("\\", "\\\\").replace('"', '\\"') + '"'


def utf7_imap(nombre):
    """Nombre de carpeta en UTF-7 modificado (RFC 3501) a texto."""
    def trozo(m):
        if not m.group(1):
            return "&"
        b64 = m.group(1).replace(",", "/")
        try:
            return base64.b64decode(b64 + "=" * (-len(b64) % 4), validate=True).decode("utf-16-be")
        except ValueError:
            return m.group(0)
    return re.sub(r"&([^-]*)-", trozo, nombre)


def nombre_en_disco(nombre_imap):
    legible = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", utf7_imap(nombre_imap))[:60].strip(" .")
    # La huella evita choques: Windows no distingue mayúsculas y el servidor sí.
    huella = hashlib.sha1(nombre_imap.encode()).hexdigest()[:6]
    return f"{legible or 'carpeta'}_{huella}"


def entrar(m, usuario, clave):
    if not (usuario + clave).isascii():
        m.authenticate("PLAIN", lambda _: f"\0{usuario}\0{clave}".encode("utf-8"))
        return
    if any(x in usuario for x in ' ()"\\{'):
        usuario = comillas(usuario)
    m.login(usuario, clave)


class Buzon:
    """Una sesión IMAP que se reconecta sola si el servidor corta."""

    def __init__(self, servidor, puerto, cuenta, clave, conexion=conectar):
        self.datos = (servidor, puerto, cuenta, clave)
        self.conexion = conexion
        self.carpeta = None
        self.validez = 0
        self.usos = {}
        self.virtuales = set()
        self.roto = False
        self.parar = None
        self.m = None
        self.abrir()

    def abrir(self):
        servidor, puerto, cuenta, clave = self.datos
        self.m = self.conexion(servidor, puerto)
        try:
            entrar(self.m, cuenta, clave)
        except BaseException:
            self.cerrar()  # si no, sigue ocupando una conexión en el servidor
            raise

    def clon(self):
        """Otra sesión del mismo buzón, para trabajar a la vez."""
        otro = Buzon(*self.datos, self.conexion)
        otro.parar = self.parar
        return otro

    def cerrar(self):
        try:
            self.m.logout()
        except Exception:
            pass

    def _reabrir(self):
        self.cerrar()
        try:
            self.abrir()
        except imaplib.IMAP4.error as error:
            if LIMITE.search(str(error)):  # demasiadas conexiones: esperar
                raise imaplib.IMAP4.abort(str(error)) from None
            raise
        if self.carpeta:
            estado, _ = self.m.select(comillas(self.carpeta), readonly=True)
            if estado != "OK" or self._validez() != self.validez:
                raise RuntimeError("la carpeta cambió en el servidor durante la copia")
        self.roto = False

    def _validez(self):
        validez = self.m.response("UIDVALIDITY")[1]
        return int(validez[0]) if validez and validez[0] else 0

    def _reintentar(self, accion):
        for intento in range(4):
            try:
                if self.roto:
                    self._reabrir()
                return accion()
            except CORTES:
                self.roto = True
                if intento == 3:
                    raise
                for _ in range(2 ** intento * 10):
                    if self.parar and self.parar():
                        raise Cancelado()
                    time.sleep(0.1)

    def carpetas(self):
        estado, lineas = self._reintentar(lambda: self.m.list())
        if estado != "OK":
            raise RuntimeError("no se puede listar las carpetas")
        salida = []
        self.usos = {}
        self.virtuales = set()
        self.ilegibles = 0
        for linea in lineas:
            literal = None
            if isinstance(linea, tuple):
                linea, literal = linea
            if not linea:
                continue
            m = re.match(rb'\((?P<f>[^)]*)\) (?:"(?P<d>(?:\\.|[^"])*)"|NIL) ?(?P<n>.*)$', linea)
            if not m:
                self.ilegibles += 1
                continue
            marcas = m["f"].lower().decode(errors="replace").split()
            if "\\noselect" in marcas or "\\nonexistent" in marcas:
                continue
            if literal is not None:
                nombre = literal.decode(errors="replace")
            else:
                nombre = m["n"].decode(errors="replace")
                if nombre.startswith('"'):
                    nombre = re.sub(r"\\(.)", r"\1", nombre[1:-1])
            delim = re.sub(rb"\\(.)", rb"\1", m["d"] or b"").decode()
            salida.append((nombre, delim))
            uso = next((u for u in marcas if u in USOS), None)
            if uso:
                self.usos[nombre] = uso
            if "\\flagged" in marcas or "\\important" in marcas:
                self.virtuales.add(nombre)
        return salida

    def examinar(self, carpeta):
        """Abre en solo lectura. Devuelve (uidvalidity, lista de UID)."""
        self.carpeta = None
        estado, _ = self._reintentar(
            lambda: self.m.select(comillas(carpeta), readonly=True))
        if estado != "OK":
            raise RuntimeError(f"no se puede abrir la carpeta {carpeta}")
        self.carpeta = carpeta
        self.validez = validez = self._validez()
        estado, datos = self._reintentar(lambda: self.m.uid("SEARCH", "ALL"))
        if estado != "OK":
            raise RuntimeError(f"no se puede leer la carpeta {carpeta}")
        return validez, [int(u) for u in b" ".join(d for d in datos if d).split()]

    def fichas(self, uids):
        """uid -> {flags, fecha, tamano}, sin descargar el mensaje."""
        salida = {}
        for i in range(0, len(uids), 500):
            tramo = ",".join(map(str, uids[i:i + 500]))
            estado, datos = self._reintentar(lambda: self.m.uid(
                "FETCH", tramo, "(UID FLAGS INTERNALDATE RFC822.SIZE)"))
            if estado != "OK":
                raise RuntimeError("no se pueden leer las fechas y marcas")
            for linea in datos:
                if isinstance(linea, tuple):
                    linea = linea[0]
                if not linea:
                    continue
                uid = re.search(rb"UID (\d+)", linea)
                if not uid:
                    continue
                flags = re.search(rb"FLAGS \(([^)]*)\)", linea)
                fecha = re.search(rb'INTERNALDATE "([^"]*)"', linea)
                tamano = re.search(rb"RFC822\.SIZE (\d+)", linea)
                # el servidor puede mandar avisos sueltos solo con las marcas
                ficha = salida.setdefault(int(uid[1]), {"flags": "", "fecha": "", "tamano": None})
                if flags:
                    ficha["flags"] = flags[1].decode(errors="replace")
                if fecha:
                    ficha["fecha"] = fecha[1].decode(errors="replace")
                if tamano:
                    ficha["tamano"] = int(tamano[1])
        return salida

    def _sin_restos(self):
        """Respuestas de una petición anterior fallida no deben mezclarse."""
        getattr(self.m, "untagged_responses", {}).pop("FETCH", None)

    def lote(self, uids):
        """uid -> contenido de varios mensajes con una sola petición."""
        tramo = ",".join(map(str, uids))

        def pedir():
            self._sin_restos()
            return self.m.uid("FETCH", tramo, "(BODY.PEEK[])")

        _, datos = self._reintentar(pedir)
        salida = {}
        for n, parte in enumerate(datos):
            if isinstance(parte, tuple):
                uid = uid_de(datos, n)
                if uid is not None:
                    salida[uid] = parte[1]
        return salida

    def mensaje(self, uid):
        return self.lote([uid]).get(uid)

    def es_gmail(self):
        try:
            _, datos = self.m.capability()
        except imaplib.IMAP4.error:
            return False
        return any(d and b"X-GM-EXT-1" in d.upper() for d in datos)

    def ids_gmail(self, uids):
        """uid -> identificador de Gmail: el mismo correo en dos etiquetas lo comparte."""
        salida = {}
        for i in range(0, len(uids), 500):
            tramo = ",".join(map(str, uids[i:i + 500]))
            estado, datos = self._reintentar(
                lambda: self.m.uid("FETCH", tramo, "(UID X-GM-MSGID)"))
            if estado != "OK":
                raise RuntimeError("no se puede comprobar qué mensajes hay")
            for linea in datos:
                if isinstance(linea, tuple):
                    linea = linea[0]
                uid = re.search(rb"UID (\d+)", linea or b"")
                ident = re.search(rb"X-GM-MSGID (\d+)", linea or b"")
                if uid and ident:
                    salida[int(uid[1])] = ident[1]
        return salida


def uid_de(datos, n):
    """El UID puede venir antes o después del contenido, según el servidor."""
    cola = datos[n + 1] if n + 1 < len(datos) else b""
    uid = re.search(rb"UID (\d+)", datos[n][0]) or re.search(
        rb"UID (\d+)", cola if isinstance(cola, bytes) else b"")
    return int(uid[1]) if uid else None


def lotes(uids, fichas):
    """Grupos de UID que no pasan de cierto número ni tamaño."""
    grupo, peso = [], 0
    for uid in uids:
        tamano = fichas.get(uid, {}).get("tamano") or 100_000
        if grupo and (len(grupo) >= LOTE_MENSAJES or peso + tamano > LOTE_BYTES):
            yield grupo
            grupo, peso = [], 0
        grupo.append(uid)
        peso += tamano
    if grupo:
        yield grupo


class Equipo:
    """Varias sesiones del mismo buzón trabajando a la vez."""

    def __init__(self, buzon, tamano=None):
        self.buzon, self.tamano = buzon, tamano or CONEXIONES
        self.local = threading.local()
        self.sesiones = []
        self.lleno = False  # el servidor no admite más sesiones
        self.hilos = ThreadPoolExecutor(self.tamano)

    def sesion(self, carpeta):
        """La del hilo actual, con la carpeta abierta. La primera vez la crea."""
        if not hasattr(self.local, "buzon"):
            if self.lleno:
                raise RuntimeError("el servidor no admite más conexiones")
            try:
                self.local.buzon = self.buzon.clon()
            except (imaplib.IMAP4.error, *CORTES):
                self.lleno = True  # no insistir: podría bloquear la cuenta
                raise
            self.sesiones.append(self.local.buzon)
        if self.local.buzon.carpeta != carpeta:
            self.local.buzon.examinar(carpeta)
        return self.local.buzon

    def cerrar(self):
        self.hilos.shutdown(wait=True, cancel_futures=True)
        for sesion in self.sesiones:
            sesion.cerrar()


def descargar(equipo, carpeta, uids, fichas):
    """Da (uid, contenido) de cada mensaje; contenido None si no se puede."""
    def traer(grupo):
        try:
            sesion = equipo.sesion(carpeta)
            cuerpos = sesion.lote(grupo)
        except Cancelado:
            raise
        except (RuntimeError, imaplib.IMAP4.error, *CORTES):
            return grupo, None  # el servidor no admite más sesiones o el lote falla
        return grupo, cuerpos

    grupos = list(lotes(uids, fichas))
    pendientes = []
    siguiente = seguidos = 0
    while siguiente < len(grupos) or pendientes:
        while siguiente < len(grupos) and len(pendientes) < equipo.tamano:
            pendientes.append(equipo.hilos.submit(traer, grupos[siguiente]))
            siguiente += 1
        grupo, cuerpos = pendientes.pop(0).result()
        for uid in grupo:
            cuerpo = (cuerpos or {}).get(uid)
            if cuerpo is None:  # por la sesión principal, de uno en uno
                try:
                    if equipo.buzon.carpeta != carpeta:
                        equipo.buzon.examinar(carpeta)
                    cuerpo = equipo.buzon.mensaje(uid)
                    seguidos = 0
                except (RuntimeError, imaplib.IMAP4.error, *CORTES):
                    # un correo que el servidor no sirve no debe tapar los siguientes
                    seguidos += 1
                    if seguidos >= FALLOS_SEGUIDOS:
                        raise
            yield uid, cuerpo


def leer_indice(carpeta):
    """clave 'uidvalidity-uid' -> ficha. Una línea a medias se ignora."""
    indice = {}
    ruta = carpeta / "indice.jsonl"
    if ruta.exists():
        # un byte estropeado solo puede perder su línea, no la copia entera
        for linea in ruta.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                ficha = json.loads(linea)
                if not CLAVE.fullmatch(ficha["clave"]):
                    continue  # se usa como nombre de archivo
                if ficha.get("baja"):
                    indice.pop(ficha["clave"], None)
                else:
                    indice[ficha["clave"]] = ficha
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    return indice


def intacto(carpeta, ficha, completa=False, si_no_se_lee=False):
    """Tamaño y huella. Si el archivo no se ha tocado desde que se escribió,
    no se vuelve a leer, salvo en la comprobación completa."""
    ruta = carpeta / f"{ficha['clave']}.eml"
    try:
        estado = ruta.stat()
        if estado.st_size != ficha["bytes"]:
            return False
        if not completa and ficha.get("mtime") == estado.st_mtime_ns:
            return True
        return ("sha256" not in ficha
                or hashlib.sha256(ruta.read_bytes()).hexdigest() == ficha["sha256"])
    except FileNotFoundError:
        return False
    except OSError:  # no poder leerlo ahora no es lo mismo que estar dañado
        return si_no_se_lee


def escribir(ruta, datos):
    """Escribe entero o nada."""
    # nombre corto: con el nombre final delante se pasaría del límite de Windows
    temporal = ruta.with_name(f"{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        temporal.write_bytes(datos)
        for intento in range(5):
            try:
                temporal.replace(ruta)
                break
            except PermissionError:  # otro programa lo está leyendo un momento
                if intento == 4:
                    raise
                time.sleep(0.05 * 2 ** intento)
    except OSError as error:
        try:
            temporal.unlink(missing_ok=True)
        except OSError:
            pass
        raise ErrorDisco(f"no se puede escribir en {ruta.parent}: {error}") from error


def guardar_correo(ruta, cuerpo):
    """Fecha del archivo escrito, o None si algo (un antivirus) no deja tenerlo."""
    try:
        escribir(ruta, cuerpo)
        return ruta.stat().st_mtime_ns
    except (ErrorDisco, OSError) as error:
        if getattr(error.__cause__ or error, "errno", None) == errno.ENOSPC:
            raise
        prueba = ruta.with_name("prueba.tmp")
        escribir(prueba, b"x")  # si ni esto se puede, es el disco: ErrorDisco
        prueba.unlink(missing_ok=True)
        return None


def escribir_json(ruta, datos):
    escribir(ruta, json.dumps(datos, ensure_ascii=False, indent=2).encode("utf-8"))


def copiar_buzon(buzon, destino, aviso=print, progreso=None, parar=None):
    equipo = Equipo(buzon)
    try:
        return _copiar(equipo, buzon, destino, aviso, progreso, parar)
    finally:
        equipo.cerrar()


def _copiar(equipo, buzon, destino, aviso, progreso, parar):
    resumen = {"fecha": datetime.now().isoformat(timespec="seconds"), "carpetas": []}
    try:
        destino.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise ErrorDisco(f"no se puede escribir en {destino}: {error}") from error
    # Si la copia se interrumpe, queda anotada como incompleta.
    try:
        anterior = json.loads((destino / "resumen.json").read_text(encoding="utf-8"))
        previas = anterior["carpetas"]
        # tras un corte o un apagón, no fiarse de la fecha de los archivos
        a_fondo = not anterior["completo"]
    except (OSError, ValueError, KeyError, TypeError):
        previas, a_fondo = [], False
    escribir_json(destino / "resumen.json",
                  {**resumen, "completo": False, "carpetas": previas})
    resumen["perdidos"] = 0
    buzon.parar = parar
    carpetas = buzon.carpetas()
    # Gmail enseña las etiquetas como carpetas y todo se repite en "Todos":
    # se deja "Todos" para el final y solo se baja lo que no esté ya.
    todos = {n for n, uso in buzon.usos.items() if uso == "\\all"}
    gmail = buzon.es_gmail()
    if buzon.ilegibles:
        resumen["carpetas"].append({
            "carpeta": "Carpetas que el servidor no ha descrito bien", "en_servidor": 0,
            "copiados": 0, "nuevos": 0, "bytes": 0, "fallos": 0, "tamano_distinto": 0,
            "error": "lista de carpetas incompleta"})
    if gmail:
        carpetas = sorted((c for c in carpetas if c[0] not in buzon.virtuales),
                          key=lambda c: c[0] in todos)
        if not todos:
            resumen["carpetas"].append({
                "carpeta": "Todos (actívala en Gmail: Ajustes, Etiquetas, Mostrar en IMAP)",
                "en_servidor": 0, "copiados": 0, "nuevos": 0, "bytes": 0, "fallos": 0,
                "tamano_distinto": 0, "error": "carpeta oculta"})

    def comprobar_parada():
        if parar and parar():
            raise Cancelado()

    avance = {"hechos": 0, "total": 0, "carpeta": "", "bytes": 0}

    def avisar_progreso():
        if progreso:
            progreso(dict(avance))

    if progreso:
        for nombre, _ in carpetas:
            comprobar_parada()
            if gmail and nombre in todos:
                continue
            try:
                avance["total"] += len(buzon.examinar(nombre)[1])
            except (RuntimeError, UnicodeError, imaplib.IMAP4.error, *CORTES):
                pass  # se anotará al copiar esa carpeta
    vistos = set()  # identificadores de Gmail ya copiados desde otra carpeta
    for nombre, delim in carpetas:
        comprobar_parada()
        fila = {"carpeta": utf7_imap(nombre), "en_servidor": 0, "copiados": 0,
                "nuevos": 0, "bytes": 0, "fallos": 0, "tamano_distinto": 0,
                "directorio": nombre_en_disco(nombre)}
        resumen["carpetas"].append(fila)
        try:
            validez, uids = buzon.examinar(nombre)
            carpeta = destino / nombre_en_disco(nombre)
            try:
                carpeta.mkdir(exist_ok=True)
            except OSError as error:
                raise ErrorDisco(f"no se puede escribir en {destino}: {error}") from error
            escribir_json(carpeta / "carpeta.json", {
                "nombre_imap": nombre, "delimitador": delim, "uso": buzon.usos.get(nombre)})
            indice = leer_indice(carpeta)
            ids = buzon.ids_gmail(uids) if gmail and uids else {}
            if gmail and nombre in todos:
                uids = [u for u in uids if u not in ids or ids[u] not in vistos]
                avance["total"] += len(uids)
            avance["carpeta"] = fila["carpeta"]
            fila["en_servidor"] = len(uids)
            fichas = buzon.fichas(uids) if uids else {}
            faltan = [u for u in uids
                      if f"{validez}-{u}" not in indice
                      or not intacto(carpeta, indice[f"{validez}-{u}"], a_fondo)]
            avance["hechos"] += len(uids) - len(faltan)
            avisar_progreso()
            try:
                with (carpeta / "indice.jsonl").open("a", encoding="utf-8") as salida:
                    salida.write("\n")  # separa de una línea que quedara a medias
                    for n, (uid, cuerpo) in enumerate(
                            descargar(equipo, nombre, faltan, fichas), 1):
                        comprobar_parada()
                        avance["hechos"] += 1
                        if cuerpo is None:
                            fila["fallos"] += 1
                            continue
                        ficha = fichas.get(uid, {"flags": "", "fecha": "", "tamano": None})
                        # hay servidores que declaran el tamaño a ojo: solo lo claramente cortado
                        if ficha["tamano"] and len(cuerpo) < ficha["tamano"] * 0.9:
                            fila["fallos"] += 1
                            continue
                        clave = f"{validez}-{uid}"
                        mtime = guardar_correo(carpeta / f"{clave}.eml", cuerpo)
                        if mtime is None:
                            fila["fallos"] += 1
                            fila["bloqueados"] = fila.get("bloqueados", 0) + 1
                            continue
                        if ficha["tamano"] not in (None, len(cuerpo)):
                            fila["tamano_distinto"] += 1
                        linea = {"clave": clave, "bytes": len(cuerpo),
                                 "sha256": hashlib.sha256(cuerpo).hexdigest(),
                                 "mtime": mtime,
                                 "flags": ficha["flags"], "fecha": ficha["fecha"]}
                        salida.write(json.dumps(linea) + "\n")
                        salida.flush()
                        indice[clave] = linea
                        fila["nuevos"] += 1
                        avance["bytes"] += len(cuerpo)
                        avisar_progreso()
                        if n % 200 == 0:
                            aviso(f"    {fila['carpeta']}: {n}/{len(faltan)}")
            finally:  # aunque se pare a medias: lo ya bajado cuenta como presente
                anotados = [k for k in (f"{validez}-{u}" for u in uids)
                            if k in indice and intacto(carpeta, indice[k])]
                escribir_json(carpeta / "presentes.json", anotados)
            presentes = [indice[k] for k in (f"{validez}-{u}" for u in uids)
                         if k in indice and intacto(carpeta, indice[k])]
            fila["copiados"] = len(presentes)
            fila["en_servidor"] = len(uids)
            # las marcas cambian después de copiar (leído, respondido)
            escribir_json(carpeta / "marcas.json",
                          {f"{validez}-{u}": d["flags"] for u, d in fichas.items()})
            resumen["perdidos"] += dar_de_baja_perdidos(
                carpeta, indice, {f"{validez}-{u}" for u in uids})
            claves = {f["clave"] for f in presentes}
            vistos.update(i for u, i in ids.items() if f"{validez}-{u}" in claves)
            fila["bytes"] = sum(f["bytes"] for f in presentes)
        except (RuntimeError, UnicodeError, imaplib.IMAP4.error, *CORTES) as error:
            fila["error"] = str(error)
        aviso(f"  {fila['carpeta']}: {fila['copiados']}/{fila['en_servidor']}"
              f" ({fila['bytes'] / 1e6:.1f} MB)"
              + (f"  ERROR: {fila['error']}" if "error" in fila else ""))
    # carpetas borradas o renombradas en el servidor: sus archivos dañados no tienen arreglo
    if carpetas and not buzon.ilegibles:
        actuales = {nombre_en_disco(n) for n, _ in carpetas}
        for meta in destino.glob("*/carpeta.json"):
            if meta.parent.name not in actuales:
                resumen["perdidos"] += dar_de_baja_perdidos(
                    meta.parent, leer_indice(meta.parent), set())
    resumen["completo"] = bool(resumen["carpetas"]) and all(
        "error" not in f and f["copiados"] == f["en_servidor"] for f in resumen["carpetas"])
    escribir_json(destino / "resumen.json", resumen)
    return resumen


def dar_de_baja_perdidos(carpeta, indice, en_servidor):
    """Archivos dañados de correos que ya no existen en el servidor: no tienen
    arreglo. Se apartan y se anota, para no avisar de lo mismo para siempre."""
    perdidos = [k for k, f in indice.items()
                if k not in en_servidor and not intacto(carpeta, f, si_no_se_lee=True)]
    if perdidos:
        with (carpeta / "indice.jsonl").open("a", encoding="utf-8") as salida:
            salida.write("\n")
            for clave in perdidos:
                ruta = carpeta / f"{clave}.eml"
                if ruta.exists():
                    ruta.replace(ruta.with_suffix(".danado"))
                salida.write(json.dumps({"clave": clave, "baja": True}) + "\n")
        lista = carpeta / "presentes.json"  # que no los eche en falta la comprobación
        try:
            quedan = [k for k in json.loads(lista.read_text(encoding="utf-8")) if k not in perdidos]
            escribir_json(lista, quedan)
        except (OSError, ValueError, TypeError):
            pass
    return len(perdidos)


def verificar(destino, completa=False, parar=None):
    """Comprueba en disco todo lo anotado. Devuelve (mensajes, bytes, problemas)."""
    total = octetos = 0
    problemas = []
    for resumen in destino.rglob("resumen.json"):
        try:
            datos = json.loads(resumen.read_text(encoding="utf-8"))
            completo = datos.get("completo")
            filas = datos["carpetas"]
        except (ValueError, KeyError, AttributeError, OSError):
            problemas.append(f"{resumen.parent.name}: el resumen de la copia está dañado")
            continue
        if not completo:
            problemas.append(f"{resumen.parent.name}: la última copia quedó incompleta")
        for fila in filas:
            directorio = fila.get("directorio")
            if directorio and not (resumen.parent / directorio / "carpeta.json").exists():
                problemas.append(f"{resumen.parent.name}: falta la carpeta {fila['carpeta']}")
    for meta in destino.rglob("carpeta.json"):
        carpeta = meta.parent
        indice = leer_indice(carpeta)
        try:
            presentes = json.loads((carpeta / "presentes.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            presentes = []
        except (OSError, ValueError):
            problemas.append(f"{carpeta.name}: la lista de correos está dañada")
            presentes = []
        sin_anotar = sum(1 for k in presentes if k not in indice)
        if sin_anotar:
            problemas.append(f"{carpeta.name}: faltan {sin_anotar} correos en el índice")
        malos = 0
        for ficha in indice.values():
            if parar and parar():
                raise Cancelado()
            total += 1
            if not intacto(carpeta, ficha, completa):
                malos += 1
                continue
            octetos += ficha["bytes"]
        if malos:
            legible = carpeta.name.rsplit("_", 1)[0]
            legible = "Entrada" if legible.upper() == "INBOX" else legible
            problemas.append(f"{legible}: " + ("falta un correo o está dañado" if malos == 1
                             else f"faltan {malos} correos o están dañados"))
    return total, octetos, problemas


def normalizar(cuerpo):
    """Los saltos de línea como quedan en el servidor al subir (imaplib usa CRLF)."""
    return re.sub(rb"\r\n|\r|\n", b"\r\n", cuerpo)


def instante(fecha):
    """La misma hora aunque el servidor la escriba en otra zona."""
    try:  # sin pasar por la hora local: Windows no admite fechas de 1970
        return datetime.strptime(fecha.strip(), "%d-%b-%Y %H:%M:%S %z").timestamp()
    except ValueError:
        return fecha.strip()


def campos_de_huella(cabecera):
    """Solo las tres cabeceras que cuentan, igual que las devuelve el servidor:
    una línea mal formada antes de ellas no debe esconderlas."""
    lineas, sigue = [], False
    for linea in re.split(rb"\r?\n\r?\n", cabecera, maxsplit=1)[0].splitlines():
        if linea[:1] not in (b" ", b"\t"):
            sigue = linea.split(b":")[0].strip().lower() in (b"message-id", b"date", b"subject")
        if sigue:
            lineas.append(linea)
    return email.parser.BytesHeaderParser().parsebytes(b"\r\n".join(lineas) + b"\r\n\r\n")


def huella_mensaje(cabecera, tamano, fecha):
    datos = campos_de_huella(cabecera)
    ident = datos.get("Message-ID")
    if not ident:
        return (tamano, instante(fecha))
    # Hay programas que repiten Message-ID en correos distintos.
    return tuple(" ".join(str(datos.get(c, "")).split())
                 for c in ("Message-ID", "Date", "Subject"))


def huellas_por_uid(buzon, uids):
    """uid -> (huella, tamaño) de los mensajes de la carpeta abierta, sin descargarlos."""
    fichas = buzon.fichas(uids) if uids else {}
    huellas = {}
    for i in range(0, len(uids), 500):
        tramo = ",".join(map(str, uids[i:i + 500]))
        estado, datos = buzon._reintentar(lambda: buzon.m.uid(
            "FETCH", tramo, "(UID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID DATE SUBJECT)])"))
        if estado != "OK":
            raise RuntimeError("no se puede comprobar qué mensajes hay")
        for n, parte in enumerate(datos):
            if not isinstance(parte, tuple):
                continue
            uid = uid_de(datos, n)
            if uid is not None:
                ficha = fichas.get(uid, {})
                huellas[uid] = (huella_mensaje(
                    parte[1], ficha.get("tamano"), ficha.get("fecha", "")), ficha.get("tamano"))
    return huellas


def ya_presentes(buzon, carpeta):
    """Cuántos mensajes de cada (huella, tamaño) hay en una carpeta del destino."""
    _, uids = buzon.examinar(carpeta)
    return Counter(huellas_por_uid(buzon, uids).values())


def los_que_faltan(copia, destino):
    """De [(dato, huella, tamaño)], los que no están ya. Distingue correos que
    comparten cabeceras: si hay dos en la copia y uno en el destino, sube uno."""
    destino = Counter(destino)
    resto = []
    for dato, huella, tamano in copia:
        if destino[huella, tamano] > 0:
            destino[huella, tamano] -= 1
        else:
            resto.append((dato, huella, tamano))
    faltan = []
    for dato, huella, tamano in resto:
        # el servidor puede declarar un tamaño que no es exacto, pero parecido
        parecido = next((c for c, n in destino.items() if n > 0 and c[0] == huella
                         and (c[1] is None or abs(c[1] - tamano) <= max(64, tamano // 50))), None)
        if parecido:
            destino[parecido] -= 1
        else:
            faltan.append((dato, huella, tamano))
    return faltan


def carpeta_destino(datos, existentes, usos, delim):
    """Nombre en el buzón de destino para una carpeta de la copia."""
    nombre, origen = datos["nombre_imap"], datos["delimitador"]
    uso_origen = datos.get("uso")
    if uso_origen:
        # "Todos" de Gmail es el archivo: si el destino no lo tiene, va a Archivo
        buscados = [uso_origen, "\\archive"] if uso_origen == "\\all" else [uso_origen]
        for buscado in buscados:
            for candidata, uso in usos.items():
                if uso == buscado:
                    return candidata
    partes = nombre.split(origen) if origen else [nombre]
    if partes[0] in ("[Gmail]", "[Google Mail]") and len(partes) > 1 \
            and not any(n.startswith(partes[0]) for n in existentes):
        partes = ["Archivo"] if uso_origen == "\\all" else partes[1:]
    partes = [p.replace(delim, "_") for p in partes]
    if len(partes) == 1 and partes[0].upper() == "INBOX":
        return "INBOX"
    otras = [n for n in existentes if n.upper() != "INBOX"]
    prefijo = "INBOX" + delim
    usa_prefijo = any(n.upper().startswith(prefijo) for n in otras)
    if len(partes) > 1 and partes[0].upper() == "INBOX" and otras and not usa_prefijo:
        partes = partes[1:]
    candidata = delim.join(partes)
    if candidata in existentes:
        return candidata
    if usa_prefijo and partes[0].upper() != "INBOX":
        return prefijo + candidata
    return candidata


def ya_subido(buzon, carpeta, cuerpo, huella, fecha):
    """Si este mismo mensaje, no uno parecido, está en la carpeta."""
    _, uids = buzon.examinar(carpeta)
    candidatos = [u for u, h in huellas_por_uid(buzon, uids).items() if h == (huella, len(cuerpo))]
    if not candidatos:
        return False
    fichas = buzon.fichas(candidatos)
    return any((not fecha or instante(fichas.get(u, {}).get("fecha", "")) == instante(fecha.strip('"')))
               and buzon.mensaje(u) == cuerpo for u in candidatos)


def subir(buzon, nombre, flags, fecha, cuerpo, huella):
    """None si el mensaje queda en el destino; si no, el motivo."""
    motivo = "el servidor no lo acepta"
    for intento in range(3):
        try:
            estado, datos = buzon.m.append(comillas(nombre), f"({flags})" if flags else None,
                                           fecha, cuerpo)
        except CORTES:
            time.sleep(2 ** intento)
            buzon.roto = True
            # puede que el servidor lo guardara antes de cortar
            if ya_subido(buzon, nombre, cuerpo, huella, fecha):
                return None
            motivo = "se corta la conexión"
            continue
        except imaplib.IMAP4.error as error:
            estado, datos = "BAD", [str(error).encode()]
        if estado == "OK":
            return None
        texto = b" ".join(d for d in datos if isinstance(d, bytes)).decode(errors="replace")
        if re.search(r"\[OVERQUOTA\]|quota|cuota|\bfull\b|no space|disk space", texto, re.I):
            raise BuzonLleno(texto)
        motivo = texto.strip()[:120] or motivo
        if not flags:
            return motivo
        flags = ""  # hay servidores que no admiten marcas propias de otro
    return motivo


def fichas_a_restaurar(carpeta, solo_ultima):
    indice = leer_indice(carpeta)
    ruta = carpeta / "presentes.json"
    if solo_ultima and ruta.exists():
        try:
            return [indice[k] for k in json.loads(ruta.read_text(encoding="utf-8")) if k in indice]
        except (OSError, ValueError, TypeError):
            pass  # lista dañada: mejor devolver de más que no devolver nada
    return list(indice.values())


def carpetas_de_la_ultima(origen, metas):
    """Las carpetas que seguían en el servidor en la última copia completa."""
    try:
        filas = json.loads((origen / "resumen.json").read_text(encoding="utf-8"))["carpetas"]
    except (OSError, ValueError, KeyError):
        filas = []
    nombres = {f["directorio"] for f in filas if "directorio" in f}
    return nombres or {m.parent.name for m in metas}


def restaurar_buzon(buzon, origen, aviso=print, solo_ultima=False,
                    progreso=None, parar=None, solo=None):
    """solo: {directorio: claves, o None para la carpeta entera}."""
    equipo = Equipo(buzon)
    try:
        return _restaurar(equipo, buzon, origen, aviso, solo_ultima, progreso, parar, solo)
    finally:
        equipo.cerrar()


def _restaurar(equipo, buzon, origen, aviso, solo_ultima, progreso, parar, solo=None):
    """Sube al buzón lo que falte. No borra ni duplica."""
    metas = sorted(origen.glob("*/carpeta.json"))
    if not metas:
        raise ValueError(f"{origen} no contiene una copia")
    buzon.parar = parar
    if solo is not None:
        metas = [m for m in metas if m.parent.name in solo]
        solo_ultima = False

    def elegidas(carpeta):
        fichas = fichas_a_restaurar(carpeta, solo_ultima)
        claves = solo.get(carpeta.name) if solo is not None else None
        return fichas if claves is None else [f for f in fichas if f["clave"] in claves]

    if solo_ultima:
        metas = [m for m in metas if m.parent.name in carpetas_de_la_ultima(origen, metas)]
    avance = {"hechos": 0, "carpeta": "", "bytes": 0,
              "total": sum(len(elegidas(m.parent)) for m in metas)}
    existentes = dict(buzon.carpetas())
    usos = dict(buzon.usos)
    delim = next((d for d in existentes.values() if d), ".")
    subidos = omitidos = fallos = 0
    motivos = set()
    for meta in metas:
        indice = {}
        nombre = meta.parent.name
        try:
            datos = json.loads(meta.read_text(encoding="utf-8"))
            indice = elegidas(meta.parent)
            avance["carpeta"] = utf7_imap(datos["nombre_imap"])
            nombre = carpeta_destino(datos, existentes, usos, delim)
            if nombre not in existentes and nombre.upper() != "INBOX":
                buzon.carpeta = None
                estado, _ = buzon._reintentar(lambda: buzon.m.create(comillas(nombre)))
                if estado != "OK" and not nombre.upper().startswith("INBOX" + delim):
                    alternativa = "INBOX" + delim + nombre
                    if buzon.m.create(comillas(alternativa))[0] == "OK":
                        nombre = alternativa
                buzon.m.subscribe(comillas(nombre))
            presentes = ya_presentes(buzon, nombre)
            try:
                marcas = json.loads((meta.parent / "marcas.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                marcas = {}

            def preparar(ficha, carpeta=meta.parent, marcas=marcas):
                cuerpo = normalizar((carpeta / f"{ficha['clave']}.eml").read_bytes())
                flags = marcas.get(ficha["clave"], ficha["flags"])
                # vienen de archivos de la copia: solo lo que no pueda colar órdenes
                flags = " ".join(f for f in str(flags).split()
                                 if MARCA.fullmatch(f) and f.lower() not in ("\\recent", "\\deleted"))
                fecha = ficha["fecha"] if FECHA_IMAP.fullmatch(str(ficha["fecha"])) else ""
                huella = huella_mensaje(cuerpo, len(cuerpo), fecha)
                return flags, f'"{fecha}"' if fecha else None, cuerpo, huella

            def uno(ficha, nombre=nombre, preparar=preparar):
                try:
                    listo = preparar(ficha)
                except OSError:
                    return "no se puede leer el archivo"
                try:
                    sesion = equipo.sesion(nombre)
                except (RuntimeError, imaplib.IMAP4.error, *CORTES):
                    return SIN_SESION
                return subir(sesion, nombre, *listo)

            def recoger(ficha, tarea, nombre=nombre, preparar=preparar):
                nonlocal subidos, fallos
                try:
                    motivo = tarea.result()
                    if motivo == SIN_SESION:  # por la sesión principal
                        if buzon.carpeta != nombre:
                            buzon.examinar(nombre)
                        motivo = subir(buzon, nombre, *preparar(ficha))
                except (RuntimeError, OSError, imaplib.IMAP4.error, EOFError):
                    motivo = "se corta la conexión"
                if motivo:
                    fallos += 1
                    motivos.add(motivo)
                else:
                    subidos += 1

            copia, vistos = [], set()
            for ficha in indice:
                if parar and parar():
                    raise Cancelado()
                if not intacto(meta.parent, ficha, completa=True):
                    avance["hechos"] += 1
                    fallos += 1
                    motivos.add("hay archivos dañados en la copia")
                    continue
                igual = (ficha.get("sha256") or ficha["clave"], ficha.get("fecha"))
                if igual in vistos:  # el mismo correo anotado dos veces
                    avance["hechos"] += 1
                    omitidos += 1
                    continue
                vistos.add(igual)
                *_, cuerpo, huella = preparar(ficha)
                copia.append((ficha, huella, len(cuerpo)))
            faltan = los_que_faltan(copia, presentes)
            omitidos += len(copia) - len(faltan)
            avance["hechos"] += len(copia) - len(faltan)

            pendientes = []
            for ficha, _, _ in faltan:
                if parar and parar():
                    raise Cancelado()
                avance["hechos"] += 1
                if progreso:
                    progreso(dict(avance))
                pendientes.append((ficha, equipo.hilos.submit(uno, ficha)))
                if len(pendientes) >= equipo.tamano * 2:
                    recoger(*pendientes.pop(0))
            for par in pendientes:
                recoger(*par)
            if progreso:
                progreso(dict(avance))
        except BuzonLleno:
            aviso("  El buzón de destino está lleno: se ha parado.")
            fallos += 1
            break
        except (RuntimeError, ValueError, KeyError, imaplib.IMAP4.error, *CORTES) as error:
            aviso(f"  {utf7_imap(nombre)}: no se ha podido subir")
            motivos.add(str(error)[:120])
            fallos += len(indice) or 1
            continue
        aviso(f"  {utf7_imap(nombre)}: hecho")
    for motivo in sorted(motivos)[:5]:
        aviso(f"  Motivo de fallos: {motivo}")
    return subidos, omitidos, fallos


def leer_cuentas(ruta):
    lineas = Path(ruta).read_text(encoding="utf-8-sig").splitlines()
    return [l.strip() for l in lineas if l.strip() and not l.startswith("#")]


def generar_claves(cuentas, archivo):
    """Escribe 'cuenta<TAB>contraseña nueva' para ponerlas a mano en el panel.

    No pisa un archivo que ya exista: puede tener contraseñas ya aplicadas.
    """
    grupos = (string.ascii_lowercase, string.ascii_uppercase, string.digits, "-_.")
    lineas = []
    for cuenta in cuentas:
        clave = ""
        while not all(set(clave) & set(g) for g in grupos):
            clave = "".join(secrets.choice("".join(grupos)) for _ in range(20))
        lineas.append(f"{cuenta}\t{clave}\n")
    with open(archivo, "x", encoding="utf-8") as salida:
        salida.writelines(lineas)


class DeArchivo:
    """Contraseñas leídas de un bloc de notas, con la misma forma que el almacén."""

    def __init__(self, ruta):
        lineas = Path(ruta).read_text(encoding="utf-8-sig").splitlines()
        self.claves = dict(l.strip().split(None, 1) for l in lineas if len(l.split()) > 1)

    def leer(self, servidor, cuenta):
        return self.claves.get(cuenta)


def pedir_acceso(servidor, puerto, cuentas, guardadas=almacen, conexion=conectar):
    """Usa la contraseña guardada y, si no vale o no hay, la pide.

    Todo al principio, para que luego no haga falta estar delante.
    """
    buzones, saltadas = [], []
    print("Si pide contraseña, escríbela (no se ve al teclear). Intro vacío: saltar.")
    for cuenta in cuentas:
        clave = guardadas.leer(servidor, cuenta)
        intentos = 0
        while intentos < 3:
            if not clave:
                clave = getpass.getpass(f"  {cuenta}: ")
                if not clave:
                    break
            try:
                buzones.append((cuenta, Buzon(servidor, puerto, cuenta, clave, conexion)))
                break
            except imaplib.IMAP4.error:
                print(f"  {cuenta}: contraseña o usuario rechazados")
            except (UnicodeEncodeError, *CORTES) as error:
                print(f"  {cuenta}: no se pudo entrar: {error}")
            clave = None
            intentos += 1
        if not buzones or buzones[-1][0] != cuenta:
            saltadas.append(cuenta)
    return buzones, saltadas


def main(argv=None):
    p = argparse.ArgumentParser(description="Copia de buzones IMAP")
    sub = p.add_subparsers(dest="orden", required=True)
    for orden in ("claves", "olvidar", "contar", "copiar", "restaurar"):
        s = sub.add_parser(orden)
        s.add_argument("--servidor", required=True)
        s.add_argument("--puerto", type=int, default=993)
        if orden == "restaurar":
            s.add_argument("--origen", required=True, type=Path)
            s.add_argument("--cuenta", required=True)
        else:
            s.add_argument("--cuentas", required=True)
        if orden == "claves":
            s.add_argument("--desde", type=Path)
        if orden == "copiar":
            s.add_argument("--destino", required=True, type=Path)
    sub.add_parser("verificar").add_argument("--destino", required=True, type=Path)
    g = sub.add_parser("generar")
    g.add_argument("--cuentas", required=True)
    g.add_argument("--archivo", required=True, type=Path)
    a = p.parse_args(argv)

    if a.orden == "generar":
        try:
            generar_claves(leer_cuentas(a.cuentas), a.archivo)
        except FileExistsError:
            print(f"{a.archivo} ya existe: no lo piso")
            return 1
        print(f"Contraseñas nuevas en {a.archivo}")
        return 0

    if a.orden == "verificar":
        total, octetos, problemas = verificar(a.destino)
        print(f"{total} mensajes, {octetos / 1e9:.2f} GB, {len(problemas)} problemas")
        for problema in problemas[:50]:
            print("  " + problema)
        return 1 if problemas or not total else 0

    cuentas = [a.cuenta] if a.orden == "restaurar" else leer_cuentas(a.cuentas)
    if a.orden == "olvidar":
        borradas = sum(almacen.borrar(a.servidor, c) for c in cuentas)
        print(f"{borradas} contraseñas borradas de Windows")
        return 0
    guardadas = DeArchivo(a.desde) if getattr(a, "desde", None) else almacen
    buzones, saltadas = pedir_acceso(a.servidor, a.puerto, cuentas, guardadas)
    mal = bool(saltadas)
    for cuenta, buzon in buzones:
        print(f"\n{cuenta}")
        try:  # que una cuenta que falle no deje sin hacer las demás
            if a.orden == "claves":
                almacen.guardar(a.servidor, cuenta, buzon.datos[3])
                print("  contraseña guardada")
            elif a.orden == "contar":
                total = 0
                for nombre, _ in buzon.carpetas():
                    _, uids = buzon.examinar(nombre)
                    total += len(uids)
                    print(f"  {utf7_imap(nombre)}: {len(uids)}")
                print(f"  total: {total}")
            elif a.orden == "copiar":
                try:
                    mal |= not copiar_buzon(buzon, a.destino / cuenta)["completo"]
                except ErrorDisco as error:
                    print(f"  {error}")
                    return 1
            else:
                try:
                    subidos, omitidos, fallos = restaurar_buzon(buzon, a.origen)
                except ValueError as error:
                    print(f"  {error}")
                    return 1
                print(f"  subidos {subidos}, ya estaban {omitidos}, fallos {fallos}")
                mal |= bool(fallos)
        except (RuntimeError, ValueError, OSError, ErrorDisco, imaplib.IMAP4.error, *CORTES) as error:
            print(f"  {error}")
            mal = True
        buzon.cerrar()
    if saltadas:
        print("\nSin copiar: " + ", ".join(saltadas))
    print("\nTerminado" + (" CON PENDIENTES" if mal else " correctamente"))
    return 1 if mal else 0


if __name__ == "__main__":
    sys.exit(main())

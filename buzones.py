"""Buzones guardados (sin contraseñas), detección de servidor y bloqueo por buzón."""
import contextlib
import json
import msvcrt
import os
import re
import socket
import subprocess
import sys
import threading
import time
import winreg
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import copia_correo as cc

SERVIDOR_THEBITS = "thebits-net.correoseguro.dinaserver.com"
PUERTO = 993
PERIODOS = {"dia": timedelta(days=1), "semana": timedelta(days=7), "mes": timedelta(days=31)}
GOOGLE = ("gmail.com", "googlemail.com")
MICROSOFT = ("outlook.com", "outlook.es", "hotmail.com", "hotmail.es", "live.com", "msn.com")
CORREO = re.compile(r"^[^@\s<>:\"/\\|?*]+@[^@\s<>:\"/\\|?*]+\.[^@\s<>:\"/\\|?*]+$")
SERVIDOR = re.compile(r"^[A-Za-z0-9.-]+$")
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def portable():
    """La carpeta del programa si es la versión portable; None si está instalado."""
    if not getattr(sys, "frozen", False):
        return None
    carpeta = Path(sys.executable).parent
    return carpeta if (carpeta / "portable.txt").exists() else None


def carpeta_datos():
    propia = portable()
    return Path(os.environ.get("COPIA_CORREO_DATOS")
                or (propia / "datos" if propia else Path(os.environ["APPDATA"]) / "CopiaCorreo"))


def documentos():
    """La carpeta Documentos real: puede estar redirigida (OneDrive)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows"
                            r"\CurrentVersion\Explorer\User Shell Folders") as clave:
            return Path(os.path.expandvars(winreg.QueryValueEx(clave, "Personal")[0]))
    except OSError:
        return Path.home() / "Documents"


def en_la_nube(ruta):
    """Si la ruta se sincroniza con OneDrive."""
    ruta = os.path.normcase(os.path.abspath(ruta)) + os.sep
    return any(os.environ.get(v) and ruta.startswith(os.path.normcase(os.environ[v]) + os.sep)
               for v in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer"))


def destino_por_defecto():
    """En Documentos, salvo que Windows lo suba a la nube: el correo no debe salir solo."""
    if portable():
        return str(portable() / "Copias de correo")
    base = documentos()
    return str((Path.home() if en_la_nube(base) else base) / "Copias de correo")


def cargar():
    ruta = carpeta_datos() / "buzones.json"
    for intento in range(20):
        try:
            lista = json.loads(ruta.read_text(encoding="utf-8"))
            for b in lista:  # antes mandaba el dominio aunque el servidor no fuera de Google
                if b.get("tipo") == "google" and str(b.get("servidor", "")).lower() not in IMAP_DE_GOOGLE:
                    b["tipo"] = "otro"
            return lista
        except FileNotFoundError:
            return []
        except ValueError:
            # no pisar un archivo dañado: se aparta para poder recuperarlo
            ruta.replace(ruta.with_name(f"buzones-danado-{datetime.now():%Y%m%d-%H%M%S}.json"))
            return []
        except OSError:  # otro proceso lo está cambiando: no es un daño
            if intento == 19:
                raise
            time.sleep(0.05)


_hilos = threading.RLock()


@contextmanager
def cambiando():
    """Para leer y volver a guardar la lista sin que otro la cambie en medio."""
    carpeta_datos().mkdir(parents=True, exist_ok=True)
    with _hilos, open(carpeta_datos() / "lista.lock", "a+b") as archivo:
        for intento in range(200):
            try:
                archivo.seek(0)
                msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if intento == 199:
                    raise
                time.sleep(0.05)
        try:
            yield
        finally:
            archivo.seek(0)
            msvcrt.locking(archivo.fileno(), msvcrt.LK_UNLCK, 1)


def guardar(buzones):
    carpeta_datos().mkdir(parents=True, exist_ok=True)
    cc.escribir_json(carpeta_datos() / "buzones.json", buzones)


def buscar(ident):
    return next((b for b in cargar() if b["id"] == ident), None)


def actualizar(ident, **cambios):
    with cambiando():
        buzones = cargar()
        for buzon in buzones:
            if buzon["id"] == ident:
                buzon.update(cambios)
        guardar(buzones)


def misma_cuenta(buzon, correo, servidor):
    """Una cuenta es dirección más servidor: la misma dirección puede estar en dos."""
    return buzon["correo"] == correo and buzon["servidor"].lower() == servidor.lower()


def anadir(buzon):
    """False si esa cuenta ya estaba: dos altas a la vez no la duplican."""
    with cambiando():
        actuales = cargar()
        if any(misma_cuenta(b, buzon["correo"], buzon["servidor"]) for b in actuales):
            return False
        ocupadas = {os.path.normcase(str(carpeta_de(b))) for b in actuales}
        # ni la de una cuenta que se quitó y cuya copia sigue ahí, de otro servidor
        antes = de_quien_es(carpeta_de(buzon))
        if (os.path.normcase(str(carpeta_de(buzon))) in ocupadas  # nunca dos en la misma carpeta
                or antes and antes != buzon["servidor"].lower()):
            buzon["carpeta"] = f"{buzon['correo']} ({buzon['servidor']})"
        guardar(actuales + [buzon])
        return True


def de_quien_es(carpeta):
    """El servidor cuyo correo guarda esa carpeta, si está anotado y hay correo."""
    try:
        if not any(carpeta.glob("*/carpeta.json")):
            return ""
        return json.loads((carpeta / "cuenta.json").read_text(encoding="utf-8"))["servidor"].lower()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def anotar_dueno(buzon):
    carpeta = carpeta_de(buzon)
    try:
        if carpeta.is_dir():
            cc.escribir_json(carpeta / "cuenta.json", {"correo": buzon["correo"], "servidor": buzon["servidor"]})
    except (OSError, cc.ErrorDisco):
        pass  # es solo un aviso para el futuro


@contextmanager
def bloqueo_de_carpeta(carpeta):
    """Dos ordenadores sobre la misma carpeta de red no se ven con «bloqueo»."""
    ruta = carpeta / ".en-uso"
    with open(ruta, "a+b") as archivo:
        archivo.seek(0)
        try:
            msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise Ocupado("Otro ordenador está usando ahora mismo esta copia.") from None
        try:
            yield
        finally:
            archivo.seek(0)
            msvcrt.locking(archivo.fileno(), msvcrt.LK_UNLCK, 1)
    with contextlib.suppress(OSError):
        ruta.unlink()


def eliminar(ident):
    with cambiando():
        guardar([b for b in cargar() if b["id"] != ident])


PREFERENCIAS = {"menu": "completo", "tema": "sistema", "destino": "", "arranque": False, "ocultos": [],
                "secciones": [], "secciones_solas": [], "plegadas": [], "colores": {}, "segunda": "", "limite": 0, "aviso_gb": 0,
                "avisar_version": True, "importados": [],
                "franja_desde": "", "franja_hasta": "", "bandeja": False, "migracion": {}, "explorador": False,
                "catalogo": False, "contacto": {}}


def preferencias():
    try:
        guardadas = json.loads((carpeta_datos() / "preferencias.json").read_text(encoding="utf-8"))
        return {k: guardadas[k] if type(guardadas.get(k)) is type(v) else v
                for k, v in PREFERENCIAS.items()}
    except (OSError, ValueError, AttributeError):
        return dict(PREFERENCIAS)


def _legible():
    """Antes de guardar: si el archivo está y no se puede leer, no se pisa."""
    for intento in range(5):
        try:
            (carpeta_datos() / "preferencias.json").read_bytes()
            return
        except FileNotFoundError:
            return
        except OSError:
            if intento == 4:
                raise
            time.sleep(0.05 * 2 ** intento)


def preferir(**cambios):
    with cambiando():
        _legible()
        cc.escribir_json(carpeta_datos() / "preferencias.json", {**preferencias(), **cambios})


def cambiar_preferencia(nombre, funcion):
    """Leer y escribir una preferencia sin que otro la cambie en medio."""
    with cambiando():
        _legible()
        todas = preferencias()
        cc.escribir_json(carpeta_datos() / "preferencias.json", {**todas, nombre: funcion(todas[nombre])})


def nuevo_id():
    return uuid.uuid4().hex[:12]


def carpeta_de(buzon):
    return Path(en_su_unidad(buzon["destino"])) / (buzon.get("carpeta") or buzon["correo"])


def correo_de_carpeta(ruta):
    """La dirección de una carpeta de copia, sin el servidor que la distingue."""
    hallado = re.fullmatch(r"(\S+@\S+) \([A-Za-z0-9.-]+\)", ruta.name)
    return hallado[1] if hallado else ruta.name


def en_su_unidad(destino):
    """Un disco USB cambia de letra de un ordenador a otro."""
    propia = portable()
    if propia and not os.path.isdir(destino):
        movido = propia.drive + os.path.splitdrive(destino)[1]
        if os.path.isdir(movido):
            return movido
    return destino


def sistema(programa):
    """Ruta completa: que no se cuele otro con el mismo nombre junto a la app."""
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / programa)


def consultar_mx(dominio):
    """La respuesta de nslookup en minúsculas, o "" si no se puede."""
    try:
        return subprocess.run([sistema("nslookup.exe"), "-type=mx", dominio], capture_output=True,
                              text=True, errors="replace", timeout=8,
                              creationflags=SIN_VENTANA).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        return ""


def tipo_de(correo, mx=consultar_mx):
    """'google', 'microsoft' u 'otro'."""
    dominio = correo.rpartition("@")[2].lower().strip()
    if dominio in GOOGLE:
        return "google"
    if dominio in MICROSOFT:
        return "microsoft"
    if not SERVIDOR.match(dominio) or "." not in dominio or dominio.startswith("-"):
        return "otro"
    registros = mx(dominio)
    if re.search(r"(google|googlemail)\.com", registros):
        return "google"
    if "mail.protection.outlook.com" in registros:
        return "microsoft"
    return "otro"


IMAP_DE_GOOGLE = ("imap.gmail.com", "imap.googlemail.com")
IMAP_DE_MICROSOFT = ("outlook.office365.com", "imap-mail.outlook.com")


def tipo_de_cuenta(correo, servidor="", mx=consultar_mx):
    """Si el servidor está escrito a mano, manda él y no el dominio: el mismo correo
    puede estar hoy en Google y conservar lo antiguo en otro sitio."""
    servidor = servidor.strip().lower()
    if not servidor:
        return tipo_de(correo, mx)
    if servidor in IMAP_DE_GOOGLE:
        return "google"
    return "microsoft" if servidor in IMAP_DE_MICROSOFT else "otro"


def direccion(nombre):
    """La IP de un servidor, o "" si no existe. Solo pregunta al DNS."""
    try:
        return socket.gethostbyname(nombre)
    except (OSError, UnicodeError):
        return ""


def candidatos(correo, tipo, elegido="", ip=direccion):
    """Servidores a probar, por orden. Si el usuario escribe uno, solo ese."""
    if elegido:
        return [elegido]
    if tipo == "google":
        return ["imap.gmail.com"]
    dominio = correo.rpartition("@")[2].lower()
    propios = [f"{dominio.replace('.', '-')}.correoseguro.dinaserver.com",
               f"mail.{dominio}", f"imap.{dominio}"]
    # solo si el dominio apunta a nuestra máquina: la clave de otros no nos llega
    nuestra = ip(SERVIDOR_THEBITS)
    if nuestra and any(ip(servidor) == nuestra for servidor in propios):
        return [SERVIDOR_THEBITS, *propios]
    return propios


@contextmanager
def bloqueo(ident):
    """Impide dos trabajos a la vez sobre el mismo buzón, también entre procesos."""
    carpeta_datos().mkdir(parents=True, exist_ok=True)
    with open(carpeta_datos() / f"{ident}.lock", "a+b") as archivo:
        archivo.seek(0)
        try:
            msvcrt.locking(archivo.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise Ocupado("Ya hay una copia de este buzón en marcha.") from None
        try:
            yield
        finally:
            archivo.seek(0)
            msvcrt.locking(archivo.fileno(), msvcrt.LK_UNLCK, 1)


class Ocupado(Exception):
    pass


def atrasado(buzon, ahora=None):
    """Lleva más del doble del periodo sin una copia correcta."""
    periodo = PERIODOS.get(buzon.get("repetir"))
    if not periodo:
        return False
    desde = max(filter(None, (buzon.get("ultima_correcta") or buzon.get("creado"),
                              buzon.get("programado_desde"))), default=None)
    if not desde:
        return False
    return (ahora or datetime.now()) - datetime.fromisoformat(desde) > 2 * periodo

"""Registro de errores para poder dar soporte. Nunca contraseñas ni correos."""
import logging
import platform
import re
import sys
import threading
from logging.handlers import RotatingFileHandler

import buzones as bz

VERSION = "1.14.0"
log = logging.getLogger("copiacorreo")
log.addHandler(logging.NullHandler())


CORREOS = re.compile(r"[^\s@<>\"'\\/]+@[^\s@<>\"'\\/]+\.\w+")


class SinCorreos(logging.Formatter):
    """También en los volcados: las direcciones no se quedan en el registro."""

    def format(self, registro):
        return CORREOS.sub("<correo>", super().format(registro))


def ruta():
    return bz.carpeta_datos() / "registro.log"


def activar(modo):
    try:
        ruta().parent.mkdir(parents=True, exist_ok=True)
        salida = RotatingFileHandler(ruta(), maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    except OSError:
        return  # sin registro se puede trabajar
    salida.setFormatter(SinCorreos("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(salida)
    log.setLevel(logging.INFO)
    log.info("Thebits Mail Backup %s, %s, modo %s", VERSION, platform.platform(), modo)
    sys.excepthook = lambda *e: log.error("fallo no controlado", exc_info=e)
    threading.excepthook = lambda a: log.error(
        "fallo en segundo plano", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))

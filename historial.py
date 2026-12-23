"""Qué se ha hecho con cada buzón en este equipo: copias, restauraciones y borrados.
Un archivo por buzón junto a los ajustes. No guarda contraseñas ni contenido de correos."""
import json
import re
from datetime import datetime

import buzones as bz
from registro import log

MAXIMO = 200


def _ruta(ident):
    return bz.carpeta_datos() / "historial" / (re.sub(r"\W", "", str(ident)) + ".jsonl")


def anotar(ident, tipo, **datos):
    """Nunca hace fallar lo que se está anotando."""
    try:
        ruta = _ruta(ident)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        suceso = {"tipo": tipo, "fecha": datetime.now().isoformat(timespec="seconds"), **datos}
        with ruta.open("a", encoding="utf-8") as salida:
            salida.write("\n" + json.dumps(suceso, ensure_ascii=False) + "\n")
    except (OSError, TypeError, ValueError):
        log.warning("no se puede anotar en el historial", exc_info=True)


def leer(ident):
    """Lo más reciente primero."""
    try:
        lineas = _ruta(ident).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    sucesos = []
    for linea in lineas:
        try:
            suceso = json.loads(linea)
            if isinstance(suceso, dict) and "tipo" in suceso:
                sucesos.append(suceso)
        except ValueError:
            continue
    return sucesos[::-1][:MAXIMO]


def olvidar(ident):
    try:
        _ruta(ident).unlink(missing_ok=True)
    except OSError:
        log.warning("no se puede borrar el historial", exc_info=True)

"""API de solo lectura para el modo Visor (Usuario).

- No almacena ni pide credenciales IMAP.
- No permite altas, borrados, limpieza ni restauración.
- Solo observa carpetas compartidas (NAS), lee estado.json, busca en el índice FTS5
  y permite abrir/exportar correos y adjuntos.
"""
import json
from pathlib import Path

import buscar
import buzones as bz
import copia_correo as cc
import extras
import indice_nas
import registro


def _ruta_config():
    return bz.carpeta_datos() / "visor.json"


def _cargar_carpetas():
    ruta = _ruta_config()
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        carpetas = datos.get("carpetas", [])
        return [str(c) for c in carpetas if isinstance(c, str) and c.strip()]
    except (OSError, ValueError, TypeError):
        return []


def _guardar_carpetas(carpetas):
    unicas = []
    vistas = set()
    for c in carpetas:
        norm = c.strip()
        clave = norm.casefold()
        if norm and clave not in vistas:
            vistas.add(clave)
            unicas.append(norm)
    ruta = _ruta_config()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    cc.escribir_json(ruta, {"carpetas": unicas})
    return unicas


def publicos(api):
    """Expone únicamente los métodos públicos permitidos (solo lectura)."""
    return [getattr(api, n) for n in dir(api) if not n.startswith("_") and callable(getattr(api, n))]


class VisorApi:
    def __init__(self):
        self._ventana = None
        self._busqueda = 0

    def inicio(self):
        carpetas = _cargar_carpetas()
        return {
            "modo": "visor",
            "version": registro.VERSION,
            "carpetas": carpetas,
            "buzones": self._descubrir_todos(carpetas),
        }

    def _descubrir_todos(self, carpetas):
        salida = []
        vistos = set()
        for raiz in carpetas:
            for b in indice_nas.descubrir_buzones(raiz):
                clave = b["carpeta"].casefold()
                if clave in vistos:
                    continue
                vistos.add(clave)
                b["raiz"] = raiz
                salida.append(b)
        salida.sort(key=lambda x: x["correo"].casefold())
        return salida

    def estado_buzones(self):
        return {"buzones": self._descubrir_todos(_cargar_carpetas())}

    def elegir_carpeta(self, actual=""):
        if not self._ventana:
            return ""
        try:
            import webview
            elegida = self._ventana.create_file_dialog(
                webview.FileDialog.FOLDER, directory=str(actual or ""))
            return elegida[0] if elegida else ""
        except Exception:
            return ""

    def anadir_carpeta(self, carpeta=""):
        carpeta = str(carpeta or "").strip() or self.elegir_carpeta("")
        if not carpeta:
            return {}
        if not Path(carpeta).is_dir():
            return {"error": "Esa carpeta no existe o no está accesible."}
        carpetas = _guardar_carpetas(_cargar_carpetas() + [carpeta])
        return {"carpetas": carpetas, "buzones": self._descubrir_todos(carpetas)}

    def quitar_carpeta(self, carpeta):
        objetivo = str(carpeta or "").strip().casefold()
        carpetas = _guardar_carpetas([c for c in _cargar_carpetas() if c.casefold() != objetivo])
        return {"carpetas": carpetas, "buzones": self._descubrir_todos(carpetas)}

    def buscar(self, datos):
        carpeta = str(datos.get("carpeta", "")).strip()
        origen = Path(carpeta)
        if not carpeta or not any(origen.glob("*/carpeta.json")):
            return {"error": "La carpeta del buzón no está accesible."}
        self._busqueda += 1
        turno = self._busqueda
        res = buscar.buscar(
            origen,
            texto=str(datos.get("texto", "")),
            carpeta=str(datos.get("dir", "")),
            borrados=bool(datos.get("borrados", False)),
            limite=max(1, min(500, int(datos.get("limite") or 100))),
            dentro=bool(datos.get("dentro", False)),
            vigente=lambda: self._busqueda == turno,
            adjuntos=bool(datos.get("adjuntos", False)),
            anio=int(datos.get("anio") or 0),
        )
        return res

    def buscar_todo(self, datos):
        self._busqueda += 1
        turno = self._busqueda
        buzones = self._descubrir_todos(_cargar_carpetas())
        texto = str(datos.get("texto", ""))
        dentro = bool(datos.get("dentro", False))
        borrados = bool(datos.get("borrados", False))
        adjuntos = bool(datos.get("adjuntos", False))
        anio = int(datos.get("anio") or 0)
        limite = max(1, min(500, int(datos.get("limite") or 100)))
        hallados, anios, fallos = [], set(), []
        for b in buzones:
            if self._busqueda != turno:
                break
            origen = Path(b["carpeta"])
            try:
                r = buscar.buscar(
                    origen, texto=texto, borrados=borrados, limite=limite,
                    dentro=dentro, vigente=lambda: self._busqueda == turno,
                    adjuntos=adjuntos, anio=anio,
                )
            except Exception as error:
                fallos.append({"correo": b["correo"], "error": str(error)})
                continue
            anios.update(r.get("anios") or ())
            for c in r.get("correos") or ():
                hallados.append({**c, "buzon": b["correo"], "origen": b["carpeta"]})
        hallados.sort(key=lambda c: c.get("fecha", ""), reverse=True)
        return {
            "total": len(hallados),
            "anios": sorted(anios, reverse=True),
            "correos": hallados[:limite],
            "fallos": fallos,
        }

    def ver(self, datos):
        carpeta = str(datos.get("carpeta", "")).strip()
        if not carpeta:
            return {"error": "Falta la carpeta."}
        correo = buscar.leer(Path(carpeta), str(datos.get("dir", "")), str(datos.get("clave", "")))
        return correo if correo is not None else {"error": "Ese correo ya no está en la copia."}

    def guardar_adjunto(self, datos, destino=""):
        carpeta = str(datos.get("carpeta", "")).strip()
        n = datos.get("n")
        if not carpeta or not isinstance(n, int):
            return {"error": "Faltan datos del adjunto."}
        hallado = buscar.adjunto(Path(carpeta), str(datos.get("dir", "")), str(datos.get("clave", "")), n)
        if not hallado:
            return {"error": "Ese adjunto ya no está."}
        destino = str(destino or "").strip() or self.elegir_carpeta("")
        if not destino:
            return {}
        try:
            ruta = extras.sin_pisar(Path(destino) / extras.nombre_seguro(hallado[0]))
            ruta.write_bytes(hallado[1])
            extras.marcar_de_internet(ruta)
            return {"archivo": str(ruta)}
        except OSError:
            return {"error": "No se ha podido escribir en esa carpeta."}

    def redescargar_indice(self, carpeta):
        if not carpeta:
            return {"error": "Falta la carpeta."}
        return indice_nas.descargar_indice(Path(str(carpeta)), forzar=True)

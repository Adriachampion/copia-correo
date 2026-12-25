"""Lo que se puede hacer con una copia sin tocarla: buscar, leer y sacar adjuntos.

Lo usan el programa de administración y el de consulta. Aquí no entra nada que copie,
borre o restaure: el de consulta no lleva ese código.
"""
import contextlib
import os
import shutil
import tempfile
import time
from pathlib import Path

import buscar
import disco
import extras
import para_outlook


def ruta_larga(ruta):
    """Windows corta a los 260 caracteres salvo con este prefijo."""
    texto = os.path.abspath(ruta)
    if len(texto) < 150 or texto.startswith("\\\\"):
        return Path(ruta)
    return Path("\\\\?\\" + texto)


SE_PUEDEN_ABRIR = frozenset("pdf txt csv jpg jpeg png gif webp bmp tif tiff heic doc docx xls xlsx ppt pptx "
                            "odt ods odp rtf zip eml ics vcf mp3 mp4 mov wav ai psd eps indd dwg dxf".split())


def publicos(api):
    """Lo único que la pantalla puede llamar. Se entrega función a función: al dar
    el objeto entero, pywebview deja llegar a sus datos privados (las claves)."""
    return [getattr(api, n) for n in dir(api) if not n.startswith("_") and callable(getattr(api, n))]


class Lectura:
    SOLO_LECTURA = False

    def buscar(self, datos):
        origen = ruta_larga(str(datos.get("carpeta", "")))
        if not str(datos.get("carpeta", "")) or not any(origen.glob("*/carpeta.json")):
            return {"error": "La carpeta no está. ¿Está conectado el disco?"}
        self._busqueda = turno = getattr(self, "_busqueda", 0) + 1
        limite = datos.get("limite")
        return buscar.buscar(origen, str(datos.get("texto", "")), str(datos.get("dir", "")),
                             bool(datos.get("borrados")),
                             limite if isinstance(limite, int) and limite > 0 else 100,
                             bool(datos.get("dentro")), lambda: turno == self._busqueda,
                             bool(datos.get("adjuntos")),
                             datos.get("anio") if isinstance(datos.get("anio"), int) else 0)

    def buscar_todo(self, datos):
        """Lo mismo que «buscar», en todas las copias a la vez. Las carpetas las pone
        la app, no la pantalla, y dice qué copias no se han podido mirar."""
        self._busqueda = turno = getattr(self, "_busqueda", 0) + 1
        vigente = lambda: turno == self._busqueda
        solo = str(datos.get("id", ""))
        limite = datos.get("limite")
        limite = limite if isinstance(limite, int) and limite > 0 else 100
        anio = datos.get("anio") if isinstance(datos.get("anio"), int) else 0
        total, anios, correos, faltan = 0, set(), [], []
        for ident, correo, carpeta, hecha in self._copias():
            if (solo and ident != solo) or not vigente():
                continue
            origen = ruta_larga(str(carpeta))
            try:
                if not disco.responde(carpeta):
                    faltan.append(correo)
                    continue
                if not any(origen.glob("*/carpeta.json")):
                    if hecha:  # sin ninguna copia todavía no es un fallo
                        faltan.append(correo)
                    continue
                r = buscar.buscar(origen, str(datos.get("texto", "")), "", bool(datos.get("borrados")),
                                  limite, bool(datos.get("dentro")), vigente,
                                  bool(datos.get("adjuntos")), anio)
            except OSError:
                faltan.append(correo)
                continue
            total += r["total"]
            anios |= set(r["anios"])
            correos += [dict(c, id=ident, buzon=correo) for c in r["correos"]]
        correos.sort(key=lambda c: c["fecha"], reverse=True)
        return {"total": total, "anios": sorted(anios, reverse=True),
                "correos": correos[:limite], "faltan": faltan}

    def ver(self, datos):
        try:
            correo = buscar.leer(ruta_larga(str(datos.get("carpeta", ""))),
                                 str(datos.get("dir", "")), str(datos.get("clave", "")))
        except OSError:
            correo = None
        return correo or {"error": "Ese correo ya no está en la copia."}

    def exportar_mbox(self, datos, destino=""):
        origen = ruta_larga(str(datos.get("carpeta", "")))
        if not str(datos.get("carpeta", "")) or not any(origen.glob("*/carpeta.json")):
            return {"error": "La carpeta no está. ¿Está conectado el disco?"}
        if getattr(self, "_exportando", None):
            return {"error": "Ya se está exportando. Espera a que termine."}
        destino = str(destino) or self.elegir_carpeta("")
        if not destino:
            return {}
        self._exportando = [0, 0]
        try:
            archivos, correos, fallos = buscar.exportar_mbox(
                origen, ruta_larga(destino), str(datos.get("dir", "")),
                lambda hechos, total: setattr(self, "_exportando", [hechos, total]))
        except OSError:
            return {"error": "No se ha podido escribir en esa carpeta. ¿Queda sitio en el disco?"}
        finally:
            self._exportando = None
        return {"archivos": archivos, "correos": correos, "fallos": fallos, "destino": destino}

    def preparar_outlook(self, datos, destino=""):
        origen = ruta_larga(str(datos.get("carpeta", "")))
        if not str(datos.get("carpeta", "")) or not any(origen.glob("*/carpeta.json")):
            return {"error": "La carpeta no está. ¿Está conectado el disco?"}
        if datos.get("tipo") not in ("msg", "eml"):
            return {"error": "Elige para qué Outlook es."}
        if getattr(self, "_exportando", None):
            return {"error": "Ya se está exportando. Espera a que termine."}
        destino = str(destino) or self.elegir_carpeta("")
        if not destino:
            return {}
        self._exportando = [0, 0]
        try:
            hecho = para_outlook.preparar(
                origen, ruta_larga(destino), datos["tipo"], str(datos.get("dir", "")),
                str(datos.get("correo", "")),
                lambda hechos, total: setattr(self, "_exportando", [hechos, total]))
        except para_outlook.RutaLarga:
            return {"error": "Esa carpeta está demasiado escondida. Elige otra, por ejemplo el Escritorio."}
        except OSError:
            return {"error": "No se ha podido escribir en esa carpeta. ¿Queda sitio en el disco?"}
        finally:
            self._exportando = None
        self._preparado = hecho["destino"]
        return hecho

    def abrir_preparado(self):
        """Solo la carpeta que se acaba de preparar: la pantalla no elige qué se abre."""
        with contextlib.suppress(OSError):
            os.startfile(getattr(self, "_preparado", "") or "")
        return {}

    def estado_exportar(self):
        return getattr(self, "_exportando", None) or []

    def _adjunto(self, datos):
        return buscar.adjunto(ruta_larga(str(datos.get("carpeta", ""))), str(datos.get("dir", "")),
                              str(datos.get("clave", "")), datos.get("n"))

    def abrir_adjunto(self, datos):
        hallado = self._adjunto(datos)
        if not hallado:
            return {"error": "Ese adjunto ya no está."}
        nombre = extras.nombre_seguro(hallado[0])
        if Path(nombre).suffix.lower().lstrip(".") not in SE_PUEDEN_ABRIR:
            return {"error": "Este tipo de archivo puede ejecutar cosas: guárdalo y ábrelo solo si te fías."}
        for vieja in Path(tempfile.gettempdir()).glob("tmb-adjunto-*"):  # las de otros días
            with contextlib.suppress(OSError):
                if time.time() - vieja.stat().st_mtime > 86400:
                    shutil.rmtree(vieja)
        try:
            ruta = Path(tempfile.mkdtemp(prefix="tmb-adjunto-")) / nombre
            ruta.write_bytes(hallado[1])
            extras.marcar_de_internet(ruta)
            os.startfile(ruta)
        except OSError:
            return {"error": "No hay ningún programa para abrirlo. Prueba a guardarlo."}
        return {}

    def guardar_adjunto(self, datos, destino=""):
        hallado = self._adjunto(datos)
        if not hallado:
            return {"error": "Ese adjunto ya no está."}
        destino = str(destino) or self.elegir_carpeta("")
        if not destino:
            return {}
        try:
            ruta = extras.sin_pisar(Path(destino) / extras.nombre_seguro(hallado[0]))
            ruta.write_bytes(hallado[1])
            extras.marcar_de_internet(ruta)
        except OSError:
            return {"error": "No se ha podido escribir en esa carpeta."}
        return {"archivo": str(ruta)}

    def abrir_correo(self, datos):
        ruta = buscar.archivo(ruta_larga(str(datos.get("carpeta", ""))),
                              str(datos.get("dir", "")), str(datos.get("clave", "")))
        if not ruta:
            return {"error": "Ese correo ya no está en la copia."}
        try:
            if self.SOLO_LECTURA:  # se abre una copia: el de la carpeta compartida no se toca
                temporal = Path(tempfile.mkdtemp(prefix="tmb-adjunto-")) / "correo.eml"
                shutil.copyfile(ruta, temporal)
                ruta = temporal
            extras.marcar_de_internet(ruta)  # que Windows y Outlook lo traten como ajeno
            os.startfile(ruta)
        except OSError:
            return {"error": "No hay ningún programa para abrir archivos .eml."}
        return {}

    def elegir_carpeta(self, actual=""):
        if not self._ventana:
            return ""
        import webview
        elegida = self._ventana.create_file_dialog(webview.FileDialog.FOLDER, directory=str(actual))
        return elegida[0] if elegida else ""

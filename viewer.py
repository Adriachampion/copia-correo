"""Thebits Mail Viewer: consultar las copias sin poder tocarlas.

No lleva contraseñas ni nada que copie, borre o restaure: solo importa lo de lectura.
La protección de verdad son los permisos de la carpeta compartida (solo lectura).
"""
import ctypes
import hashlib
import json
import os
import sys
import webbrowser
from pathlib import Path
from urllib.parse import quote

import buscar
import buzones as bz
import catalogo
import copia_correo as cc
import disco
import registro
from lectura import Lectura, publicos, ruta_larga
from registro import VERSION
from ventana import hay_webview2, recurso, solo_la_interfaz

TITULO = "Thebits Mail Viewer"


def _leer(ruta):
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError):
        return {}


def copias_en(carpeta):
    """Las copias de buzón que hay en esa carpeta o justo dentro."""
    try:
        raiz = ruta_larga(carpeta)
        if any(raiz.glob("*/carpeta.json")):
            return [Path(carpeta)]
        return sorted({Path(carpeta) / m.parent.parent.name for m in raiz.glob("*/*/carpeta.json")})
    except OSError:
        return []


class Viewer(Lectura):
    SOLO_LECTURA = True

    def __init__(self, junto):
        self._ventana = None
        self._junto = _leer(Path(junto) / "viewer.json")  # lo deja preparado el administrador

    def _mias(self):
        return _leer(bz.carpeta_datos() / "viewer.json").get("carpetas", [])

    def _raices(self):
        vistas = {}
        for c in [*self._junto.get("carpetas", []), *self._mias()]:
            vistas.setdefault(os.path.normcase(str(c)), str(c))
        return list(vistas.values())

    def _guardar(self, carpetas):
        bz.carpeta_datos().mkdir(parents=True, exist_ok=True)
        cc.escribir_json(bz.carpeta_datos() / "viewer.json", {"carpetas": carpetas})

    def _buzones(self):
        salida = {}
        for raiz in self._raices():
            if not disco.responde(raiz):
                continue
            for carpeta in copias_en(raiz):
                ident = hashlib.sha256(os.path.normcase(str(carpeta)).encode("utf-8")).hexdigest()[:12]
                ficha = catalogo.leer_ficha(ruta_larga(carpeta)) or {}
                salida[ident] = {
                    "id": ident, "carpeta": str(carpeta), "raiz": raiz,
                    "correo": str(ficha.get("correo") or bz.correo_de_carpeta(carpeta)),
                    "indice": bool(ficha), "estado": ficha.get("estado", ""),
                    "ultima_correcta": ficha.get("ultima_correcta", ""),
                    "correos": ficha.get("correos", 0), "bytes": ficha.get("bytes", 0)}
        return sorted(salida.values(), key=lambda b: b["correo"].casefold())

    def _copias(self):
        return [(b["id"], b["correo"], Path(b["carpeta"]), True) for b in self._buzones()]

    def _limpiar_indices(self, buzones):
        """Fuera el texto guardado de copias que ya no se ven. Con la red caída no se toca."""
        try:
            for raiz in self._raices():
                if not disco.responde(raiz):
                    return
                os.listdir(raiz)
        except OSError:
            return
        catalogo.solo_las_de([b["carpeta"] for b in buzones])

    def inicio(self):
        buzones = self._buzones()
        self._limpiar_indices(buzones)
        return {"version": VERSION, "buzones": buzones, "importados": [], "destino": "",
                "preferencias": bz.preferencias(), "raices": self._raices(), "mias": self._mias(),
                "sin_red": [r for r in self._raices() if not disco.responde(r)]}

    def anadir(self, carpeta=""):
        carpeta = str(carpeta) or self.elegir_carpeta("")
        if not carpeta:
            return {}
        if not copias_en(carpeta):
            return {"error": "Ahí no hay ninguna copia de correo. Elige la carpeta compartida de las "
                             "copias, o la de un buzón."}
        self._guardar(list(dict.fromkeys([*self._mias(), carpeta])))
        return {"ok": True}

    def quitar(self, carpeta):
        self._guardar([c for c in self._mias() if c != str(carpeta)])
        return {}

    def preferir(self, cambios):
        validos = {}
        if cambios.get("menu") in ("iconos", "completo"):
            validos["menu"] = cambios["menu"]
        if cambios.get("tema") in ("sistema", "claro", "oscuro", "azul"):
            validos["tema"] = cambios["tema"]
        if isinstance(cambios.get("explorador"), bool):
            validos["explorador"] = cambios["explorador"]
        bz.preferir(**validos)
        return {}

    def contacto(self, carpeta):
        """A quién pedir que restaure un correo de esa copia."""
        ficha = catalogo.leer_ficha(ruta_larga(str(carpeta))) or {}
        dado = ficha.get("contacto") or self._junto.get("contacto") or {}
        correo = str(dado.get("correo", ""))
        return {"nombre": str(dado.get("nombre", ""))[:80],
                "correo": correo if bz.CORREO.match(correo.lower()) else ""}

    def pedir_restauracion(self, carpeta, texto):
        """Abre su programa de correo con el aviso escrito. No se envía nada solo."""
        correo = self.contacto(carpeta)["correo"]
        if not correo:
            return {"error": "No hay un correo de contacto configurado."}
        webbrowser.open(f"mailto:{quote(correo, safe='@')}?subject={quote('Restaurar un correo')}"
                        f"&body={quote(str(texto)[:1500])}")
        return {}


def main():
    os.environ.setdefault("COPIA_CORREO_DATOS",
                          str(Path(os.environ["LOCALAPPDATA"]) / "ThebitsMailViewer"))
    registro.activar("viewer")
    import webview
    if not hay_webview2():
        ctypes.windll.user32.MessageBoxW(
            None, "Falta un componente gratuito de Windows (WebView2). Instálalo desde "
                  "developer.microsoft.com/microsoft-edge/webview2", TITULO, 0x30 | 0x40000)
        return 1
    buscar.CATALOGO = catalogo.abrir
    buscar.GUARDAR_CABECERAS = False  # en la carpeta compartida no se escribe nada
    api = Viewer(Path(sys.executable if getattr(sys, "frozen", False) else __file__).parent)
    api._ventana = webview.create_window(TITULO, recurso("ui/index.html"), width=1100, height=760,
                                         min_size=(420, 560), background_color="#112233")
    api._ventana.expose(*publicos(api))
    api._ventana.events.before_show += lambda: solo_la_interfaz(api._ventana)
    webview.start(gui="edgechromium")
    return 0


if __name__ == "__main__":
    sys.exit(main())

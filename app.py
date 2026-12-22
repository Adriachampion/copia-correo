"""Copia de correo: ventana, copia programada (--copia ID) y revisión (--revisar)."""
import ctypes
import os
import subprocess
import sys
import threading
import webbrowser
import winreg
from pathlib import Path

import almacen
import app_api
import buzones as bz
import registro
import tareas

TITULO = "Copia de correo"


def recurso(ruta):
    """Dentro del .exe, PyInstaller descomprime los archivos en _MEIPASS."""
    return str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / ruta)


def avisar(texto):
    # 0x30 icono de atención, 0x40000 siempre visible
    ctypes.windll.user32.MessageBoxW(None, texto, TITULO, 0x30 | 0x40000)


def avisar_aparte(texto):
    """El aviso espera un clic: en otro proceso, para no dejar la tarea abierta."""
    orden = [sys.executable] + ([] if getattr(sys, "frozen", False) else [__file__])
    subprocess.Popen(orden + ["--aviso", texto], close_fds=True,
                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def hay_webview2():
    cliente = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for raiz, ruta in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\" + cliente),
                       (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\" + cliente),
                       (winreg.HKEY_CURRENT_USER, "Software\\" + cliente)):
        try:
            with winreg.OpenKey(raiz, ruta) as clave:
                if winreg.QueryValueEx(clave, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def copia_programada(ident, avisar=avisar_aparte, hacer=app_api.hacer_copia):
    buzon = bz.buscar(ident)
    if not buzon:
        return 0
    try:
        clave = app_api.clave_guardada(buzon, {})
        if not clave:
            resultado = {"estado": "fallo", "correos": 0,
                         "problemas": ["No hay contraseña guardada."]}
            bz.actualizar(ident, ultima={**resultado, "fecha": bz.datetime.now().isoformat()})
        else:
            resultado = hacer(ident, clave)
    except app_api.Aviso:
        return 0  # ya hay otra copia de este buzón en marcha
    except Exception as error:  # sin ventana no hay nadie que vea un volcado
        registro.log.exception("copia programada")
        resultado = {"estado": "fallo", "problemas": [str(error)]}
    if resultado["estado"] == "bien":
        return 0
    detalle = " ".join(resultado["problemas"][:3])
    avisar(f"La copia de {buzon['correo']} no se ha podido completar.\n\n{detalle}\n\n"
           "Abre «Copia de correo» para terminarla.")
    return 1


def revisar(avisar=avisar_aparte):
    atrasados = [b["correo"] for b in bz.cargar() if bz.atrasado(b)]
    if atrasados:
        avisar("Hace demasiado que no se copia:\n\n" + "\n".join(atrasados)
               + "\n\nAbre «Copia de correo» y pulsa «Copiar ahora».")
    return 0


def desinstalar(credenciales):
    """Lo llama el desinstalador. Las copias de correo no se tocan nunca."""
    try:
        lista = bz.cargar()
    except OSError:
        lista = []
    tareas.borrar_todas([b["id"] for b in lista])
    if credenciales:
        for b in lista:
            almacen.borrar(b["servidor"], b["usuario"])
    return 0


def ya_abierta():
    """Una sola ventana: si ya hay otra, se trae al frente."""
    nucleo = ctypes.WinDLL("kernel32", use_last_error=True)
    nucleo.CreateMutexW(None, False, "CopiaCorreo-ventana")  # dura lo que el proceso
    if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
        return False
    otra = ctypes.windll.user32.FindWindowW(None, TITULO)
    if otra:
        ctypes.windll.user32.ShowWindow(otra, 9)  # restaurar si está minimizada
        ctypes.windll.user32.SetForegroundWindow(otra)
    return True


def ventana():
    if ya_abierta():
        return 0
    import webview

    if not hay_webview2():
        si = ctypes.windll.user32.MessageBoxW(
            None, "Falta un componente gratuito de Windows (WebView2).\n\n"
            "¿Abrimos la página de Microsoft para instalarlo? Después vuelve a abrir el programa.",
            TITULO, 0x4 | 0x20 | 0x40000)
        if si == 6:
            webbrowser.open("https://developer.microsoft.com/microsoft-edge/webview2/")
        return 1
    api = app_api.Api()
    threading.Thread(target=api._reprogramar, daemon=True).start()
    api._ventana = webview.create_window(
        TITULO, recurso("ui/index.html"), js_api=api,
        width=940, height=720, min_size=(420, 560), background_color="#F8F8F8")

    def al_cerrar():
        if not api.estado_trabajo().get("activo"):
            return True
        que = {"copia": "una copia", "restauracion": "una restauración",
               "comprobacion": "una comprobación", "todos": "una copia"}[api.estado_trabajo()["tipo"]]
        if api._ventana.create_confirmation_dialog(
                TITULO, f"Hay {que} en marcha. ¿Cerrar y dejarla a medias?"):
            api.cancelar()
            return True
        return False

    api._ventana.events.closing += al_cerrar
    webview.start(gui="edgechromium")
    return 0


def main(argv):
    if argv[:1] == ["--desinstalar"]:
        return desinstalar("--credenciales" in argv)
    registro.activar(argv[0] if argv else "ventana")
    if argv[:1] == ["--copia"] and len(argv) == 2:
        return copia_programada(argv[1])
    if argv[:1] == ["--aviso"] and len(argv) == 2:
        avisar(argv[1])
        return 0
    if argv == ["--revisar"]:
        return revisar()
    return ventana()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

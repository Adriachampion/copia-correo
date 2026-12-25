"""Lo común a las ventanas de los dos programas."""
import sys
import winreg
from pathlib import Path
from urllib.parse import urlsplit


def recurso(ruta):
    """Dentro del .exe, PyInstaller descomprime los archivos en _MEIPASS."""
    return str(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / ruta)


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


def solo_la_interfaz(ventana):
    """La ventana no sale de sus propias pantallas, pase lo que pase dentro."""
    propia = urlsplit(ventana.real_url)[:2]

    def al_navegar(_, args):
        if urlsplit(str(args.Uri))[:2] != propia:
            args.Cancel = True

    ventana.native.webview.NavigationStarting += al_navegar

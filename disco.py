"""Preguntar a una carpeta de red que no está bloquea decenas de segundos.

Aquí se pregunta en un hilo aparte y se espera solo lo justo. Mientras no conteste,
las siguientes consultas no esperan nada; cuando vuelve, se nota en la siguiente.
"""
import os
import threading
import time

ESPERA = 1.0     # lo más que puede tardar una pantalla por una carpeta que no está
VIGENCIA = 10.0  # cuánto vale una respuesta antes de volver a preguntar
_SONDAS = {}     # raíz -> la última pregunta
_CERROJO = threading.Lock()


def _preguntar(raiz):
    os.stat(raiz)


class _Sonda:
    def __init__(self, raiz, anterior):
        self.inicio, self.fin, self.esta = time.monotonic(), 0.0, False
        self.fallaba = anterior is False
        self.listo = threading.Event()
        threading.Thread(target=self._mirar, args=(raiz,), daemon=True).start()

    def _mirar(self, raiz):
        try:
            _preguntar(raiz)
            self.esta = True
        except PermissionError:  # está, aunque no deje mirar
            self.esta = True
        except OSError:
            self.esta = False
        self.fin = time.monotonic()
        self.listo.set()


def responde(carpeta, espera=ESPERA):
    """¿Se puede preguntar por esa carpeta sin quedarse colgado? Se mira su unidad
    o su carpeta compartida: la carpeta en sí puede no existir todavía."""
    raiz = os.path.splitdrive(os.path.abspath(str(carpeta)))[0] + os.sep
    clave = raiz.casefold()
    with _CERROJO:
        sonda = _SONDAS.get(clave)
        if not sonda or (sonda.listo.is_set() and time.monotonic() - sonda.fin > VIGENCIA):
            anterior = sonda.esta if sonda else None
            sonda = _SONDAS[clave] = _Sonda(raiz, anterior)
    if not sonda.fallaba:
        sonda.listo.wait(max(0.0, espera - (time.monotonic() - sonda.inicio)))
    return sonda.listo.is_set() and sonda.esta

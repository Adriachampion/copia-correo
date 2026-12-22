"""Contraseñas en el Administrador de credenciales de Windows (cifradas por usuario)."""
import ctypes
from ctypes import wintypes

GENERICA = 1
EN_ESTE_EQUIPO = 2
NO_EXISTE = 1168


class CREDENTIAL(ctypes.Structure):
    _fields_ = [
        ("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
        ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
        ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
        ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
        ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
        ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR),
    ]


def _api():
    return ctypes.WinDLL("advapi32", use_last_error=True)


def _destino(servidor, cuenta):
    return f"copia-correo:{servidor}:{cuenta}"


def guardar(servidor, cuenta, clave):
    datos = clave.encode("utf-16-le")
    blob = (ctypes.c_ubyte * len(datos)).from_buffer_copy(datos)
    cred = CREDENTIAL(Type=GENERICA, TargetName=_destino(servidor, cuenta),
                      CredentialBlobSize=len(datos), CredentialBlob=blob,
                      Persist=EN_ESTE_EQUIPO, UserName=cuenta)
    if not _api().CredWriteW(ctypes.byref(cred), 0):
        raise ctypes.WinError(ctypes.get_last_error())


def leer(servidor, cuenta):
    """La contraseña guardada, o None."""
    api = _api()
    puntero = ctypes.POINTER(CREDENTIAL)()
    if not api.CredReadW(_destino(servidor, cuenta), GENERICA, 0, ctypes.byref(puntero)):
        if ctypes.get_last_error() == NO_EXISTE:
            return None
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        cred = puntero.contents
        return ctypes.string_at(cred.CredentialBlob, cred.CredentialBlobSize).decode("utf-16-le")
    finally:
        api.CredFree(puntero)


def borrar(servidor, cuenta):
    """True si había algo que borrar."""
    if _api().CredDeleteW(_destino(servidor, cuenta), GENERICA, 0):
        return True
    if ctypes.get_last_error() == NO_EXISTE:
        return False
    raise ctypes.WinError(ctypes.get_last_error())

"""Publicación atómica del índice FTS5 y estado de copia en el NAS.

- Solo el equipo archivador escribe ``indice.sqlite.gz``, ``indice.json`` y ``estado.json``.
- Los equipos lectores nunca abren el SQLite sobre SMB: descargan el archivo comprimido
  una sola vez, verifican su SHA-256 y lo guardan en local para seguir actualizando
  de forma incremental.
"""
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

import copia_correo as cc
import indice

NOMBRE_GZ = "indice.sqlite.gz"
NOMBRE_MANIFIESTO = "indice.json"
NOMBRE_ESTADO = "estado.json"
BLOQUE = 1024 * 1024


def _sha256_archivo(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        while chunk := f.read(BLOQUE):
            h.update(chunk)
    return h.hexdigest()


def _reemplazo_atomico(temporal, destino):
    os.replace(str(temporal), str(destino))


def leer_manifiesto(origen):
    ruta = Path(origen) / NOMBRE_MANIFIESTO
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else None
    except (OSError, ValueError):
        return None


def leer_estado(origen):
    ruta = Path(origen) / NOMBRE_ESTADO
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else None
    except (OSError, ValueError):
        return None


def publicar_estado(origen, correo="", ultima_copia_ok=None, ultimo_error=None,
                    correos=None, bytes_archivo=None, carpetas=None,
                    indice_fecha=None):
    """Actualiza atómicamente estado.json en la carpeta del buzón del NAS."""
    origen = Path(origen)
    actual = leer_estado(origen) or {}
    estado = {
        "correo": correo or actual.get("correo") or origen.name,
        "ultima_copia_ok": actual.get("ultima_copia_ok", "") if ultima_copia_ok is None else ultima_copia_ok,
        "ultimo_error": actual.get("ultimo_error", "") if ultimo_error is None else ultimo_error,
        "correos": actual.get("correos", 0) if correos is None else int(correos),
        "bytes_archivo": actual.get("bytes_archivo", 0) if bytes_archivo is None else int(bytes_archivo),
        "carpetas": actual.get("carpetas", 0) if carpetas is None else int(carpetas),
        "indice_fecha": actual.get("indice_fecha", "") if indice_fecha is None else indice_fecha,
        "actualizado": datetime.now().isoformat(timespec="seconds"),
    }
    cc.escribir_json(origen / NOMBRE_ESTADO, estado)
    return estado


def publicar_indice(origen, ruta_db=None, correo=""):
    """Genera una instantánea consistente del índice FTS5 y la publica en el NAS."""
    origen = Path(origen)
    ruta_db = Path(ruta_db) if ruta_db is not None else indice.ruta_indice(origen)
    indice.actualizar(origen, ruta_db=ruta_db)
    stats = indice.estadisticas(ruta_db)

    tmp_dir = Path(tempfile.mkdtemp(prefix="copia_pub_"))
    try:
        snap = tmp_dir / "snapshot.sqlite"
        src = sqlite3.connect(str(ruta_db), timeout=30)
        dst = sqlite3.connect(str(snap))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

        sha_sqlite = _sha256_archivo(snap)
        bytes_sqlite = snap.stat().st_size

        # Escribir .gz en el mismo directorio de destino para poder hacer os.replace atómico
        tmp_gz_fd, tmp_gz_name = tempfile.mkstemp(prefix=".indice.", suffix=".gz.tmp", dir=str(origen))
        os.close(tmp_gz_fd)
        tmp_gz = Path(tmp_gz_name)
        try:
            with open(snap, "rb") as entrada, open(tmp_gz, "wb") as salida:
                with gzip.GzipFile(filename="", mode="wb", fileobj=salida, mtime=0) as gz:
                    while chunk := entrada.read(BLOQUE):
                        gz.write(chunk)
            sha_gz = _sha256_archivo(tmp_gz)
            bytes_gz = tmp_gz.stat().st_size
            _reemplazo_atomico(tmp_gz, origen / NOMBRE_GZ)
        except Exception:
            try:
                tmp_gz.unlink()
            except OSError:
                pass
            raise

        ahora = datetime.now().isoformat(timespec="seconds")
        manifiesto = {
            "version": indice.VERSION_ESQUEMA,
            "creado": ahora,
            "correos": stats["correos"],
            "carpetas": stats["carpetas"],
            "bytes_archivo": stats["bytes_archivo"],
            "bytes_sqlite": bytes_sqlite,
            "bytes_gz": bytes_gz,
            "sha256_gz": sha_gz,
            "sha256_sqlite": sha_sqlite,
        }
        cc.escribir_json(origen / NOMBRE_MANIFIESTO, manifiesto)
        publicar_estado(
            origen,
            correo=correo,
            correos=stats["correos"],
            bytes_archivo=stats["bytes_archivo"],
            carpetas=stats["carpetas"],
            indice_fecha=ahora,
        )
        return manifiesto
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def descargar_indice(origen, ruta_db=None, forzar=False):
    """Descarga el índice comprimido del NAS si no existe copia local (o si forzar=True)."""
    origen = Path(origen)
    ruta_db = Path(ruta_db) if ruta_db is not None else indice.ruta_indice(origen)
    manifiesto = leer_manifiesto(origen)
    if not manifiesto:
        return {"descargado": False, "motivo": "sin_manifiesto"}
    if int(manifiesto.get("version") or 0) != indice.VERSION_ESQUEMA:
        return {"descargado": False, "motivo": "version_incompatible"}
    if ruta_db.exists() and not forzar:
        try:
            con = sqlite3.connect(str(ruta_db), timeout=10)
            try:
                row = con.execute("SELECT valor FROM meta WHERE clave = 'version'").fetchone()
                if row and int(row[0]) == indice.VERSION_ESQUEMA:
                    return {"descargado": False, "motivo": "ya_existe"}
            finally:
                con.close()
        except (sqlite3.DatabaseError, ValueError, TypeError):
            pass

    ruta_gz = origen / NOMBRE_GZ
    if not ruta_gz.is_file():
        return {"descargado": False, "motivo": "sin_archivo"}

    ruta_db.parent.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix="copia_dl_"))
    try:
        local_gz = tmp_dir / NOMBRE_GZ
        local_db = tmp_dir / "indice.sqlite"
        h_gz = hashlib.sha256()
        with open(ruta_gz, "rb") as src, open(local_gz, "wb") as dst:
            while chunk := src.read(BLOQUE):
                h_gz.update(chunk)
                dst.write(chunk)
        esperado_gz = str(manifiesto.get("sha256_gz") or "")
        if esperado_gz and h_gz.hexdigest() != esperado_gz:
            return {"descargado": False, "motivo": "sha256_gz_invalido"}

        h_sql = hashlib.sha256()
        with gzip.open(local_gz, "rb") as src, open(local_db, "wb") as dst:
            while chunk := src.read(BLOQUE):
                h_sql.update(chunk)
                dst.write(chunk)
        esperado_sql = str(manifiesto.get("sha256_sqlite") or "")
        if esperado_sql and h_sql.hexdigest() != esperado_sql:
            return {"descargado": False, "motivo": "sha256_sqlite_invalido"}

        # Actualizar metadata local para que sepa su origen y la huella descargada
        con = sqlite3.connect(str(local_db), timeout=10)
        try:
            with con:
                con.execute(
                    "INSERT OR REPLACE INTO meta(clave, valor) VALUES ('origen', ?)",
                    (indice._ruta_canonica(origen),),
                )
                con.execute(
                    "INSERT OR REPLACE INTO meta(clave, valor) VALUES ('publicado_sha256', ?)",
                    (esperado_gz,),
                )
        finally:
            con.close()

        # Quitar -wal/-shm antiguos si los hubiera antes de reemplazar
        for sufijo in ("-wal", "-shm"):
            try:
                Path(f"{ruta_db}{sufijo}").unlink()
            except OSError:
                pass
        shutil.copyfile(str(local_db), str(ruta_db.with_suffix(".tmp")))
        _reemplazo_atomico(ruta_db.with_suffix(".tmp"), ruta_db)
        return {"descargado": True, "motivo": "ok", "manifiesto": manifiesto}
    except (OSError, gzip.BadGzipFile, sqlite3.DatabaseError) as error:
        return {"descargado": False, "motivo": str(error)}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def descubrir_buzones(raiz):
    """Lista las carpetas de buzón encontradas en una ruta del NAS."""
    raiz = Path(raiz)
    if not raiz.is_dir():
        return []
    candidatos = []
    if any(raiz.glob("*/carpeta.json")) or (raiz / NOMBRE_ESTADO).is_file():
        candidatos.append(raiz)
    else:
        try:
            hijos = sorted(p for p in raiz.iterdir() if p.is_dir())
        except OSError:
            hijos = []
        for hijo in hijos:
            if any(hijo.glob("*/carpeta.json")) or (hijo / NOMBRE_ESTADO).is_file():
                candidatos.append(hijo)
    salida = []
    for c in candidatos:
        estado = leer_estado(c)
        manifiesto = leer_manifiesto(c)
        correo = (estado or {}).get("correo") or c.name
        salida.append({
            "carpeta": str(c),
            "correo": correo,
            "estado": estado or {},
            "indice": manifiesto or {},
        })
    return salida

"""Índice SQLite FTS5 persistente y local para búsquedas rápidas en copias de correo.

- El índice se guarda en la carpeta de datos del equipo (nunca se abre en red/SMB).
- Se actualiza de forma incremental por firma de carpeta (solo lee los .eml nuevos).
- Los equipos lectores pueden descargar una instantánea preconstruida del NAS
  y seguir actualizando incrementalmente después.
"""
import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import buzones as bz
import copia_correo as cc

VERSION_ESQUEMA = 1
MAX_CUERPO = 500_000
_A_LA_BASURA = re.compile(
    r"(?i)(^|[./])(trash|papelera|deleted( items| messages)?|elementos eliminados|junk|spam)$"
)
_PALABRA = re.compile(r"[^\W_]+", re.UNICODE)

ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS carpetas (
    dir TEXT PRIMARY KEY,
    nombre TEXT NOT NULL,
    firma TEXT NOT NULL,
    basura INTEGER NOT NULL DEFAULT 0,
    total INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS correos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dir TEXT NOT NULL,
    clave TEXT NOT NULL,
    sha256 TEXT NOT NULL DEFAULT '',
    momento REAL NOT NULL DEFAULT 0,
    anio INTEGER NOT NULL DEFAULT 0,
    de TEXT NOT NULL DEFAULT '',
    para TEXT NOT NULL DEFAULT '',
    copia TEXT NOT NULL DEFAULT '',
    asunto TEXT NOT NULL DEFAULT '',
    adjuntos_nombres TEXT NOT NULL DEFAULT '',
    tiene_adjuntos INTEGER NOT NULL DEFAULT 0,
    tamano INTEGER NOT NULL DEFAULT 0,
    borrado INTEGER NOT NULL DEFAULT 0,
    presente INTEGER NOT NULL DEFAULT 1,
    leido INTEGER NOT NULL DEFAULT 0,
    destacado INTEGER NOT NULL DEFAULT 0,
    cuerpo TEXT NOT NULL DEFAULT '',
    UNIQUE(dir, clave)
);

CREATE INDEX IF NOT EXISTS idx_correos_dir ON correos(dir);
CREATE INDEX IF NOT EXISTS idx_correos_sha ON correos(sha256);
CREATE INDEX IF NOT EXISTS idx_correos_momento ON correos(momento DESC);
CREATE INDEX IF NOT EXISTS idx_correos_anio ON correos(anio);

CREATE VIRTUAL TABLE IF NOT EXISTS correos_fts USING fts5(
    de,
    para,
    copia,
    asunto,
    cuerpo,
    adjuntos_nombres,
    content='correos',
    content_rowid='id',
    tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS correos_ai AFTER INSERT ON correos BEGIN
    INSERT INTO correos_fts(rowid, de, para, copia, asunto, cuerpo, adjuntos_nombres)
    VALUES (new.id, new.de, new.para, new.copia, new.asunto, new.cuerpo, new.adjuntos_nombres);
END;

CREATE TRIGGER IF NOT EXISTS correos_ad AFTER DELETE ON correos BEGIN
    INSERT INTO correos_fts(correos_fts, rowid, de, para, copia, asunto, cuerpo, adjuntos_nombres)
    VALUES ('delete', old.id, old.de, old.para, old.copia, old.asunto, old.cuerpo, old.adjuntos_nombres);
END;

CREATE TRIGGER IF NOT EXISTS correos_au AFTER UPDATE OF de, para, copia, asunto, cuerpo, adjuntos_nombres ON correos BEGIN
    INSERT INTO correos_fts(correos_fts, rowid, de, para, copia, asunto, cuerpo, adjuntos_nombres)
    VALUES ('delete', old.id, old.de, old.para, old.copia, old.asunto, old.cuerpo, old.adjuntos_nombres);
    INSERT INTO correos_fts(rowid, de, para, copia, asunto, cuerpo, adjuntos_nombres)
    VALUES (new.id, new.de, new.para, new.copia, new.asunto, new.cuerpo, new.adjuntos_nombres);
END;
"""


def _ruta_canonica(origen):
    texto = os.path.normcase(os.path.abspath(str(origen)))
    return texto


def ruta_indice(origen):
    """Ruta del fichero SQLite local correspondiente a una carpeta de copia."""
    huella = hashlib.sha256(_ruta_canonica(origen).encode("utf-8")).hexdigest()[:24]
    carpeta = bz.carpeta_datos() / "Indices"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta / f"{huella}.sqlite"


def _firma_carpeta(carpeta):
    salida = []
    for ruta in (carpeta, carpeta / "indice.jsonl", carpeta / "presentes.json",
                 carpeta / "carpeta.json", carpeta / "marcas.json"):
        try:
            st = ruta.stat()
            salida.append((st.st_mtime_ns, st.st_size))
        except OSError:
            salida.append(None)
    return json.dumps(salida)


def _es_basura(meta):
    try:
        datos = json.loads(meta.read_text(encoding="utf-8"))
        nombre = cc.utf7_imap(str(datos.get("nombre_imap", "")))
        return datos.get("uso") in ("\\trash", "\\junk") or bool(_A_LA_BASURA.search(nombre))
    except (OSError, ValueError, AttributeError):
        return False


def _nombre_carpeta(meta):
    try:
        nombre = cc.utf7_imap(json.loads(meta.read_text(encoding="utf-8"))["nombre_imap"])
    except (OSError, ValueError, KeyError, TypeError):
        nombre = meta.parent.name
    return "Entrada" if nombre.upper() == "INBOX" else re.sub(r"(?i)^INBOX[./]", "", nombre)


def _leer_presentes(carpeta):
    try:
        datos = json.loads((carpeta / "presentes.json").read_text(encoding="utf-8"))
        return set(datos) if isinstance(datos, list) else None
    except (OSError, ValueError, TypeError):
        return None


def _leer_marcas(carpeta):
    try:
        datos = json.loads((carpeta / "marcas.json").read_text(encoding="utf-8"))
        return datos if isinstance(datos, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _conectar(ruta_db):
    ruta_db = Path(ruta_db)
    ruta_db.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(ruta_db), timeout=30)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.executescript(ESQUEMA)
        return con
    except Exception:
        try:
            con.close()
        except Exception:
            pass
        raise


def _version_db(con):
    row = con.execute("SELECT valor FROM meta WHERE clave = 'version'").fetchone()
    try:
        return int(row["valor"]) if row else 0
    except (ValueError, TypeError):
        return 0


def abrir_sano(ruta_db, origen=""):
    """Abre el SQLite; si está corrupto o con versión antigua, lo recrea vacío."""
    ruta_db = Path(ruta_db)
    for intento in range(2):
        con = None
        try:
            con = _conectar(ruta_db)
            version = _version_db(con)
            if version not in (0, VERSION_ESQUEMA):
                con.close()
                _borrar_db(ruta_db)
                continue
            if version == 0:
                with con:
                    con.execute("INSERT OR REPLACE INTO meta(clave, valor) VALUES ('version', ?)",
                                (str(VERSION_ESQUEMA),))
                    if origen:
                        con.execute("INSERT OR REPLACE INTO meta(clave, valor) VALUES ('origen', ?)",
                                    (_ruta_canonica(origen),))
            return con
        except sqlite3.DatabaseError:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
            if intento == 0:
                _borrar_db(ruta_db)
                continue
            raise


def _borrar_db(ruta_db):
    for sufijo in ("", "-wal", "-shm"):
        try:
            Path(f"{ruta_db}{sufijo}").unlink()
        except OSError:
            pass


def _extraer_mensaje(ruta_eml, ficha):
    """Lee cabeceras, cuerpo plano y nombres de adjuntos de un .eml."""
    import buscar as mod_buscar

    cab = ficha.get("cab") if isinstance(ficha.get("cab"), dict) else None
    crudo = None
    try:
        crudo = ruta_eml.read_bytes()
    except OSError:
        return None
    if cab is None:
        cab = cc.cabeceras(crudo[:128 * 1024])
    de = str(cab.get("de") or "")
    para = str(cab.get("para") or "")
    copia = str(cab.get("copia") or "")
    asunto = str(cab.get("asunto") or "")
    texto, adjuntos = "", []
    try:
        texto, adjuntos = mod_buscar._texto_de(crudo)
    except Exception:
        pass
    cuerpo = re.sub(r"\s+", " ", (texto or "")[:MAX_CUERPO]).strip()
    adj_nombres = " ".join(str(a) for a in adjuntos)
    return de, para, copia, asunto, cuerpo, adj_nombres, 1 if adjuntos else 0


def _reconciliar_borrados(con):
    """Marca como 'borrado' lo que ya no está presente ni en otra carpeta no-basura."""
    presentes_no_basura = {
        r[0] for r in con.execute(
            "SELECT DISTINCT c.sha256 FROM correos c "
            "JOIN carpetas f ON f.dir = c.dir "
            "WHERE c.presente = 1 AND f.basura = 0 AND c.sha256 != ''"
        )
    }
    con.execute("UPDATE correos SET borrado = 0 WHERE presente = 1")
    rows = con.execute("SELECT id, dir, sha256 FROM correos WHERE presente = 0").fetchall()
    # También comprobar copias presentes dentro de la misma carpeta
    presentes_por_dir = {}
    for dir_name, sha in con.execute(
        "SELECT DISTINCT dir, sha256 FROM correos WHERE presente = 1 AND sha256 != ''"
    ):
        presentes_por_dir.setdefault(dir_name, set()).add(sha)

    ids_borrados, ids_movidos = [], []
    for row in rows:
        sha = row["sha256"]
        if sha and (sha in presentes_no_basura or sha in presentes_por_dir.get(row["dir"], ())):
            ids_movidos.append((row["id"],))
        else:
            ids_borrados.append((row["id"],))
    if ids_movidos:
        con.executemany("UPDATE correos SET borrado = 0 WHERE id = ?", ids_movidos)
    if ids_borrados:
        con.executemany("UPDATE correos SET borrado = 1 WHERE id = ?", ids_borrados)


def actualizar(origen, ruta_db=None, vigente=lambda: True):
    """Actualiza incrementalmente el índice SQLite FTS5 de una carpeta de copia.

    Devuelve un resumen con carpetas actualizadas, correos nuevos y eliminados.
    """
    origen = Path(origen)
    ruta_db = Path(ruta_db) if ruta_db is not None else ruta_indice(origen)
    con = abrir_sano(ruta_db, origen)
    nuevos = eliminados = carpetas_tocadas = 0
    try:
        metas = sorted(origen.glob("*/carpeta.json"))
        dirs_disco = {m.parent.name for m in metas}
        guardadas = {
            r["dir"]: (r["firma"], r["basura"])
            for r in con.execute("SELECT dir, firma, basura FROM carpetas")
        }
        cambio_estructura = False

        # Eliminar carpetas que ya no existen en el origen
        quitadas = set(guardadas) - dirs_disco
        if quitadas:
            with con:
                for d in quitadas:
                    con.execute("DELETE FROM correos WHERE dir = ?", (d,))
                    con.execute("DELETE FROM carpetas WHERE dir = ?", (d,))
            cambio_estructura = True

        for meta in metas:
            if not vigente():
                break
            carpeta = meta.parent
            directorio = carpeta.name
            firma = _firma_carpeta(carpeta)
            basura = 1 if _es_basura(meta) else 0
            if guardadas.get(directorio) == (firma, basura):
                continue

            carpetas_tocadas += 1
            cambio_estructura = True
            nombre = _nombre_carpeta(meta)
            indice = cc.leer_indice(carpeta)
            presentes = _leer_presentes(carpeta)
            marcas = _leer_marcas(carpeta)
            try:
                estan = set(os.listdir(carpeta))
            except OSError:
                estan = set()

            existentes = {
                r["clave"]: (r["id"], r["sha256"], r["presente"], r["leido"], r["destacado"])
                for r in con.execute(
                    "SELECT id, clave, sha256, presente, leido, destacado FROM correos WHERE dir = ?",
                    (directorio,),
                )
            }
            claves_validas = set()
            a_insertar, a_actualizar_estado = [], []

            for clave, ficha in indice.items():
                if not vigente():
                    break
                if f"{clave}.eml" not in estan:
                    continue
                claves_validas.add(clave)
                sha = str(ficha.get("sha256") or "")
                presente = 1 if (presentes is None or clave in presentes) else 0
                flags = str(marcas.get(clave, ficha.get("flags", ""))).lower().split()
                leido = 1 if "\\seen" in flags else 0
                destacado = 1 if "\\flagged" in flags else 0

                actual = existentes.get(clave)
                if actual and actual[1] == sha:
                    if actual[2:] != (presente, leido, destacado):
                        a_actualizar_estado.append((presente, leido, destacado, actual[0]))
                    continue

                extraido = _extraer_mensaje(carpeta / f"{clave}.eml", ficha)
                if extraido is None:
                    continue
                de, para, copia, asunto, cuerpo, adj_nombres, tiene_adj = extraido
                momento = cc.instante(str(ficha.get("fecha", "")))
                momento = momento if isinstance(momento, float) else 0.0
                anio = time.localtime(momento).tm_year if momento > 0 else 0
                tamano = int(ficha.get("bytes") or 0)
                if actual:
                    a_borrar_clave = actual[0]
                    with con:
                        con.execute("DELETE FROM correos WHERE id = ?", (a_borrar_clave,))
                a_insertar.append((
                    directorio, clave, sha, momento, anio, de, para, copia, asunto,
                    adj_nombres, tiene_adj, tamano, 0, presente, leido, destacado, cuerpo,
                ))

            ids_quitar = [(v[0],) for k, v in existentes.items() if k not in claves_validas]
            with con:
                if ids_quitar:
                    con.executemany("DELETE FROM correos WHERE id = ?", ids_quitar)
                    eliminados += len(ids_quitar)
                if a_actualizar_estado:
                    con.executemany(
                        "UPDATE correos SET presente = ?, leido = ?, destacado = ? WHERE id = ?",
                        a_actualizar_estado,
                    )
                if a_insertar:
                    con.executemany(
                        "INSERT OR REPLACE INTO correos("
                        "dir, clave, sha256, momento, anio, de, para, copia, asunto, "
                        "adjuntos_nombres, tiene_adjuntos, tamano, borrado, presente, leido, destacado, cuerpo"
                        ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        a_insertar,
                    )
                    nuevos += len(a_insertar)
                if vigente():
                    con.execute(
                        "INSERT OR REPLACE INTO carpetas(dir, nombre, firma, basura, total) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (directorio, nombre, firma, basura, len(claves_validas)),
                    )

        if cambio_estructura and vigente():
            with con:
                _reconciliar_borrados(con)
                con.execute(
                    "INSERT OR REPLACE INTO meta(clave, valor) VALUES ('actualizado', ?)",
                    (datetime.now().isoformat(timespec="seconds"),),
                )
        return {
            "ruta": str(ruta_db),
            "carpetas": carpetas_tocadas,
            "nuevos": nuevos,
            "eliminados": eliminados,
        }
    finally:
        con.close()


def _consulta_fts(texto, dentro):
    """Convierte texto libre del usuario en una expresión FTS5 segura."""
    tokens = _PALABRA.findall(texto or "")
    if not tokens:
        return ""
    columnas = "{de para copia asunto cuerpo adjuntos_nombres}" if dentro else "{de para copia asunto}"
    return " AND ".join(f'{columnas}: "{t}"*' for t in tokens)


def consultar(origen, texto="", carpeta="", borrados=False, limite=100, dentro=False,
              vigente=lambda: True, adjuntos=False, anio=0, ruta_db=None,
              auto_actualizar=True):
    """Ejecuta una búsqueda sobre el índice FTS5 y devuelve el formato de buscar.buscar()."""
    origen = Path(origen)
    ruta_db = Path(ruta_db) if ruta_db is not None else ruta_indice(origen)
    if auto_actualizar:
        actualizar(origen, ruta_db=ruta_db, vigente=vigente)
    if not ruta_db.exists():
        return {"total": 0, "anios": [], "carpetas": [], "correos": []}

    con = abrir_sano(ruta_db, origen)
    try:
        carpetas_rows = con.execute(
            "SELECT dir, nombre FROM carpetas ORDER BY nombre COLLATE NOCASE"
        ).fetchall()
        nombres = {r["dir"]: r["nombre"] for r in carpetas_rows}

        # Conteo visible por carpeta (excluyendo movidos a otra carpeta)
        conteos_rows = con.execute(
            "SELECT dir, COUNT(*) AS n FROM correos "
            "WHERE presente = 1 OR borrado = 1 GROUP BY dir"
        ).fetchall()
        conteos = {r["dir"]: r["n"] for r in conteos_rows}
        carpetas_salida = [
            {"id": r["dir"], "nombre": r["nombre"], "n": conteos.get(r["dir"], 0)}
            for r in carpetas_rows
        ]

        # Años disponibles según filtro de carpeta y borrados
        where_base = ["(c.presente = 1 OR c.borrado = 1)"]
        params_base = []
        if carpeta:
            where_base.append("c.dir = ?")
            params_base.append(carpeta)
        if borrados:
            where_base.append("c.borrado = 1")
        anios_rows = con.execute(
            f"SELECT DISTINCT c.anio FROM correos c WHERE {' AND '.join(where_base)} AND c.anio > 0 "
            "ORDER BY c.anio DESC",
            params_base,
        ).fetchall()
        anios = [r["anio"] for r in anios_rows]

        where = list(where_base)
        params = list(params_base)
        if anio:
            where.append("c.anio = ?")
            params.append(int(anio))
        if adjuntos:
            where.append("c.tiene_adjuntos = 1")

        match = _consulta_fts(texto, dentro)
        if match:
            sql = (
                "SELECT c.dir, c.clave, c.sha256, c.momento, c.borrado, c.de, c.asunto "
                "FROM correos c JOIN correos_fts f ON f.rowid = c.id "
                f"WHERE correos_fts MATCH ? AND {' AND '.join(where)} "
                "ORDER BY c.momento DESC"
            )
            params_sql = [match] + params
        else:
            sql = (
                "SELECT c.dir, c.clave, c.sha256, c.momento, c.borrado, c.de, c.asunto "
                f"FROM correos c WHERE {' AND '.join(where)} "
                "ORDER BY c.momento DESC"
            )
            params_sql = params

        rows = con.execute(sql, params_sql).fetchall()

        # En búsqueda global, un borrado repetido (carpeta + papelera) sale una sola vez
        vistos_borrados = set()
        filtrados = []
        for r in rows:
            if not carpeta and r["borrado"] and r["sha256"]:
                if r["sha256"] in vistos_borrados:
                    continue
                vistos_borrados.add(r["sha256"])
            filtrados.append(r)

        total = len(filtrados)
        correos = [
            {
                "dir": r["dir"],
                "carpeta": nombres.get(r["dir"], r["dir"]),
                "clave": r["clave"],
                "borrado": bool(r["borrado"]),
                "fecha": datetime.fromtimestamp(r["momento"]).isoformat(timespec="minutes")
                if r["momento"] > 0 else "",
                "de": r["de"],
                "asunto": r["asunto"],
            }
            for r in filtrados[:limite]
        ]
        return {"total": total, "anios": anios, "carpetas": carpetas_salida, "correos": correos}
    finally:
        con.close()


def estadisticas(ruta_db):
    """Resumen ligero de un índice SQLite local."""
    con = sqlite3.connect(str(ruta_db), timeout=10)
    try:
        correos = con.execute("SELECT COUNT(*) FROM correos").fetchone()[0]
        carpetas = con.execute("SELECT COUNT(*) FROM carpetas").fetchone()[0]
        tamano = con.execute("SELECT COALESCE(SUM(tamano), 0) FROM correos").fetchone()[0]
        row = con.execute("SELECT valor FROM meta WHERE clave = 'actualizado'").fetchone()
        return {
            "correos": correos,
            "carpetas": carpetas,
            "bytes_archivo": tamano,
            "actualizado": row[0] if row else "",
        }
    finally:
        con.close()

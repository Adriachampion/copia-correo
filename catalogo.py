"""El índice que el programa de administración deja junto a cada copia para el de consulta.

Leer miles de .eml por una VPN tarda horas. El administrador publica en la carpeta de
la copia un solo archivo comprimido con remitentes, asuntos y texto; el programa de
consulta lo descarga una vez y busca en su equipo. Solo abre el .eml que se quiere leer.
"""
import ctypes
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path

import buscar
import buzones as bz
import copia_correo as cc

# cada versión con su nombre: quien esté descargando la anterior no impide publicar
NOMBRE = re.compile(r"catalogo-[0-9a-f]{12}\.db\.gz")
FICHA = "catalogo.json"
FORMATO = 1
CADA = 200            # correos leídos entre guardados: un corte no obliga a empezar de cero
CADUCA = 20           # segundos entre miradas a la ficha

ESQUEMA = """
CREATE TABLE IF NOT EXISTS textos(id TEXT PRIMARY KEY, de TEXT, para TEXT, copia TEXT,
    asunto TEXT, texto TEXT, adjuntos INTEGER);
CREATE TABLE IF NOT EXISTS correos(dir TEXT, clave TEXT, id TEXT, sha TEXT, momento REAL,
    borrado INTEGER, marcas TEXT, PRIMARY KEY(dir, clave));
CREATE TABLE IF NOT EXISTS carpetas(dir TEXT PRIMARY KEY);
"""


def de_red(ruta):
    """¿Está en una carpeta compartida? Vale también para las unidades con letra."""
    texto = str(ruta)
    if texto.startswith("\\\\?\\"):
        texto = texto[4:]
        if texto.startswith("UNC\\"):
            return True
    if texto.startswith("\\\\"):
        return True
    unidad = os.path.splitdrive(os.path.abspath(texto))[0]
    return bool(unidad) and ctypes.windll.kernel32.GetDriveTypeW(unidad + "\\") == 4


def _local(origen, que):
    ruta = os.path.abspath(origen)
    if ruta.startswith("\\\\?\\"):
        ruta = ("\\\\" + ruta[8:]) if ruta.startswith("\\\\?\\UNC\\") else ruta[4:]
    huella = hashlib.sha256(os.path.normcase(ruta).encode("utf-8")).hexdigest()[:24]
    carpeta = bz.carpeta_datos() / "catalogos"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta / f"{huella}{que}"


def leer_ficha(origen):
    try:
        ficha = json.loads((Path(origen) / FICHA).read_text(encoding="utf-8"))
        return ficha if isinstance(ficha, dict) else None
    except (OSError, ValueError):
        return None


def _sha(ruta):
    huella = hashlib.sha256()
    with open(ruta, "rb") as archivo:
        while trozo := archivo.read(1 << 20):
            huella.update(trozo)
    return huella.hexdigest()


def _del_correo(ruta):
    """(de, para, copia, asunto, texto, adjuntos) de un .eml, o None si no se puede leer."""
    try:
        crudo = ruta.read_bytes()
    except OSError:
        return None
    try:
        cabeceras = cc.cabeceras(crudo[:128 * 1024])
    except Exception:  # un correo roto no para el índice
        cabeceras = {}
    try:
        texto, adjuntos = buscar._texto_de(crudo)
    except Exception:
        texto, adjuntos = "", []
    return (*(str(cabeceras.get(c) or "") for c in ("de", "para", "copia", "asunto")),
            buscar._plano(" ".join([texto[:buscar.MAX_HTML], *adjuntos])), int(bool(adjuntos)))


def publicados(origen):
    """Los índices (y restos) que hay en esa carpeta."""
    return [r for r in Path(origen).glob("catalogo-*.db.gz*")
            if NOMBRE.fullmatch(r.name.removesuffix(".tmp"))]


def olvidar(origen):
    """Quita de este equipo lo que se guardó del índice de esa copia."""
    for que in (".pub", ".db", ".sha", ".gz.tmp", ".db.tmp"):
        try:
            _local(origen, que).unlink(missing_ok=True)
        except OSError:
            pass  # en uso: ya se quitará
    _ABIERTOS.pop(os.path.normcase(str(origen)), None)


def solo_las_de(origenes):
    """Borra lo guardado de cualquier copia que no esté en esa lista."""
    buenas = {_local(o, "").name for o in origenes}
    for resto in (bz.carpeta_datos() / "catalogos").glob("*"):
        if resto.name.split(".")[0] not in buenas:
            try:
                resto.unlink()
            except OSError:
                pass


def publicar(origen, datos, parar=None):
    """Deja en la copia el índice y su ficha («datos»: cómo está la copia). Solo se leen
    los correos que no estuvieran ya, y si no ha cambiado nada no se vuelve a subir."""
    origen = Path(origen)
    base = _local(origen, ".pub")
    try:
        with closing(sqlite3.connect(base)) as db:
            db.executescript(ESQUEMA)
    except sqlite3.DatabaseError:  # estropeado: se rehace
        base.unlink()
    with closing(sqlite3.connect(base)) as db, db:
        db.executescript(ESQUEMA)
        nuevos = 0
        hechos = {f[0] for f in db.execute("SELECT id FROM textos")}
        filas, carpetas = [], []
        for meta, _, mirar, estan in buscar._de_los_archivos(origen):
            directorio = meta.parent.name
            carpetas.append(directorio)
            try:
                marcas = dict(json.loads((meta.parent / "marcas.json").read_text(encoding="utf-8")))
            except (OSError, ValueError, TypeError):
                marcas = {}
            for clave, ficha, borrado in mirar:
                if f"{clave}.eml" not in estan:
                    continue
                sha = str(ficha.get("sha256") or "")
                ident = sha or f"{directorio}/{clave}"
                if ident not in hechos:
                    if parar and parar():
                        db.commit()
                        raise cc.Cancelado()
                    leido = _del_correo(meta.parent / f"{clave}.eml")
                    if leido is None:
                        continue
                    db.execute("INSERT INTO textos VALUES (?,?,?,?,?,?,?)", (ident, *leido))
                    hechos.add(ident)
                    nuevos += 1
                    if nuevos % CADA == 0:
                        db.commit()
                filas.append((directorio, clave, ident, sha, ficha["_cuando"], int(borrado),
                              str(marcas.get(clave, ficha.get("flags", "")))))
        db.execute("DELETE FROM correos")
        db.execute("DELETE FROM carpetas")
        db.executemany("INSERT INTO correos VALUES (?,?,?,?,?,?,?)", filas)
        db.executemany("INSERT INTO carpetas VALUES (?)", [(c,) for c in carpetas])
        db.execute("DELETE FROM textos WHERE id NOT IN (SELECT id FROM correos)")
    huella = hashlib.sha256(json.dumps([FORMATO, carpetas, sorted(filas)]).encode("utf-8")).hexdigest()
    anterior = leer_ficha(origen) or {}
    nombre = str(anterior.get("archivo") or "")
    ficha = {**datos, "formato": FORMATO, "huella": huella, "indexados": len(filas),
             "sha256": anterior.get("sha256", ""), "archivo": nombre}
    if anterior.get("huella") != huella or not (NOMBRE.fullmatch(nombre) and (origen / nombre).is_file()):
        with closing(sqlite3.connect(base)) as db:
            db.execute("VACUUM")  # lo borrado no debe viajar dentro del archivo
        nuevo = origen / f"catalogo-{huella[:12]}.db.gz.tmp"
        with open(base, "rb") as entrada, open(nuevo, "wb") as salida, \
                gzip.GzipFile(fileobj=salida, mode="wb", mtime=0, compresslevel=6) as z:
            shutil.copyfileobj(entrada, z, 1 << 20)
        ficha["sha256"], ficha["archivo"] = _sha(nuevo), nuevo.stem
        os.replace(nuevo, origen / ficha["archivo"])
    cc.escribir_json(origen / FICHA, ficha)
    for viejo in publicados(origen):
        if viejo.name != ficha["archivo"]:
            try:
                viejo.unlink()
            except OSError:
                pass  # alguien lo está descargando: la próxima vez
    return ficha


_ABIERTOS = {}  # origen -> (cuándo se miró, Catalogo o None)
_CANDADO = threading.Lock()  # la ventana pregunta desde varios hilos a la vez


def _ya_no_esta(origen):
    """Sin índice porque lo han quitado, no porque la red esté caída."""
    try:
        return FICHA not in os.listdir(origen)
    except FileNotFoundError:
        try:
            return Path(origen).name not in os.listdir(Path(origen).parent)
        except OSError:
            return False
    except OSError:
        return False


def abrir(origen):
    with _CANDADO:
        return _abrir(origen)


def _abrir(origen):
    """El índice publicado de esa copia, ya en este equipo. None si no hay ninguno."""
    clave = os.path.normcase(str(origen))
    visto = _ABIERTOS.get(clave)
    if visto and time.monotonic() - visto[0] < CADUCA:
        return visto[1]
    local, anotado = _local(origen, ".db"), _local(origen, ".sha")
    try:
        tengo = anotado.read_text(encoding="ascii") if local.is_file() else ""
    except OSError:
        tengo = ""
    ficha = leer_ficha(origen)
    if not ficha and tengo and _ya_no_esta(origen):
        olvidar(origen)
        tengo = ""
    if (ficha and ficha.get("formato") == FORMATO and ficha.get("sha256") != tengo
            and NOMBRE.fullmatch(str(ficha.get("archivo")))):
        comprimido, nuevo = _local(origen, ".gz.tmp"), _local(origen, ".db.tmp")
        try:
            shutil.copyfile(Path(origen) / ficha["archivo"], comprimido)
            if _sha(comprimido) == ficha.get("sha256"):  # a medio publicar: se deja para luego
                with gzip.open(comprimido, "rb") as entrada, open(nuevo, "wb") as salida:
                    shutil.copyfileobj(entrada, salida, 1 << 20)
                os.replace(nuevo, local)
                anotado.write_text(ficha["sha256"], encoding="ascii")
                tengo = ficha["sha256"]
        except (OSError, EOFError, gzip.BadGzipFile):
            pass  # sin red o a medias: vale el que hubiera
        finally:
            for resto in (comprimido, nuevo):
                try:
                    resto.unlink(missing_ok=True)
                except OSError:
                    pass
    catalogo = Catalogo(local) if tengo and local.is_file() else None
    _ABIERTOS[clave] = (time.monotonic(), catalogo)
    return catalogo


def _seguro(nombre):
    """Lo que venga del índice no puede salirse de la carpeta de la copia."""
    return bool(nombre) and not any(c in nombre for c in "\\/:") and nombre not in (".", "..")


class Catalogo:
    """Responde lo que «buscar» preguntaría a los archivos de la copia."""

    def __init__(self, ruta):
        self.ruta = ruta

    def _consulta(self, sql, datos=()):
        with closing(sqlite3.connect(self.ruta)) as db:
            return db.execute(sql, datos).fetchall()

    def carpetas(self, origen):
        # el mismo orden que al leer los archivos: Windows no distingue mayúsculas
        por_carpeta = {d: [] for d in sorted((d for d, in self._consulta("SELECT dir FROM carpetas")),
                                             key=str.lower) if _seguro(d)}
        for d, clave, sha, momento, borrado, marcas, de, para, copia, asunto in self._consulta(
                "SELECT c.dir, c.clave, c.sha, c.momento, c.borrado, c.marcas, t.de, t.para, t.copia,"
                " t.asunto FROM correos c JOIN textos t ON t.id = c.id"):
            if d in por_carpeta and _seguro(clave):
                ficha = {"sha256": sha or None, "_cuando": momento, "flags": marcas,
                         "cab": {"de": de, "para": para, "copia": copia, "asunto": asunto}}
                por_carpeta[d].append((clave, ficha, bool(borrado)))
        return [(origen / d / "carpeta.json", {k: f for k, f, _ in mirar}, mirar,
                 {f"{k}.eml" for k, _, _ in mirar}) for d, mirar in por_carpeta.items()]

    def textos(self, idents):
        marcas = ",".join("?" * len(idents))
        return dict(self._consulta(f"SELECT id, texto FROM textos WHERE id IN ({marcas})", idents))

    def con_adjuntos(self):
        return {i for i, in self._consulta("SELECT id FROM textos WHERE adjuntos = 1")}

    def tiene(self, carpeta, clave):
        return _seguro(carpeta) and _seguro(clave) and bool(self._consulta(
            "SELECT 1 FROM correos WHERE dir = ? AND clave = ?", (carpeta, clave)))

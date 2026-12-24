"""Pruebas del índice SQLite FTS5 persistente e incremental."""
import json
import os
import sqlite3
import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

import buscar
import copia_correo as cc
import indice


def _eml(de, para, asunto, cuerpo, fecha="05-Jan-2026 10:00:00 +0100", adjunto=None):
    m = EmailMessage()
    m["From"] = de
    m["To"] = para
    m["Subject"] = asunto
    m["Date"] = "Mon, 05 Jan 2026 10:00:00 +0100"
    m.set_content(cuerpo)
    if adjunto:
        nombre, datos = adjunto
        m.add_attachment(datos, maintype="application", subtype="octet-stream", filename=nombre)
    return m.as_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"), fecha


def _escribir_carpeta(raiz, dir_name, nombre_imap, mensajes, presentes=None, uso=""):
    import hashlib
    carpeta = raiz / dir_name
    carpeta.mkdir(parents=True, exist_ok=True)
    meta = {"nombre_imap": nombre_imap}
    if uso:
        meta["uso"] = uso
    (carpeta / "carpeta.json").write_text(json.dumps(meta), encoding="utf-8")
    lineas = []
    claves = []
    for i, (crudo, fecha) in enumerate(mensajes, 1):
        clave = f"7-{i}"
        (carpeta / f"{clave}.eml").write_bytes(crudo)
        sha = hashlib.sha256(crudo).hexdigest()
        lineas.append(json.dumps({
            "clave": clave, "bytes": len(crudo), "sha256": sha,
            "fecha": fecha, "flags": "\\Seen",
        }))
        claves.append(clave)
    (carpeta / "indice.jsonl").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    (carpeta / "presentes.json").write_text(
        json.dumps(claves if presentes is None else presentes), encoding="utf-8"
    )
    return carpeta


class IndiceFTS5(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="copia_indice_"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.datos = self.tmp / "datos"
        self.copia = self.tmp / "buzon@ejemplo.es"
        self.copia.mkdir()
        self.env = mock.patch.dict(os.environ, {"COPIA_CORREO_DATOS": str(self.datos)})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_indexa_busca_sin_acentos_adjuntos_y_anio(self):
        m1 = _eml("José Pérez <jose@ejemplo.es>", "ana@ejemplo.es",
                  "Presupuesto rotulación", "Texto secreto del contrato",
                  fecha="05-Jan-2025 10:00:00 +0100",
                  adjunto=("factura_enero.pdf", b"%PDF-1.4"))
        m2 = _eml("Marta <marta@ejemplo.es>", "ana@ejemplo.es",
                  "Reunión semanal", "Sin adjuntos aquí",
                  fecha="12-Feb-2026 09:00:00 +0100")
        _escribir_carpeta(self.copia, "INBOX_1", "INBOX", [m1, m2])

        # Cabecera sin acentos
        r = buscar.buscar(self.copia, texto="jose rotulacion")
        self.assertEqual(1, r["total"])
        self.assertEqual("Presupuesto rotulación", r["correos"][0]["asunto"])
        self.assertEqual([2026, 2025], r["anios"])

        # En el cuerpo solo aparece con dentro=True
        self.assertEqual(0, buscar.buscar(self.copia, texto="secreto")["total"])
        self.assertEqual(1, buscar.buscar(self.copia, texto="secreto", dentro=True)["total"])

        # Nombre de adjunto + filtro de adjuntos
        self.assertEqual(1, buscar.buscar(self.copia, texto="factura_enero", dentro=True)["total"])
        self.assertEqual(1, buscar.buscar(self.copia, adjuntos=True)["total"])

        # Filtro por año
        self.assertEqual(1, buscar.buscar(self.copia, anio=2025)["total"])
        self.assertEqual(1, buscar.buscar(self.copia, anio=2026)["total"])

    def test_actualizacion_incremental_no_relee_carpetas_iguales(self):
        m1 = _eml("a@x.es", "b@x.es", "Primero", "Uno")
        _escribir_carpeta(self.copia, "INBOX_1", "INBOX", [m1])
        res1 = indice.actualizar(self.copia)
        self.assertEqual((1, 1), (res1["carpetas"], res1["nuevos"]))

        # Segunda pasada sin cambios: 0 carpetas releídas
        res2 = indice.actualizar(self.copia)
        self.assertEqual((0, 0), (res2["carpetas"], res2["nuevos"]))

        # Añadir un correo nuevo: solo 1 nuevo insertado
        m2 = _eml("c@x.es", "b@x.es", "Segundo", "Dos")
        _escribir_carpeta(self.copia, "INBOX_1", "INBOX", [m1, m2])
        res3 = indice.actualizar(self.copia)
        self.assertEqual((1, 1), (res3["carpetas"], res3["nuevos"]))
        self.assertEqual(2, buscar.buscar(self.copia)["total"])

    def test_movido_no_cuenta_como_borrado(self):
        m1 = _eml("a@x.es", "b@x.es", "Movido", "Contenido")
        m2 = _eml("a@x.es", "b@x.es", "Eliminado", "Adios")
        _escribir_carpeta(self.copia, "INBOX_1", "INBOX", [m1, m2], presentes=[])
        _escribir_carpeta(self.copia, "Archivo_2", "INBOX.Archivo", [m1])

        borrados = buscar.buscar(self.copia, borrados=True)
        self.assertEqual(1, borrados["total"])
        self.assertEqual("Eliminado", borrados["correos"][0]["asunto"])

    def test_recuperacion_automatica_si_sqlite_corrupto(self):
        m1 = _eml("a@x.es", "b@x.es", "Sano", "Todo bien")
        _escribir_carpeta(self.copia, "INBOX_1", "INBOX", [m1])
        ruta = indice.ruta_indice(self.copia)
        ruta.write_bytes(b"esto no es un archivo sqlite valido")

        r = buscar.buscar(self.copia, texto="Sano")
        self.assertEqual(1, r["total"])
        con = sqlite3.connect(str(ruta))
        try:
            self.assertEqual(1, con.execute("SELECT COUNT(*) FROM correos").fetchone()[0])
        finally:
            con.close()


if __name__ == "__main__":
    unittest.main()

"""Pruebas de publicación atómica, descarga verificada y estado.json en NAS."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import buscar
import indice
import indice_nas
from test_indice import _eml, _escribir_carpeta


class IndiceNAS(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="copia_nas_"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.nas = self.tmp / "nas"
        self.buzon = self.nas / "equipo@empresa.es"
        self.buzon.mkdir(parents=True)
        self.datos_admin = self.tmp / "datos_admin"
        self.datos_lector = self.tmp / "datos_lector"

    def test_publicar_descargar_y_delta_incremental(self):
        m1 = _eml("Ana <ana@empresa.es>", "equipo@empresa.es",
                  "Presupuesto inicial", "Detalle clave alpha")
        _escribir_carpeta(self.buzon, "INBOX_1", "INBOX", [m1])

        # Equipo archivador publica el índice en el NAS
        with mock.patch.dict(os.environ, {"COPIA_CORREO_DATOS": str(self.datos_admin)}):
            manifiesto = indice_nas.publicar_indice(self.buzon, correo="equipo@empresa.es")
            indice_nas.publicar_estado(
                self.buzon, correo="equipo@empresa.es",
                ultima_copia_ok="2026-12-24T10:00:00", ultimo_error="",
            )

        self.assertTrue((self.buzon / indice_nas.NOMBRE_GZ).is_file())
        self.assertTrue((self.buzon / indice_nas.NOMBRE_MANIFIESTO).is_file())
        self.assertTrue((self.buzon / indice_nas.NOMBRE_ESTADO).is_file())
        self.assertEqual(1, manifiesto["correos"])

        # Equipo lector nuevo: sin índice local, descarga automáticamente el .gz del NAS
        with mock.patch.dict(os.environ, {"COPIA_CORREO_DATOS": str(self.datos_lector)}):
            ruta_lector = indice.ruta_indice(self.buzon)
            self.assertFalse(ruta_lector.exists())
            r = buscar.buscar(self.buzon, texto="alpha", dentro=True)
            self.assertEqual(1, r["total"])
            self.assertTrue(ruta_lector.exists())

            # Si se vuelve a llamar descargar_indice sin forzar, no re-descarga
            dl = indice_nas.descargar_indice(self.buzon)
            self.assertEqual({"descargado": False, "motivo": "ya_existe"}, dl)

            # Llega un correo nuevo al NAS: el lector solo lee el incremental
            m2 = _eml("Luis <luis@empresa.es>", "equipo@empresa.es",
                      "Factura diciembre", "Detalle beta")
            _escribir_carpeta(self.buzon, "INBOX_1", "INBOX", [m1, m2])
            res_inc = indice.actualizar(self.buzon)
            self.assertEqual(1, res_inc["nuevos"])
            self.assertEqual(1, buscar.buscar(self.buzon, texto="beta", dentro=True)["total"])

    def test_descarga_rechaza_sha256_invalido(self):
        m1 = _eml("Ana <ana@empresa.es>", "equipo@empresa.es", "Hola", "Mundo")
        _escribir_carpeta(self.buzon, "INBOX_1", "INBOX", [m1])
        with mock.patch.dict(os.environ, {"COPIA_CORREO_DATOS": str(self.datos_admin)}):
            indice_nas.publicar_indice(self.buzon)

        # Alterar el archivo comprimido en el NAS
        (self.buzon / indice_nas.NOMBRE_GZ).write_bytes(b"corrupto")

        with mock.patch.dict(os.environ, {"COPIA_CORREO_DATOS": str(self.datos_lector)}):
            res = indice_nas.descargar_indice(self.buzon)
            self.assertFalse(res["descargado"])
            self.assertEqual("sha256_gz_invalido", res["motivo"])
            self.assertFalse(indice.ruta_indice(self.buzon).exists())

    def test_descubrir_buzones_lee_estado_json(self):
        _escribir_carpeta(self.buzon, "INBOX_1", "INBOX",
                          [_eml("a@x.es", "b@x.es", "Asunto", "Cuerpo")])
        with mock.patch.dict(os.environ, {"COPIA_CORREO_DATOS": str(self.datos_admin)}):
            indice_nas.publicar_indice(self.buzon, correo="equipo@empresa.es")
            indice_nas.publicar_estado(
                self.buzon, correo="equipo@empresa.es",
                ultima_copia_ok="2026-12-24T12:00:00", ultimo_error="",
            )
        hallados = indice_nas.descubrir_buzones(self.nas)
        self.assertEqual(1, len(hallados))
        self.assertEqual("equipo@empresa.es", hallados[0]["correo"])
        self.assertEqual("2026-12-24T12:00:00", hallados[0]["estado"]["ultima_copia_ok"])
        self.assertEqual(1, hallados[0]["indice"]["correos"])


if __name__ == "__main__":
    unittest.main()

"""Pruebas del modo Visor (solo lectura)."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import indice_nas
import visor_api
from test_indice import _eml, _escribir_carpeta


class ModoVisor(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="copia_visor_"))
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.datos_admin = self.tmp / "datos_admin"
        self.datos_visor = self.tmp / "datos_visor"
        self.nas = self.tmp / "nas"
        self.buzon = self.nas / "ventas@empresa.es"
        self.buzon.mkdir(parents=True)

        m1 = _eml("Cliente <cli@externo.es>", "ventas@empresa.es",
                  "Pedido urgente", "Necesitamos 10 unidades",
                  adjunto=("pedido.txt", b"10 unidades"))
        _escribir_carpeta(self.buzon, "INBOX_1", "INBOX", [m1])
        with mock.patch.dict(os.environ, {"COPIA_CORREO_DATOS": str(self.datos_admin)}):
            indice_nas.publicar_indice(self.buzon, correo="ventas@empresa.es")
            indice_nas.publicar_estado(
                self.buzon, correo="ventas@empresa.es",
                ultima_copia_ok="2026-12-24T15:00:00", ultimo_error="",
            )

        self.env = mock.patch.dict(os.environ, {"COPIA_CORREO_DATOS": str(self.datos_visor)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.api = visor_api.VisorApi()

    def test_no_expone_metodos_de_escritura_ni_imap(self):
        nombres = {fn.__name__ for fn in visor_api.publicos(self.api)}
        prohibidos = {
            "alta", "ajustes", "quitar", "copiar", "copiar_todos",
            "hacer_copia", "liberar", "limpiar", "restaurar", "mover_copia",
        }
        self.assertEqual(set(), nombres & prohibidos)

    def test_observar_carpeta_estado_busqueda_y_lectura(self):
        r0 = self.api.inicio()
        self.assertEqual("visor", r0["modo"])
        self.assertEqual([], r0["buzones"])

        r1 = self.api.anadir_carpeta(str(self.nas))
        self.assertEqual(1, len(r1["buzones"]))
        self.assertEqual("ventas@empresa.es", r1["buzones"][0]["correo"])
        self.assertEqual("2026-12-24T15:00:00", r1["buzones"][0]["estado"]["ultima_copia_ok"])

        # Buscar en todos los buzones observados (descarga automática del índice del NAS)
        busq = self.api.buscar_todo({"texto": "unidades", "dentro": True})
        self.assertEqual(1, busq["total"])
        item = busq["correos"][0]
        self.assertEqual("ventas@empresa.es", item["buzon"])

        # Abrir correo
        msg = self.api.ver({"carpeta": item["origen"], "dir": item["dir"], "clave": item["clave"]})
        self.assertIn("10 unidades", msg["texto"])
        self.assertEqual(1, len(msg["adjuntos"]))

        # Guardar adjunto
        dest = self.tmp / "salida"
        dest.mkdir()
        g = self.api.guardar_adjunto(
            {"carpeta": item["origen"], "dir": item["dir"], "clave": item["clave"], "n": 0},
            destino=str(dest),
        )
        self.assertTrue(Path(g["archivo"]).is_file())

        # Quitar carpeta observada no borra los archivos del NAS
        r2 = self.api.quitar_carpeta(str(self.nas))
        self.assertEqual([], r2["carpetas"])
        self.assertTrue(self.buzon.is_dir())


if __name__ == "__main__":
    unittest.main()

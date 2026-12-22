"""Lo que salió de la mesa redonda: fallos serios, buscar en la copia y copiar todos."""
import json
import unittest

import buscar
import buzones as bz
import copia_correo as cc
import test_app
from test_copia_correo import FECHA, correo

HTML = (b"Message-ID: <h@x>\r\nFrom: =?utf-8?q?Jos=C3=A9?= <jose@ejemplo.es>\r\n"
        b"Subject: Presupuesto rotulaci=?utf-8?q?=C3=B3?=n\r\nContent-Type: text/html\r\n\r\n"
        b"<html><head><title>no</title></head><body><script>alert(1)</script><p>Hola &amp; adios</p>"
        b"<img src=http://rastreo/x.png></body></html>\r\n")


class Servidores(unittest.TestCase):
    def test_la_clave_de_un_dominio_ajeno_no_va_a_thebits(self):
        ips = {bz.SERVIDOR_THEBITS: "1.1.1.1", "mail.ajeno.es": "2.2.2.2"}
        lista = bz.candidatos("a@ajeno.es", "otro", ip=lambda s: ips.get(s, ""))
        self.assertNotIn(bz.SERVIDOR_THEBITS, lista)
        self.assertEqual("ajeno-es.correoseguro.dinaserver.com", lista[0])

    def test_un_dominio_alojado_con_nosotros_va_primero_a_thebits(self):
        ips = {bz.SERVIDOR_THEBITS: "1.1.1.1", "mail.nuestro.es": "1.1.1.1"}
        lista = bz.candidatos("a@nuestro.es", "otro", ip=lambda s: ips.get(s, ""))
        self.assertEqual(bz.SERVIDOR_THEBITS, lista[0])

    def test_sin_dns_no_se_prueba_thebits(self):
        self.assertNotIn(bz.SERVIDOR_THEBITS, bz.candidatos("a@b.es", "otro", ip=lambda s: ""))


class Copia(test_app.Aplicacion):
    def carpeta(self, ident):
        return bz.carpeta_de(bz.buscar(ident))

    def entrada(self, ident):
        return next(self.carpeta(ident).glob("INBOX*"))

    def copiado(self, *mensajes):
        if mensajes:
            self.servidor.carpetas["INBOX"] = [(m, "", FECHA) for m in mensajes]
        ident = self.alta()
        self.copiar(ident)
        return ident

    def copiar(self, ident):
        self.assertEqual({}, self.api.copiar(ident))
        return self.esperar()

    def restaurar(self, ident, **mas):
        r = self.api.restaurar({"carpeta": str(self.carpeta(ident)), "correo": "ana@empresa.com",
                                "clave": "x", **mas})
        self.assertEqual({}, r, r)
        return self.esperar()

    def test_un_correo_vacio_o_cortado_no_sale_verificado(self):
        original = self.servidor.RequestHandlerClass

        class Corta(original):
            def setup(self):
                super().setup()
                escribir = self.wfile.write
                self.wfile.write = lambda d: escribir(
                    b"* 1 FETCH (UID 1 BODY[] {0}\r\n)\r\n"
                    if d.startswith(b"* 1 FETCH (UID 1 BODY[] {") and b"cuerpo 1" in d else d)

        self.servidor.RequestHandlerClass = Corta
        ident = self.alta()
        resultado = self.copiar(ident)
        self.assertNotEqual("bien", resultado["estado"])
        self.assertEqual(1, resultado["faltan"])

    def test_mismas_cabeceras_y_distinto_contenido_se_restaura(self):
        base = b"Message-ID: <r@x>\r\nSubject: igual\r\n\r\n"
        ident = self.copiado(base + b"version B, mucho mas larga " * 20)
        self.servidor.carpetas["INBOX"] = [(base + b"version A", "", FECHA)]
        self.assertEqual(1, self.restaurar(ident)["subidos"])

    def test_nada_vuelve_marcado_como_borrado(self):
        self.servidor.carpetas["INBOX"] = [(correo(1), "\\Seen \\Deleted", FECHA)]
        ident = self.alta()
        self.copiar(ident)
        self.servidor.carpetas["INBOX"] = []
        self.restaurar(ident)
        self.assertEqual("\\Seen", self.servidor.carpetas["INBOX"][0][1])

    def test_copia_parada_a_medias_anota_lo_que_bajo(self):
        ident = self.copiado(correo(1))
        self.servidor.carpetas["INBOX"] += [(correo(n), "", FECHA) for n in range(2, 60)]
        llamadas = []
        destino = self.carpeta(ident)
        sesion = cc.Buzon("x", 993, "a", "b", conexion=self.conectar)
        self.addCleanup(sesion.cerrar)
        with self.assertRaises(cc.Cancelado):
            cc.copiar_buzon(sesion, destino, aviso=lambda t: None,
                            parar=lambda: len(llamadas) > 20 or llamadas.append(1))
        entrada = self.entrada(ident)
        presentes = json.loads((entrada / "presentes.json").read_text(encoding="utf-8"))
        self.assertGreater(len(presentes), 1)
        self.assertEqual(len(presentes), len(cc.leer_indice(entrada)))

    def test_buscar_por_palabras_sin_acentos_y_solo_borrados(self):
        ident = self.copiado(HTML, correo(2))
        carpeta = str(self.carpeta(ident))
        r = self.api.buscar({"carpeta": carpeta, "texto": "jose rotulacion"})
        self.assertEqual((1, "Presupuesto rotulación"), (r["total"], r["correos"][0]["asunto"]))
        self.assertEqual(0, self.api.buscar({"carpeta": carpeta, "borrados": True})["total"])
        del self.servidor.carpetas["INBOX"][0]
        self.copiar(ident)
        self.assertEqual(1, self.api.buscar({"carpeta": carpeta, "borrados": True})["total"])

    def test_ver_un_correo_solo_da_texto(self):
        ident = self.copiado(HTML)
        carpeta = str(self.carpeta(ident))
        m = self.api.buscar({"carpeta": carpeta})["correos"][0]
        c = self.api.ver({"carpeta": carpeta, "dir": m["dir"], "clave": m["clave"]})
        self.assertEqual("Hola & adios", c["texto"])

    def test_no_se_lee_nada_que_no_este_en_la_copia(self):
        ident = self.copiado(correo(1))
        origen = self.carpeta(ident)
        entrada = self.entrada(ident).name
        for carpeta, clave in ((entrada, "../resumen"), ("..", "7-1"), (entrada, "7-999")):
            self.assertIsNone(buscar.archivo(origen, carpeta, clave))

    def test_restaurar_solo_los_elegidos(self):
        ident = self.copiado(correo(1), correo(2), correo(3))
        m = self.api.buscar({"carpeta": str(self.carpeta(ident)), "texto": "m2"})["correos"][0]
        self.servidor.carpetas["INBOX"] = []
        r = self.restaurar(ident, solo=[{"dir": m["dir"], "clave": m["clave"]}])
        self.assertEqual(1, r["subidos"])
        self.assertIn(b"cuerpo 2", self.servidor.carpetas["INBOX"][0][0])

    def test_restaurar_una_carpeta_entera(self):
        ident = self.copiado(correo(1), correo(2))
        self.servidor.carpetas["INBOX"] = []
        r = self.restaurar(ident, solo=[{"dir": self.entrada(ident).name}])
        self.assertEqual(2, r["subidos"])

    def test_copiar_todos(self):
        self.alta()
        self.alta(correo="bea@empresa.com")
        self.assertEqual({}, self.api.copiar_todos())
        r = self.esperar()
        self.assertEqual(("bien", 2), (r["estado"], len(r["buzones"])))


# las pruebas heredadas ya se pasan en test_app.py
for nombre in [n for n in dir(test_app.Aplicacion) if n.startswith("test_")]:
    setattr(Copia, nombre, None)

if __name__ == "__main__":
    unittest.main()

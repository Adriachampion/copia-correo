"""Los errores que solo se ven en la ventana: la abre de verdad (WebView2) con datos
de mentira y la maneja. Números del informe. COPIA_UI permite probar otra versión."""
import json
import os
import time
import unittest
from pathlib import Path

UI = Path(os.environ.get("COPIA_UI") or Path(__file__).with_name("ui"))
CLAVE_MALA = "El usuario o la contraseña no son correctos para mail.mitienda.es."


class Falsa:
    """Hace de app_api.Api: contesta lo que cada escena necesita."""

    def __init__(self):
        self.escena({})

    def escena(self, cambios):
        self.buzones, self.trabajo = [], {"activo": False}
        for k, v in cambios.items():
            setattr(self, k, v)

    def inicio(self):
        return {"buzones": self.buzones, "destino": r"C:\Copias de correo", "version": "x"}

    def estado_trabajo(self):
        return self.trabajo

    def en_la_nube(self, ruta):
        return False

    def detectar(self, correo):
        return "otro"

    def copiar(self, ident, clave=""):
        return {"falta_clave": True}

    def mirar_copia(self, carpeta):
        return {"carpeta": carpeta, "correo": "a@b.c", "hay_ultima": True, "ultima": 5, "todo": 6}

    def buscar(self, datos):
        return {"total": 1, "carpetas": [{"id": "INBOX_1", "nombre": "Entrada", "n": 3}], "correos": [
            {"dir": "INBOX_1", "carpeta": "Entrada", "clave": "7-1", "borrado": True,
             "fecha": "2026-03-12T10:00", "de": "<img src=x onerror=alert(1)>", "asunto": "Factura"}]}

    def restaurar(self, datos):
        self.trabajo = {"activo": False, "tipo": "restauracion", "correo": datos["correo"],
                        "resultado": {"estado": "fallo", "problemas": ["No hay internet."]}}
        return {}


def buzon(estado="bien", **mas):
    ultima = {"estado": estado, "correos": 420 if estado == "bien" else 0, "problemas": [],
              "fecha": "2026-12-20T09:00:00"}
    ultima.update(mas.pop("ultima", {}))
    return {"id": "a1", "correo": "carmen@mitienda.es", "servidor": "mail.mitienda.es",
            "repetir": "no", "hora": "09:00", "recordar": True, "tiene_clave": True,
            "atrasado": False, "falta": False, "copiando": False, "guardados": 420,
            "carpeta": r"C:\Copias de correo\carmen@mitienda.es", "ultima": ultima,
            "ultima_correcta": "2026-12-20T09:00:00", **mas}


MALA = buzon("fallo", ultima={"problemas": [CLAVE_MALA], "clave_mal": True})
JS = """const q=s=>document.querySelector(s), todos=s=>[...document.querySelectorAll(s)];
const visible=e=>!!e && e.getClientRects().length>0;
const pulsa=texto=>todos('button').find(b=>visible(b) && b.textContent.trim().includes(texto)).click();
const escribe=(s,v)=>{const e=q(s); e.value=v; for (const t of ['input','change']) e.dispatchEvent(new Event(t,{bubbles:true}));};
"""


def escenas(falsa, mira, haz):
    def inicio(**cambios):
        falsa.escena(cambios)
        haz("document.querySelectorAll('dialog[open]').forEach(d=>d.close()); inicio()")

    def alta():
        inicio()
        haz("q('[data-accion=nuevo]').click()")

    r = {}
    inicio(buzones=[MALA])
    r["22"] = mira("q('h1').textContent")
    r["26"] = mira("[q('.tarjeta').textContent, todos('.tarjeta button').map(b=>b.textContent)]")
    haz("q('[data-accion=ajustes]').click()")
    r["30"] = mira("(()=>{const v=q('[data-accion=inicio]').getBoundingClientRect(), x=q('#quitar')"
                   ".getBoundingClientRect(); return [Math.abs(x.top-v.top), q('#quitar').className]})()")
    inicio(buzones=[buzon("interrumpida", tiene_clave=False)])
    haz("q('[data-accion=copiar]').click()")
    haz("q('#si-pregunta').click()")
    r["31"] = mira("q('#dlg-pregunta').open")
    r["32"] = mira("[q('#enviar-opinion').textContent, q('#escribir').textContent]")
    alta()
    haz("q('#abrir').click(); escribe('#correo','ana@yahoo.es')")
    r["25a"] = mira("visible(q('#sugerido'))")
    haz("escribe('#correo','ana@miempresa.com')")
    r["25b"] = mira("visible(q('#sugerido'))")
    haz("q('[data-accion=inicio]').click()")
    haz("q('[data-accion=nuevo]').click()")
    r["27"] = mira("q('#correo').value")
    def recuperar():
        inicio(buzones=[buzon()])
        haz("q('[data-accion=restaurar]').click()")
        haz("escribe('#correo','carmen@mitienda.es'); q('#otra-clave').click()")
        haz("escribe('#clave','nueva'); q('#devolver').requestSubmit()")

    recuperar()
    haz("q('#atras').click()")
    r["06"] = mira("[visible(q('#clave')), q('#clave').value]")
    inicio(buzones=[buzon()])
    haz("q('[data-accion=restaurar]').click()")
    haz("escribe('#correo','otro@mitienda.es'); escribe('#clave','nueva'); q('#devolver').requestSubmit()")
    haz("q('#si').click()")
    haz("q('#app .btn.naranja').click()")
    r["07"] = mira("q('#correo').value")
    inicio()
    haz("resultadoRestauracion({correo: 'a@b.c', resultado: {estado: 'bien', subidos: 0, omitidos: 5, fallos: 0}})")
    r["35"] = mira("q('h1').textContent")
    inicio(buzones=[buzon()])
    haz("q('[data-accion=buscar]').click()")
    haz("q('#correos input').click(); q('#recuperar').click()")
    r["busca"] = mira("[visible(q('#ojo')), visible(q('.opciones')), q('#devolver').textContent]")
    inicio(buzones=[buzon()])
    haz("q('[data-accion=buscar]').click()")
    r["html"] = mira("[todos('#correos img').length, q('#correos b').textContent]")
    falsa.escena({"buzones": [buzon(copiando=True)] * 12})
    haz("inicio()")
    haz("q('#app').scrollTop = 400; inicio(true)")
    r["scroll"] = mira("q('#app').scrollTop")
    return r


def recoger():
    import webview

    falsa, resultado = Falsa(), {}
    ventana = webview.create_window("prueba", str(UI / "index.html"), js_api=falsa,
                                    width=940, height=720)

    def haz(js):
        if js:
            ventana.evaluate_js("{" + JS + js + "}")
        time.sleep(0.6)

    def mira(js):
        return json.loads(ventana.evaluate_js("{" + JS + "JSON.stringify(" + js + ")}") or "null")

    def recorrer():
        try:
            time.sleep(3)
            resultado.update(escenas(falsa, mira, haz))
        except Exception as error:  # que la ventana se cierre siempre
            resultado["fallo"] = repr(error)
        finally:
            ventana.destroy()

    webview.start(recorrer, gui="edgechromium")
    return resultado


class Ventana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.r = recoger()
        except ImportError:
            raise unittest.SkipTest("sin pywebview") from None

    def visto(self, numero):
        self.assertIn(numero, self.r, self.r.get("fallo"))
        return self.r[numero]

    def test_los_elegidos_se_restauran_sin_preguntar_que(self):
        aviso, opciones, texto = self.visto("busca")
        self.assertEqual((False, False), (aviso, opciones))
        self.assertIn("1 correo elegido", texto)

    def test_las_cabeceras_de_un_correo_no_son_html(self):
        self.assertEqual([0, "<img src=x onerror=alert(1)>"], self.visto("html"))

    def test_el_refresco_no_sube_la_lista(self):
        self.assertGreater(self.visto("scroll"), 300)

    def test_35_sin_nada_que_recuperar_no_dice_que_ha_vuelto(self):
        self.assertNotIn("vuelto", self.visto("35"))

    def test_06_volver_no_pierde_la_contrasena_nueva(self):
        self.assertEqual([True, "nueva"], self.visto("06"))

    def test_07_volver_a_intentar_no_empieza_de_cero(self):
        self.assertEqual("otro@mitienda.es", self.visto("07"))

    def test_22_no_dice_a_salvo_si_la_copia_fallo(self):
        self.assertNotRegex(self.visto("22"), "a salvo|está guardado")

    def test_25_no_sugiere_dinahosting_a_un_yahoo(self):
        self.assertEqual((False, True), (self.visto("25a"), self.visto("25b")))

    def test_26_inicio_dice_por_que_fallo_y_como_arreglarlo(self):
        texto, botones = self.visto("26")
        self.assertIn(CLAVE_MALA, texto)
        self.assertIn("Cambiar contraseña", botones)

    def test_27_lo_escrito_no_se_pierde_al_volver(self):
        self.assertEqual("ana@miempresa.com", self.visto("27"))

    def test_30_quitar_lejos_de_volver(self):
        distancia, clase = self.visto("30")
        self.assertGreater(distancia, 100)
        self.assertIn("peligro", clase)

    def test_31_contrasena_vacia_no_cierra_el_aviso(self):
        self.assertTrue(self.visto("31"))

    def test_32_los_botones_dicen_que_abren_el_correo(self):
        for texto in self.visto("32"):
            self.assertIn("correo", texto)



if __name__ == "__main__":
    unittest.main()

"""El informe en PDF, con la marca de la app y sin depender de nada."""
import re
from datetime import date
from pathlib import Path

ANCHO, ALTO, MARGEN = 595, 842, 40  # A4 en puntos
PIE = 58  # hueco reservado abajo
WEB = "https://thebits.net"
AZUL, NARANJA = (.067, .133, .2), (1, .4, .267)
TINTA, GRIS, LINEA, FONDO = (.08, .08, .08), (.4, .4, .4), (.894, .894, .894), (.973, .973, .973)
BLANCO = (1, 1, 1)
ESTADOS = {"A salvo": ((.886, .937, .902), (.102, .498, .216)),
           "Por revisar": ((1, .918, .898), (.706, .22, .106))}
LOGO = Path(__file__).parent / "ui" / "logo.svg"
LOGO_ANCHO, LOGO_ALTO = 1052.65, 182.67


def _texto(t):
    crudo = str(t).replace("\r", " ").replace("\n", " ").encode("cp1252", "replace")
    return crudo.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _cortar(t, ancho, cuerpo):
    cabe = max(3, int(ancho / (cuerpo * 0.52)))
    t = str(t)
    return t if len(t) <= cabe else t[:cabe - 1] + "…"


def _trazo(d):
    """Un «d» de SVG (M, L, H, V, C, S y Z) en órdenes de PDF."""
    piezas = re.findall(r"[MmLlHhVvCcSsZz]|-?(?:\d+\.?\d*|\.\d+)", d)
    salida, x, y, inicio, control, orden, i = [], 0.0, 0.0, (0.0, 0.0), None, "M", 0

    def toma(n):
        nonlocal i
        valores = [float(v) for v in piezas[i:i + n]]
        i += n
        return valores

    while i < len(piezas):
        if piezas[i].isalpha():
            orden, i = piezas[i], i + 1
        tipo, rel = orden.upper(), orden.islower()
        bx, by = (x, y) if rel else (0.0, 0.0)
        if tipo == "Z":
            salida.append("h")
            (x, y), control = inicio, None
            continue
        if tipo in "ML":
            a, b = toma(2)
            x, y, control = a + bx, b + by, None
            salida.append(f"{x:.2f} {y:.2f} {'m' if tipo == 'M' else 'l'}")
            if tipo == "M":
                inicio, orden = (x, y), "l" if rel else "L"
        elif tipo in "HV":
            a = toma(1)[0]
            x, y, control = (a + bx, y, None) if tipo == "H" else (x, a + by, None)
            salida.append(f"{x:.2f} {y:.2f} l")
        else:
            v = toma(6 if tipo == "C" else 4)
            puntos = [(v[k] + bx, v[k + 1] + by) for k in range(0, len(v), 2)]
            if tipo == "S":  # el primer control es el reflejo del anterior
                puntos.insert(0, (2 * x - control[0], 2 * y - control[1]) if control else (x, y))
            control, (x, y) = puntos[1], puntos[2]
            salida.append(" ".join(f"{a:.2f} {b:.2f}" for a, b in puntos) + " c")
    return " ".join(salida)


def _logo(x, arriba, alto, color):
    """El logotipo de la app, en vectores. Vacío si no está el archivo."""
    try:
        svg = LOGO.read_text(encoding="utf-8")
    except OSError:
        return b""
    trazos = [_trazo(d) for d in re.findall(r'\sd="([^"]+)"', svg)]
    for r in re.findall(r"<rect[^>]*>", svg):
        a = {k: float(v) for k, v in re.findall(r'\s(x|y|width|height)="([\d.]+)"', r)}
        trazos.append(f"{a['x']} {a['y']} {a['width']} {a['height']} re")
    e = alto / LOGO_ALTO
    return (f"q {color[0]} {color[1]} {color[2]} rg {e:.5f} 0 0 {-e:.5f} {x} {arriba} cm "
            f"{' '.join(t + ' f' for t in trazos)} Q").encode("ascii")


class Documento:
    def __init__(self, producto="Thebits Mail Backup"):
        self.producto = producto
        self.paginas = []
        self._pagina()

    def _pagina(self):
        self.paginas.append([])
        self.y = ALTO - MARGEN

    def _sitio(self, alto):
        if self.y - alto < PIE:
            self._pagina()
            return True
        return False

    def _caja(self, x, y, ancho, alto, radio, color):
        r, k = min(radio, ancho / 2, alto / 2), .448
        d, a = x + ancho, y + alto
        self.paginas[-1].append((
            f"{color[0]} {color[1]} {color[2]} rg {x + r} {y} m {d - r} {y} l "
            f"{d - r * k} {y} {d} {y + r * k} {d} {y + r} c {d} {a - r} l "
            f"{d} {a - r * k} {d - r * k} {a} {d - r} {a} c {x + r} {a} l "
            f"{x + r * k} {a} {x} {a - r * k} {x} {a - r} c {x} {y + r} l "
            f"{x} {y + r * k} {x + r * k} {y} {x + r} {y} c f").encode("ascii"))

    def _pon(self, x, y, t, cuerpo=10, negrita=False, color=TINTA):
        self.paginas[-1].append(b"BT %.3f %.3f %.3f rg /F%d %d Tf %d %d Td (%s) Tj ET" % (
            *color, 2 if negrita else 1, cuerpo, int(x), int(y), _texto(t)))

    def banda(self, titulo, detalle):
        """La cabecera: logotipo, producto, de qué es el informe y la línea naranja."""
        base = ALTO - 132
        self._caja(0, base, ANCHO, 132, 0, AZUL)
        self._caja(0, base - 4, ANCHO, 4, 0, NARANJA)
        logo = _logo(MARGEN, ALTO - 28, 20, BLANCO)
        if logo:
            self.paginas[-1].append(logo)
        else:
            self._pon(MARGEN, ALTO - 44, "Thebits", 18, True, BLANCO)
        self._pon(ANCHO - MARGEN - 108, ALTO - 42, self.producto, 10, False, BLANCO)
        self._pon(MARGEN, base + 42, _cortar(titulo, ANCHO - 2 * MARGEN, 22), 22, True, BLANCO)
        self._pon(MARGEN, base + 22, _cortar(detalle, ANCHO - 2 * MARGEN, 10), 10, False, (.78, .82, .86))
        self.y = base - 24

    def tarjetas(self, cifras):
        """[(cifra, qué es)] en una fila."""
        hueco, alto = 10, 58
        ancho = (ANCHO - 2 * MARGEN - hueco * (len(cifras) - 1)) / len(cifras)
        self.y -= alto
        for n, (cifra, texto) in enumerate(cifras):
            x = MARGEN + n * (ancho + hueco)
            self._caja(x, self.y, ancho, alto, 12, FONDO)
            self._pon(x + 14, self.y + 28, cifra, 20, True, AZUL)
            self._pon(x + 14, self.y + 13, texto, 9, False, GRIS)
        self.y -= 18

    def tabla(self, titulos, anchos, filas):
        def cabecera():
            self.y -= 24
            self._caja(MARGEN, self.y, ANCHO - 2 * MARGEN, 24, 12, AZUL)
            x = MARGEN + 12
            for t, ancho in zip(titulos, anchos):
                self._pon(x, self.y + 9, t, 8, True, BLANCO)
                x += ancho

        self._sitio(52)
        cabecera()
        for fila in filas:
            if self._sitio(24):
                cabecera()
            self.y -= 24
            x = MARGEN + 12
            for celda, ancho in zip(fila, anchos):
                texto = _cortar(celda, ancho - 6, 9)
                if texto in ESTADOS:
                    fondo, tinta = ESTADOS[texto]
                    self._caja(x - 6, self.y + 5, len(texto) * 4.6 + 12, 15, 8, fondo)
                    self._pon(x, self.y + 9, texto, 8, True, tinta)
                else:
                    self._pon(x, self.y + 9, texto, 9)
                x += ancho
            self._caja(MARGEN, self.y, ANCHO - 2 * MARGEN, .6, 0, LINEA)
        self.y -= 14

    def linea(self, t, cuerpo=10, negrita=False, color=TINTA):
        """Un párrafo, partido por palabras."""
        cabe = int((ANCHO - 2 * MARGEN) / (cuerpo * 0.5))
        resto = str(t)
        while True:
            corte = len(resto) if len(resto) <= cabe else (resto.rfind(" ", 0, cabe) + 1 or cabe)
            self._sitio(int(cuerpo * 1.6))
            self.y -= int(cuerpo * 1.6)
            self._pon(MARGEN, self.y, resto[:corte].rstrip(), cuerpo, negrita, color)
            resto = resto[corte:]
            if not resto:
                return

    def salto(self, alto=8):
        self.y -= alto

    def datos(self):
        hojas_dibujadas, total = self.paginas, len(self.paginas)
        listas = []
        for n, contenido in enumerate(hojas_dibujadas, 1):
            self.paginas = [list(contenido)]  # el pie va sobre una copia de la hoja
            self._caja(MARGEN, 40, ANCHO - 2 * MARGEN, .6, 0, LINEA)
            self._pon(MARGEN, 26, f"© {date.today().year} Thebits Tech Solutions", 8, False, GRIS)
            self._pon(ANCHO / 2 - 24, 26, "thebits.net", 8, True, AZUL)
            self._pon(ANCHO - MARGEN - 52, 26, f"Página {n} de {total}", 8, False, GRIS)
            listas += self.paginas
        self.paginas = hojas_dibujadas
        objetos = [b"<< /Type /Catalog /Pages 2 0 R >>", None]
        for negrita in (b"Helvetica", b"Helvetica-Bold"):
            objetos.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s "
                           b"/Encoding /WinAnsiEncoding >>" % negrita)
        objetos.append(b"<< /Type /Annot /Subtype /Link /Border [0 0 0] /Rect [%d 22 %d 36] "
                       b"/A << /S /URI /URI (%s) >> >>"
                       % (ANCHO // 2 - 26, ANCHO // 2 + 30, WEB.encode("ascii")))
        enlace, hojas = len(objetos), []
        for contenido in listas:
            flujo = b"\n".join(contenido)
            objetos.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
                           b"/Annots [%d 0 R] "
                           b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>"
                           % (ANCHO, ALTO, len(objetos) + 2, enlace))
            hojas.append(len(objetos))
            objetos.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(flujo), flujo))
        objetos[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
            b" ".join(b"%d 0 R" % n for n in hojas), len(hojas))
        salida, sitios = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
        for n, objeto in enumerate(objetos, 1):
            sitios.append(len(salida))
            salida += b"%d 0 obj\n%s\nendobj\n" % (n, objeto)
        indice = len(salida)
        salida += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1)
        salida += b"".join(b"%010d 00000 n \n" % s for s in sitios)
        salida += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
            len(objetos) + 1, indice)
        return bytes(salida)

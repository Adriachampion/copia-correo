"""Un PDF sencillo, de texto y tablas, sin depender de nada."""

ANCHO, ALTO, MARGEN = 595, 842, 40  # A4 en puntos


def _texto(t):
    crudo = str(t).replace("\r", " ").replace("\n", " ").encode("cp1252", "replace")
    return crudo.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _cortar(t, ancho, cuerpo):
    cabe = max(3, int(ancho / (cuerpo * 0.52)))
    t = str(t)
    return t if len(t) <= cabe else t[:cabe - 1] + "…"


class Documento:
    def __init__(self):
        self.paginas = []
        self._pagina()

    def _pagina(self):
        self.paginas.append([])
        self.y = ALTO - MARGEN

    def _sitio(self, alto):
        if self.y - alto < MARGEN:
            self._pagina()
        self.y -= alto

    def _pon(self, x, t, cuerpo, negrita):
        self.paginas[-1].append(b"BT /F%d %d Tf %d %d Td (%s) Tj ET" % (
            2 if negrita else 1, cuerpo, x, int(self.y), _texto(t)))

    def linea(self, t, cuerpo=10, negrita=False):
        """Un párrafo, partido por palabras."""
        cabe = int((ANCHO - 2 * MARGEN) / (cuerpo * 0.5))
        resto = str(t)
        while True:
            corte = len(resto) if len(resto) <= cabe else (resto.rfind(" ", 0, cabe) + 1 or cabe)
            self._sitio(int(cuerpo * 1.6))
            self._pon(MARGEN, resto[:corte].rstrip(), cuerpo, negrita)
            resto = resto[corte:]
            if not resto:
                return

    def fila(self, celdas, anchos, negrita=False, cuerpo=9):
        self._sitio(16)
        x = MARGEN
        for celda, ancho in zip(celdas, anchos):
            self._pon(x, _cortar(celda, ancho - 4, cuerpo), cuerpo, negrita)
            x += ancho
        self.paginas[-1].append(b"0.85 G %d %d m %d %d l S 0 G" % (
            MARGEN, int(self.y) - 5, ANCHO - MARGEN, int(self.y) - 5))

    def salto(self, alto=8):
        self._sitio(alto)

    def datos(self):
        objetos = [b"<< /Type /Catalog /Pages 2 0 R >>", None]
        for negrita in (b"Helvetica", b"Helvetica-Bold"):
            objetos.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s "
                           b"/Encoding /WinAnsiEncoding >>" % negrita)
        hojas = []
        for contenido in self.paginas:
            flujo = b"\n".join(contenido)
            objetos.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents %d 0 R "
                           b"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> >>"
                           % (ANCHO, ALTO, len(objetos) + 2))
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

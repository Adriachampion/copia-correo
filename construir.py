"""Genera el instalador en dist/. Uso: .venv\\Scripts\\python construir.py

Necesita NSIS (nsis.sourceforge.io) descomprimido en herramientas/nsis/.
"""
import hashlib
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

from registro import VERSION

AQUI = Path(__file__).parent

LEEME = """Copia de correo {version}

Instalar
1. Haz doble clic en {setup}.
2. Si Windows muestra «Windows protegió su PC», pulsa «Más información» y
   «Ejecutar de todas formas». Sale porque el programa todavía no está firmado.
3. Ábrelo desde el icono del escritorio.

Probar
- Añade un buzón, pulsa «Crear copia» y espera a que ponga «verificada».
- Prueba «Comprobar copia» y «Buscar correos».
- Para probar «Restaurar», usa solo un correo de pruebas.
- Gmail necesita una «contraseña de aplicación». Microsoft (Outlook, Hotmail,
  Microsoft 365) todavía no funciona.

Si algo falla
Ayuda > Abrir el registro de errores, y manda registro.log a hola@thebits.net.
El registro no guarda contraseñas ni el contenido de los correos.

Desinstalar
Ajustes de Windows > Aplicaciones > Copia de correo. Las copias no se borran.

Comprobación del instalador (SHA-256)
{huella}
"""


def icono(ruta):
    """El símbolo de Thebits Tech Solutions: cuadrado dentro de cuadrado."""
    azul, blanco = b"\x11\x22\x33\xff", b"\xff\xff\xff\xff"

    def trozo(tipo, datos):
        return struct.pack(">I", len(datos)) + tipo + datos + struct.pack(">I", zlib.crc32(tipo + datos))

    def png(lado):
        marco, centro = round(lado * .16), round(lado * .25)

        def color(x, y):
            borde = min(x, y, lado - 1 - x, lado - 1 - y)
            return azul if borde < marco or borde >= centro else blanco

        filas = b"".join(b"\0" + b"".join(color(x, y) for x in range(lado)) for y in range(lado))
        return (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", lado, lado, 8, 6, 0, 0, 0))
                + trozo(b"IDAT", zlib.compress(filas, 9)) + trozo(b"IEND", b""))

    lados = (16, 32, 48, 256)
    imagenes = [png(lado) for lado in lados]
    cabecera, posicion = struct.pack("<HHH", 0, 1, len(lados)), 6 + 16 * len(lados)
    for lado, imagen in zip(lados, imagenes):
        cabecera += struct.pack("<BBBBHHII", lado % 256, lado % 256, 0, 0, 1, 32, len(imagen), posicion)
        posicion += len(imagen)
    ruta.write_bytes(cabecera + b"".join(imagenes))


def datos_de_version(ruta):
    """Lo que Windows enseña en las propiedades del .exe."""
    numeros = tuple(map(int, VERSION.split("."))) + (0,)
    textos = {"CompanyName": "Thebits", "FileDescription": "Copia de correo",
              "FileVersion": VERSION, "ProductName": "Copia de correo",
              "ProductVersion": VERSION, "OriginalFilename": "CopiaCorreo.exe",
              "LegalCopyright": "Thebits"}
    filas = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in textos.items())
    ruta.write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={numeros}, prodvers={numeros}), kids=["
        f"StringFileInfo([StringTable('0c0a04b0', [{filas}])]), "
        "VarFileInfo([VarStruct('Translation', [3082, 1200])])])", encoding="utf-8")


if __name__ == "__main__":
    makensis = next((AQUI / "herramientas" / "nsis").glob("*/makensis.exe"), None)
    if not makensis:
        sys.exit("Falta NSIS en herramientas/nsis/ (zip de nsis.sourceforge.io).")
    for carpeta in ("build", "dist"):  # que no viaje nada de una construcción anterior
        shutil.rmtree(AQUI / carpeta, ignore_errors=True)
    (AQUI / "build").mkdir()
    entrega = AQUI / "dist" / "entrega"
    icono(AQUI / "build" / "icono.ico")
    datos_de_version(AQUI / "build" / "version.txt")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
                    "--windowed", "--noupx", "--exclude-module", "tkinter", "--exclude-module", "setuptools",
                    "--name", "CopiaCorreo", "--icon", str(AQUI / "build" / "icono.ico"),
                    "--version-file", str(AQUI / "build" / "version.txt"),
                    "--add-data", f"{AQUI / 'ui'};ui", "--specpath", str(AQUI / "build"),
                    str(AQUI / "app.py")], cwd=AQUI, check=True)
    entrega.mkdir()
    setup = entrega / f"CopiaCorreo-Setup-{VERSION}.exe"
    subprocess.run([str(makensis), "/V2", "/INPUTCHARSET", "UTF8", f"/DVERSION={VERSION}",
                    f"/DSALIDA={setup}", str(AQUI / "instalador.nsi")], cwd=AQUI, check=True)
    huella = hashlib.sha256(setup.read_bytes()).hexdigest()
    (entrega / "LEEME.txt").write_text(
        LEEME.format(version=VERSION, setup=setup.name, huella=huella), encoding="utf-8-sig")
    print(f"Instalador: {setup} ({setup.stat().st_size / 1e6:.1f} MB)\nSHA-256: {huella}")

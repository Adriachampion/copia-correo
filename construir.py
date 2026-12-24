"""Genera el instalador en dist/. Uso: .venv\\Scripts\\python construir.py

Necesita NSIS (nsis.sourceforge.io) descomprimido en herramientas/nsis/.
"""
import hashlib
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib
from pathlib import Path

from registro import VERSION

AQUI = Path(__file__).parent

LEEME = """Thebits Mail Backup {version}

Instalar
1. Haz doble clic en {setup}.
2. Si Windows muestra «Windows protegió su PC», pulsa «Más información» y
   «Ejecutar de todas formas». Sale porque el programa todavía no está firmado.
3. Ábrelo desde el icono del escritorio.

Probar
- Añade un buzón, pulsa «Crear copia» y espera a que ponga «comprobada».
- Prueba «Revisar toda la copia» y «Ver correos».
- Para probar «Recuperar», usa solo un correo de pruebas.
- Gmail necesita una «contraseña de aplicación». Microsoft (Outlook, Hotmail,
  Microsoft 365) todavía no funciona.

Si algo falla
Ayuda > Abrir el registro de errores, y manda registro.log a hola@thebits.net.
El registro no guarda contraseñas ni el contenido de los correos.

Sin instalar (portable)
Descomprime CopiaCorreo-portable-{version}.zip donde quieras (también un disco USB)
y abre CopiaCorreo.exe.

Desinstalar
Ajustes de Windows > Aplicaciones > Thebits Mail Backup. Las copias no se borran.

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
    textos = {"CompanyName": "Thebits", "FileDescription": "Thebits Mail Backup",
              "FileVersion": VERSION, "ProductName": "Thebits Mail Backup",
              "ProductVersion": VERSION, "OriginalFilename": "CopiaCorreo.exe",
              "LegalCopyright": "Thebits"}
    filas = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in textos.items())
    ruta.write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={numeros}, prodvers={numeros}), kids=["
        f"StringFileInfo([StringTable('0c0a04b0', [{filas}])]), "
        "VarFileInfo([VarStruct('Translation', [3082, 1200])])])", encoding="utf-8")


def construir_visor():
    """Genera el ejecutable portable de solo lectura (CopiaCorreoVisor)."""
    destino = AQUI / "dist" / "CopiaCorreoVisor"
    shutil.rmtree(destino, ignore_errors=True)
    (AQUI / "build").mkdir(exist_ok=True)
    icono(AQUI / "build" / "icono.ico")
    datos_de_version(AQUI / "build" / "version.txt")
    lanzador = AQUI / "build" / "visor_main.py"
    lanzador.write_text(
        "import os, sys\n"
        "os.environ['COPIA_CORREO_MODO'] = 'visor'\n"
        "import app\n"
        "sys.exit(app.main(['--modo-visor']))\n",
        encoding="utf-8",
    )
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir",
                    "--windowed", "--noupx", "--exclude-module", "tkinter", "--exclude-module", "setuptools",
                    "--name", "CopiaCorreoVisor", "--icon", str(AQUI / "build" / "icono.ico"),
                    "--version-file", str(AQUI / "build" / "version.txt"),
                    "--add-data", f"{AQUI / 'ui'};ui",
                    "--add-data", f"{AQUI / 'licencias'};licencias",
                    "--specpath", str(AQUI / "build"),
                    str(lanzador)], cwd=AQUI, check=True)
    print(f"Visor listo en: {destino}")


if __name__ == "__main__":
    if "--visor" in sys.argv[1:]:
        construir_visor()
        sys.exit(0)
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
                    "--add-data", f"{AQUI / 'ui'};ui",
                    "--add-data", f"{AQUI / 'licencias'};licencias", "--specpath", str(AQUI / "build"),
                    str(AQUI / "app.py")], cwd=AQUI, check=True)
    entrega.mkdir()
    setup = entrega / f"CopiaCorreo-Setup-{VERSION}.exe"
    subprocess.run([str(makensis), "/V2", "/INPUTCHARSET", "UTF8", f"/DVERSION={VERSION}",
                    f"/DSALIDA={setup}", str(AQUI / "instalador.nsi")], cwd=AQUI, check=True)
    # la misma carpeta, sin instalar: portable.txt hace que todo se quede junto al programa
    portable = entrega / f"CopiaCorreo-portable-{VERSION}.zip"
    with zipfile.ZipFile(portable, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for archivo in sorted((AQUI / "dist" / "CopiaCorreo").rglob("*")):
            if archivo.is_file():
                z.write(archivo, Path("CopiaCorreo") / archivo.relative_to(AQUI / "dist" / "CopiaCorreo"))
        z.writestr("CopiaCorreo/portable.txt",
                   "Versión portable: los ajustes y las copias se guardan en esta carpeta.\r\n"
                   "Las contraseñas se quedan en cada ordenador (Administrador de credenciales),\r\n"
                   "y las copias programadas también: en otro equipo hay que volver a activarlas.\r\n")
    (entrega / f"{portable.name}.sha256").write_text(
        f"{hashlib.sha256(portable.read_bytes()).hexdigest()}  {portable.name}\n", encoding="ascii")
    huella = hashlib.sha256(setup.read_bytes()).hexdigest()
    # instalar.ps1 lo exige en cada versión publicada
    (entrega / f"{setup.name}.sha256").write_text(f"{huella}  {setup.name}\n", encoding="ascii")
    (entrega / "LEEME.txt").write_text(
        LEEME.format(version=VERSION, setup=setup.name, huella=huella), encoding="utf-8-sig")
    print(f"Instalador: {setup} ({setup.stat().st_size / 1e6:.1f} MB)\nSHA-256: {huella}")

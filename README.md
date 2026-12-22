# Copia de correo

Guarda en tu ordenador una copia de tu correo (IMAP), compruébala y recupéralo cuando haga falta. Para Windows.

Hecha por [Thebits](https://thebits.net) para los clientes de su hosting. **Libre para cualquiera.**

![Pantalla de inicio](docs/capturas/inicio.png)

## Instalar o actualizar

Abre **PowerShell** y pega:

```powershell
irm https://raw.githubusercontent.com/Adriachampion/copia-correo/main/instalar.ps1 | iex
```

Descarga la última versión, comprueba su SHA-256 e instala solo para tu usuario, sin administrador. Antes de actualizar, cierra la aplicación.

¿Prefieres hacerlo a mano? Descarga el `Setup.exe` desde [Releases](https://github.com/Adriachampion/copia-correo/releases/latest). Como no está firmado, Windows puede avisar: «Más información» → «Ejecutar de todas formas».

## Qué hace

| | |
|---|---|
| ![Añadir un buzón](docs/capturas/alta.png) | **Copia** todas las carpetas a archivos `.eml`, que abren Outlook o Thunderbird. Una vez o cada día, semana o mes. |
| ![Buscar en la copia](docs/capturas/buscar.png) | **Busca** en la copia por persona, dirección o asunto, también lo que ya borraste. |
| ![Confirmar antes de restaurar](docs/capturas/restaurar.png) | **Restaura** todo, una carpeta o un solo correo. No borra ni duplica. |

- **Comprueba** cada archivo guardado y avisa si falta algo.
- **Copiar todos** los buzones de una vez.

## Tu correo y tus contraseñas

- Copiar no modifica nada en el servidor.
- No hay nube ni cuentas: los archivos se quedan en la carpeta que elijas.
- Las contraseñas, si pides recordarlas, se guardan en el Administrador de credenciales de Windows.
- Se conecta solo a tu servidor de correo, siempre cifrado. Para encontrarlo prueba los nombres habituales de tu dominio (`mail.`, `imap.` y el de Dinahosting); el de Thebits solo si tu dominio apunta a él.
- **Los `.eml` no van cifrados**: quien use tu equipo puede leerlos.

## Qué funciona y qué no

- Cualquier correo IMAP. Probada sobre todo con servidores simulados: antes de confiar en ella, haz una restauración de prueba con un buzón tuyo.
- Gmail: necesita una «contraseña de aplicación».
- Microsoft (Outlook, Hotmail, Microsoft 365): todavía no.
- Requisitos: Windows 10 u 11 con WebView2.

## Desinstalar

Ajustes de Windows → Aplicaciones → Copia de correo. Tus copias no se borran.

## Ayuda

hola@thebits.net. El soporte es para clientes de Thebits; el programa se ofrece tal cual, sin garantía.

## Para desarrolladores

Python 3.12. El motor (`copia_correo.py`) funciona solo, desde la línea de comandos: `python copia_correo.py --help`.

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install pywebview==6.2.1 pyinstaller==6.22.3
```

```powershell
.venv\Scripts\python -m unittest
```

```powershell
.venv\Scripts\python construir.py
```

`construir.py` deja el instalador en `dist\entrega\` y necesita NSIS 3 descomprimido en `herramientas\nsis\`. La versión está en `registro.py`.

Licencia: [MIT](LICENSE).

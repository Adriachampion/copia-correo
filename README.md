# Thebits Mail Backup

Guarda en tu ordenador una copia de tu correo (IMAP), compruébala y recupéralo cuando haga falta. Para Windows.

Hecha por [Thebits](https://thebits.net) para los clientes de su hosting. **Libre para cualquiera.**

![Pantalla de inicio](docs/capturas/inicio.png)

![Lista de buzones](docs/capturas/buzones.png)

## Instalar o actualizar

Abre **PowerShell** y pega:

```powershell
irm https://raw.githubusercontent.com/Adriachampion/copia-correo/main/instalar.ps1 | iex
```

Descarga la última versión, comprueba su SHA-256 e instala solo para tu usuario, sin administrador. Antes de actualizar, cierra la aplicación.

¿Prefieres hacerlo a mano? Descarga el `Setup.exe` desde [Releases](https://github.com/Adriachampion/copia-correo/releases/latest). Como no está firmado, Windows puede avisar: «Más información» → «Ejecutar de todas formas».

**Sin instalar:** descarga el ZIP portable de Releases, descomprímelo y abre `CopiaCorreo.exe`. Ajustes y copias se quedan en esa carpeta; las contraseñas y las copias programadas, en cada ordenador.

## Solo para consultar: Thebits Mail Viewer

Para quien tiene que leer las copias pero no administrarlas. Abre la carpeta donde están, busca y lee; **no puede copiar, borrar, cambiar ajustes ni restaurar**. Si alguien necesita recuperar un correo, le prepara el mensaje para pedírselo al administrador.

```powershell
irm https://raw.githubusercontent.com/Adriachampion/copia-correo/main/instalar-viewer.ps1 | iex
```

**Correo antiguo de vuelta a Outlook:** dentro de un buzón, «⋯» → «Preparar para Outlook». Deja en una carpeta aparte un archivo por correo (`.msg` para la Outlook clásica, `.eml` para la nueva) y las instrucciones para pasarlos. La copia no se toca.

Para compartir las copias de un equipo o de un NAS:

1. Guarda las copias en una carpeta de red. Si las haces en el propio equipo y las compartes, activa en Ajustes → Thebits Mail Viewer «Preparar también las copias de este equipo».
2. Pon en Ajustes tu nombre y tu correo: es a quien escribirá quien necesite restaurar.
3. Da a los usuarios del Viewer permiso de **solo lectura** en esa carpeta. Es lo que de verdad protege las copias.
4. En cada equipo, abre el Viewer y «Añadir carpeta».

Para dejarlo ya configurado, puedes poner un `viewer.json` junto a `ThebitsMailViewer.exe`:

```json
{"carpetas": ["\\\\servidor\\copias"], "contacto": {"nombre": "Ana", "correo": "ana@tudominio.com"}}
```

Cada copia en una carpeta de red deja un índice comprimido (`catalogo.db.gz`) para que buscar sea rápido sin leer los correos uno a uno. Contiene remitentes, asuntos y texto: protégelo igual que las copias.

## Qué hace

| | |
|---|---|
| ![Añadir un buzón](docs/capturas/alta.png) | **Copia** todas las carpetas a archivos `.eml`, que abren Outlook o Thunderbird. Una vez o cada día, semana o mes. |
| ![Buscar en la copia](docs/capturas/buscar.png) | **Consulta** todas tus copias a la vez: por persona, dirección, asunto o texto, con filtros por buzón, año, adjuntos y borrados. O explóralas carpeta a carpeta. |
| ![Confirmar antes de restaurar](docs/capturas/restaurar.png) | **Restaura** todo, una carpeta o un solo correo. No borra ni duplica. |

- **Buzones de un vistazo**: estado de cada uno, sus últimas semanas y aviso si dos son el mismo (un alias y su dirección).
- **Importa** correo de archivos PST y OST de Outlook, MBOX o EML, para verlo, buscarlo y restaurarlo como una copia.
- **Comprueba** cada archivo guardado y avisa si falta algo.
- **Contactos y calendarios** (CardDAV y CalDAV), si tu servidor los ofrece: se copian y se restauran sin duplicar ni enviar invitaciones.
- **Liberar espacio**: borra del servidor lo antiguo, solo después de comprobar que está en la copia. Si se corta a medias, la siguiente copia quita las marcas pendientes.
- **Limpieza automática** (desactivada de fábrica): deja en el servidor solo los últimos 6 meses, 1 año o 2 años tras cada copia programada correcta.
- **Varias cuentas a la vez**: se añaden desde una lista, se copian todas y se restauran en bloque, también en un hosting nuevo.
- **Historial** de cada buzón: qué carpetas están copiadas y qué se ha restaurado o borrado.
- **Secciones y etiquetas** para ordenar muchos buzones, con informe en PDF.
- **Segunda copia** en disco USB o NAS, revisión de la copia y avisos de cambios raros.
- **Archivo** de buzones de personas que se van, **cambio de hosting** paso a paso y lista de adjuntos grandes.
- **Icono junto al reloj**, horario y límite de velocidad.
- **Espacio**: cuánto ocupan las copias en cada disco, mover o borrar una copia y aviso de tamaño. Ninguna copia se borra sola.
- **Versiones nuevas**: al abrir avisa si hay una publicada; no descarga ni instala nada solo, y se puede apagar en Ajustes.

## Tu correo y tus contraseñas

- Copiar no modifica nada en el servidor. Solo se borra con «Liberar espacio» o si activas la limpieza automática.
- No hay nube ni cuentas: los archivos se quedan en la carpeta que elijas.
- Las contraseñas, si pides recordarlas, se guardan en el Administrador de credenciales de Windows.
- Se conecta solo a tu servidor de correo, siempre cifrado (TLS, o STARTTLS en el puerto 143). Para encontrarlo prueba los nombres habituales de tu dominio (`mail.`, `imap.` y el de Dinahosting); el de Thebits solo si tu dominio apunta a él. Para contactos y calendarios, solo a ese servidor (en Dinahosting, también a su webmail) o a la dirección que escribas.
- **Los `.eml` no van cifrados**: quien use tu equipo puede leerlos.

## Qué funciona y qué no

- **No se copian** filtros, reglas, firmas ni respuestas automáticas.
- Contactos, calendarios, liberar espacio y portable son nuevos: probados con servidores simulados.
- Cualquier correo IMAP. Probada sobre todo con servidores simulados: antes de confiar en ella, haz una restauración de prueba con un buzón tuyo.
- Gmail: necesita una «contraseña de aplicación».
- Microsoft (Outlook, Hotmail, Microsoft 365): todavía no.
- Requisitos: Windows 10 u 11 con WebView2.

## Desinstalar

Ajustes de Windows → Aplicaciones → Thebits Mail Backup. Tus copias no se borran. El Viewer se quita borrando `%LOCALAPPDATA%\Programs\ThebitsMailViewer` y sus accesos directos.

## Ayuda

hola@thebits.net. El soporte es para clientes de Thebits; el programa se ofrece tal cual, sin garantía.

## Para desarrolladores

Python 3.12. El motor (`copia_correo.py`) funciona solo, desde la línea de comandos: `python copia_correo.py --help`.

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\python -m pip install pywebview==6.2.1 pyinstaller==6.22.3 libpff-python==20261030
```

```powershell
.venv\Scripts\python -m unittest
```

```powershell
.venv\Scripts\python construir.py
```

`construir.py` deja el instalador en `dist\entrega\` y necesita NSIS 3 descomprimido en `herramientas\nsis\`. La versión está en `registro.py`.

Licencia: [MIT](LICENSE). La lectura de PST usa libpff (LGPL): ver [licencias/TERCEROS.txt](licencias/TERCEROS.txt).

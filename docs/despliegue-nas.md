# Despliegue en NAS (1 Archivador + N Visores)

Guía rápida para desplegar **Thebits Mail Backup** en clientes con cuentas IMAP grandes (20–60 GB) y un NAS compartido (por ejemplo Synology).

## Arquitectura recomendada

- **1 equipo Archivador (Admin):**
  - Se ejecuta en un servidor o PC fijo de la oficina central (conectado por LAN Gigabit al NAS).
  - Es el **único** equipo con credenciales IMAP y permisos SMB de **lectura/escritura** sobre la carpeta compartida del NAS.
  - Realiza copias programadas, limpieza segura (`UIDPLUS` + `SHA-256` + `CONDSTORE`/`MODSEQ` cuando el servidor lo anuncia), genera el índice SQLite FTS5 y publica de forma atómica:
    - `indice.sqlite.gz` (instantánea consistente comprimida)
    - `indice.json` (fecha, versión de esquema, total de correos y SHA-256)
    - `estado.json` (última copia OK, último error, total de correos y tamaño)
- **N equipos Visores (Usuario):**
  - Arrancan en modo solo lectura (`app.py --modo-visor`, `COPIA_CORREO_MODO=visor`, o el ejecutable `CopiaCorreoVisor`).
  - Solo necesitan permisos SMB de **solo lectura** en las carpetas de buzón del NAS que deban consultar.
  - **Nunca se abre el SQLite en red/SMB.** Al abrir un buzón por primera vez (incluso por VPN), descargan `indice.sqlite.gz`, validan su SHA-256 y lo guardan en `%LOCALAPPDATA%` para buscar 100 % en local.
  - En los días siguientes solo leen los cambios incrementales (carpetas cuya firma cambió).

## Permisos en Synology

Estructura sugerida:

```text
\\NAS\ArchivoCorreo\
├── direccion@empresa.es\
├── ventas@empresa.es\
└── administracion@empresa.es\
```

- Cuenta de servicio del **Archivador**: lectura/escritura en `ArchivoCorreo`.
- Usuarios del **Visor**: solo lectura únicamente en los buzones que correspondan a su departamento.

## Cómo arrancar cada modo desde código

```powershell
# Archivador (Admin)
.\.venv\Scripts\python.exe app.py

# Visor (Usuario, solo lectura)
$env:COPIA_CORREO_DATOS = Join-Path $env:LOCALAPPDATA 'CopiaCorreoVisor'
.\.venv\Scripts\python.exe app.py --modo-visor
```

## Compilar ejecutables

```powershell
# Archivador (instalador + portable)
.\.venv\Scripts\python.exe construir.py

# Visor (portable de solo lectura)
.\.venv\Scripts\python.exe construir.py --visor
```

"""Copias periódicas con el Programador de tareas de Windows."""
import os
import subprocess
import sys
import tempfile
import winreg
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

import buzones as bz
from buzones import SIN_VENTANA

CARPETA = "CopiaCorreo"
ARRANQUE = r"Software\Microsoft\Windows\CurrentVersion\Run"

CALENDARIO = {
    "dia": "<ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>",
    "semana": "<ScheduleByWeek><WeeksInterval>1</WeeksInterval>"
              "<DaysOfWeek><Monday/></DaysOfWeek></ScheduleByWeek>",
    "mes": "<ScheduleByMonth><DaysOfMonth><Day>1</Day></DaysOfMonth><Months>"
           "<January/><February/><March/><April/><May/><June/><July/><August/>"
           "<September/><October/><November/><December/></Months></ScheduleByMonth>",
}


def usuario():
    return f"{os.environ.get('USERDOMAIN', '.')}\\{os.environ['USERNAME']}"


def xml_tarea(programa, argumentos, disparador):
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>{disparador}</Triggers>
  <Principals><Principal id="Author"><UserId>{escape(usuario())}</UserId>
    <LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT72H</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{escape(programa)}</Command><Arguments>{escape(argumentos)}</Arguments>
  </Exec></Actions>
</Task>
"""


def disparador_calendario(repetir, hora):
    return (f"<CalendarTrigger><StartBoundary>{datetime.now():%Y-%m-%d}T{hora}:00</StartBoundary>"
            f"<Enabled>true</Enabled>{CALENDARIO[repetir]}</CalendarTrigger>")


def disparador_inicio():
    return (f"<LogonTrigger><Enabled>true</Enabled><UserId>{escape(usuario())}</UserId>"
            "<Delay>PT5M</Delay></LogonTrigger>")


def schtasks(*argumentos):
    return subprocess.run([bz.sistema("schtasks.exe"), *argumentos], capture_output=True,
                          text=True, encoding="oem", errors="replace", creationflags=SIN_VENTANA)


def crear(nombre, xml):
    with tempfile.TemporaryDirectory() as tmp:
        ruta = Path(tmp) / "tarea.xml"
        ruta.write_text(xml, encoding="utf-16")
        hecho = schtasks("/Create", "/TN", f"{CARPETA}\\{nombre}", "/XML", str(ruta), "/F")
    if hecho.returncode:
        raise RuntimeError("Windows no ha dejado programar la copia: " + hecho.stderr.strip())


def borrar(nombre):
    schtasks("/Delete", "/TN", f"{CARPETA}\\{nombre}", "/F")


def existe(nombre):
    return not schtasks("/Query", "/TN", f"{CARPETA}\\{nombre}").returncode


def programa_instalado():
    """(programa, argumentos previos). La app instalada no cambia de sitio."""
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    return sys.executable, f'"{Path(__file__).with_name("app.py")}" '


def programar(ident, repetir, hora):
    """Crea, cambia o quita la tarea de un buzón."""
    if repetir not in CALENDARIO:
        borrar(ident)
        if not any(b["id"] != ident and b.get("repetir") in CALENDARIO for b in bz.cargar()):
            borrar("revisar")
        return
    programa, previos = programa_instalado()
    crear(ident, xml_tarea(programa, f"{previos}--copia {ident}",
                           disparador_calendario(repetir, hora)))
    try:
        crear("revisar", xml_tarea(programa, f"{previos}--revisar", disparador_inicio()))
    except (OSError, RuntimeError):
        borrar(ident)  # no dejar media programación
        raise


def poner_arranque(activo):
    """Abrir la ventana, minimizada, al iniciar sesión en Windows."""
    programa, previos = programa_instalado()
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, ARRANQUE) as clave:
        if activo:
            winreg.SetValueEx(clave, CARPETA, 0, winreg.REG_SZ,
                              f'"{programa}" {previos}--minimizado')
        else:
            try:
                winreg.DeleteValue(clave, CARPETA)
            except FileNotFoundError:
                pass


def borrar_todas(identificadores):
    """Al desinstalar. También las que la lista de buzones ya no recuerde."""
    nombres = set(identificadores) | {"revisar"}
    for linea in schtasks("/Query", "/FO", "CSV", "/NH").stdout.splitlines():
        primero = linea.split('","')[0].strip('"')
        if primero.startswith(f"\\{CARPETA}\\"):
            nombres.add(primero.rsplit("\\", 1)[1])
    for nombre in nombres:
        borrar(nombre)

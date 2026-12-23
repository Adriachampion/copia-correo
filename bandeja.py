"""El icono junto al reloj y el aviso entre ventanas."""
import ctypes
import sys
import threading

import buzones as bz
import registro

MOSTRAR = "CopiaCorreo-mostrar"
TITULO = "Thebits Mail Backup"

_nucleo = ctypes.WinDLL("kernel32", use_last_error=True)
_nucleo.CreateEventW.restype = _nucleo.OpenEventW.restype = ctypes.c_void_p
_nucleo.SetEvent.argtypes = _nucleo.CloseHandle.argtypes = [ctypes.c_void_p]
_nucleo.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]


def pedir_mostrar(nombre=MOSTRAR):
    """Desde una segunda ventana: que se enseñe la que ya está. False si no hay quien oiga."""
    ctypes.windll.user32.AllowSetForegroundWindow(-1)
    evento = _nucleo.OpenEventW(0x0002, False, nombre)  # EVENT_MODIFY_STATE
    if not evento:
        return False
    _nucleo.SetEvent(evento)
    _nucleo.CloseHandle(evento)
    return True


def escuchar(al_pedir, nombre=MOSTRAR):
    evento = _nucleo.CreateEventW(None, False, False, nombre)

    def espera():
        while _nucleo.WaitForSingleObject(evento, 0xFFFFFFFF) == 0:
            try:
                al_pedir()
            except Exception:
                registro.log.exception("mostrar la ventana")

    threading.Thread(target=espera, daemon=True).start()


def estado(lista, trabajando):
    """Una línea para el icono. Windows no admite más de 63 letras."""
    if trabajando:
        return f"{TITULO}: trabajando…"
    vivos = [b for b in lista if not b.get("archivado")]
    mal = sum(1 for b in vivos
              if b.get("alerta") or bz.atrasado(b) or (b.get("ensayo") or {}).get("fallos")
              or (b.get("ultima") or {}).get("estado") not in (None, "bien"))
    if mal:
        return f"{TITULO}: {mal} {'buzón' if mal == 1 else 'buzones'} para revisar"
    return f"{TITULO}: todo al día" if vivos else f"{TITULO}: sin buzones"


def resumen(resultado):
    """El globo que sale al acabar un trabajo pedido desde el icono."""
    hechos = resultado.get("buzones", [])
    bien = sum(1 for h in hechos if h.get("estado") == "bien")
    sin = len(resultado.get("sin_clave", []))
    if resultado.get("estado") == "bien":
        return f"Copia terminada: {bien} {'buzón' if bien == 1 else 'buzones'}.", False
    detalle = f"{bien} de {len(hechos) + sin} bien. Abre el programa para ver el resto."
    return detalle, True


class Icono:
    """Se crea en el hilo de la ventana (antes de enseñarse)."""

    def __init__(self, ventana, api):
        import clr
        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        import System.Windows.Forms as formas
        from System import Action
        from System.Drawing import Icon

        self.ventana, self.api, self.formas, self.accion = ventana, api, formas, Action
        self.saliendo = False
        self._pedido, self._vueltas = False, 0
        self.icono = formas.NotifyIcon()
        self.icono.Icon = Icon.ExtractAssociatedIcon(sys.executable)
        menu = formas.ContextMenuStrip()
        for texto, hacer in (("Abrir", self.abrir), ("Copiar todos ahora", self.copiar),
                             ("Salir", self.salir)):
            menu.Items.Add(texto).Click += self._aparte(hacer)
        self.icono.ContextMenuStrip = menu
        self.icono.DoubleClick += self._aparte(self.abrir)
        self.icono.Text = estado(bz.cargar(), False)
        self.icono.Visible = bz.preferencias()["bandeja"]
        self.reloj = formas.Timer()
        self.reloj.Interval = 2000
        self.reloj.Tick += self._tic
        self.reloj.Start()
        forma = ventana.native
        # al apagar Windows no se esconde: se cierra
        forma.FormClosing += self._apagando
        forma.FormClosed += self._quitar

    def _aparte(self, hacer):
        """Fuera del hilo de la ventana: preguntar algo a la página desde él lo bloquea."""
        def manejar(*_):
            def seguro():
                try:
                    hacer()
                except Exception:
                    registro.log.exception("icono de la bandeja")

            threading.Thread(target=seguro, daemon=True).start()
        return manejar

    def activo(self):
        return bool(bz.preferencias()["bandeja"]) and not self.saliendo

    def abrir(self):
        forma = self.ventana.native

        def mostrar():
            forma.Show()
            if forma.WindowState == self.formas.FormWindowState.Minimized:
                forma.WindowState = self.formas.FormWindowState.Normal
            forma.Activate()
            ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(forma.Handle.ToInt64()))

        forma.Invoke(self.accion(mostrar))

    def copiar(self):
        respuesta = self.api.copiar_todos()
        if respuesta.get("error"):
            return self.globo(respuesta["error"], True)
        self._pedido = True
        self.ventana.evaluate_js("trabajo()")  # que la pantalla enseñe lo que pasa

    def salir(self):
        self.saliendo = True
        self.abrir()  # por si hay que preguntar antes de cortar un trabajo
        self.ventana.destroy()

    def globo(self, texto, aviso=False):
        def sacar():
            tipo = self.formas.ToolTipIcon
            self.icono.ShowBalloonTip(8000, TITULO, texto, tipo.Warning if aviso else tipo.Info)

        self.ventana.native.Invoke(self.accion(sacar))

    def _tic(self, *_):
        try:
            self.icono.Visible = self.activo() or self.saliendo
            trabajo = self.api.estado_trabajo()
            self._vueltas += 1
            if self._pedido and not trabajo.get("activo"):
                self._pedido, self._vueltas = False, 0
                texto, aviso = resumen(trabajo.get("resultado") or {})
                tipo = self.formas.ToolTipIcon
                self.icono.ShowBalloonTip(8000, TITULO, texto, tipo.Warning if aviso else tipo.Info)
                self.icono.Text = estado(bz.cargar(), False)
            elif trabajo.get("activo"):
                self.icono.Text = estado([], True)
                self._vueltas = 0
            elif self._vueltas % 15 == 1:  # leer los buzones, cada medio minuto
                self.icono.Text = estado(bz.cargar(), False)
        except Exception:  # un fallo aquí cerraría el programa
            registro.log.exception("icono de la bandeja")

    def _apagando(self, _, args):
        motivo = self.formas.CloseReason
        if args.CloseReason in (motivo.WindowsShutDown, motivo.TaskManagerClosing):
            args.Cancel = False

    def _quitar(self, *_):
        self.reloj.Stop()
        self.icono.Visible = False
        self.icono.Dispose()

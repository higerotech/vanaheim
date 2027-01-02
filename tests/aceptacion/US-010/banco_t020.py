"""Banco de pruebas de T-020 (HIG-291). Corre DENTRO del contenedor; no contiene ningún oráculo.

Lee de la entrada estándar {"casos": [...]} y escribe en la salida estándar lo que se observó. Las comprobaciones están en
las pruebas del host (prueba_t020_*.py).

Cada caso es un proceso con su propia red (solo loopback) y sus propios montajes: /run/vanaheim, /etc/passwd y /etc/group
son suyos. Dentro hay uno o varios Vör, cada uno en su pseudoterminal y con el usuario que diga el caso, y un `vanaheimd`
falso con el uid que diga el caso, que hace lo que dice su guion con cada conexión.

De cada Vör se graba todo lo que escribe, con su hora, y cada cambio de tamaño: el host vuelve a pasar la grabación por
`terminal_t020.py` y mira la pantalla en cualquier instante. Aquí la misma terminal solo sirve para esperar a que algo
aparezca. También se apuntan los modos de la terminal (termios) antes y después, y del proceso, su memoria, su CPU, sus
hijos, sus sockets y lo que deja en su carpeta.
"""

import ctypes
import fcntl
import http.server
import json
import os
import pty
import select
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import traceback
import zlib

import banco_t012 as S
from terminal_t020 import Terminal

T, B = S.T, S.B
b64, de_b64 = B.b64, B.de_b64
RUTA = "/run/vanaheim/estado.sock"
OTROS_SOCKETS = ("acciones.sock", "energia.sock")
#: Lo que había en la terminal antes de lanzar Vör.
PREVIO = b"linea previa uno\r\nlinea previa dos\r\n$ vor "
LECTURA = 985  # vanaheim-lectura, en el /etc/group del caso
TIC = os.sysconf("SC_CLK_TCK")
MS_BIND = 1 << 12
PR_SET_CHILD_SUBREAPER = 36
PULSO_S, PARON_S = 0.02, 0.05


def montar(que, donde, tipo=None, modo=0):
    T._sistema(T.LIBC.mount(que.encode(), donde.encode(), tipo and tipo.encode(), modo, None) == 0, "mount " + donde)


def escuchar(ruta, uid, cola=64):
    """Un socket que, para quien conecte (SO_PEERCRED), es de ese uid. La llamada al sistema cambia solo este hilo."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        S._llamar(S.SETRESGID, -1, uid, -1)
        S._llamar(S.SETRESUID, -1, uid, -1)
        s.bind(ruta)
        s.listen(cola)
    finally:
        S._llamar(S.SETRESUID, -1, 0, -1)
        S._llamar(S.SETRESGID, -1, 0, -1)
    os.chmod(ruta, 0o666)
    return s


# --------------------------------------------------------------------------------------------- vanaheimd falso


class Conexion:
    def __init__(self, servidor, s, k):
        self.servidor, self.s, self.k = servidor, s, k
        self.reloj = servidor.caso.reloj
        self.t, self.fin, self.recibido, self.enviados, self.empezados = self.reloj(), None, b"", [], []
        self.primera = threading.Event()
        self.cerrada = False
        for f in (self._leer, self._guion):
            threading.Thread(target=f, daemon=True).start()

    def _leer(self):
        while True:
            try:
                x = self.s.recv(65536)
            except OSError:
                x = b""
            if not x:
                self.fin = self.fin or self.reloj()
                self.primera.set()
                return
            self.recibido += x
            if b"\n" in self.recibido:
                self.primera.set()

    def _mandar(self, clave, datos=None):
        self.empezados.append([self.reloj(), clave])
        self.s.sendall(self.servidor.caso.datos[clave] if datos is None else datos)
        self.enviados.append([self.reloj(), clave])

    def _guion(self):
        guiones = self.servidor.d["guiones"]
        try:
            for paso in guiones[min(self.k, len(guiones) - 1)]:
                que, args = paso[0], paso[1:]
                if que == "leer":
                    self.primera.wait(10)
                elif que == "esperar":
                    time.sleep(args[0])
                elif que == "orden":
                    self.servidor.caso.orden(args[0]).wait(60)
                elif que == "mandar":
                    self._mandar(args[0])
                elif que == "todos":  # (claves, separación)
                    for clave in args[0]:
                        self._mandar(clave)
                        time.sleep(args[1])
                elif que == "trozos":  # (clave, en cuántos, en cuánto tiempo)
                    datos, n = self.servidor.caso.datos[args[0]], args[1]
                    cortes = [len(datos) * i // n for i in range(n + 1)]
                    t0 = time.monotonic()
                    for i in range(n - 1):
                        self.s.sendall(datos[cortes[i]:cortes[i + 1]])
                        time.sleep(max(0, t0 + args[2] * (i + 1) / n - time.monotonic()))
                    self._mandar(args[0], datos[cortes[-2]:])
                elif que == "medio":  # solo el principio de un mensaje
                    datos = self.servidor.caso.datos[args[0]]
                    self.s.sendall(datos[:len(datos) // 2])
                elif que == "juntos":
                    self._mandar(args[0][-1], b"".join(self.servidor.caso.datos[c] for c in args[0]))
                elif que == "inundar":  # (clave, segundos)
                    hasta = time.monotonic() + args[1]
                    while time.monotonic() < hasta:
                        self.s.sendall(self.servidor.caso.datos[args[0]])
                elif que == "cada":
                    while True:
                        self._mandar(args[0])
                        time.sleep(args[1])
                elif que == "cerrar":
                    self.cerrar()
                else:
                    raise ValueError(que)
        except OSError:
            pass

    def cerrar(self):
        self.cerrada = True
        try:
            self.s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def volcar(self):
        return {"t": self.t, "fin": self.fin, "cerrada_aqui": self.cerrada, "recibido": b64(self.recibido), "enviados": self.enviados,
                "empezados": self.empezados}


class Servidor:
    """d: {"uid", "guiones": un guion por conexión; el último se repite, "cola_llena"}."""

    def __init__(self, caso, d):
        self.caso, self.d, self.conexiones, self.t = caso, d, [], caso.reloj()
        self.s = escuchar(RUTA, d["uid"], 0 if d.get("cola_llena") else 64)
        self.relleno = []
        while d.get("cola_llena"):
            x = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            x.setblocking(False)
            self.relleno.append(x)
            try:
                x.connect(RUTA)
            except BlockingIOError:
                return
        threading.Thread(target=self._aceptar, daemon=True).start()

    def _aceptar(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            self.conexiones.append(Conexion(self, c, len(self.conexiones)))

    def parar(self):
        os.unlink(RUTA)
        try:
            self.s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.s.close()
        for x in self.relleno:
            x.close()
        for c in self.conexiones:
            c.cerrar()


# --------------------------------------------------------------------------------------------- vanaheimd de verdad


class Nornas(http.server.BaseHTTPRequestHandler):
    cuerpo, codigo = b"", 200

    def do_GET(self):
        self.send_response(self.codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(self.cuerpo)))
        self.end_headers()
        self.wfile.write(self.cuerpo)

    def log_message(self, *_):
        pass


# --------------------------------------------------------------------------------------------- un Vör en su terminal


class Vor:
    def __init__(self, caso, nombre, d):
        self.caso, self.nombre, self.d = caso, nombre, d
        self.cerrojo = threading.RLock()
        self.sucesos, self.marcas, self.muestras, self.vistos = [], {}, {}, []
        self.leyendo, self.colgado, self.acabar = True, False, False
        self.fin = self.rc = self.senal = None
        self.casa = tempfile.mkdtemp(dir=caso.tmp)
        os.chown(self.casa, d["uid"], d["uid"])
        columnas, filas = d["tam"]
        self.maestro, self.esclavo = pty.openpty()
        os.set_inheritable(self.esclavo, False)
        os.fchown(self.esclavo, d["uid"], 5)
        self._winsize(columnas, filas)
        self.terminal = Terminal(columnas or 80, filas or 24, lambda x: os.write(self.maestro, x))
        self._apuntar("s", PREVIO)
        self.antes, self.originales = self._modos(), termios.tcgetattr(self.esclavo)
        self.llena, self.modos_antes_de_parar = [], None
        env = {"HOME": self.casa, "PATH": "/usr/local/bin:/usr/bin:/bin"}
        env.update(d["env"])
        if d.get("reloj"):
            env.update(LD_PRELOAD="/banco/reloj_t020.so", RELOJ_T020=caso.fichero_reloj)
        self.tuberias = {}
        sitios = {}
        for i, k in enumerate(("entrada", "salida", "errores")):
            que = d.get(k, "tty")
            if que == "tty":
                sitios[k] = self.esclavo
            elif que == "nada":
                sitios[k] = os.open("/dev/null", os.O_RDWR)
            elif que == "tuberia":
                r, w = os.pipe()
                sitios[k] = r if i == 0 else w
                self.tuberias[k] = w if i == 0 else r
            else:  # cerrada
                sitios[k] = None
        cerrar = [i for i, k in enumerate(("entrada", "salida", "errores")) if sitios[k] is None]
        controla = not d.get("sin_tty")

        def antes_de_ejecutar():
            if controla:
                fcntl.ioctl(self.esclavo, termios.TIOCSCTTY, 0)
            for x in cerrar:
                os.close(x)

        orden, programa = [d.get("argv0", "vor")] + d["args"], d["programa"]
        aviso = None
        if d.get("capas"):  # la terminal es de otra shell, y Vör lo lanza una intermedia
            aviso = os.path.join(caso.tmp, "capas-" + nombre)
            orden, programa = [sys.executable, "-B", os.path.abspath(__file__), "--capas", aviso, programa] + orden, sys.executable
            os.close(os.open(aviso, os.O_CREAT | os.O_WRONLY))
            os.chown(aviso, d["uid"], d["uid"])
        self.t = caso.reloj()
        self.p = subprocess.Popen(orden, executable=programa, env=env, cwd=self.casa,
                                  stdin=sitios["entrada"], stdout=sitios["salida"], stderr=sitios["errores"], user=d["uid"], group=d["uid"],
                                  extra_groups=[LECTURA],
                                  start_new_session=True, preexec_fn=antes_de_ejecutar)
        for k, x in sitios.items():
            if x is not None and x != self.esclavo:
                os.close(x)
        self.pid, self.intermedia = self.p.pid, None
        if aviso:
            hasta = time.monotonic() + 10
            while not (x := open(aviso).read()).endswith("\n") and time.monotonic() < hasta:
                time.sleep(0.01)
            self.intermedia, self.pid = map(int, x.split())
        self.salidas = {k: b"" for k in self.tuberias}
        for f in (self._leer, self._vigilar) + ((self._disparar,) if d.get("matar") else ()):
            threading.Thread(target=f, daemon=True).start()
        for k in self.tuberias:
            if k != "entrada":
                threading.Thread(target=self._leer_tuberia, args=(k,), daemon=True).start()

    # --- la terminal

    def _winsize(self, columnas, filas):
        fcntl.ioctl(self.maestro, termios.TIOCSWINSZ, struct.pack("HHHH", filas, columnas, 0, 0))

    def _modos(self):
        m = termios.tcgetattr(self.esclavo)
        m[6] = [x if isinstance(x, int) else x[0] for x in m[6]]
        return m + [fcntl.fcntl(self.esclavo, fcntl.F_GETFL)]

    def _apuntar(self, que, *datos):
        with self.cerrojo:
            if que == "s":
                self.terminal.escribir(datos[0])
                self.sucesos.append([self.caso.reloj(), "s", b64(datos[0])])
            else:
                self.terminal.redimensionar(*datos)
                self.sucesos.append([self.caso.reloj(), "r", *datos])

    def _leer(self):
        while not self.acabar:
            if not self.leyendo or self.colgado:
                time.sleep(0.02)
                continue
            try:
                if select.select([self.maestro], [], [], 0.05)[0]:
                    self._apuntar("s", os.read(self.maestro, 65536))
            except (OSError, ValueError):
                time.sleep(0.05)

    def _leer_tuberia(self, k):
        while x := os.read(self.tuberias[k], 65536):
            self.salidas[k] += x

    # --- el proceso

    def _vigilar(self):
        if self.pid == self.p.pid:
            rc = self.p.wait()
        else:  # hasta que muere la shell intermedia, no es hijo de este proceso
            while True:
                try:
                    pid, estado = os.waitpid(self.pid, os.WNOHANG)
                    if pid:
                        rc = os.waitstatus_to_exitcode(estado)
                        break
                except ChildProcessError:
                    pass
                time.sleep(0.01)
        self.fin, self.rc = self.caso.reloj(), rc

    def _disparar(self):
        """Una señal en cuanto la terminal cambia de modo, en cuanto escribe algo o a los tantos milisegundos."""
        m = self.d["matar"]
        hasta = time.monotonic() + 3
        while self.fin is None and time.monotonic() < hasta:
            if m["al"] == "termios" and self._modos() != self.antes:
                break
            if m["al"] == "salida" and select.select([self.maestro], [], [], 0)[0]:
                break
            if m["al"] == "ms" and self.caso.reloj() - self.t >= m["ms"] / 1000:
                break
        self.mandar_senal(m["senal"])

    def mandar_senal(self, nombre):
        if self.fin is None:
            self.senal = self.caso.reloj()
            try:
                os.kill(self.pid, getattr(signal, "SIG" + nombre))
            except ProcessLookupError:
                pass

    def huerfano(self):
        """Muere la shell intermedia que lanzó a Vör, y la de fuera recupera la terminal."""
        self.marcar("huerfano")
        os.kill(self.intermedia, signal.SIGKILL)

    def _escribible(self):
        """Si cabe un byte más en la terminal, visto desde un descriptor propio: el de Vör no se toca."""
        if self.colgado:
            return False
        x = os.open(os.ttyname(self.esclavo), os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            return os.write(x, b"\r") == 1  # lo único que no cambia nada: Vör coloca el cursor antes de escribir
        except BlockingIOError:
            return False
        finally:
            os.close(x)

    def llenar(self, detener):
        """Deja la terminal sin leer y llena: quien escriba ahora se queda esperando. Con `detener`, además no saca nada aunque se
        tire lo pendiente, como la consola con Bloq Despl."""
        self.leyendo = False
        time.sleep(0.12)  # lo que tarda en enterarse el hilo que lee
        x = os.open(os.ttyname(self.esclavo), os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
        seguidas = 0
        while seguidas < 10:  # el kernel la vacía a ratos en su propia cola
            for n in (4096, 256, 1):  # cuando ya no cabe un trozo grande, todavía cabe uno pequeño
                try:
                    while True:
                        os.write(x, b"\r" * n)
                        seguidas = 0
                except BlockingIOError:
                    pass
            seguidas += 1
            time.sleep(0.01)
        os.close(x)
        if detener:
            termios.tcflow(self.esclavo, termios.TCOOFF)
        self.marcar("llena")
        self.llena = [not self._escribible()]

    def ensuciar(self, texto):
        """Lo que hace una shell con la terminal mientras Vör está parado: vuelve a sus modos y escribe."""
        self.modos_antes_de_parar = self._modos()
        termios.tcsetattr(self.esclavo, termios.TCSANOW, self.originales)
        os.write(self.esclavo, texto)

    def muestra(self):
        """Lo que se ve del proceso desde fuera."""
        d, base = {"t": self.caso.reloj()}, "/proc/%d/" % self.pid
        try:
            d["modos"] = None if self.colgado else self._modos()
            with open(base + "status") as h:
                estado = dict(x.split(":", 1) for x in h.read().splitlines() if ":" in x)
            with open(base + "stat") as h:
                campos = h.read().rsplit(")", 1)[1].split()
            d.update(estado=campos[0], cpu=(int(campos[11]) + int(campos[12])) / TIC, hwm=int(estado.get("VmHWM", "0").split()[0]),
                     hilos=int(estado["Threads"]))
            with open("/proc/%d/task/%d/children" % (self.pid, self.pid)) as h:
                d["hijos"] = h.read().split()
            enlaces = []
            for x in os.listdir(base + "fd"):
                try:
                    enlaces.append(os.readlink(base + "fd/" + x))
                except OSError:
                    pass
            red = set()
            for f in ("tcp", "tcp6", "udp", "udp6", "raw", "raw6", "icmp", "icmp6"):
                try:
                    with open("/proc/net/" + f) as h:
                        red |= {"socket:[%s]" % x.split()[9] for x in h.read().splitlines()[1:]}
                except OSError:
                    pass
            d["fds"], d["red"] = sorted(enlaces), sorted(set(enlaces) & red)
        except (OSError, IndexError, KeyError, ValueError) as e:
            d["error"] = repr(e)
        return d

    def marcar(self, nombre):
        with self.cerrojo:
            self.marcas[nombre] = [self.caso.reloj(), len(self.sucesos)]

    def esperar_fin(self, plazo):
        hasta = time.monotonic() + plazo
        while self.fin is None and time.monotonic() < hasta:
            time.sleep(0.01)
        return self.fin is not None

    def despedir(self):
        """Si sigue vivo, `q`. Después, lo que queda de él."""
        if self.llena:
            self.llena.append(not self._escribible())
            termios.tcflow(self.esclavo, termios.TCOON)
        self.leyendo = True
        self.muestras["final"] = self.muestra() if self.fin is None else None
        self.pidio_salir = None
        if self.fin is None and not self.colgado and self.d.get("despedir", True):
            self.pidio_salir = self.caso.reloj()
            os.write(self.maestro, b"q")
            self.esperar_fin(4)
        self.a_la_fuerza = self.fin is None
        if self.a_la_fuerza:
            self.muestras["colgado"] = self.muestra()
            os.kill(self.pid, signal.SIGKILL)
            self.esperar_fin(3)
        time.sleep(0.2)
        self.acabar = True
        self.despues = None if self.colgado else self._modos()
        if self.intermedia:
            self.p.kill()  # la shell de fuera

    def volcar(self):
        return {"t": self.t, "fin": self.fin, "rc": self.rc, "senal": self.senal, "colgado": self.colgado, "a_la_fuerza": self.a_la_fuerza,
                "pidio_salir": self.pidio_salir, "antes": self.antes, "despues": self.despues, "sucesos": self.sucesos,
                "marcas": self.marcas, "muestras": self.muestras, "vistos": self.vistos, "tam": self.d["tam"],
                "llena": self.llena, "modos_antes_de_parar": self.modos_antes_de_parar,
                "deja": sorted(os.listdir(self.casa)), "salidas": {k: b64(v) for k, v in self.salidas.items()}}


# --------------------------------------------------------------------------------------------- el caso


class Caso:
    def __init__(self, d):
        self.d, self.origen = d, time.monotonic()
        self.datos = {k: zlib.decompress(de_b64(v)) for k, v in d["datos"].items()}
        self.ordenes, self.vors, self.servidores, self.activo = {}, {}, [], None
        self.cerrojo = threading.Lock()
        self.nucleo = None
        self.indiscretas = []  # conexiones a los otros sockets de la carpeta
        self.pared, self.saltos = time.time(), []  # la hora de pared al empezar, y [cuándo, cuántos segundos] se desplaza la de los Vör
        self.parones = []  # con `pulso`: [desde, hasta] de cada rato en el que el equipo no dejó correr ni al banco

    def reloj(self):
        return round(time.monotonic() - self.origen, 4)

    def orden(self, nombre):
        with self.cerrojo:
            return self.ordenes.setdefault(nombre, threading.Event())

    def preparar(self):
        T.aislar()
        self.direcciones = T.Direcciones()
        os.makedirs("/run/vanaheim", exist_ok=True)
        montar("tmpfs", "/run/vanaheim", "tmpfs")
        os.chmod("/run/vanaheim", 0o1777)
        montar("tmpfs", "/mnt", "tmpfs")
        os.chmod("/mnt", 0o755)
        self.tmp = "/mnt"
        self.poner_fichero("passwd", self.d["passwd"])
        self.poner_fichero("group", self.d["group"])
        self.fichero_reloj = "/mnt/reloj"
        with open(self.fichero_reloj, "wb") as h:
            h.write(struct.pack("q", 0))
        for nombre in OTROS_SOCKETS:
            s = escuchar("/run/vanaheim/" + nombre, 991)
            threading.Thread(target=self._indiscreta, args=(s, nombre), daemon=True).start()

    def _indiscreta(self, s, nombre):
        while True:
            s.accept()
            self.indiscretas.append(nombre)

    def _pulso(self):
        antes = self.reloj()
        while True:
            time.sleep(PULSO_S)
            ahora = self.reloj()
            if ahora - antes > PULSO_S + PARON_S:
                self.parones.append([antes, ahora])
            antes = ahora

    def poner_fichero(self, nombre, texto):
        with open("/mnt/" + nombre, "w") as h:
            h.write(texto)
        os.chmod("/mnt/" + nombre, 0o644)
        montar("/mnt/" + nombre, "/etc/" + nombre, None, MS_BIND)

    # --- vanaheimd de verdad

    def nucleo_preparar(self, d):
        for x in (d["pi"], d["nornas"]):
            self.direcciones.poner(x)
        os.makedirs("/etc/vanaheim", exist_ok=True)
        montar("tmpfs", "/etc/vanaheim", "tmpfs")
        for nombre, datos, modo in (("vanaheimd.conf", d["conf"], 0o644), ("hlidskjalf.token", d["token"], 0o640)):
            with open("/etc/vanaheim/" + nombre, "w") as h:
                h.write(datos)
            os.chown("/etc/vanaheim/" + nombre, 0, B.GID)
            os.chmod("/etc/vanaheim/" + nombre, modo)
        os.chmod("/etc/vanaheim", 0o755)
        Nornas.cuerpo = de_b64(d["resumen"])
        self.nornas_en_marcha()
        if d.get("vecinos"):  # T-023: midgard contesta también al ping (lo hace el kernel) y al DNS; los demás vecinos, solo al ping
            T._ajuste("ping_group_range", "0 2147483647")
            for x in d["vecinos"]:
                self.direcciones.poner(x)
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("0.0.0.0", 53))
            threading.Thread(target=self._dns, args=(s, d["nornas"]), daemon=True).start()

    def nornas_en_marcha(self):
        self.nornas = http.server.ThreadingHTTPServer((self.d["nucleo"]["nornas"], self.d["nucleo"]["puerto"]), Nornas)
        threading.Thread(target=self.nornas.serve_forever, args=(0.05,), daemon=True).start()

    @staticmethod
    def _dns(s, midgard):
        while True:
            q, quien = s.recvfrom(4096)
            for _origen, _puerto, datos in T.respuestas_dns("normal", q, midgard):
                s.sendto(datos, quien)

    def desplazar(self, segundos):
        """La hora de pared que ven los Vör lanzados con `reloj`."""
        with open(self.fichero_reloj, "r+b") as h:
            h.write(struct.pack("q", segundos))
        self.saltos.append([self.reloj(), segundos])

    def nucleo_arrancar(self):
        self.nucleo = subprocess.Popen([self.d["nucleo"]["programa"]], env={"PATH": "/usr/bin:/bin"}, user=B.UID, group=B.GID,
                                       extra_groups=[LECTURA], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # --- los pasos

    def hacer(self, x):
        que = x["h"]
        v = self.vors.get(x.get("en", "a"))
        if que == "esperar":
            time.sleep(x["s"])
        elif que == "lanzar":
            self.vors[x.get("en", "a")] = Vor(self, x.get("en", "a"), x["d"])
        elif que == "orden":
            self.orden(x["nombre"]).set()
        elif que == "servidor":
            self.activo = Servidor(self, self.d["servidores"][x["n"]])
            self.servidores.append(self.activo)
        elif que == "parar_servidor":
            self.activo.parar()
        elif que == "nucleo":
            self.nucleo_arrancar()
        elif que == "matar_nucleo":
            self.nucleo.kill()
            self.nucleo.wait()
        elif que == "reloj":
            self.desplazar(x["s"])
        elif que == "hora":  # la hora de pared pasa a ser esa, en segundos desde 1970
            self.desplazar(round(x["epoca"] - time.time()))
        elif que == "nornas":  # deja de escuchar, vuelve, o contesta con otro código
            Nornas.codigo = x.get("codigo", 200)
            if x.get("parar"):
                self.nornas.shutdown()
                self.nornas.server_close()
            elif x.get("arrancar"):
                self.nornas_en_marcha()
        elif que == "quitar":  # esas direcciones dejan de contestar
            for ip in x["ips"]:
                self.direcciones.quitar(ip)
        elif que == "poner":
            for ip in x["ips"]:
                self.direcciones.poner(ip)
        elif que in ("ver", "no_ver"):  # espera a que un texto aparezca o desaparezca
            hasta = time.monotonic() + x["plazo"]
            while True:
                with v.cerrojo:
                    esta = x["texto"] in v.terminal.texto()
                if esta == (que == "ver") or time.monotonic() > hasta or v.fin is not None:
                    break
                time.sleep(0.02)
            v.vistos.append([v.caso.reloj(), que, x["texto"], esta == (que == "ver")])
        elif que == "foto":
            time.sleep(x.get("calma", 0.3))
            v.marcar(x["nombre"])
            v.muestras[x["nombre"]] = v.muestra()
        elif que == "teclas":
            for trozo in x["trozos"]:
                os.write(v.maestro, de_b64(trozo))
                time.sleep(x.get("pausa", 0.03))
        elif que == "tam":
            v._apuntar("r", x["c"] or 80, x["f"] or 24)
            v._winsize(x["c"], x["f"])
        elif que == "senal":
            v.mandar_senal(x["nombre"])
        elif que == "colgar":  # lo que pasa cuando se corta la sesión ssh
            v.marcar("colgar")
            v.colgado = True
            time.sleep(0.1)
            os.close(v.esclavo)
            os.close(v.maestro)
        elif que == "marca":
            v.marcar(x["nombre"])
        elif que == "medir":
            v.muestras[x["nombre"]] = v.muestra()
        elif que == "leer":
            v.leyendo = x["si"]
        elif que == "llenar":
            v.llenar(x["detener"])
        elif que == "huerfano":
            v.huerfano()
        elif que == "ensuciar":
            v.ensuciar(de_b64(x["texto"]))
        elif que == "fin":
            v.esperar_fin(x["plazo"])
        else:
            raise ValueError(que)

    def ejecutar(self):
        self.preparar()
        if self.d.get("nucleo"):
            self.nucleo_preparar(self.d["nucleo"])
        if self.d.get("pulso"):
            threading.Thread(target=self._pulso, daemon=True).start()
        for x in self.d["pasos"]:
            self.hacer(x)
        hilos = [threading.Thread(target=v.despedir) for v in self.vors.values()]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        res = {"final": self.reloj(), "vors": {k: v.volcar() for k, v in self.vors.items()}, "indiscretas": self.indiscretas, "parones": self.parones,
               "pared": self.pared, "saltos": self.saltos,
               "servidores": [{"t": s.t, "conexiones": [c.volcar() for c in s.conexiones]} for s in self.servidores]}
        if self.nucleo:
            self.nucleo.kill()
        return res


# --------------------------------------------------------------------------------------------- órdenes


def capas(aviso, programa, *orden):
    """Una shell de sesión que lanza otra, y esta a Vör, cada una en su grupo. Cuando la de en medio muere, la de fuera recupera la
    terminal y sus modos, como hace bash. Así, Vör se queda en un grupo huérfano: no recibe ninguna señal y leer le da error."""
    signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    modos = termios.tcgetattr(0)
    intermedia = os.fork()
    if not intermedia:
        os.setpgid(0, 0)
        vor = os.fork()
        if not vor:
            os.setpgid(0, 0)
            os.tcsetpgrp(0, os.getpid())
            signal.signal(signal.SIGTTOU, signal.SIG_DFL)
            os.execv(programa, orden)
        with open(aviso, "w") as h:
            h.write("%d %d\n" % (os.getpid(), vor))
        while True:
            signal.pause()
    os.waitpid(intermedia, 0)
    os.tcsetpgrp(0, os.getpgrp())
    termios.tcsetattr(0, termios.TCSANOW, modos)
    while True:
        signal.pause()


def un_caso():
    ctypes.CDLL(None).prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)  # si muere quien lanzó a Vör, su padre pasa a ser este proceso
    try:
        res = Caso(json.load(sys.stdin)).ejecutar()
    except Exception:  # noqa: BLE001 - se enseña en la prueba
        res = {"error": traceback.format_exc()[-1500:]}
    sys.stdout.write(b64(zlib.compress(json.dumps(res).encode(), 3)))
    sys.stdout.flush()
    os._exit(0)  # hay hilos esperando


def lanzar_caso(d, res):
    p = subprocess.run([sys.executable, "-B", os.path.abspath(__file__), "--caso"], input=json.dumps(d).encode(), capture_output=True,
                       timeout=d["tope"])
    res[d["id"]] = p.stdout.decode() or b64(zlib.compress(json.dumps({"error": p.stderr.decode("utf-8", "replace")[-1500:]}).encode()))


def seguro(d, res):
    try:
        lanzar_caso(d, res)
    except subprocess.TimeoutExpired:
        res[d["id"]] = b64(zlib.compress(json.dumps({"error": "el caso no acabó en %s s" % d["tope"]}).encode()))


def todos():
    """Primero, de uno en uno, los que miden cuánto tarda algo; después, todos los demás a la vez."""
    res, casos = {}, json.load(sys.stdin)["casos"]
    for d in casos:
        if d.get("solo"):
            seguro(d, res)
    hilos = []
    for d in sorted((d for d in casos if not d.get("solo")), key=lambda d: -d["tope"]):
        hilos.append(threading.Thread(target=seguro, args=(d, res)))
        hilos[-1].start()
        time.sleep(0.05)
    for h in hilos:
        h.join()
    json.dump(res, sys.stdout)


if __name__ == "__main__":
    if sys.argv[1:] == ["--caso"]:
        un_caso()
    elif sys.argv[1:2] == ["--capas"]:
        capas(*sys.argv[2:])
    else:
        todos()

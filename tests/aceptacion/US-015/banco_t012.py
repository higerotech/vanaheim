"""Banco de pruebas de T-012 (HIG-287). Corre DENTRO del contenedor; no contiene ningún oráculo.

Amplía el de T-011 (banco_t011.py): cada caso sigue teniendo su propia red, su chroot, su Nornas y sus destinos. Añade:

- /etc/passwd, /etc/group y /run/vanaheim en el chroot, y lo que el caso quiera dejar antes en el sitio del socket;
- sesiones de clientes con el uid y los grupos que diga el caso, que apuntan a qué hora llega cada mensaje;
- un vigilante que ve por qué permisos pasa el socket mientras se abre;
- los casos del crate `ipc`: un servidor falso con otro uid y la sonda (sonda_t012.rs) como cliente.

`vanaheimd` corre como 990:990, sin capacidades, con no_new_privs, la umask de su unidad y solo los grupos del caso.
"""

import ctypes
import json
import os
import select
import shutil
import signal
import socket
import stat
import subprocess
import sys
import threading
import time
import zlib

import banco_t010 as B
import banco_t011 as T

LIBC, b64, de_b64 = T.LIBC, B.b64, B.de_b64
SOCKET = "run/vanaheim/estado.sock"
SETRESUID, SETRESGID, SETGROUPS = {"x86_64": (117, 119, 116), "aarch64": (147, 149, 159)}[os.uname().machine]
IDLE = 5  # SCHED_IDLE


def _llamar(numero, *args):
    args = [x if isinstance(x, ctypes.Array) else ctypes.c_long(x) for x in args]
    T._sistema(LIBC.syscall(ctypes.c_long(numero), *args) == 0, "syscall %d" % numero)


def conectar(ruta, uid, gid, grupos):
    """Una conexión hecha con esa identidad. Las funciones de Python la cambiarían en todos los hilos; la llamada al
    sistema, solo en este, y el kernel apunta la del hilo que conecta."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(3)
    try:
        _llamar(SETGROUPS, len(grupos), (ctypes.c_uint32 * len(grupos))(*grupos))
        _llamar(SETRESGID, -1, gid, -1)
        _llamar(SETRESUID, -1, uid, -1)
        s.connect(ruta)
    except OSError:
        s.close()
        raise
    finally:
        _llamar(SETRESUID, -1, 0, -1)
        _llamar(SETRESGID, -1, 0, -1)
        _llamar(SETGROUPS, 0, 0)
    s.settimeout(None)
    return s


RAFAGA_S = 8


class Sesion:
    """Un cliente del socket de estado: manda lo que diga el caso y apunta todo lo que recibe."""

    def __init__(self, ruta, reloj, d):
        self.d, self.reloj, self.t = d, reloj, reloj()
        self.error = self.enviado = self.fin = self.cerrada = None
        self.datos, self.llegadas = [], []
        try:
            self.s = conectar(ruta, *d["quien"])
        except OSError as e:
            self.error = type(e).__name__
            return
        for f in (self._mandar, self._leer if d.get("leer", True) else self._mirar):
            threading.Thread(target=f, daemon=True).start()

    def _mandar(self):
        for espera, datos in self.d["enviar"]:
            time.sleep(espera)
            try:
                self.s.sendall(de_b64(datos))
                self.enviado = self.reloj()
            except OSError:
                return

    def _leer(self):
        while True:
            try:
                x = self.s.recv(65536)
            except OSError as e:
                return self._acabar(type(e).__name__)
            t = self.reloj()
            if not x:
                return self._acabar("fin")
            self.datos.append(x)
            self.llegadas += [t] * x.count(b"\n")

    def _mirar(self):
        """No lee nada: solo espera a que el servidor cierre."""
        p = select.poll()
        p.register(self.s, 0)
        p.poll()
        self._acabar("fin")

    def _acabar(self, como):
        if self.cerrada is None:
            self.fin = [self.reloj(), como]

    def cerrar(self):
        if self.error is None and self.cerrada is None:
            self.cerrada = self.reloj()
            try:
                self.s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.s.close()

    def volcar(self):
        return {"t": self.t, "error": self.error, "enviado": self.enviado, "fin": self.fin, "cerrada": self.cerrada,
                "uid": self.d["quien"][0], "llegadas": self.llegadas, "datos": b64(zlib.compress(b"".join(self.datos), 1))}


class Caso(T.Caso):
    def __init__(self, d, binario, libs):
        super().__init__(d, binario, libs)
        self.ruta = os.path.join(self.raiz, SOCKET)
        self.carpeta = os.path.dirname(self.ruta)
        self.sesiones, self.mudas, self.mirado, self.rafagas, self.a_mano = {}, [], {}, {}, {}
        self.abierto = self.otro = None

    # --- lo que hay en el chroot

    def preparar_raiz(self):
        super().preparar_raiz()
        with open(self.raiz + ".json", "w") as h:  # para `lanzar`
            json.dump({k: self.d.get(k) for k in ("grupos", "umask", "vigilar")}, h)
        for f in self.d["ficheros"]:
            self.escribir(f)
        if self.d.get("directorio"):
            self.crear_directorio(self.d["directorio"])
        for a in self.d.get("antes") or []:
            self.dejar(**a)
        self.previo = self.mirar()

    def escribir(self, f):
        """Un fichero del chroot, de una vez (rename)."""
        destino = os.path.join(self.raiz, f["ruta"])
        with open(destino + ".nuevo", "wb") as h:
            h.write(de_b64(f["datos"]))
        os.chmod(destino + ".nuevo", 0o644)
        os.rename(destino + ".nuevo", destino)

    def crear_directorio(self, modo):
        """/run/vanaheim. En el Pi es de root con 1755 y una ACL para los tres servidores; aquí, 1775 y grupo vanaheim."""
        os.makedirs(self.carpeta, exist_ok=True)
        os.chown(self.carpeta, 0, B.GID)
        os.chmod(self.carpeta, modo)

    def dejar(self, que, uid=B.UID, gid=None):
        """Lo que otro dejó en el sitio del socket."""
        if que in ("abandonado", "vivo", "cola_llena"):
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.bind(self.ruta)
            os.chmod(self.ruta, 0o660)
            if que == "abandonado":
                s.close()
            else:
                s.listen(0 if que == "cola_llena" else 64)
                self.otro = [s]
            while que == "cola_llena":
                x = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                x.setblocking(False)
                self.otro.append(x)
                try:
                    x.connect(self.ruta)
                except BlockingIOError:
                    break
        elif que == "fichero":
            with open(self.ruta, "w") as h:
                h.write("no soy un socket\n")
        elif que == "directorio":
            os.mkdir(self.ruta)
        elif que == "tuberia":
            os.mkfifo(self.ruta)
        elif que == "enlace":  # a un socket abandonado
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.bind(self.ruta + ".viejo")
            os.lchown(self.ruta + ".viejo", uid, uid)
            os.symlink("estado.sock.viejo", self.ruta)
        else:
            raise ValueError(que)
        os.lchown(self.ruta, uid, uid if gid is None else gid)

    def mirar(self):
        """Qué hay en el sitio del socket y qué más hay en la carpeta."""
        res = {"t": self.reloj(), "hay": None}
        try:
            res["lista"] = sorted(os.listdir(self.carpeta))
            st = os.lstat(self.ruta)
        except OSError:
            return res
        res["hay"] = {"id": [st.st_ino, st.st_mtime_ns], "modo": stat.S_IMODE(st.st_mode), "uid": st.st_uid, "gid": st.st_gid,
                      "socket": stat.S_ISSOCK(st.st_mode)}
        return res

    # --- acciones

    def hacer(self, a):
        que = a["hacer"]
        if que == "entrar":
            self.sesiones[a["nombre"]] = Sesion(self.ruta, self.reloj, a)
        elif que == "salir":
            self.sesiones[a["nombre"]].cerrar()
        elif que == "mirar":
            self.mirado[a["nombre"]] = self.mirar()
        elif que == "rafaga":
            self.rafagas[a["nombre"]] = self._rafaga(a)
        elif que == "callar_socket":
            for _ in range(a["n"]):
                try:
                    self.mudas.append(conectar(self.ruta, *a["quien"]))
                except OSError:
                    pass
        elif que == "a_mano":
            p = subprocess.run([sys.executable, "-B", T.__file__, "--lanzar", self.raiz, "--resumen"], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=10, env={"PATH": "/usr/bin:/bin"})
            self.a_mano[a["nombre"]] = {"rc": p.returncode, "salida": b64(p.stdout), "errores": b64(p.stderr)}
        elif que == "escribir":
            self.escribir(a["f"])
        elif que == "crear_directorio":
            self.crear_directorio(a["modo"])
        elif que == "borrar_socket":
            os.unlink(self.ruta)
        elif que == "parar":  # solo a este servicio; al acabar, el banco lo despierta o lo mata con SIGKILL
            self.p.send_signal(signal.SIGSTOP)
        elif que == "seguir":
            self.p.send_signal(signal.SIGCONT)
        elif que == "matar_otro":
            for s in self.otro:
                s.close()
        else:
            return super().hacer(a)
        self.hechas.append([self.reloj(), que])
        return None

    def _rafaga(self, a):
        """Entra y sale muchas veces seguidas. Con `esperar`, sale al recibir el primer mensaje; sin él, espera a que lo echen."""
        res, empieza = {"n": 0, "cerradas": 0, "bytes": 0, "errores": 0, "peor": 0.0}, self.reloj()
        for _ in range(a["n"]):
            t = self.reloj()
            if t > empieza + RAFAGA_S:  # si no los echan, no se espera a los mil
                break
            res["n"] += 1
            try:
                with conectar(self.ruta, *a["quien"]) as s:
                    s.settimeout(3)
                    try:
                        s.sendall(de_b64(a["datos"]))
                    except OSError:
                        pass  # ya lo han echado
                    recibido = b""
                    while not (a.get("esperar") and b"\n" in recibido):
                        try:
                            x = s.recv(65536)
                        except ConnectionResetError:
                            x = b""
                        if not x:
                            res["cerradas"] += 1
                            break
                        recibido += x
                    res["bytes"] += len(recibido)
            except OSError:
                res["errores"] += 1
            res["peor"] = max(res["peor"], self.reloj() - t)
        return res

    # --- el caso

    def _toca(self, cuando, casa, t):
        """Añade {"abierto": s}: segundos desde que el socket aparece."""
        if self.abierto is None:
            hay = self.mirar()["hay"]
            if hay and hay["socket"] and (self.previo["hay"] or {}).get("id") != hay["id"]:
                self.abierto = self.reloj()
        if "abierto" in cuando:
            return self.abierto is not None and t >= self.abierto + cuando["abierto"]
        return super()._toca(cuando, casa, t)

    def _correr_caso(self, casa):
        vigilante = None
        if self.d.get("vigilar"):
            vigilante = subprocess.Popen([sys.executable, "-B", T.__file__, "--vigilar", self.carpeta], stdout=subprocess.PIPE)
            vigilante.stdout.readline()
        res = super()._correr_caso(casa)
        vistos = []
        if vigilante:
            time.sleep(0.3)
            vigilante.kill()
            vistos = [json.loads(x) for x in vigilante.stdout.read().splitlines()]
        self.mirado["final"] = self.mirar()
        abiertas = 0
        for s in self.mudas:
            p = select.poll()
            p.register(s, 0)
            abiertas += not p.poll(0)
        for s in self.sesiones.values():
            s.cerrar()
        res.update(sesiones={k: s.volcar() for k, s in self.sesiones.items()}, abierto=self.abierto, previo=self.previo,
                   mirado=self.mirado, rafagas=self.rafagas, a_mano=self.a_mano, vigilado=vistos, mudas=[len(self.mudas), abiertas])
        return res


def lanzar(raiz, args):
    """Como el de T-011, con los grupos, la umask y la prioridad del caso."""
    with open(raiz + ".json") as h:
        op = json.load(h)
    if op["vigilar"]:  # solo avanza cuando el vigilante, en la misma CPU, no tiene nada que mirar
        os.sched_setaffinity(0, {0})
        os.sched_setscheduler(0, IDLE, os.sched_param(0))
    os.chroot(raiz)
    os.chdir("/")
    for cap in range(64):
        if LIBC.prctl(24, cap, 0, 0, 0) != 0:  # PR_CAPBSET_DROP, hasta la última que exista
            break
    os.setgroups(op["grupos"])
    os.setresgid(B.GID, B.GID, B.GID)
    os.setresuid(B.UID, B.UID, B.UID)
    os.umask(op["umask"])
    T._sistema(LIBC.prctl(38, 1, 0, 0, 0) == 0, "no_new_privs")
    os.execve("/vanaheimd", ["/vanaheimd"] + args, {"PATH": "/usr/bin:/bin"})


def vigilar(carpeta):
    """Enseña los permisos de todo lo que hay en la carpeta cada vez que algo cambia. El servicio corre en la misma CPU con
    la prioridad más baja: el kernel se la quita en cuanto hay un cambio, así que ningún permiso intermedio se escapa."""
    os.sched_setaffinity(0, {0})
    fd = LIBC.inotify_init1(0)
    T._sistema(fd >= 0 and LIBC.inotify_add_watch(fd, carpeta.encode(), 0x100 | 0x80 | 0x40 | 0x4) >= 0, "inotify")
    print("listo", flush=True)
    while True:
        os.read(fd, 65536)
        for nombre in os.listdir(carpeta):
            try:
                st = os.lstat(os.path.join(carpeta, nombre))
            except OSError:
                continue
            print(json.dumps([nombre, stat.S_IMODE(st.st_mode), st.st_uid, st.st_gid]), flush=True)


# --------------------------------------------------------------------------------------------- crate ipc


class CasoIpc:
    """La sonda del crate `ipc` contra un servidor falso, que es otro proceso con el uid que diga el caso."""

    def __init__(self, d, _binario, libs):
        self.d, self.libs = d, libs
        self.raiz = os.path.join(B.RAICES, d["id"])

    def ejecutar(self):
        d, carpeta = self.d, os.path.join(self.raiz, "run/vanaheim")
        os.makedirs(carpeta)
        os.makedirs(os.path.join(self.raiz, "etc"))
        os.chmod(carpeta, 0o777)
        for f in d["ficheros"]:
            with open(os.path.join(self.raiz, f["ruta"]), "wb") as h:
                h.write(de_b64(f["datos"]))
        for lib in self.libs:
            os.makedirs(os.path.dirname(self.raiz + lib), exist_ok=True)
            os.link(os.path.realpath(lib), self.raiz + lib)
        shutil.copy(d["sonda"], os.path.join(self.raiz, "sonda"))
        os.chmod(os.path.join(self.raiz, "sonda"), 0o755)
        leer, escribir = os.pipe()
        fin_r, fin_w = os.pipe()
        listo_r, listo_w = os.pipe()
        t0 = time.monotonic()  # el mismo reloj en los dos procesos
        hijo = os.fork()
        if hijo == 0:
            try:
                os.close(fin_w)
                self._servir(t0, listo_w, fin_r, escribir)
            finally:
                os._exit(0)
        os.close(escribir)
        os.close(fin_r)
        os.close(listo_w)
        os.read(listo_r, 1)
        p = subprocess.run(["/usr/sbin/chroot", "--userspec=470:470", "--groups=", self.raiz, "/sonda", "/" + SOCKET, d["usuario"]],
                           input="".join(x + "\n" for x in d["ordenes"]).encode(), capture_output=True, timeout=40)
        os.close(fin_w)
        servidor = b""
        while x := os.read(leer, 65536):
            servidor += x
        os.waitpid(hijo, 0)
        shutil.rmtree(self.raiz, ignore_errors=True)
        return {"rc": p.returncode, "salida": b64(p.stdout), "errores": b64(p.stderr), "servidor": json.loads(servidor or b"null")}

    def _servir(self, t0, listo, fin, resultado):
        d = self.d
        reloj = lambda: time.monotonic() - t0  # noqa: E731
        res = {"conexiones": 0, "recibido": [], "cierre": None, "enviados": 0}
        if d.get("uid") is None:
            os.write(listo, b"x")
            os.write(resultado, json.dumps(res).encode())
            return
        os.setgroups([])
        os.setresgid(d["uid"], d["uid"], d["uid"])
        os.setresuid(d["uid"], d["uid"], d["uid"])
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(os.path.join(self.raiz, SOCKET))
        os.chmod(os.path.join(self.raiz, SOCKET), 0o666)
        s.listen(8)
        os.write(listo, b"x")

        def atender():
            c, _ = s.accept()
            res["conexiones"] += 1

            def leer():
                while True:
                    try:
                        x = c.recv(65536)
                    except OSError:
                        x = b""
                    if not x:
                        res["cierre"] = reloj()
                        return
                    res["recibido"].append([reloj(), b64(x)])
            if d["lee"]:
                threading.Thread(target=leer, daemon=True).start()
            for paso, valor in d["guion"]:
                try:
                    if paso == "mandar":
                        c.sendall(de_b64(valor))
                        res["enviados"] += len(de_b64(valor))
                    elif paso == "esperar":
                        time.sleep(valor)
                    elif paso == "cerrar":
                        c.shutdown(socket.SHUT_RDWR)
                    elif paso == "soltar":  # con lee=False, se va sin haber leído nada
                        c.close()
                except OSError:
                    return
        threading.Thread(target=atender, daemon=True).start()
        os.read(fin, 1)  # hasta que la sonda termina
        time.sleep(0.1)
        os.write(resultado, json.dumps(res).encode())


# --------------------------------------------------------------------------------------------- órdenes

if __name__ == "__main__":
    # El banco de T-011 reparte los casos y lanza los procesos; aquí se le dice que el programa y el caso son estos.
    T.__file__ = os.path.abspath(__file__)
    T.Caso = lambda d, binario, libs: (CasoIpc if d.get("ipc") else Caso)(d, binario, libs)
    modo = sys.argv[1] if len(sys.argv) > 1 else ""
    if modo == "--lanzar":
        lanzar(sys.argv[2], sys.argv[3:])
    elif modo == "--vigilar":
        vigilar(sys.argv[2])
    elif modo == "--caso":
        T.un_caso()
    else:
        T.todos()

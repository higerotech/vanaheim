"""Banco de pruebas de T-010 (HIG-283). Corre DENTRO del contenedor; no contiene ningún oráculo.

Lee de la entrada estándar {"binario": ruta, "casos": [...]}, ejecuta cada caso contra un Nornas falso y escribe en la
salida estándar lo que se observó. Las comprobaciones están en las pruebas del host (prueba_t010_*.py).

Cada caso tiene su propio chroot, con sus /etc/vanaheim/vanaheimd.conf y /etc/vanaheim/hlidskjalf.token, y su propio
puerto: por eso corren a la vez aunque las rutas del binario sean fijas. El binario corre como 990:990, sin
privilegios, como el usuario `vanaheim` del Pi. El contenedor no tiene red: solo loopback, con 192.0.2.1 añadida a `lo`.

Este fichero no imprime nunca un token: lo que devuelve lo oculta el host antes de enseñarlo.
"""

import base64
import contextlib
import fcntl
import json
import os
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

IP = "192.0.2.1"  # RFC 5737; la de los ejemplos del repositorio
IP_AJENA = "127.0.0.1"
UID = GID = 990
RAICES = "/tmp/raices"
BASE_GENERADO = 1796585100
TOPE_INFINITO = 64 * 1024 * 1024
TURNOS = {}  # puerto fijo -> cerrojo: dos casos no pueden escuchar a la vez en el mismo


def b64(datos):
    return base64.b64encode(datos).decode("ascii")


def de_b64(texto):
    return base64.b64decode(texto)


def poner_ip():
    """192.0.2.1 en lo:1 (necesita CAP_NET_ADMIN)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        peticion = struct.pack("16sH2s4s8s", b"lo:1", socket.AF_INET, b"\0" * 2, socket.inet_aton(IP), b"\0" * 8)
        fcntl.ioctl(s, 0x8916, peticion)  # SIOCSIFADDR


def bibliotecas(binario):
    """Rutas de las bibliotecas dinámicas del binario (vacío si es estático)."""
    p = subprocess.run(["ldd", binario], capture_output=True, text=True)
    res = []
    for linea in p.stdout.splitlines():
        for palabra in linea.split():
            if palabra.startswith("/") and os.path.exists(palabra):
                res.append(palabra)
    return res


class Servidor:
    """Servidor HTTP/1.1 a mano, para poder gotear, colgarse, cortar o mentir. Una respuesta por conexión."""

    def __init__(self, ip, puerto, respuestas, nombre, reloj, registro):
        self.respuestas, self.nombre, self.reloj, self.registro = respuestas, nombre, reloj, registro
        self.cerrojo = threading.Lock()
        self.conexiones = 0
        self.atendidas = 0
        self.terminadas = 0
        self.enviados = 0
        self.fin = threading.Event()
        self.s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.bind((ip, puerto))
        self.puerto = self.s.getsockname()[1]

    def escuchar(self):
        self.s.listen(64)
        threading.Thread(target=self._aceptar, daemon=True).start()

    def _aceptar(self):
        while not self.fin.is_set():
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            with self.cerrojo:
                self.conexiones += 1
            threading.Thread(target=self._atender, args=(c,), daemon=True).start()

    def _atender(self, c):
        try:
            c.settimeout(20)
            cabeza = b""
            while b"\r\n\r\n" not in cabeza and len(cabeza) < 65536:
                trozo = c.recv(4096)
                if not trozo:
                    break
                cabeza += trozo
            if not cabeza:
                return
            lineas = cabeza.split(b"\r\n\r\n")[0].split(b"\r\n")
            cab = [linea.partition(b":")[::2] for linea in lineas[1:]]
            peticion = {"servidor": self.nombre, "t": self.reloj(), "linea": b64(lineas[0]),
                        "cabeceras": [[k.decode("latin-1").strip().lower(), b64(v.strip())] for k, v in cab]}
            with self.cerrojo:
                n = self.atendidas
                self.atendidas += 1
                self.registro.append(peticion)
            r = self.respuestas[min(n, len(self.respuestas) - 1)] if self.respuestas else {"colgar": True}
            autorizacion = [v.strip() for k, v in cab if k.strip().lower() == b"authorization"]
            if r.get("exige") is not None and autorizacion != [b"Bearer " + de_b64(r["exige"])]:
                r = {"estado": 401, "cuerpo": b64(b'{"error":"no autorizado"}')}
            try:
                self._responder(c, r, n)
            finally:
                peticion["t_fin"] = self.reloj()
                with self.cerrojo:
                    self.terminadas += 1
        except OSError:
            pass
        finally:
            try:
                c.close()
            except OSError:
                pass

    def _mandar(self, c, datos):
        c.sendall(datos)
        with self.cerrojo:
            self.enviados += len(datos)

    def _gotear(self, c, datos, cada):
        for i in range(len(datos)):
            if self.fin.wait(cada):
                return
            self._mandar(c, datos[i:i + 1])

    def _hasta_que_cierre(self, c):
        """No manda nada más, y espera a que el cliente se vaya o termine el caso."""
        c.settimeout(0.5)
        while not self.fin.is_set():
            try:
                if not c.recv(4096):
                    return
            except socket.timeout:
                continue

    def _responder(self, c, r, n):
        if self.fin.wait(r.get("retraso", 0)):
            return
        if r.get("colgar"):
            self._hasta_que_cierre(c)
            return
        if r.get("reset"):
            c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            return
        if r.get("crudo") is not None:
            self._mandar(c, de_b64(r["crudo"]))
            return
        cuerpo = de_b64(r.get("cuerpo", "")).replace(b'"@GENERADO@"', str(BASE_GENERADO + n).encode())
        forma = r.get("forma", "longitud")
        lineas = [b"HTTP/1.1 %d %s" % (r.get("estado", 200), de_b64(r["motivo"]) if r.get("motivo") else b"Prueba")]
        lineas += [k.encode("latin-1") + b": " + de_b64(v) for k, v in r.get("cabeceras", [])]
        lineas.append(b"Connection: close")
        if not r.get("sin_cuerpo"):
            lineas.append(b"Content-Type: application/json; charset=utf-8")
            if forma == "longitud":
                lineas.append(b"Content-Length: %d" % (len(cuerpo) + r.get("longitud_de_mas", 0)))
            elif forma == "trozos":
                lineas.append(b"Transfer-Encoding: chunked")
        cabeza = b"\r\n".join(lineas) + b"\r\n\r\n"
        if r.get("goteo") == "cabeceras":
            self._gotear(c, cabeza, r["cada"])
            return
        self._mandar(c, cabeza)
        if r.get("sin_cuerpo"):
            return
        if self.fin.wait(r.get("retraso_cuerpo", 0)):
            return
        if r.get("infinito"):
            bloque = b" " * 65536
            trama = b"%x\r\n" % len(bloque) + bloque + b"\r\n"
            while self.enviados < TOPE_INFINITO and not self.fin.is_set():
                self._mandar(c, trama)
            return
        if r.get("goteo") == "cuerpo":
            self._gotear(c, cuerpo, r["cada"])
            return
        if forma == "trozos":
            for i in range(0, len(cuerpo), 30000):
                t = cuerpo[i:i + 30000]
                self._mandar(c, b"%x\r\n" % len(t) + t + b"\r\n")
            self._mandar(c, b"0\r\n\r\n")
        else:
            self._mandar(c, cuerpo)
        if r.get("colgar_al_final"):
            self._hasta_que_cierre(c)

    def cerrar(self):
        self.fin.set()
        try:
            self.s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.s.close()


class Negro:
    """Puerto que no contesta al SYN: la cola de aceptación está llena."""

    def __init__(self):
        self.s = socket.socket()
        self.s.bind((IP, 0))
        self.s.listen(0)
        self.puerto = self.s.getsockname()[1]
        self.relleno = []
        for _ in range(6):
            x = socket.socket()
            x.setblocking(False)
            try:
                x.connect((IP, self.puerto))
            except BlockingIOError:
                pass
            self.relleno.append(x)
        time.sleep(0.3)
        with socket.socket() as prueba:
            prueba.settimeout(1)
            try:
                prueba.connect((IP, self.puerto))
            except socket.timeout:
                return
            raise RuntimeError("el puerto que no contesta ha contestado")

    def cerrar(self):
        for x in self.relleno + [self.s]:
            x.close()


class Caso:
    def __init__(self, d, binario, libs):
        self.d, self.binario, self.libs = d, binario, libs
        self.raiz = os.path.join(RAICES, d["id"])

    def preparar_raiz(self):
        for sub in ("etc/vanaheim", "dev", "tmp"):
            os.makedirs(os.path.join(self.raiz, sub))
        os.chmod(os.path.join(self.raiz, "tmp"), 0o1777)
        for nombre, menor in (("null", 3), ("urandom", 9)):
            p = os.path.join(self.raiz, "dev", nombre)
            os.mknod(p, stat.S_IFCHR | 0o666, os.makedev(1, menor))
            os.chmod(p, 0o666)
        for lib in self.libs:
            destino = self.raiz + lib
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            if not os.path.exists(destino):
                os.link(os.path.realpath(lib), destino)
        os.link(self.binario, os.path.join(self.raiz, "vanaheimd"))

    def poner(self, nombre, f):
        """Pone (o quita, con None) un fichero de /etc/vanaheim de una vez, con un rename."""
        destino = os.path.join(self.raiz, "etc/vanaheim", nombre)
        if f is None:
            if os.path.lexists(destino):
                os.unlink(destino)
            return
        nuevo = destino + ".nuevo"
        tipo = f.get("tipo", "fichero")
        if tipo == "directorio":
            os.mkdir(nuevo)
        elif tipo == "fifo":
            os.mkfifo(nuevo)
        else:
            with open(nuevo, "wb") as h:
                h.write(self.sustituir(de_b64(f["datos"])))
        os.chown(nuevo, f.get("uid", 0), f.get("gid", GID))
        os.chmod(nuevo, f.get("modo", 0o640))
        os.rename(nuevo, destino)

    def sustituir(self, datos):
        for marca, valor in self.marcas.items():
            datos = datos.replace(marca, valor)
        return datos

    def ejecutar(self):
        d = self.d
        t0 = time.monotonic()
        reloj = lambda: time.monotonic() - t0  # noqa: E731
        registro = []
        nornas = ajeno = proxy = negro = None
        try:
            respuestas = d.get("respuestas") or []
            nornas = Servidor(IP, d.get("puerto", 0), respuestas, "nornas", reloj, registro)
            ajeno = Servidor(IP_AJENA, 0, d.get("ajeno") or [{"estado": 404}], "ajeno", reloj, registro)
            proxy = Servidor(IP_AJENA, 0, d.get("proxy") or [{"estado": 404}], "proxy", reloj, registro)
            puerto = nornas.puerto
            if d.get("negro"):
                negro = Negro()
                puerto = negro.puerto
            elif not d.get("cerrado"):
                nornas.escuchar()
            ajeno.escuchar()
            proxy.escuchar()
            self.marcas = {b"{PUERTO}": str(puerto).encode(),
                           b"{URL}": ("http://%s:%d/hlidskjalf/resumen" % (IP, puerto)).encode(),
                           b"{AJENO}": ("http://%s:%d" % (IP_AJENA, ajeno.puerto)).encode(),
                           b"{PROXY}": ("http://%s:%d" % (IP_AJENA, proxy.puerto)).encode()}
            for r in respuestas:
                r["cabeceras"] = [[k, b64(self.sustituir(de_b64(v)))] for k, v in r.get("cabeceras", [])]
            self.preparar_raiz()
            self.poner("vanaheimd.conf", d.get("conf"))
            self.poner("hlidskjalf.token", d.get("token"))
            env = {"PATH": "/usr/bin:/bin"}
            env.update({k: self.sustituir(v.encode()).decode() for k, v in (d.get("env") or {}).items()})
            return self._correr(reloj, env, nornas, ajeno, proxy, registro)
        finally:
            for s in (nornas, ajeno, proxy, negro):
                if s is not None:
                    s.cerrar()
            shutil.rmtree(self.raiz, ignore_errors=True)

    def _correr(self, reloj, env, nornas, ajeno, proxy, registro):
        d = self.d
        inicio = reloj()
        p = subprocess.Popen(["/usr/sbin/chroot", "--userspec=%d:%d" % (UID, GID), "--groups=", self.raiz, "/vanaheimd"]
                             + d["args"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=env)
        salida, errores = [], []

        def leer_salida():
            salida.append(p.stdout.read())

        def leer_errores():
            for linea in iter(p.stderr.readline, b""):
                errores.append([reloj(), b64(linea)])

        lectores = [threading.Thread(target=f, daemon=True) for f in (leer_salida, leer_errores)]
        for h in lectores:
            h.start()
        cambios = list(d.get("cambios") or [])
        fin = d.get("fin")  # None: hasta que termine solo
        tope = d.get("tope", 20)
        limite = None
        agotado = False
        while p.poll() is None:
            t = reloj() - inicio
            for c in list(cambios):
                if ("tras" in c and nornas.terminadas >= c["tras"]) or ("en" in c and t >= c["en"]):
                    self.poner(c["fichero"], c["f"])
                    cambios.remove(c)
            if fin is not None and limite is None:
                hechas = ajeno.terminadas if fin.get("de") == "ajeno" else nornas.terminadas
                if ("peticiones" in fin and hechas >= fin["peticiones"]) or ("segundos" in fin and t >= fin["segundos"]):
                    limite = t + fin.get("cola", 1.0)
            if limite is not None and t >= limite:
                break
            if t >= tope:
                agotado = True
                break
            time.sleep(0.01 if fin is None else 0.05)
        vivo = p.poll() is None
        final = reloj()
        if vivo:
            p.send_signal(signal.SIGTERM)
            try:
                p.wait(2)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        for h in lectores:
            h.join(5)
        return {"rc": None if vivo else p.returncode, "vivo": vivo, "agotado": agotado, "segundos": final - inicio,
                "inicio": inicio, "final": final, "salida": b64(b"".join(salida)), "errores": errores,
                "peticiones": registro, "enviados": nornas.enviados, "pendientes": len(cambios),
                "conexiones": {"nornas": nornas.conexiones, "ajeno": ajeno.conexiones, "proxy": proxy.conexiones}}


def main():
    entrada = json.load(sys.stdin)
    poner_ip()
    shutil.rmtree(RAICES, ignore_errors=True)
    os.makedirs(RAICES)
    binario = os.path.join(RAICES, "vanaheimd")
    shutil.copy(entrada["binario"], binario)
    os.chmod(binario, 0o755)
    libs = bibliotecas(binario)
    resultados = {}

    for d in entrada["casos"]:
        TURNOS.setdefault(d.get("puerto", 0), threading.Lock())

    def uno(d):
        try:
            with TURNOS[d["puerto"]] if d.get("puerto") else contextlib.nullcontext():
                resultados[d["id"]] = Caso(d, binario, libs).ejecutar()
        except Exception as e:  # noqa: BLE001  (lo que falle aquí es del banco: el host lo dice como «entorno»)
            resultados[d["id"]] = {"error": "%s: %s" % (type(e).__name__, e)}

    # Los que esperan (bucles y plazos) van todos a la vez, porque casi no usan CPU. Los demás, unos pocos a la vez.
    lentos = [d for d in entrada["casos"] if d.get("lento")]
    rapidos = [d for d in entrada["casos"] if not d.get("lento")]
    hilos = [threading.Thread(target=uno, args=(d,)) for d in lentos]
    for h in hilos:
        h.start()
    with ThreadPoolExecutor(max_workers=max(2, min(6, (os.cpu_count() or 2) // 2))) as grupo:
        list(grupo.map(uno, rapidos))
    for h in hilos:
        h.join()
    json.dump(resultados, sys.stdout)


if __name__ == "__main__":
    main()

"""Banco de pruebas de T-011 (HIG-284). Corre DENTRO del contenedor; no contiene ningún oráculo.

Lee de la entrada estándar {"binario": ruta, "casos": [...]}, ejecuta todos a la vez y escribe en la salida estándar lo
que se observó. Las comprobaciones están en las pruebas del host (prueba_t011_*.py).

Cada caso es un proceso con su propia red (`unshare`) y su propio chroot, así que todos usan las mismas direcciones y el
puerto 9472. En esa red solo hay loopback, con una ruta por defecto que vuelve a `lo`: nada puede salir, y lo que
`vanaheimd` envíe a una dirección que nadie tiene se ve y se pierde en silencio, como con un equipo apagado.

- Un capturador ve todo lo que sale: cada ping, cada consulta DNS y cada conexión, con su hora.
- El kernel no contesta a los pings: lo hace el banco, según el guion del caso (en silencio, tarde, desde otro sitio...).
- El DNS también lo contesta el banco. Nornas es el servidor falso de T-010 (banco_t010.py).

`vanaheimd` corre como 990:990, sin grupos, sin capacidades (tampoco en el conjunto límite) y con no_new_privs.
Este fichero no imprime nunca un token: lo que devuelve lo oculta el host antes de enseñarlo.
"""

import base64
import ctypes
import fcntl
import http.client
import json
import os
import random
import select
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

import banco_t010 as B

PI = "192.0.2.171"
OTRO = "192.0.2.99"  # el que contesta sin que se le haya preguntado
PUERTO_METRICAS = 9472
UID = GID = 990
SEPARACION = 5.0  # s: lo que llegue más tarde que esto es otro ciclo
CLK = os.sysconf("SC_CLK_TCK")

b64, de_b64 = B.b64, B.de_b64

# --------------------------------------------------------------------------------------------- red del caso

LIBC = ctypes.CDLL(None, use_errno=True)


def _sistema(ok, que):
    if not ok:
        raise OSError(ctypes.get_errno(), que)


def aislar():
    """Red y montajes propios de este proceso y de sus hijos."""
    _sistema(LIBC.unshare(0x40000000 | 0x00020000) == 0, "unshare")  # CLONE_NEWNET | CLONE_NEWNS
    _sistema(LIBC.mount(b"none", b"/", None, 0x44000, None) == 0, "mount privado")  # MS_REC | MS_PRIVATE


def _ioctl(orden, datos):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        return fcntl.ioctl(s, orden, datos)


def _direccion(ip):
    return struct.pack("H2s4s8s", socket.AF_INET, b"", socket.inet_aton(ip), b"")


def _ajuste(nombre, valor):
    with open("/proc/sys/net/ipv4/" + nombre, "w") as h:
        h.write(valor)


class Direcciones:
    """Direcciones y ruta por defecto de `lo`, sin iproute2."""

    def __init__(self):
        self.alias = {}
        self.siguiente = 1
        _ioctl(0x8914, struct.pack("16sH14x", b"lo", 0x1 | 0x8 | 0x40))  # SIOCSIFFLAGS: UP, LOOPBACK, RUNNING

    def poner(self, ip):
        nombre = b"lo:%d" % self.siguiente
        self.siguiente += 1
        self.alias[ip] = nombre
        _ioctl(0x8916, struct.pack("16s", nombre) + _direccion(ip))  # SIOCSIFADDR
        _ioctl(0x891C, struct.pack("16s", nombre) + _direccion("255.255.255.255"))  # SIOCSIFNETMASK

    def quitar(self, ip):
        _ioctl(0x8914, struct.pack("16sH14x", self.alias.pop(ip), 0))

    def ruta(self, orden):
        """Ruta por defecto hacia lo: SIOCADDRT (0x890B) o SIOCDELRT (0x890C)."""
        dev = ctypes.create_string_buffer(b"lo")
        cero = _direccion("0.0.0.0")
        _ioctl(orden, struct.pack("@L16s16s16sHhLPhPLLH", 0, cero, cero, cero, 0x1, 0, 0, 0, 0, ctypes.addressof(dev),
                                  0, 0, 0))


def suma(datos):
    if len(datos) % 2:
        datos += b"\0"
    s = sum(struct.unpack("!%dH" % (len(datos) // 2), datos))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return ~s & 0xFFFF


# --------------------------------------------------------------------------------------------- DNS


def _rr(nombre, tipo, datos, longitud=None):
    return nombre + struct.pack("!HHIH", tipo, 1, 60, len(datos) if longitud is None else longitud) + datos


def _nombre(texto):
    return b"".join(bytes([len(x)]) + x for x in texto.encode().split(b".")) + b"\0"


def respuestas_dns(modo, q, destino):
    """[(origen, puerto, datagrama)] para la consulta `q`, según el modo. Vacío si no se contesta."""
    if modo == "no" or len(q) < 17:
        return []
    ident, fin = q[:2], 12
    while fin < len(q) and q[fin]:
        fin += 1 + q[fin]
    nombre, pregunta = q[12:fin + 1], q[12:fin + 5]
    puntero = b"\xc0\x0c"
    a = _rr(puntero, 1, bytes([192, 0, 2, 53]))

    def m(resp=(a,), flags=0x8580, preg=pregunta, i=ident, an=None, adic=b"", ar=0):
        return i + struct.pack("!HHHHH", flags, 1, len(resp) if an is None else an, 0, ar) + preg + b"".join(resp) + adic

    otro_id = bytes([ident[0] ^ 0x5A, ident[1] ^ 0xA5])
    otro = nombre[:1] + (b"x" if nombre[1:2] != b"x" else b"y") + nombre[2:]  # del mismo largo: solo cambia una letra
    alias = _nombre("alias.example")
    aaaa = _rr(puntero, 28, bytes.fromhex("20010db8000000000000000000000001"))
    datos = {
        # contestan de verdad
        "normal": m(),
        "cname_y_a": m((_rr(puntero, 5, alias), _rr(alias, 1, bytes([192, 0, 2, 54])))),
        "varias_a": m(tuple(_rr(puntero, 1, bytes([192, 0, 2, i])) for i in range(1, 25))),
        "aaaa_y_a": m((aaaa, a)),
        "mayusculas": m(preg=nombre.swapcase() + pregunta[len(nombre):]),
        "sin_compresion": m((_rr(nombre, 1, bytes([192, 0, 2, 53])),)),
        "con_edns": m(adic=b"\0" + struct.pack("!HHIH", 41, 1232, 0, 0), ar=1),
        "sin_autoridad": m(flags=0x8180),
        # no contestan a lo que se preguntó
        "nxdomain": m((), 0x8583), "nxdomain_con_a": m(flags=0x8583), "servfail": m((), 0x8182),
        "servfail_con_a": m(flags=0x8182), "refused": m((), 0x8185), "sin_respuestas": m(()), "solo_aaaa": m((aaaa,)),
        "solo_cname": m((_rr(puntero, 5, alias),)), "otro_id": m(i=otro_id),
        "otro_nombre": m(preg=otro + pregunta[len(nombre):]), "truncada": m(flags=0x8780), "es_pregunta": m(flags=0x0100),
        # malformadas
        "vacia": b"", "corta": m()[:5], "solo_cabecera": m()[:12], "cortada_en_la_a": m()[:-2],
        "a_de_3_bytes": m((_rr(puntero, 1, bytes([192, 0, 2])),)),
        "longitud_enorme": m((_rr(puntero, 1, bytes([192, 0, 2, 53]), 65535),)),
        "faltan_respuestas": m(an=9),
        "puntero_en_bucle": m((_rr(struct.pack("!H", 0xC000 | (12 + len(pregunta))), 1, bytes([192, 0, 2, 53])),)),
        "puntero_fuera": m((_rr(b"\xff\xff", 1, bytes([192, 0, 2, 53])),)),
        "pregunta_en_bucle": m(preg=puntero + pregunta[len(nombre):]),
        "basura": ident + random.Random(284).randbytes(510),
    }
    if modo == "otro_origen":
        return [(OTRO, 53, m())]
    if modo == "otro_puerto":
        return [(destino, 5353, m())]
    if modo == "ajenas_y_buena":
        return [(OTRO, 53, m(())), (destino, 53, m((), 0x8583, i=otro_id)), (destino, 53, m())]
    return [(destino, 53, datos[modo])]


# --------------------------------------------------------------------------------------------- capturador y guion


class Casa:
    """Todo lo que hay al otro lado del Pi: ve lo que sale y contesta según el guion."""

    def __init__(self, d, reloj):
        self.d, self.reloj = d, reloj
        self.trafico = []  # [t, clase, destino, puerto, detalle]
        self.flujos = {}  # puerto de origen -> entrada de trafico de su SYN
        self.guiones = {("ping", ip): g for ip, g in (d.get("icmp") or {}).items()}
        self.guiones.update({("dns", ip): g for ip, g in (d.get("dns") or {}).items()})
        self.vistos = {}  # (clase, ip) -> [ciclo, t del primero de ese ciclo, último paquete]
        self.ciclos = []
        self.fin = False
        self.s = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(3))
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 * 1024 * 1024)
        self.s.bind(("lo", 3))
        self.s.settimeout(0.5)
        self.raw = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_RAW)
        self.tragar = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)  # que el kernel no diga «puerto cerrado»
        if not d.get("dns_cerrado"):
            self.tragar.bind(("0.0.0.0", 53))
        threading.Thread(target=self._mirar, daemon=True).start()

    def _mirar(self):
        while not self.fin:
            try:
                p, origen = self.s.recvfrom(65535)
            except (socket.timeout, OSError):
                continue
            if origen[2] != 4:  # PACKET_OUTGOING: cada paquete de lo se ve dos veces, al salir y al entrar
                continue
            try:
                self._paquete(p, origen[1])
            except (IndexError, struct.error):
                self.trafico.append([self.reloj(), "raro", "", 0, b64(p[:64])])

    def _paquete(self, p, tipo):
        t = self.reloj()
        if tipo == 0x86DD:
            if p[6] != 58:
                self.trafico.append([t, "ipv6", "", 0, p[6]])
            return
        if tipo != 0x0800:
            return
        largo = (p[0] & 15) * 4
        proto, src, dst, c = p[9], socket.inet_ntoa(p[12:16]), socket.inet_ntoa(p[16:20]), p[largo:]
        if proto == 1:
            if c[0] == 8:
                self.trafico.append([t, "ping", dst, 0, None])
                self._responder("ping", t, src, dst, 0, c)
            return
        sp, dp = struct.unpack("!HH", c[:4])
        if proto == 17:
            if sp in (53, 5353):  # el propio banco
                return
            self.trafico.append([t, "dns" if dp == 53 else "udp", dst, dp, b64(c[8:])])
            if dp == 53:
                self._responder("dns", t, src, dst, sp, c[8:])
        elif proto == 6:
            if PUERTO_METRICAS in (sp, dp):
                return
            if c[13] & 0x12 == 0x02:  # SYN sin ACK
                anterior = self.flujos.get((sp, dst))
                if anterior is None or t - anterior[0] > SEPARACION:
                    self.flujos[(sp, dst)] = entrada = [t, "tcp", dst, dp, 0]
                    self.trafico.append(entrada)
            elif (sp, dst) in self.flujos:
                total = struct.unpack("!H", p[2:4])[0]
                self.flujos[(sp, dst)][4] += max(0, total - largo - (c[12] >> 4) * 4)
        else:
            self.trafico.append([t, "raro", dst, proto, None])

    def _responder(self, clase, t, src, dst, puerto, datos):
        if not self.ciclos or t - self.ciclos[-1] > SEPARACION:
            self.ciclos.append(t)
        visto = self.vistos.get((clase, dst))
        nuevo = visto is None or t - visto[1] > SEPARACION
        n = 0 if visto is None else visto[0] + (1 if nuevo else 0)
        anterior = visto[2] if visto else None
        self.vistos[(clase, dst)] = [n, t if nuevo else visto[1], datos]
        guion = self.guiones.get((clase, dst)) or ["no"]
        accion = guion[min(n, len(guion) - 1)]
        retraso = 0
        if isinstance(accion, dict):
            retraso, accion = accion["tras"], accion.get("modo", "si" if clase == "ping" else "normal")
        if clase == "ping":
            envios = self._ping(accion, src, dst, datos, anterior)
        else:
            envios = [self._udp(o, src, po, puerto, m) for o, po, m in respuestas_dns(accion, datos, dst)]
        for i, e in enumerate(envios):
            # Las que llevan otra delante salen un poco después, para que lleguen en orden.
            espera = retraso + 0.15 * i
            if espera:
                h = threading.Timer(espera, self._enviar, args=(e, src))
                h.daemon = True
                h.start()
            else:
                self._enviar(e, src)

    def _enviar(self, paquete, destino):
        try:
            self.raw.sendto(paquete, (destino, 0))
        except OSError:
            pass  # se quitó la dirección o la ruta a mitad del caso

    @staticmethod
    def _ip(origen, destino, proto, carga):
        cab = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(carga), 0, 0, 64, proto, 0, socket.inet_aton(origen),
                          socket.inet_aton(destino))
        return cab + carga  # el kernel pone la suma de la cabecera

    def _udp(self, origen, destino, sp, dp, datos):
        return self._ip(origen, destino, 17, struct.pack("!HHHH", sp, dp, 8 + len(datos), 0) + datos)

    def _ping(self, accion, src, dst, c, anterior):
        def eco(q, origen=dst, ident=None):
            cuerpo = (ident or q[4:6]) + q[6:]
            return self._ip(origen, src, 1, b"\0\0" + struct.pack("!H", suma(b"\0\0\0\0" + cuerpo)) + cuerpo)
        if accion == "si":
            return [eco(c)]
        if accion == "otro_origen":
            return [eco(c, OTRO)]
        if accion == "otro_id":
            return [eco(c, ident=bytes([c[4] ^ 0x5A, c[5]]))]
        if accion == "vieja":  # la respuesta al ping del ciclo anterior
            return [eco(anterior)] if anterior else []
        if accion == "ajenas_y_buena":
            return [eco(c, OTRO)] + ([eco(anterior)] if anterior else []) + [eco(c)]
        if accion == "inalcanzable":
            original = self._ip(src, dst, 1, c)[:28]
            original = original[:10] + struct.pack("!H", suma(original[:20])) + original[12:]
            m = struct.pack("!I", 0) + original
            return [self._ip(OTRO, src, 1, b"\x03\x01" + struct.pack("!H", suma(b"\x03\x01\0\0" + m)) + m)]
        return []

    def cerrar(self):
        self.fin = True


# --------------------------------------------------------------------------------------------- cliente de /metrics

#: Lo que manda Prometheus de verdad: prefiere OpenMetrics si se lo ofrecen.
CABECERAS = (b"Host: 192.0.2.171:9472\r\nUser-Agent: Prometheus/3.14.0\r\n"
             b"Accept: application/openmetrics-text;version=1.0.0;q=0.6,text/plain;version=0.0.4;q=0.4,*/*;q=0.1\r\n"
             b"Accept-Encoding: gzip\r\nX-Prometheus-Scrape-Timeout-Seconds: 10\r\n\r\n")


def pedir(reloj, trozos, ip="127.0.0.1", pausa=0.0, plazo=2.0):
    """Una petición HTTP a trozos. Devuelve lo que se recibió, con la hora y lo que tardó."""
    t = reloj()
    try:
        with socket.create_connection((ip, PUERTO_METRICAS), timeout=plazo) as s:
            for i, x in enumerate(trozos):
                if i:
                    time.sleep(pausa)
                s.sendall(x)
            r = http.client.HTTPResponse(s, method="GET")
            r.begin()
            cuerpo = r.read(1024 * 1024)
            return {"t": t, "dt": reloj() - t, "estado": r.status, "tipo": r.getheader("Content-Type", ""),
                    "codificacion": r.getheader("Content-Encoding", ""), "cuerpo": b64(cuerpo)}
    except (OSError, http.client.HTTPException) as e:
        return {"t": t, "dt": reloj() - t, "error": type(e).__name__}


def peticion(ruta="/metrics", metodo="GET", version="1.1"):
    return ("%s %s HTTP/%s\r\n" % (metodo, ruta, version)).encode() + CABECERAS


# --------------------------------------------------------------------------------------------- un caso


class Tuberia:
    """La stderr de `vanaheimd` cuando el caso necesita dejar de leerla, como un journald atascado."""

    def __init__(self, reloj, errores):
        self.r, self.w = os.pipe()
        self.reloj, self.errores = reloj, errores
        self.leyendo, self.turno = threading.Event(), threading.Lock()
        self.leyendo.set()
        self.resto, self.relleno = b"", 0

    def leer(self):
        while True:
            self.leyendo.wait()
            with self.turno:
                if not self.leyendo.is_set() or not select.select([self.r], [], [], 0.05)[0]:
                    continue
                datos = os.read(self.r, 65536)
            if not datos:
                return
            quitar = min(self.relleno, len(datos))  # lo que metió el banco sale antes que lo que esperaba el servicio
            self.relleno -= quitar
            self.resto += datos[quitar:]
            while b"\n" in self.resto:
                linea, self.resto = self.resto.split(b"\n", 1)
                self.errores.append([self.reloj(), b64(linea + b"\n")])

    def tapar(self):
        """Deja de leer y la llena: la siguiente línea que escriba `vanaheimd` se queda esperando."""
        self.leyendo.clear()
        with self.turno:
            # Otra apertura de la misma tubería: así solo es no bloqueante para el banco.
            w = os.open("/proc/self/fd/%d" % self.r, os.O_WRONLY | os.O_NONBLOCK)
            for bloque in (b"." * 4096, b"."):
                try:
                    while True:
                        self.relleno += os.write(w, bloque)
                except BlockingIOError:
                    pass
            os.close(w)

    def destapar(self):
        self.leyendo.set()


class Caso(B.Caso):
    def __init__(self, d, binario, libs):
        super().__init__(d, binario, libs)
        self.marcas = {}
        self.muestras, self.http, self.hechas = [], {}, []
        self.abiertas = []
        self.terminado = threading.Event()
        self.respuestas_dadas = 0

    # --- entorno

    def abrir_nornas(self):
        n = self.d["nornas"]
        self.nornas = B.Servidor(n["ip"], n["puerto"], n.get("respuestas") or [], "nornas", self.reloj, self.registro)
        self.nornas.atendidas = self.respuestas_dadas
        self.nornas.escuchar()

    def cerrar_nornas(self):
        if self.nornas is not None:
            self.respuestas_dadas = self.nornas.atendidas
            self.nornas.cerrar()
            self.nornas = None

    def ocupar(self):
        self.ocupante = socket.socket()
        self.ocupante.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ocupante.bind(("0.0.0.0", PUERTO_METRICAS))
        self.ocupante.listen(8)

    def ejecutar(self):
        d = self.d
        t0 = time.monotonic()
        self.reloj = lambda: time.monotonic() - t0
        self.registro, self.nornas, self.ocupante = [], None, None
        aislar()
        self.red = Direcciones()
        self.red.poner(PI)
        for ip in d.get("ips") or []:
            self.red.poner(ip)
        if not d.get("sin_ruta"):
            self.red.ruta(0x890B)
        _ajuste("icmp_echo_ignore_all", "1")
        _ajuste("ping_group_range", d.get("ping_group_range", "0 2147483647"))
        casa = Casa(d, self.reloj)
        if (d.get("nornas") or {}).get("escucha", True):
            self.abrir_nornas()
        if d.get("ocupado"):
            self.ocupar()
        self.preparar_raiz()
        proc = os.path.join(self.raiz, "proc")
        os.mkdir(proc)
        _sistema(LIBC.mount(b"proc", proc.encode(), b"proc", 0, None) == 0, "mount proc")
        try:
            self.poner("vanaheimd.conf", d.get("conf"))
            self.poner("hlidskjalf.token", d.get("token"))
            return self._correr_caso(casa)
        finally:
            self.terminado.set()
            casa.cerrar()
            self.cerrar_nornas()
            LIBC.umount2(proc.encode(), 2)
            shutil.rmtree(self.raiz, ignore_errors=True)

    # --- lo que se mira mientras corre

    def _proceso(self):
        """Memoria (bytes), máximo de memoria (bytes) y CPU (s) según el kernel, y las líneas de identidad."""
        with open("/proc/%d/status" % self.p.pid) as h:
            st = dict(x.split(":", 1) for x in h.read().splitlines() if ":" in x)
        with open("/proc/%d/stat" % self.p.pid) as h:
            campos = h.read().rsplit(")", 1)[1].split()
        kb = lambda k: int(st.get(k, "0 kB").split()[0]) * 1024  # noqa: E731
        return kb("VmRSS"), kb("VmHWM"), (int(campos[11]) + int(campos[12])) / CLK, st

    def muestrear(self):
        m = pedir(self.reloj, [peticion()])
        try:
            m["rss"], m["hwm"], m["cpu"], _ = self._proceso()
        except (OSError, IndexError, ValueError):
            pass
        return m

    def _sondear_metricas(self):
        cada = self.d.get("cada", 1.0)
        while not self.terminado.wait(cada):
            self.muestras.append(self.muestrear())

    # --- acciones del guion

    def hacer(self, a):
        que = a["hacer"]
        if que == "quitar_ip":
            self.red.quitar(a["ip"])
        elif que == "poner_ip":
            self.red.poner(a["ip"])
        elif que == "poner_ruta":
            self.red.ruta(0x890B)
        elif que == "cerrar_nornas":
            self.cerrar_nornas()
        elif que == "abrir_nornas":
            self.abrir_nornas()
        elif que == "poner":
            self.poner(a["fichero"], a["f"])
        elif que == "tapar":
            self.tuberia.tapar()
        elif que == "destapar":
            self.tuberia.destapar()
            self.ciclos_antes = len(self.casa.ciclos)
        elif que == "soltar":
            self.ocupante.close()
        elif que == "http":
            trozos = [de_b64(x) for x in a["trozos"]] if "trozos" in a else [peticion(a.get("ruta", "/metrics"),
                                                                                      version=a.get("version", "1.1"))]
            self.http[a["nombre"]] = pedir(self.reloj, trozos, a.get("ip", "127.0.0.1"), a.get("pausa", 0), a.get("plazo", 2))
        elif que == "callar":
            for _ in range(a["n"]):
                try:
                    s = socket.create_connection(("127.0.0.1", PUERTO_METRICAS), timeout=2)
                    self.abiertas.append(s)
                    s.sendall(de_b64(a["prefijo"]))
                except OSError:
                    break  # el servidor no quiere más: lo que importa es si después atiende a otro
        elif que == "inundar":
            self.http[a["nombre"]] = self._inundar(a)
        elif que == "cpu":
            # Peticiones seguidas hasta que el kernel le cuente medio segundo de CPU, o 12 s.
            fin = time.monotonic() + 12
            while time.monotonic() < fin and self._proceso()[2] < 0.5:
                for _ in range(20):
                    pedir(self.reloj, [peticion()])
            self.http[a["nombre"]] = self.muestrear()
        else:
            raise ValueError("acción que el banco no conoce: " + que)
        self.hechas.append([self.reloj(), que])

    def _inundar(self, a):
        """Manda un prefijo y después bloques sin parar, hasta `total` bytes o hasta que el servidor corte."""
        enviados, bloque = 0, de_b64(a["bloque"]) * a.get("repetir", 1)
        t = self.reloj()
        try:
            with socket.create_connection(("127.0.0.1", PUERTO_METRICAS), timeout=3) as s:
                s.sendall(de_b64(a["prefijo"]))
                while enviados < a["total"]:
                    s.sendall(bloque)
                    enviados += len(bloque)
        except OSError:
            pass
        return {"t": t, "dt": self.reloj() - t, "enviados": enviados}

    # --- el caso

    def _toca(self, cuando, casa, t):
        if "ciclo" in cuando:
            return len(casa.ciclos) >= cuando["ciclo"] and t >= casa.ciclos[cuando["ciclo"] - 1] + cuando.get("mas", 0)
        if "callado" in cuando:  # segundos desde que empezó el último ciclo que se vio
            return bool(casa.ciclos) and t >= casa.ciclos[-1] + cuando["callado"]
        if "tras_destapar" in cuando:  # segundos desde que empezó el primer ciclo después de destapar
            return len(casa.ciclos) > self.ciclos_antes and t >= casa.ciclos[self.ciclos_antes] + cuando["tras_destapar"]
        return t >= self.inicio + cuando["en"]

    def _correr_caso(self, casa):
        d, self.casa = self.d, casa
        salida, errores = [], []
        self.tuberia = Tuberia(self.reloj, errores) if d.get("tapable") else None
        self.inicio = self.reloj()
        self.p = p = subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), "--lanzar", self.raiz]
                                      + (d.get("args") or []), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=self.tuberia.w if self.tuberia else subprocess.PIPE,
                                      env={"PATH": "/usr/bin:/bin"})
        if self.tuberia:
            os.close(self.tuberia.w)

        def leer_salida():
            salida.append(p.stdout.read())

        def leer_errores():
            if self.tuberia:
                self.tuberia.leer()
                return
            for linea in iter(p.stderr.readline, b""):
                errores.append([self.reloj(), b64(linea)])

        lectores = [threading.Thread(target=f, daemon=True) for f in (leer_salida, leer_errores)]
        for h in lectores:
            h.start()
        if d.get("cada", 1.0):
            threading.Thread(target=self._sondear_metricas, daemon=True).start()
        acciones = list(d.get("acciones") or [])
        fin, tope, agotado = d.get("fin"), d.get("tope", 30), False
        while p.poll() is None:
            t = self.reloj()
            while acciones and self._toca(acciones[0]["cuando"], casa, t):
                self.hacer(acciones.pop(0))
                t = self.reloj()
            if not acciones and fin is not None and self._toca(fin, casa, t):
                break
            if t - self.inicio >= tope:
                agotado = True
                break
            time.sleep(0.03)
        vivo, identidad, hwm = p.poll() is None, {}, 0
        final = self.reloj()
        self.terminado.set()
        if self.tuberia:
            self.tuberia.destapar()
        if vivo:
            _, hwm, _, st = self._proceso()
            identidad = {k: st.get(k, "").split() for k in ("Uid", "Gid", "Groups", "CapInh", "CapPrm", "CapEff", "CapBnd",
                                                            "CapAmb", "NoNewPrivs")}
            p.send_signal(signal.SIGTERM)
            try:
                p.wait(2)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
        for h in lectores:
            h.join(5)
        for s in self.abiertas:
            s.close()
        return {"rc": None if vivo else p.returncode, "vivo": vivo, "agotado": agotado, "inicio": self.inicio,
                "final": final, "salida": b64(b"".join(salida)), "errores": errores, "trafico": casa.trafico,
                "ciclos": casa.ciclos, "muestras": self.muestras, "http": self.http, "hechas": self.hechas,
                "pendientes": len(acciones), "peticiones": self.registro, "identidad": identidad, "hwm": hwm}


def lanzar(raiz, args):
    """Se encierra en el chroot, suelta todos los privilegios y se convierte en vanaheimd."""
    os.chroot(raiz)
    os.chdir("/")
    for cap in range(64):
        if LIBC.prctl(24, cap, 0, 0, 0) != 0:  # PR_CAPBSET_DROP, hasta la última que exista
            break
    os.setgroups([])
    os.setresgid(GID, GID, GID)
    os.setresuid(UID, UID, UID)
    _sistema(LIBC.prctl(38, 1, 0, 0, 0) == 0, "no_new_privs")
    os.execve("/vanaheimd", ["/vanaheimd"] + args, {"PATH": "/usr/bin:/bin"})


# --------------------------------------------------------------------------------------------- órdenes


def un_caso():
    entrada = json.load(sys.stdin)
    d = entrada["caso"]
    try:
        res = Caso(d, entrada["binario"], entrada["libs"]).ejecutar()
    except Exception as e:  # noqa: BLE001  (lo que falle aquí es del banco: el host lo dice como «entorno»)
        res = {"error": "%s: %s" % (type(e).__name__, e)}
    json.dump(res, sys.stdout)
    sys.stdout.flush()
    os._exit(0)


def todos():
    entrada = json.load(sys.stdin)
    shutil.rmtree(B.RAICES, ignore_errors=True)
    os.makedirs(B.RAICES)
    binario = os.path.join(B.RAICES, "vanaheimd")
    shutil.copy(entrada["binario"], binario)
    os.chmod(binario, 0o755)
    libs = B.bibliotecas(binario)
    resultados = {}
    rapidos = threading.Semaphore(8)

    def uno(d):
        datos = json.dumps({"binario": binario, "libs": libs, "caso": d}).encode()
        orden = [sys.executable, "-B", os.path.abspath(__file__), "--caso"]
        if d.get("rapido"):
            with rapidos:
                p = subprocess.run(orden, input=datos, capture_output=True)
        else:
            p = subprocess.run(orden, input=datos, capture_output=True)
        try:
            resultados[d["id"]] = json.loads(p.stdout)
        except ValueError:
            resultados[d["id"]] = {"error": "el proceso del caso falló (rc=%d): %s" % (p.returncode, p.stderr.decode()[-600:])}

    hilos = [threading.Thread(target=uno, args=(d,)) for d in entrada["casos"]]
    for h in hilos:
        h.start()
        time.sleep(0.03)  # que no arranquen todos en el mismo instante
    for h in hilos:
        h.join()
    json.dump(resultados, sys.stdout)


def casa_de_la_unidad():
    """La red del contenedor con systemd: aquí los pings los contesta el kernel; el banco, el DNS y Nornas."""
    d = json.load(sys.stdin)
    t0 = time.monotonic()
    red = Direcciones()
    for ip in d["ips"]:
        red.poner(ip)
    red.ruta(0x890B)
    Casa(d, lambda: time.monotonic() - t0)
    n = d["nornas"]
    B.Servidor(n["ip"], n["puerto"], n["respuestas"], "nornas", lambda: time.monotonic() - t0, []).escuchar()
    with open("/tmp/lista", "w") as h:
        h.write("lista")
    while True:
        time.sleep(60)


def una_muestra():
    json.dump(pedir(time.monotonic, [peticion()]), sys.stdout)


if __name__ == "__main__":
    modo = sys.argv[1] if len(sys.argv) > 1 else ""
    if modo == "--lanzar":
        lanzar(sys.argv[2], sys.argv[3:])
    elif modo == "--caso":
        un_caso()
    elif modo == "--casa":
        casa_de_la_unidad()
    elif modo == "--muestra":
        una_muestra()
    else:
        todos()

"""Apoyo común de las pruebas de aceptación protegidas de T-020 (HIG-291): el armazón de Vör.

Contiene:

- el ORÁCULO: qué se ve, en cuánto tiempo y qué queda al salir, con el origen de cada valor;
- los mensajes de `vanaheimd` y los guiones de cada caso;
- las grabaciones: vuelve a pasar por `terminal_t020.py` lo que escribió Vör y mira la pantalla en cualquier instante;
- el entorno de Docker: compila `vor` y `vanaheimd`, desconecta la red y ejecuta los casos con `banco_t020.py`.

El oráculo sale de:

- la X1 de T-020, diez reglas (Jeremi, 2026-12-28; plan-construccion.yaml);
- AC-007, AC-100, AC-101, AC-106, AC-107 y AC-114 (vanaheim.yaml), RNF-002 y THR-027;
- ADR-0002, punto 5, ADR-0003, punto 2, y contratos/ipc-v1.schema.json, que se lee del árbol que se comprueba.

Nunca de una implementación: cuando se escribió no existía ninguna. Lo que decidió el evaluador está en el README.

Variables de entorno: las de T-001 (VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER, VANAHEIM_IMAGEN_RUST) y
VANAHEIM_CACHE_CARGO, el nombre de un volumen de Docker donde guardar lo compilado entre ejecuciones (opcional).
"""

import base64
import copy
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
import zlib

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "US-015"))
sys.path.insert(0, AQUI)

import apoyo_t012 as T12  # noqa: E402
from terminal_t020 import RESIDUO, Terminal  # noqa: E402,F401

T1, T10, T11 = T12.T1, T12.T10, T12.T11
ruta, rel, leer, ejecutar, docker_exe = T12.ruta, T12.rel, T12.leer, T12.ejecutar, T12.docker_exe
b64 = T10.b64

# --------------------------------------------------------------------------------------------- oráculo

CRATE = ("crates", "vor")
RATATUI = "0.30.2"  # X1
SOCKET = T12.SOCKET
UID_NUCLEO, UID_VOR, UID_JALCALA, UID_AJENO = 990, 470, 1000, 1234
SUSCRIBIR = {"v": 1, "tipo": "suscribir"}  # regla 1: lo único que envía

#: AC-101: el estado y lo que se lee en la cabecera. Sale de la tabla de T-010, que es la de `hlidskjalf.cabecera`.
TEXTOS = T10.TEXTOS
BLOQUES = ("RED", "NODOS Y SERVICIOS", "ALERTAS", "SENSORES")  # regla 4, en el orden de apilado
DOS_COLUMNAS = (120, 30)  # regla 4
VIGENCIA_S = 10  # regla 3: con más de 10 s sin mensajes, SIN DATOS
REINTENTO_S = 5  # regla 3
PRIMERA_S = 2.0  # regla 6 y AC-106
RSS_MAXIMO_KB = 30 * 1024  # AC-010 (30 MB)
CPU_MAXIMA = 0.10  # AC-012, de un núcleo

#: Interfaz que fija el evaluador (README).
ILEGIBLE = "ilegible"
SIN_CONTENIDO = "sin contenido"  # hasta T-022, en los bloques vacíos; desde entonces, en ninguno
SIN_SENSORES = "sin sensores dados de alta"  # X1 de T-022
RE_HACE = re.compile(r"\bhace (\d+) s\b")
RE_MAS = re.compile(r"\+\d+")
FILAS_PIE = 2

#: Holguras para un PC cargado, y decisiones del evaluador (README).
PRONTO_S = 1.5  # un mensaje recibido, a la vista
SALIR_S = 2.0  # desde la tecla o la señal hasta que termina
SEPARACION_S = (4.0, 7.0)  # entre dos intentos de conexión
SEPARACION_MUDO_S = 11.5  # si el servidor acepta y calla, el intento puede durar hasta la vigencia
QUIETO_BYTES = 2000  # en 10 s sin nada nuevo, a 240x67; repintarlo entero son 16 000 celdas

# --------------------------------------------------------------------------------------------- mensajes

BUENOS = []  # los que tienen que cumplir el contrato: lo comprueba e14


def version_del_arbol():
    return T1.cargar_toml("Cargo.toml")["workspace"]["package"]["version"]


def inc(wan, severidad, titulo, tipo="wan", host=None):
    d = {"nombre": "Alerta", "severidad": severidad, "titulo": titulo, "resumen": titulo, "desde": "2026-12-06T19:16:00.000Z"}
    return {"id": "%s:%s:%s" % (tipo, host or "", wan), "entidad": {"tipo": tipo, "id": wan, "host": host}, "severidad": severidad,
            "desde": d["desde"], "titulo": titulo, "alertas": [d], "impactos": []}


def resumen(estado="NORMAL", wan=("wan1", "wan2"), incidentes=(), motivo=None, **cambios):
    """Un resumen v2 completo. `wan`: nombres, o diccionarios con los campos que cambian."""
    base = T10.ejemplo("critica")["wan"][1]
    lista = [dict(base, **(w if isinstance(w, dict) else {"wan": w})) for w in wan]
    return T10.ejemplo("critica", **dict({"wan": lista, "alertas": [], "avisos": [], "hallazgos": [], "incidentes": list(incidentes),
                                          "estado_global": {"estado": estado, "motivo": motivo}}, **cambios))


def objeto(estado="NORMAL", *incidentes, wan=("wan1", "wan2"), version=None, motivo=None, edad_s=0, fallo=None, res=True, texto=None,
           incompletas=(), **mas):
    """El mensaje `estado` como objeto. `res`: True, el resumen de siempre; None, sin resumen; o el resumen que se diga."""
    r = resumen(estado or "NORMAL", wan, incidentes) if res is True else res
    sondeo = [{"destino": d, "estado": "arriba", "latencia_ms": 1.5, "ultimo_contacto_s": 0} for d in T11.DESTINOS]
    return dict({"v": 1, "tipo": "estado", "version": version or version_del_arbol(),
                 "hlidskjalf": {"cabecera": {"estado": estado, "texto": TEXTOS[estado] if texto is None else texto, "motivo": motivo},
                                "fallo": fallo, "edad_s": edad_s if r else None, "version": 2 if r else None, "aviso_version": None,
                                "incompletas": list(incompletas), "resumen": r}, "sondeo": sondeo}, **mas)


def linea(d):
    return T12.compacto(d).encode() + b"\n"


def mensaje(*args, **mas):
    """Un mensaje que cumple el contrato, ya en bytes y con su salto de línea."""
    d = objeto(*args, **mas)
    BUENOS.append(d)
    return linea(d)


# --------------------------------------------------------------------------------------------- casos

CASOS = {}
XTERM = {"TERM": "xterm-256color", "LANG": "C.UTF-8"}
CONSOLA = {"TERM": "linux", "LANG": "C.UTF-8"}
PROGRAMAS = "/opt/t020/"


def servidor(*guiones, uid=UID_NUCLEO, cola_llena=False):
    """Un `vanaheimd` falso. Un guion por conexión, y el último para todas las demás."""
    return {"uid": uid, "guiones": [list(g) for g in guiones] or [[]], "cola_llena": cola_llena}


def paso(h, **mas):
    return dict({"h": h}, **mas)


def lanzar(tam=(120, 40), en="a", uid=UID_VOR, args=(), env=None, argv0="-vor", programa="vor", **mas):
    """Vör en una terminal nueva. `argv0` es el que le da `login` a una shell: `-vor`."""
    return paso("lanzar", en=en, d=dict({"tam": list(tam), "uid": uid, "args": list(args), "env": XTERM if env is None else env,
                                         "argv0": argv0, "programa": PROGRAMAS + programa}, **mas))


def ver(texto, plazo=8, en="a"):
    return paso("ver", texto=texto, plazo=plazo, en=en)


def no_ver(texto, plazo=8, en="a"):
    return paso("no_ver", texto=texto, plazo=plazo, en=en)


def foto(nombre, en="a", calma=0.3):
    return paso("foto", nombre=nombre, en=en, calma=calma)


def esperar(s):
    return paso("esperar", s=s)


def orden(nombre):
    return paso("orden", nombre=nombre)


def teclas(*trozos, en="a", pausa=0.03):
    return paso("teclas", trozos=[b64(x) for x in trozos], en=en, pausa=pausa)


def tam(c, f, en="a"):
    return paso("tam", c=c, f=f, en=en)


ARRANCA = paso("servidor", n=0)


def caso(ident, pasos, *servidores, **mas):
    """Registra un caso. Todos se ejecutan juntos la primera vez que una prueba pide un resultado. En los guiones, los mensajes
    van en bytes: aquí se guardan aparte y cada uno recibe un nombre."""
    if ident in CASOS:
        raise ValueError("caso repetido: " + ident)
    claves = {}

    def guardar(x):
        if isinstance(x, bytes):
            return claves.setdefault(x, "d%d" % len(claves))
        return [guardar(y) for y in x] if isinstance(x, (list, tuple)) else x

    lista = [dict(s, guiones=guardar(s["guiones"])) for s in servidores]
    passwd, group = (base64.b64decode(f["datos"]).decode() for f in (T12.etc_passwd(), T12.etc_group()))
    CASOS[ident] = dict({"id": ident, "pasos": pasos, "servidores": lista, "passwd": passwd, "group": group, "tope": 70,
                         "datos": {n: b64(zlib.compress(x)) for x, n in claves.items()}, "_claves": claves}, **mas)
    return ident


def fijo(*mensajes, cada=None):
    """Guion: contesta con los mensajes a quien se suscribe y, con `cada`, repite el último."""
    return [["leer"]] + [["mandar", m] for m in mensajes] + ([["esperar", cada], ["cada", mensajes[-1], cada]] if cada else [])


# --------------------------------------------------------------------------------------------- lo que se ve


def plano(texto):
    """Sin bordes ni espacios de más, para buscar un texto que puede ir en dos líneas."""
    return " ".join(re.sub(r"[─-╿│|]", " ", texto).split())


class Vista:
    """La pantalla en un instante."""

    def __init__(self, terminal, t):
        self.t, self.columnas, self.filas = t, terminal.columnas, terminal.filas
        self.celdas = [list(f) for f in terminal.pantalla]
        self.alternativa, self.borrados = terminal.alternativa, terminal.borrados
        self.cursor = terminal.modos[25]
        self.previa = terminal.lineas(False)
        self.lineas = ["".join(c[0] for c in f) for f in self.celdas]
        self.texto = "\n".join(x.rstrip() for x in self.lineas)

    def __str__(self):
        borde = "+" + "-" * self.columnas + "+"
        return "\n".join([borde] + ["|%s|" % x for x in self.lineas] + [borde])

    def titulos(self):
        """{bloque: (fila, columna)}. Cada título sale una vez, en mayúsculas y como palabra suelta."""
        res = {}
        for f, fila in enumerate(self.celdas):
            texto, columna = "", []
            for c, (x, _e) in enumerate(fila):
                texto += x
                columna += [c] * len(x)
            for b in BLOQUES:
                for m in re.finditer(r"(?<!\w)%s(?!\w)" % b, texto):
                    res.setdefault(b, []).append((f, columna[m.start()]))
        return res

    def completa(self):
        t = self.titulos()
        return all(len(t.get(b, ())) == 1 for b in BLOQUES)

    def dos_columnas(self):
        t = {b: x[0] for b, x in self.titulos().items()}
        return t["ALERTAS"][1] > t["RED"][1]

    def rectangulo(self, bloque):
        """(fila, fila final, columna, columna final) de lo que hay bajo un título, hasta el siguiente de su columna."""
        t = {b: x[0] for b, x in self.titulos().items()}
        f, c = t[bloque]
        pie = self.filas - 1
        if self.dos_columnas():
            corte = t["ALERTAS"][1] - t["RED"][1]
            debajo = {"RED": "NODOS Y SERVICIOS", "ALERTAS": "SENSORES"}
            c0, c1 = (0, corte) if c < corte else (corte, self.columnas)
        else:
            debajo = dict(zip(BLOQUES, BLOQUES[1:]))
            c0, c1 = 0, self.columnas
        return f + 1, t[debajo[bloque]][0] if bloque in debajo else pie, c0, c1

    def filas_de(self, bloque):
        f0, f1, c0, c1 = self.rectangulo(bloque)
        return ["".join(x[0] for x in self.celdas[f][c0:c1]) for f in range(f0, f1)]

    def bloque(self, bloque):
        return plano("\n".join(self.filas_de(bloque)))

    def estilos(self, bloque, texto):
        """Los estilos con los que está escrito un texto que cabe en una línea del bloque."""
        f0, f1, c0, c1 = self.rectangulo(bloque)
        for f in range(f0, f1):
            fila = self.celdas[f][c0:c1]
            i = "".join(x[0] or "\0" for x in fila).find(texto)
            if i >= 0:
                return [x[1] for x in fila[i:i + len(texto)]]
        return None

    @property
    def cabecera(self):
        """Todo lo que hay por encima del primer bloque."""
        return plano("\n".join(self.lineas[:self.titulos()["RED"][0][0]]))

    @property
    def pie(self):
        return plano("\n".join(self.lineas[-FILAS_PIE:]))

    def quieta(self):
        """Lo que tiene que ser igual en dos momentos: todo, menos una hora o una antigüedad en la cabecera, si las hubiera."""
        n = self.titulos()["RED"][0][0]
        return re.sub(r"\d+:\d\d(:\d\d)?|\d+ s\b", "·", self.cabecera), self.lineas[n:]

    def estados(self):
        """Los textos de estado que hay en la cabecera."""
        return sorted(x for x in TEXTOS.values() if re.search(r"(?<!\w)%s(?!\w)" % x, self.cabecera))


class Vor:
    """Lo que se grabó de un Vör."""

    def __init__(self, caso_, nombre, d):
        self.caso, self.nombre, self.d = caso_, nombre, d
        for k in ("t", "fin", "rc", "senal", "colgado", "a_la_fuerza", "pidio_salir", "antes", "despues", "marcas", "muestras", "vistos",
                  "deja", "llena", "modos_antes_de_parar"):
            setattr(self, k, d[k])
        self.salidas = {k: base64.b64decode(v) for k, v in d["salidas"].items()}
        self.sucesos = [[x[0], x[1], base64.b64decode(x[2])] if x[1] == "s" else x for x in d["sucesos"]]
        self.fotos, self.vistas = {}, []
        t = Terminal(d["tam"][0] or 80, d["tam"][1] or 24)
        por_indice = {}
        for m, (hora, n) in self.marcas.items():
            por_indice.setdefault(n, []).append((m, hora))
        self.inicial = None
        for i, x in enumerate(self.sucesos + [None]):
            for m, hora in por_indice.get(i, ()):
                self.fotos[m] = Vista(t, hora)
            if x is None:
                break
            t.escribir(x[2]) if x[1] == "s" else t.redimensionar(x[2], x[3])
            siguiente = self.sucesos[i + 1][0] if i + 1 < len(self.sucesos) else float("inf")
            if siguiente - x[0] > 0.03 and t.alternativa:  # el fotograma está entero
                self.vistas.append(Vista(t, x[0]))
            if self.inicial is None:
                self.inicial = (t.reposo(), t.lineas(False), t.f, t.c)
        self.final = (t.reposo(), t.lineas(False), t.f, t.c)
        self.errores = t.errores
        self.redimensionada = any(x[1] == "r" for x in self.sucesos)

    def bytes_entre(self, a, b):
        """Lo escrito entre dos marcas."""
        return b"".join(x[2] for x in self.sucesos[self.marcas[a][1]:self.marcas[b][1]] if x[1] == "s")

    def ultima(self):
        return self.vistas[-1] if self.vistas else None

    def primera(self, condicion, desde=0.0):
        """La hora del primer fotograma que la cumple."""
        return next((v.t for v in self.vistas if v.t >= desde and condicion(v)), None)

    def ver(self):
        d = "Vör «%s»: lanzado en %.2f, fin=%s, rc=%s, señal=%s; esperas %s; muestras %s" % (
            self.nombre, self.t, self.fin, self.rc, self.senal, self.vistos,
            {k: {x: y for x, y in (m or {}).items() if x != "fds"} for k, m in self.muestras.items()})
        v = self.ultima()
        cola = ascii(self.sucesos[-1][2][-200:]) if self.sucesos and self.sucesos[-1][1] == "s" else ""
        return "%s\nlo último que escribió: %s\nerrores de terminal: %s\n%s\npantalla normal al final:\n%s" % (
            d, cola, self.errores[:5], v or "(nunca pintó nada)", "\n".join(x for x in self.final[1] if x))


class Resultado:
    def __init__(self, ident, d):
        self.ident, self.error = ident, d.get("error")
        if self.error:
            return
        self.final, self.indiscretas, self.parones = d["final"], d["indiscretas"], d["parones"]
        self.pared, self.saltos = d["pared"], d["saltos"]
        self.vors = {k: Vor(self, k, v) for k, v in d["vors"].items()}
        self.a = self.vors.get("a")
        self.conexiones = []
        for s in d["servidores"]:
            for c in s["conexiones"]:
                self.conexiones.append(dict(c, recibido=base64.b64decode(c["recibido"])))
        self.sano = False

    def enviado(self, m, k=0):
        """Cuándo acabó de enviarse por k-ésima vez el mensaje `m`."""
        clave = CASOS[self.ident]["_claves"][m]
        horas = sorted(t for c in self.conexiones for t, x in c["enviados"] if x == clave)
        return horas[k] if k < len(horas) else None

    def ver(self):
        cs = ["conexión en %.2f hasta %s%s: recibe %r; envía %s" % (
            c["t"], c["fin"], " (la cierra el servidor)" if c["cerrada_aqui"] else "", c["recibido"][:120],
            [t for t, _ in c["enviados"]][:12]) for c in self.conexiones[:12]]
        return "caso %s\n%s\n%s" % (self.ident, "\n".join(cs), "\n".join(v.ver() for v in self.vors.values()))


# --------------------------------------------------------------------------------------------- Docker

#: Cambios que se hacen en una copia del árbol para que falle a propósito: en el hilo que dibuja y en el que lee el socket.
FALLO_PANTALLA, FALLO_RED = "☠", "FALLO-DE-RED"
GUION_FALLO = r"""
import re, shutil, glob, os
nucleo = [d for d in glob.glob("/usr/local/cargo/registry/src/*/ratatui-core-*")]
version = re.search(r'name = "ratatui-core"\nversion = "([^"]+)"', open("/src/Cargo.lock").read()).group(1)
nucleo = [d for d in nucleo if d.endswith("ratatui-core-" + version)][0]
shutil.rmtree("/parche", ignore_errors=True)
shutil.copytree(nucleo, "/parche/ratatui-core")
shutil.rmtree("/src-fallo", ignore_errors=True)
shutil.copytree("/src", "/src-fallo", ignore=shutil.ignore_patterns(".git"))

def cambiar(ficheros, ancla, detras):
    hay = [f for f in ficheros if open(f).read().count(ancla) == 1]
    assert len(hay) == 1, "el ancla «%s» no está en un solo sitio: %s" % (ancla, hay)
    texto = open(hay[0]).read()
    open(hay[0], "w").write(texto.replace(ancla, detras))

ancla = "pub fn flush(&mut self) -> Result<(), B::Error> {"
cambiar(glob.glob("/parche/ratatui-core/src/terminal/*.rs"), ancla, ancla + r'''
        if self.buffers[self.current].content.iter().any(|c| c.symbol() == "\u{2620}") {
            panic!("fallo a proposito en la pantalla");
        }''')
cambiar(glob.glob("/src-fallo/crates/ipc/src/*.rs"), "return Ok(mensaje);", '''
                    if mensaje.windows(12).any(|x| x == b"FALLO-DE-RED") {
                        panic!("fallo a proposito en la red");
                    }
                    return Ok(mensaje);''')
"""


def falta(*rutas):
    return "falta " + ", ".join(rel(p) for p in rutas) + " (T-020 aún no implementada o fichero mal nombrado)"


class _Entorno:
    """Se prepara una vez por proceso: compila, corta la red y ejecuta todos los casos registrados."""

    def __init__(self):
        self.nombre = "vanaheim-t020-" + os.urandom(5).hex()
        self.motivo = self.motivo_fallo = self.resultados = None
        self.versiones = {}

    def exec(self, orden_, entrada=None, timeout=1800):
        return ejecutar([docker_exe(), "exec", "-i", self.nombre] + orden_, entrada=entrada, timeout=timeout)

    def sh(self, guion, **mas):
        return self.exec(["sh", "-c", guion], **mas)

    def exigir(self, que, guion):
        rc, out = self.sh(guion)
        if rc != 0:
            raise RuntimeError("%s:\n%s" % (que, out[-3000:]))
        return out

    def preparar(self):
        if not os.path.exists(ruta(*CRATE, "Cargo.toml")):
            self.motivo = falta(ruta(*CRATE, "Cargo.toml"))
            return
        ok, detalle = T1.docker_disponible()
        if not ok:
            self.motivo = ("Docker no está disponible (%s). Estas pruebas lo necesitan; para omitirlas a propósito fija "
                           "VANAHEIM_SIN_DOCKER=1." % detalle)
            return
        try:
            t0 = time.time()
            self._arrancar()
            self._compilar()
            self.segundos_compilacion = time.time() - t0
            self._ejecutar_casos()
        except RuntimeError as e:
            self.motivo = str(e)
        finally:
            ejecutar([docker_exe(), "rm", "-f", "-v", self.nombre], timeout=120)

    def _arrancar(self):
        exe, cache = docker_exe(), os.environ.get("VANAHEIM_CACHE_CARGO")
        # --privileged: cada caso monta su /run/vanaheim y sus cuentas, y tiene su propia red.
        rc, out = ejecutar([exe, "run", "-d", "--rm", "--init", "--privileged", "--name", self.nombre] +
                           (["-v", cache + ":/cache"] if cache else []) +
                           ["-e", "CARGO_TARGET_DIR=" + ("/cache/target" if cache else "/tmp/target"), "-e", "CARGO_TERM_COLOR=never",
                            T1.imagen_base(), "sleep", "infinity"], timeout=900)
        if rc != 0:
            raise RuntimeError("entorno: no arrancó el contenedor de Rust (%s): %s" % (T1.imagen_base(), out[-1500:]))
        tmp = tempfile.mkdtemp(prefix="vanaheim-t020-")
        try:
            shutil.copytree(T1.raiz(), os.path.join(tmp, "src"), ignore=shutil.ignore_patterns("target", ".git", "__pycache__", "urd"))
            os.mkdir(os.path.join(tmp, "banco"))
            for f in ("US-010/banco_t020.py", "US-010/terminal_t020.py", "US-010/reloj_t020.c", "US-015/banco_t012.py",
                      "US-012/banco_t011.py", "US-011/banco_t010.py"):
                shutil.copy(os.path.join(AQUI, "..", *f.split("/")), os.path.join(tmp, "banco"))
            for d in ("src", "banco"):
                rc, out = ejecutar([exe, "cp", os.path.join(tmp, d), "%s:/%s" % (self.nombre, d)], timeout=300)
                if rc != 0:
                    raise RuntimeError("entorno: docker cp de %s falló: %s" % (d, out[-800:]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def _compilar(self):
        """El árbol de prueba no trae su .git: aquí se hace otro, con un commit que se conoce (AC-007)."""
        cargo = "cd /src && cargo build --release --locked -p vor --bin vor"
        guardar = " && mkdir -p %s && install -m 0755 $CARGO_TARGET_DIR/release/vor %s" % (PROGRAMAS, PROGRAMAS)
        commit = ("git -c user.name=prueba -c user.email=prueba@example.org commit -q --no-verify --allow-empty -m '%s'")
        self.exigir("entorno: no se pudo preparar el árbol",
                    "[ -d /cache ] && mkdir -p /cache/registry && ln -s /cache/registry /usr/local/cargo/registry; "
                    "chown -R 0:0 /src && find /src -type f -exec touch {} + && cd /src && git init -q && git add -A && " + commit % "uno")
        self.exigir("no compila: '%s' falló" % cargo, cargo + guardar + "vor")
        self.exigir("no compila vanaheimd", "cd /src && cargo build --release --locked -p vanaheimd && "
                    "install -m 0755 $CARGO_TARGET_DIR/release/vanaheimd " + PROGRAMAS)
        self._version("uno", "vor")
        self.exigir("no compila tras un commit nuevo", "cd /src && " + commit % "dos" + " && " + cargo + guardar + "vor-dos")
        self._version("dos", "vor-dos")
        self.exigir("no compila sin .git", "mv /src/.git /git-aparte && " + cargo + guardar + "vor-sin-git")
        self._version("sin git", "vor-sin-git")
        rc, out = self.sh("python3 -B - && cd /src-fallo && cargo build --release --offline -p vor --bin vor --config "
                          "'patch.crates-io.ratatui-core.path=\"/parche/ratatui-core\"'" + guardar + "vor-fallo", entrada=GUION_FALLO)
        if rc != 0:
            self.motivo_fallo = "entorno: no se pudo compilar la copia de Vör que falla a propósito:\n" + out[-3000:]
        self.exigir("entorno: no compila reloj_t020.c", "cc -shared -fPIC -O1 -o /banco/reloj_t020.so /banco/reloj_t020.c")
        T11._Entorno._cortar_red(self.nombre)

    def _version(self, clave, programa):
        rc, out = self.exec(["timeout", "10", PROGRAMAS + programa, "--version"], timeout=60)
        _rc, commit = self.sh("git -C /src rev-parse HEAD 2>/dev/null || true")
        self.versiones[clave] = (rc, out, commit.strip())

    def _ejecutar_casos(self):
        casos = [{k: v for k, v in d.items() if not k.startswith("_")} for d in CASOS.values()
                 if not (self.motivo_fallo and "vor-fallo" in str(d["pasos"]))]
        t0 = time.time()
        rc, out = self.exec(["python3", "-B", "/banco/banco_t020.py"], entrada=json.dumps({"casos": casos}), timeout=900)
        self.segundos_casos = time.time() - t0
        try:
            if rc != 0:
                raise ValueError
            self.crudos = json.loads(out)
        except ValueError:
            raise RuntimeError("entorno: el banco de pruebas falló (rc=%s): %s" % (rc, out[-1500:])) from None
        self.resultados = {}

    def resultado(self, ident):
        if ident not in self.resultados:
            self.resultados[ident] = Resultado(ident, json.loads(zlib.decompress(base64.b64decode(self.crudos[ident]))))
        return self.resultados[ident]


_ENTORNO = None


def entorno():
    global _ENTORNO
    if _ENTORNO is None:
        _ENTORNO = _Entorno()
        _ENTORNO.preparar()
    return _ENTORNO


def tiempos():
    e = _ENTORNO
    if e is None or not hasattr(e, "segundos_casos"):
        return None
    return "T-020: %.0f s de compilación y %.0f s para %d casos" % (e.segundos_compilacion, e.segundos_casos, len(e.crudos))


# --------------------------------------------------------------------------------------------- comprobaciones


class ConVor(unittest.TestCase):
    """Con VANAHEIM_SIN_DOCKER=1 se omite. Si falta el crate, no hay Docker o no compila, falla con la causa."""

    maxDiff = 2000

    @classmethod
    def setUpClass(cls):
        if T1.sin_docker_pedido():
            raise unittest.SkipTest("VANAHEIM_SIN_DOCKER=1: se omiten a propósito las pruebas que necesitan Docker")

    def setUp(self):
        if entorno().motivo:
            self.fail(entorno().motivo)

    # --- lo que se exige en todos los casos

    def caso(self, ident, terminales=True):
        """El resultado de un caso, después de comprobar lo que vale para todos (README, «En todos los casos»)."""
        if ident not in entorno().crudos:
            self.fail(entorno().motivo_fallo)
        res = entorno().resultado(ident)
        self.assertIsNone(res.error, "entorno: el banco no pudo ejecutar el caso %s: %s" % (ident, res.error))
        if not res.sano:
            self._solo_se_suscribe(res)
            for v in res.vors.values() if terminales else ():
                self._sano(res, v)
            res.sano = True
        return res

    def _solo_se_suscribe(self, res):
        self.assertEqual(res.indiscretas, [], "Vör se conecta a otro socket de /run/vanaheim (regla 1)")
        for c in res.conexiones:
            if not c["recibido"]:
                continue
            self.assertEqual(c["recibido"].count(b"\n"), 1, "envía algo más que la suscripción (regla 1).\n" + res.ver())
            self.assertTrue(c["recibido"].endswith(b"\n"), res.ver())
            m = json.loads(c["recibido"])
            self.assertEqual(m, SUSCRIBIR, "no es la suscripción del contrato (regla 1).\n" + res.ver())
            self.assertIs(type(m["v"]), int, res.ver())

    def _sano(self, res, v):
        que = lambda x: "%s.\n%s" % (x, res.ver())  # noqa: E731
        self.assertEqual(v.errores, [], que("envía a la terminal algo que no debería (regla 9)"))
        self.assertEqual(v.deja, [], que("escribe ficheros en su carpeta (regla 1)"))
        for nombre, m in v.muestras.items():
            if not m or "error" in m:
                continue
            self.assertEqual((m["hijos"], m["red"]), ([], []), que("lanza procesos o abre sockets de red (reglas 1 y 7), en «%s»" % nombre))
            self.assertNotIn(m["estado"], "TZ", que("está parado (regla 7), en «%s»" % nombre))
            self.assertLess(m["hwm"], RSS_MAXIMO_KB, que("más de 30 MB de memoria (AC-010)"))
            if m["t"] - v.t > 8:
                self.assertLess(m["cpu"] / (m["t"] - v.t), CPU_MAXIMA, que("más del 10 %% de un núcleo (AC-012), en «%s»" % nombre))
        self.assertFalse(v.a_la_fuerza, que("no termina: hubo que matarlo"))
        if v.pidio_salir is not None:
            self.assertLess(v.fin - v.pidio_salir, SALIR_S, que("tarda en salir con «q» (regla 7)"))
            self.assertEqual(v.rc, 0, que("salir con «q» no es un fallo"))
        if not v.colgado:
            self.restaurada(res, v)

    def restaurada(self, res, v, anade=False):
        """Regla 8. `anade`: después de salir puede escribir algo, como la causa de un fallo."""
        self.assertEqual(v.despues, v.antes, "los modos de la terminal (termios) no quedan como estaban (regla 8).\n" + res.ver())
        reposo, lineas, f, c = v.final
        self.assertEqual(reposo, v.inicial[0], "la terminal no queda como estaba: pantalla alternativa, cursor, estilo o modos "
                                               "(regla 8).\n" + res.ver())
        if v.redimensionada:
            return
        antes = [x for x in v.inicial[1] if x]
        if anade:
            self.assertEqual(lineas[:len(antes) - 1], antes[:-1], "pisa lo que había en la pantalla (regla 8).\n" + res.ver())
            self.assertTrue(lineas[len(antes) - 1].startswith(antes[-1]), res.ver())
        else:
            self.assertEqual((lineas, f, c), v.inicial[1:], "lo que había en la pantalla antes de Vör cambia (regla 8).\n" + res.ver())

    # --- piezas

    def foto(self, res, nombre, en="a"):
        """La pantalla de una marca, con los cuatro bloques."""
        v = res.vors[en]
        self.assertIn(nombre, v.fotos, "se quedó sin hacer «%s».\n%s" % (nombre, res.ver()))
        f = v.fotos[nombre]
        self.assertTrue(f.alternativa and f.completa(), "en «%s» no están los cuatro bloques, una vez cada uno: %s\n%s\n%s"
                        % (nombre, f.titulos(), f, res.ver()))
        return f

    def dice(self, f, estado, res):
        """La cabecera dice ese estado y ningún otro, y NORMAL no sale en ningún otro sitio (AC-101)."""
        texto = TEXTOS[estado]
        self.assertEqual(f.estados(), [texto], "la cabecera tiene que decir «%s» y nada más; dice «%s».\n%s\n%s"
                         % (texto, f.cabecera, f, res.ver()))
        if estado != "NORMAL":
            self.assertIsNone(re.search(r"(?<!\w)NORMAL(?!\w)", f.texto), "dice NORMAL sin que lo sea.\n%s" % f)

    def marcada(self, f, wan, titulo, res):
        """AC-100: el título está junto a su WAN: en su línea o debajo, antes de la siguiente."""
        texto = f.bloque("RED")
        i = texto.find(titulo)
        self.assertGreaterEqual(i, 0, "falta «%s» en el bloque de red.\n%s\n%s" % (titulo, f, res.ver()))
        antes = re.findall(r"\bwan\d+\b", texto[:i])
        self.assertEqual(antes[-1:], [wan], "«%s» tiene que ir con %s.\n%s" % (titulo, wan, f))

    def a_la_vista(self, res, m, condicion, plazo=PRONTO_S, en="a", k=0, que=""):
        """Lo que trae un mensaje se ve enseguida desde que se envió."""
        t = res.enviado(m, k)
        self.assertIsNotNone(t, "no llegó a pedir el mensaje %s.\n%s" % (que, res.ver()))
        visto = res.vors[en].primera(condicion, t - 0.05)
        self.assertIsNotNone(visto, "nunca se ve lo que trae el mensaje %s.\n%s" % (que, res.ver()))
        self.assertLess(visto - t, plazo, "tarda en verse el mensaje %s.\n%s" % (que, res.ver()))
        return visto


def con_estado(texto):
    """Condición para `primera`: los cuatro bloques y ese texto en la cabecera."""
    return lambda v: v.completa() and v.estados() == [texto]


copiar = copy.deepcopy

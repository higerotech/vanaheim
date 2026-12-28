"""Apoyo común de las pruebas de aceptación protegidas de T-011 (HIG-284): el sondeo local de `vanaheimd`.

Contiene:

- el ORÁCULO: destinos, plazos, histéresis, métricas y registro, con el origen de cada valor;
- los guiones: qué contesta cada destino en cada ciclo, y lo que se espera ver en /metrics y en el registro;
- el entorno de Docker: compila una vez `vanaheimd` y la sonda del dominio, desconecta la red y ejecuta a la vez todos
  los casos con `banco_t011.py`, y mientras tanto la unidad real bajo systemd en otro contenedor.

El oráculo sale de:

- ADR-0006, punto 6, «Reglas del sondeo local» (X1 de T-011, Jeremi, 2026-12-27);
- AC-120, AC-123 y AC-124, y la obligación de prueba de AC-124: fronteras de 2, 3 y 4 fallos (vanaheim.yaml);
- docs/02-design/contratos/metricas.md y la definición de hecho de T-011 (plan-construccion.yaml);
- la interfaz acordada, resumida en el README de este directorio.

Nunca de una implementación: cuando se escribió no existía ninguna. Lo que decidió el evaluador está en el README.

Variables de entorno: las de T-001 (VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER, VANAHEIM_IMAGEN_RUST).

El token de cada caso se genera al azar y ningún mensaje lo enseña: todo lo que sale del contenedor pasa por `ocultar`.
"""

import atexit
import base64
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
import uuid

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "US-001"))
sys.path.insert(0, os.path.join(AQUI, "..", "US-011"))

import apoyo_t001 as T1  # noqa: E402
import apoyo_t004 as T4  # noqa: E402
import apoyo_t010 as T10  # noqa: E402

raiz, ruta, rel, leer, ejecutar, docker_exe = T1.raiz, T1.ruta, T1.rel, T1.leer, T1.ejecutar, T1.docker_exe
b64, r, token = T10.b64, T10.r, T10.token

# --------------------------------------------------------------------------------------------- oráculo

CRATE = ("crates", "vanaheimd")
MODULO_SONDEO = ("crates", "dominio", "src", "sondeo")
EJEMPLO_CONF = ("deploy", "vanaheimd", "vanaheimd.conf.ejemplo")
UNIDAD = ("deploy", "systemd", "vanaheimd.service")
BINARIO = "vanaheimd"

DESTINOS = ("midgard", "nidavellir", "dns_midgard", "nornas", "internet_1", "internet_2")
CICLO_S = 10  # AC-120
PLAZO_S = 2  # ADR-0006
FALLOS_CAIDO = 3  # AC-124
CICLO_RESUMEN_S = 5  # ADR-0006, reglas del resumen
MEMORIA_MAXIMA = 30 * 1024 * 1024  # MemoryMax de vanaheimd.service (AC-014)
REINTENTO_PUERTO_S = 15  # interfaz
BLOQUEADO_S = 30  # sin terminar un sondeo durante más tiempo, su estado y su latencia dejan de publicarse

TIPOS = {"vanaheim_sondeo_arriba": "gauge", "vanaheim_sondeo_rtt_segundos": "gauge",
         "vanaheim_resumen_edad_segundos": "gauge", "vanaheim_sesiones_vor": "gauge", "process_resident_memory_bytes": "gauge",
         "process_cpu_seconds_total": "counter"}
CON_DESTINO = ("vanaheim_sondeo_arriba", "vanaheim_sondeo_rtt_segundos")

#: Holguras para un PC cargado. Ninguna alcanza al fallo que se quiere ver: en serie, seis destinos caídos tardan 12 s, y
#: un ciclo contado desde el final del sondeo se va a 12 s.
ARRANQUE_S = 3.5  # el primer sondeo sale al arrancar
A_LA_VEZ_S = 1.0  # del primer envío de un ciclo al último
MARGEN_CICLO_S = 0.9
ASENTADO_S = 3.2  # desde que empieza el ciclo: los 2 s de plazo y margen
MARGEN_RTT_S = 0.7

RE_SONDEO = re.compile(r"^sondeo: destino=(%s) estado=(arriba|caido|desconocido|sin_configurar)(?:\s.*)?$" % "|".join(DESTINOS))
RE_METRICAS = re.compile(r"^metricas: estado=(escuchando|sin_puerto)(?:\s.*)?$")
RE_SOCKET = re.compile(r"^socket: estado=(escuchando|sin_socket)(?:\s.*)?$")  # T-012: lo comprueba US-015
RE_IPV4 = re.compile(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}")


def modelo(patron):
    """Transcripción de AC-124 y de la regla del arranque: patrón de sondeos («B» bueno, «F» fallido) -> estados."""
    estado, seguidos, res = "desconocido", 0, []
    for x in patron:
        if x == "B":
            estado, seguidos = "arriba", 0
        else:
            seguidos += 1
            if seguidos >= FALLOS_CAIDO:
                estado = "caido"
        res.append(estado)
    return res


# --------------------------------------------------------------------------------------------- casos

PI = "192.0.2.171"
MIDGARD, NIDAVELLIR, INTERNET_1, INTERNET_2 = "192.0.2.1", "192.0.2.2", "198.51.100.1", "203.0.113.1"
NORNAS = "192.0.2.3"  # solo cuando el caso necesita apagar Nornas sin tocar midgard
PUERTO = 1880
NOMBRE = "midgard.casa.example"

BASE = {"resumen": "http://%s:%d/hlidskjalf/resumen" % (MIDGARD, PUERTO), "midgard": MIDGARD, "nidavellir": NIDAVELLIR,
        "internet_1": INTERNET_1, "internet_2": INTERNET_2, "dns_nombre": NOMBRE}

#: Acciones del guion que son un sondeo bueno. Todas las demás son un fallo. Una respuesta que tarda es buena si cabe en
#: los 2 s; las de los guiones tardan 1,6 s o menos, o 2,6 s.
BUENAS = {"si", "ajenas_y_buena", "normal", "cname_y_a", "varias_a", "aaaa_y_a", "mayusculas", "sin_compresion", "con_edns",
          "sin_autoridad"}


def es_buena(accion):
    if isinstance(accion, dict):
        return accion["tras"] < PLAZO_S and es_buena(accion.get("modo", "si"))
    return accion in BUENAS


def retraso(accion):
    return accion["tras"] if isinstance(accion, dict) else 0.0


CASOS = {}
_SECRETOS = {}


def texto_conf(_quitar=(), _detras="", **cambios):
    d = dict(BASE, **cambios)
    return "# Direcciones de prueba\n" + "".join("%s = %s\n" % (k, v) for k, v in d.items() if k not in _quitar) + _detras


def conf(*quitar, detras="", **cambios):
    """vanaheimd.conf: la de siempre, sin las claves `quitar`, con los `cambios` y con lo que se añada detrás."""
    return {"datos": b64(texto_conf(quitar, detras, **cambios)), "modo": 0o644, "gid": 0}


def crudo(datos):
    return {"datos": b64(datos), "modo": 0o644, "gid": 0}


def caso(ident, guion=None, patron_nornas=None, trafico=None, **mas):
    """Registra un caso. Todos se ejecutan juntos la primera vez que una prueba pide un resultado.

    guion: {destino: [acción de cada ciclo]}; la última se repite. Sin guion, todos contestan.
    patron_nornas: «B» y «F» de cada ciclo; lo que lo provoca va en `acciones`.
    trafico: {"ping": direcciones, "dns": direcciones, "tcp": [(dirección, puerto)]} que se admiten.
    """
    if ident in CASOS:
        raise ValueError("caso repetido: " + ident)
    g = {"midgard": ["si"], "nidavellir": ["si"], "internet_1": ["si"], "internet_2": ["si"], "dns_midgard": ["normal"]}
    g.update(guion or {})
    valor = T10.nuevo_token()
    d = {"id": ident, "conf": conf(), "token": token(valor), "ips": [MIDGARD],
         "icmp": {MIDGARD: g["midgard"], NIDAVELLIR: g["nidavellir"], INTERNET_1: g["internet_1"], INTERNET_2: g["internet_2"]},
         "dns": {MIDGARD: g["dns_midgard"]},
         "nornas": {"ip": MIDGARD, "puerto": PUERTO, "respuestas": [r(T10.con_estado("NORMAL", generado="@GENERADO@"))]},
         "fin": {"ciclo": 1, "mas": 5}}
    d.update(mas)
    # Si faltan sondeos, el caso se corta: lo previsto y un margen.
    fin = d["fin"] or {}
    d.setdefault("tope", fin["en"] + 5 if "en" in fin else CICLO_S * (fin.get("ciclo", 1) - 1) + fin.get("mas", 5) + 12)
    CASOS[ident] = d
    _SECRETOS[ident] = [valor]
    d["_guion"], d["_nornas"] = g, patron_nornas
    d["_trafico"] = trafico or {"ping": {MIDGARD, NIDAVELLIR, INTERNET_1, INTERNET_2}, "dns": {MIDGARD},
                                "tcp": {(d["nornas"]["ip"], d["nornas"]["puerto"])}}
    return ident


def tras(ciclo, mas, hacer, **datos):
    """Una acción del guion, `mas` segundos después de que empiece el ciclo."""
    return dict({"cuando": {"ciclo": ciclo, "mas": mas}, "hacer": hacer}, **datos)


def en(segundos, hacer, **datos):
    return dict({"cuando": {"en": segundos}, "hacer": hacer}, **datos)


# --------------------------------------------------------------------------------------------- métricas


class Formato(Exception):
    pass


_RE_NOMBRE = re.compile(r"[a-zA-Z_:][a-zA-Z0-9_:]*")
_RE_ETIQUETA = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\\n]|\\["\\n])*)"')


def leer_metricas(texto):
    """({nombre: tipo}, {(nombre, ((etiqueta, valor), ...)): valor}) del formato de texto 0.0.4. Formato si no lo es."""
    if texto and not texto.endswith("\n"):
        raise Formato("la última línea no termina en salto de línea")
    if "\r" in texto:
        raise Formato("hay retornos de carro")
    tipos, series, cerradas, actual = {}, {}, set(), None
    for linea in texto.split("\n"):
        if not linea.strip():
            continue
        if linea.startswith("#"):
            p = linea.split(" ")
            if len(p) >= 3 and p[1] == "TYPE":
                if len(p) != 4 or p[3] not in ("gauge", "counter", "histogram", "summary", "untyped"):
                    raise Formato("línea TYPE mal escrita: %r" % linea)
                if p[2] in tipos:
                    raise Formato("TYPE repetido de " + p[2])
                if any(k[0] == p[2] for k in series):
                    raise Formato("TYPE de %s después de sus series" % p[2])
                tipos[p[2]] = p[3]
            continue
        m = _RE_NOMBRE.match(linea)
        if not m:
            raise Formato("línea ilegible: %r" % linea[:120])
        nombre, resto, etiquetas = m.group(0), linea[m.end():], []
        if resto.startswith("{"):
            resto = resto[1:]
            while not resto.startswith("}"):
                e = _RE_ETIQUETA.match(resto)
                if not e:
                    raise Formato("etiquetas ilegibles: %r" % linea[:120])
                etiquetas.append((e.group(1), e.group(2)))
                resto = resto[e.end():]
                if resto.startswith(","):
                    resto = resto[1:]
                elif not resto.startswith("}"):
                    raise Formato("etiquetas ilegibles: %r" % linea[:120])
            resto = resto[1:]
        campos = resto.split()
        if not resto[:1].isspace() or len(campos) not in (1, 2):
            raise Formato("muestra ilegible: %r" % linea[:120])
        clave = (nombre, tuple(sorted(etiquetas)))
        if clave in series:
            raise Formato("serie repetida: %r" % linea[:120])
        if nombre != actual:
            if nombre in cerradas:
                raise Formato("las series de %s no van juntas" % nombre)
            cerradas.add(actual)
            actual = nombre
        try:
            series[clave] = float(campos[0])
        except ValueError:
            raise Formato("valor ilegible: %r" % linea[:120]) from None
    return tipos, series


class Muestra:
    """Una lectura de /metrics."""

    def __init__(self, d, secretos):
        self.t, self.dt, self.error, self.estado = d["t"], d["dt"], d.get("error"), d.get("estado")
        self.rss, self.hwm, self.cpu, self.tipo = d.get("rss"), d.get("hwm"), d.get("cpu"), d.get("tipo", "")
        self.codificacion = d.get("codificacion", "")
        texto = base64.b64decode(d.get("cuerpo", "")).decode("utf-8", errors="replace")
        self.fuga = T10.contiene_secreto(texto, secretos)
        self.texto = T10.ocultar(texto, secretos)
        self.formato, self.tipos, self.series = None, {}, {}
        if self.estado == 200:
            try:
                self.tipos, self.series = leer_metricas(texto)
            except Formato as e:
                self.formato = str(e)

    @property
    def buena(self):
        return self.error is None and self.estado == 200

    def valor(self, nombre, destino=None):
        return self.series.get((nombre, (("destino", destino),) if destino else ()))

    def arriba(self, destino):
        return self.valor("vanaheim_sondeo_arriba", destino)

    def rtt(self, destino):
        return self.valor("vanaheim_sondeo_rtt_segundos", destino)

    @property
    def edad(self):
        return self.valor("vanaheim_resumen_edad_segundos")


# --------------------------------------------------------------------------------------------- resultados


class Resultado:
    """Lo que se vio en un caso, con los secretos ya ocultos."""

    def __init__(self, ident, d):
        self.ident, self.error = ident, d.get("error")
        if self.error:
            return
        sec = _SECRETOS[ident]
        for k in ("rc", "vivo", "agotado", "inicio", "final", "trafico", "ciclos", "hechas", "pendientes", "peticiones",
                  "identidad", "hwm"):
            setattr(self, k, d[k])
        salida = base64.b64decode(d["salida"]).decode("utf-8", errors="replace")
        lineas = [(t, base64.b64decode(x).decode("utf-8", errors="replace").rstrip("\n")) for t, x in d["errores"]]
        self.fuga = T10.contiene_secreto(salida + "\0" + "\0".join(x for _t, x in lineas), sec)
        self.salida = T10.ocultar(salida, sec)
        self.lineas = [(t, T10.ocultar(x, sec)) for t, x in lineas]
        self.muestras = [Muestra(m, sec) for m in d["muestras"]]
        self.http = {k: Muestra(m, sec) if "enviados" not in m else m for k, m in d["http"].items()}
        self.sondeo = {x: [] for x in DESTINOS}
        self.metricas, self.socket, self.resumen, self.otras = [], [], [], []
        for t, linea in self.lineas:
            s, m, k = RE_SONDEO.match(linea), RE_METRICAS.match(linea), RE_SOCKET.match(linea)
            if s:
                self.sondeo[s.group(1)].append((t, s.group(2)))
            elif m:
                self.metricas.append((t, m.group(1)))
            elif k:
                self.socket.append((t, k.group(1)))
            elif T10.RE_LINEA.match(linea):
                self.resumen.append((t, linea))
            else:
                self.otras.append((t, linea))

    def envios(self, clase, ip, puerto=None):
        """Horas en que salió un ping, una consulta o una conexión hacia esa dirección."""
        return [x[0] for x in self.trafico if x[1] == clase and x[2] == ip and puerto in (None, x[3])]

    def conexiones(self, ip, puerto, con_datos):
        return [x[0] for x in self.trafico if x[1] == "tcp" and x[2:4] == [ip, puerto] and bool(x[4]) == con_datos]

    def ver(self, destino=None):
        lineas = [x for x in self.lineas if destino is None or "destino=%s " % destino in x[1] + " "]
        cambios, antes = [], None
        for m in self.muestras:
            if destino:
                ahora = "arriba=%s rtt=%s" % (m.arriba(destino), "sí" if m.rtt(destino) is not None else "no")
            else:
                ahora = " ".join("%s=%s" % (x, m.arriba(x)) for x in DESTINOS)
            ahora = "error %s" % m.error if m.error else ("código %s" % m.estado if m.estado != 200 else ahora)
            if ahora != antes:
                cambios.append("%7.2f  %s" % (m.t, ahora))
                antes = ahora
        return ("caso %s: rc=%s vivo=%s, de %.1f a %.1f s; ciclos vistos en %s\n--- stderr ---\n%s\n--- /metrics, cuando cambia ---\n%s"
                % (self.ident, self.rc, self.vivo, self.inicio, self.final, ["%.1f" % x for x in self.ciclos],
                   "\n".join("%7.2f  %s" % x for x in lineas[-25:])[:3000], "\n".join(cambios[-25:])))


# --------------------------------------------------------------------------------------------- Docker


def falta(*rutas):
    return "falta " + ", ".join(rel(p) for p in rutas) + " (T-011 aún no implementada o fichero mal nombrado)"


class ContenedorUnidad(T4.Contenedor):
    """El contenedor con systemd de T-004, con otro nombre."""

    def __init__(self, nombre):
        super().__init__()
        self.nombre = nombre


class _Entorno:
    """Se prepara una vez por proceso: compila, corta la red y ejecuta todos los casos registrados y la unidad."""

    def __init__(self):
        sello = uuid.uuid4().hex[:10]
        self.nombre = "vanaheim-t011-eval-" + sello
        self.nombre_casa = "vanaheim-t011-eval-casa-" + sello
        self.nombre_unidad = "vanaheim-t011-eval-unidad-" + sello
        self.motivo = self.motivo_binario = self.motivo_sonda = self.motivo_unidad = None
        self.resultados = self.unidad = None

    def exec(self, orden, entrada=None, timeout=1800):
        return ejecutar([docker_exe(), "exec", "-i", self.nombre] + orden, entrada=entrada, timeout=timeout)

    def preparar(self):
        ok, detalle = T1.docker_disponible()
        if not ok:
            self.motivo = ("Docker no está disponible (%s). Estas pruebas lo necesitan; para omitirlas a propósito "
                           "fija VANAHEIM_SIN_DOCKER=1." % detalle)
            return
        atexit.register(self.destruir)
        try:
            self._compilar()
        except RuntimeError as e:
            self.motivo = "entorno: %s" % e

    def _compilar(self):
        exe, t0 = docker_exe(), time.time()
        # Con privilegios, como el de T-004: cada caso se hace su propia red. `vanaheimd` corre sin ninguno.
        rc, out = ejecutar([exe, "run", "-d", "--rm", "--init", "--privileged", "--name", self.nombre,
                            "-e", "CARGO_TARGET_DIR=/tmp/target", "-e", "CARGO_TERM_COLOR=never", T1.imagen_base(),
                            "sleep", "infinity"], timeout=900)
        if rc != 0:
            raise RuntimeError("no arrancó el contenedor de Rust (%s): %s" % (T1.imagen_base(), out[-1500:]))
        tmp = tempfile.mkdtemp(prefix="vanaheim-t011-")
        try:
            shutil.copytree(raiz(), os.path.join(tmp, "src"),
                            ignore=shutil.ignore_patterns("target", ".git", "__pycache__"))
            os.mkdir(os.path.join(tmp, "sonda"))
            with open(os.path.join(tmp, "sonda", "Cargo.toml"), "w", encoding="utf-8", newline="") as h:
                h.write(T10.SONDA_CARGO.replace("t010", "t011"))
            shutil.copy(os.path.join(AQUI, "sonda_t011.rs"), os.path.join(tmp, "sonda", "main.rs"))
            os.mkdir(os.path.join(tmp, "banco"))
            shutil.copy(os.path.join(AQUI, "banco_t011.py"), os.path.join(tmp, "banco"))
            shutil.copy(os.path.join(AQUI, "..", "US-011", "banco_t010.py"), os.path.join(tmp, "banco"))
            for d in ("src", "sonda", "banco"):
                rc, out = ejecutar([exe, "cp", os.path.join(tmp, d), "%s:/%s" % (self.nombre, d)], timeout=300)
                if rc != 0:
                    raise RuntimeError("docker cp de %s falló: %s" % (d, out[-800:]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        rc, out = self.exec(["sh", "-c", "cd /src && cargo build --release --locked -p vanaheimd --bin " + BINARIO])
        if rc != 0:
            self.motivo_binario = ("no compila: 'cargo build --release --locked -p vanaheimd --bin %s' falló:\n%s"
                                   % (BINARIO, out[-3000:]))
        # En modo de desarrollo: un desbordamiento del contador de fallos es un pánico, no un número absurdo.
        rc, out = self.exec(["sh", "-c", "cd /sonda && CARGO_TARGET_DIR=/tmp/target-sonda cargo build --offline"])
        if rc != 0:
            self.motivo_sonda = ("dominio::sondeo no compila con la interfaz acordada (README, «Dominio»):\n%s"
                                 % out[-3000:])
        self._cortar_red(self.nombre)
        self.segundos_compilacion = time.time() - t0

    @staticmethod
    def _cortar_red(nombre):
        exe = docker_exe()
        rc, out = ejecutar([exe, "inspect", "-f", "{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}", nombre],
                           timeout=60)
        for red in out.split() if rc == 0 else []:
            ejecutar([exe, "network", "disconnect", red, nombre], timeout=60)
        rc, out = ejecutar([exe, "exec", nombre, "sh", "-c", "tail -n +2 /proc/net/route | wc -l"], timeout=60)
        if rc != 0 or out.strip() != "0":
            raise RuntimeError("el contenedor %s sigue teniendo red; estas pruebas corren sin ella: %s" % (nombre, out[-300:]))

    def ejecutar_casos(self):
        hilo = threading.Thread(target=self._ejecutar_unidad)
        hilo.start()
        casos = [{k: v for k, v in d.items() if not k.startswith("_")} for d in CASOS.values()]
        entrada = json.dumps({"binario": "/tmp/target/release/" + BINARIO, "casos": casos})
        t0 = time.time()
        rc, out = self.exec(["python3", "-B", "/banco/banco_t011.py"], entrada=entrada, timeout=900)
        hilo.join()
        self.segundos_casos = time.time() - t0
        todos = [s for lista in _SECRETOS.values() for s in lista]
        try:
            if rc != 0:
                raise ValueError
            self.resultados = {k: Resultado(k, v) for k, v in json.loads(out).items()}
        except ValueError:
            self.motivo_binario = "entorno: el banco de pruebas falló (rc=%s): %s" % (rc, T10.ocultar(out[-1500:], todos))

    # --- la unidad real

    def _ejecutar_unidad(self):
        try:
            self.unidad = self._probar_unidad()
        except (RuntimeError, AssertionError, ValueError, OSError) as e:
            self.motivo_unidad = "entorno: no se pudo probar la unidad bajo systemd: %s" % e

    def _probar_unidad(self):
        """vanaheimd.service tal cual, con el binario real. midgard, internet_1, internet_2, el DNS y Nornas contestan;
        nidavellir no. Devuelve lo que se vio, sin juzgarlo."""
        exe, valor = docker_exe(), T10.nuevo_token()
        _SECRETOS["unidad"] = [valor]
        c = ContenedorUnidad(self.nombre_unidad)
        c.preparar()
        self._cortar_red(c.nombre)
        tmp = tempfile.mkdtemp(prefix="vanaheim-t011-")
        try:
            local = os.path.join(tmp, BINARIO)
            for orden in (["cp", "%s:/tmp/target/release/%s" % (self.nombre, BINARIO), local],
                          ["cp", local, "%s:/tmp/vanaheimd" % c.nombre],
                          ["cp", ruta(*UNIDAD), "%s:/tmp/original.service" % c.nombre],
                          ["cp", "%s:/banco" % self.nombre, tmp],
                          ["run", "-d", "--rm", "--init", "--privileged", "--name", self.nombre_casa,
                           "--network", "container:" + c.nombre, T1.imagen_base(), "sleep", "infinity"],
                          ["cp", os.path.join(tmp, "banco"), "%s:/banco" % self.nombre_casa]):
                rc, out = ejecutar([exe] + orden, timeout=300)
                if rc != 0:
                    raise RuntimeError("docker %s falló: %s" % (orden[0], out[-800:]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        casa = {"ips": [PI, MIDGARD, INTERNET_1, INTERNET_2], "dns": {MIDGARD: ["normal"]},
                "nornas": {"ip": MIDGARD, "puerto": PUERTO,
                           "respuestas": [r(T10.con_estado("NORMAL", generado="@GENERADO@"), exige=b64(valor))]}}
        # La configuración va por stdin: nada de esto pasa por la línea de órdenes.
        hilo = threading.Thread(target=ejecutar, args=([exe, "exec", "-i", self.nombre_casa, "python3", "-B",
                                                        "/banco/banco_t011.py", "--casa"], json.dumps(casa), 300), daemon=True)
        hilo.start()
        lista = T4.esperar(lambda: ejecutar([exe, "exec", self.nombre_casa, "cat", "/tmp/lista"], timeout=30)[0] == 0, 30)
        if not lista:
            raise RuntimeError("no se prepararon las direcciones de prueba")
        c.escribir("/etc/vanaheim/vanaheimd.conf", texto_conf())
        c.escribir("/etc/vanaheim/hlidskjalf.token", valor + "\n", "0640")
        rc, out = c.sh("chgrp vanaheim /etc/vanaheim/hlidskjalf.token && install -m 0755 /tmp/vanaheimd "
                       "/opt/vanaheim/actual/bin/vanaheimd && systemctl start vanaheimd.service")
        res = {"arranque": (rc, out[-800:]), "muestras": []}
        t0 = time.time()
        for espera in (5, 27):  # tras el primer sondeo, y tras el tercero
            time.sleep(max(0, t0 + espera - time.time()))
            rc, out = ejecutar([exe, "exec", self.nombre_casa, "python3", "-B", "/banco/banco_t011.py", "--muestra"], timeout=60)
            res["muestras"].append(Muestra(json.loads(out), [valor]) if rc == 0 else None)
        res["show"] = c.systemctl_show("vanaheimd.service", "ActiveState", "NRestarts", "DropInPaths", "FragmentPath",
                                       "MainPID", "ExecMainStatus")
        res["igual"] = c.sh("cmp /tmp/original.service %s" % res["show"].get("FragmentPath", "/x"))[0] == 0
        _, out = c.sh("cat /proc/%s/status" % res["show"].get("MainPID", "0"))
        res["identidad"] = {k: v.split() for k, v in (x.split(":", 1) for x in out.splitlines() if ":" in x)}
        res["uid"] = c.sh("id -u vanaheim")[1].strip()
        registro = [str(e.get("MESSAGE", "")) for e in c.journal("vanaheimd.service") if e.get("_COMM") == BINARIO]
        res["fuga"] = T10.contiene_secreto("\0".join(registro), [valor])
        res["registro"] = [T10.ocultar(x, [valor]) for x in registro]
        return res

    def destruir(self):
        for n in (self.nombre_casa, self.nombre_unidad, self.nombre):
            ejecutar([docker_exe(), "rm", "-f", "-v", n], timeout=120)


_ENTORNO = None


def _entorno():
    global _ENTORNO
    if _ENTORNO is None:
        _ENTORNO = _Entorno()
        _ENTORNO.preparar()
    return _ENTORNO


def tiempos():
    e = _ENTORNO
    if e is None or not hasattr(e, "segundos_compilacion"):
        return None
    return "T-011: %.0f s de compilación y %.0f s para %d casos y la unidad" % (
        e.segundos_compilacion, getattr(e, "segundos_casos", 0), len(e.resultados or {}))


class ConDocker(unittest.TestCase):
    """Con VANAHEIM_SIN_DOCKER=1 se omite. Si no hay Docker o no compila, falla con la causa."""

    maxDiff = 2000

    @classmethod
    def setUpClass(cls):
        if T1.sin_docker_pedido():
            raise unittest.SkipTest("VANAHEIM_SIN_DOCKER=1: se omiten a propósito las pruebas que necesitan Docker")

    def setUp(self):
        if _entorno().motivo:
            self.fail(_entorno().motivo)


class CasoDominio(ConDocker):
    """Pruebas de `dominio::sondeo` por medio de la sonda."""

    def setUp(self):
        super().setUp()
        if _entorno().motivo_sonda:
            self.fail(_entorno().motivo_sonda)

    def sonda(self, ordenes):
        """[(estado, último contacto en ns o None)] tras cada orden."""
        rc, out = _entorno().exec(["/tmp/target-sonda/debug/sonda-t011"], entrada="\n".join(ordenes) + "\n", timeout=60)
        self.assertEqual(rc, 0, "dominio::sondeo entró en pánico:\n%s" % out[-1500:])
        return [(e, None if u == "-" else int(u)) for e, u in (x.split(" ") for x in out.splitlines())]


class CasoBinario(ConDocker):
    """Pruebas de `vanaheimd` por medio del banco."""

    def setUp(self):
        super().setUp()
        e = _entorno()
        if e.motivo_binario is None and e.resultados is None:
            e.ejecutar_casos()
        if e.motivo_binario:
            self.fail(e.motivo_binario)

    def crudo(self, ident):
        res = _entorno().resultados[ident]
        self.assertIsNone(res.error, "entorno: el banco no pudo ejecutar el caso %s: %s" % (ident, res.error))
        return res

    def servicio(self, ident):
        """Resultado de un caso del servicio. Comprueba lo común a todos."""
        res = self.crudo(ident)
        self.assertTrue(res.vivo, "el servicio terminó por sí solo.\n" + res.ver())
        self.assertFalse(res.agotado, "no se vieron los sondeos previstos en %d s: faltan ciclos.\n%s"
                         % (CASOS[ident]["tope"], res.ver()))
        self.assertEqual(res.pendientes, 0, "entorno: quedaron acciones del guion sin hacer.\n" + res.ver())
        self.assertEqual(res.salida, "", "el servicio no escribe en stdout.\n" + res.ver())
        self.assertEqual(res.otras, [], "líneas de stderr que no son «resumen:», «sondeo:», «metricas:» ni «socket:».\n" + res.ver())
        for que, lista in [(x, res.sondeo[x]) for x in DESTINOS] + [("metricas", res.metricas), ("socket", res.socket)]:
            for a, b in zip(lista, lista[1:]):
                self.assertNotEqual(a[1], b[1], "%s: línea repetida sin cambio de estado.\n%s" % (que, res.ver()))
        self.assertFalse(res.fuga or any(m.fuga for m in res.muestras), "el token sale en el registro o en /metrics (%s)" % ident)
        i = res.identidad
        grupos = [str(g) for g in CASOS[ident].get("grupos", [])]
        self.assertEqual((i["Uid"], i["Gid"], i["Groups"]), (["990"] * 4, ["990"] * 4, grupos), "entorno: identidad del proceso")
        self.assertEqual({k: v for k, v in i.items() if k.startswith("Cap") and int(v[0], 16)}, {}, "entorno: capacidades")
        self.trafico_permitido(res)
        self.muestras_bien_formadas(res)
        return res

    def trafico_permitido(self, res):
        """Solo sale lo que dicen las reglas: pings, la pregunta al DNS y conexiones a Nornas, a las direcciones escritas."""
        vale = CASOS[res.ident]["_trafico"]
        malos = [x[:4] for x in res.trafico if not (
            (x[1] in ("ping", "dns") and x[2] in vale[x[1]]) or (x[1] == "tcp" and (x[2], x[3]) in {tuple(y) for y in vale["tcp"]}))]
        self.assertEqual(malos[:5], [], "envió algo que no está en la configuración: [hora, clase, dirección, puerto].\n"
                         + res.ver())

    def muestras_bien_formadas(self, res):
        for m in [x for x in res.muestras if x.error is None]:
            self.metricas_bien_formadas(m, res.ident)

    def metricas_bien_formadas(self, m, ident):
        self.assertEqual((m.estado, m.formato), (200, None), "GET /metrics (caso %s):\n%s" % (ident, m.texto[:1500]))
        self.assertIn(m.codificacion, ("", "identity"), "comprimida sin que haga falta (caso %s)" % ident)
        self.assertRegex(m.tipo, r"^text/plain\s*;\s*version=0\.0\.4\b", "Content-Type del formato 0.0.4 (caso %s)" % ident)
        self.assertIsNone(RE_IPV4.search(m.texto), "/metrics lleva una dirección (caso %s):\n%s" % (ident, m.texto[:1500]))
        for (nombre, etiquetas), valor in m.series.items():
            contexto = "%s%r = %r (caso %s)" % (nombre, etiquetas, valor, ident)
            self.assertIn(nombre, m.tipos, "serie sin # TYPE: " + contexto)
            if nombre.startswith("vanaheim_"):
                self.assertIn(nombre, TIPOS, "serie que no está en el contrato: " + contexto)
            if nombre in TIPOS:
                self.assertEqual(m.tipos[nombre], TIPOS[nombre], "tipo: " + contexto)
                if nombre in CON_DESTINO:
                    self.assertEqual([k for k, _ in etiquetas], ["destino"], "etiquetas: " + contexto)
                    self.assertIn(etiquetas[0][1], DESTINOS, contexto)
                elif nombre == "vanaheim_sesiones_vor":  # T-012: cuántas son lo comprueba US-015
                    self.assertIn(etiquetas, ((("origen", "consola"),), (("origen", "ssh"),)), "etiquetas: " + contexto)
                else:
                    self.assertEqual(etiquetas, (), "no lleva etiquetas: " + contexto)
                self.assertTrue(valor in (0, 1) if nombre == "vanaheim_sondeo_arriba" else 0 <= valor < float("inf"), contexto)
        for d in DESTINOS:
            if m.arriba(d) is None:
                self.assertIsNone(m.rtt(d), "%s publica latencia sin publicar estado (caso %s)" % (d, ident))
        for nombre in ("process_resident_memory_bytes", "process_cpu_seconds_total"):
            self.assertIsNotNone(m.valor(nombre), "falta %s (caso %s)" % (nombre, ident))

    def respondio(self, res, nombre, plazo=2.0):
        """Una petición del guion a /metrics, contestada a tiempo y bien formada."""
        m = res.http[nombre]
        self.assertEqual((m.error, m.estado), (None, 200), "/metrics %s: no respondió en %.1f s.\n%s" % (nombre, m.dt, res.ver()))
        self.assertLess(m.dt, plazo, "/metrics %s tardó %.1f s" % (nombre, m.dt))
        self.metricas_bien_formadas(m, res.ident)
        return m

    # --- guiones

    def ventanas(self, res, ciclos):
        """[(inicio del ciclo, muestras de cuando ese ciclo ya terminó y el siguiente no ha empezado)]."""
        self.assertGreaterEqual(len(ciclos), 1, "no se vio ningún sondeo.\n" + res.ver())
        ultimo = ciclos[-1] + CICLO_S
        return [(a, [m for m in res.muestras if m.buena and a + ASENTADO_S <= m.t and m.t + m.dt <= b - 0.3])
                for a, b in zip(ciclos, ciclos[1:] + [ultimo])]

    def seguir(self, res, destino, patron, ciclos=None, retrasos=None):
        """El destino pasa por los estados que dan las reglas para ese patrón de sondeos, en /metrics y en el registro."""
        ciclos = ciclos if ciclos is not None else res.ciclos
        esperados = modelo(patron)
        ventanas = self.ventanas(res, ciclos)
        self.assertGreaterEqual(len(ventanas), len(patron), "%s: faltan ciclos.\n%s" % (destino, res.ver(destino)))
        for k, (sondeo, estado, (t, muestras)) in enumerate(zip(patron, esperados, ventanas)):
            contexto = "%s, ciclo %d (en %.1f s) con los sondeos %s: %%s.\n%s" % (destino, k + 1, t, patron[:k + 1], res.ver(destino))
            self.assertTrue(muestras, contexto % "/metrics no respondió en todo el ciclo")
            for m in muestras:
                self.assertEqual(m.arriba(destino), {"arriba": 1, "caido": 0}.get(estado),
                                 contexto % ("en %.1f s se esperaba el estado «%s»" % (m.t, estado)))
                if sondeo == "F":
                    self.assertIsNone(m.rtt(destino), contexto % "el sondeo falló y publica latencia")
                else:
                    self.assertIsNotNone(m.rtt(destino), contexto % "el sondeo fue bueno y no publica latencia")
                    minimo = retrasos[k] if retrasos else 0
                    self.assertTrue(max(0, minimo - 0.02) <= m.rtt(destino) <= minimo + MARGEN_RTT_S,
                                    contexto % ("latencia de %.3f s; la respuesta tardó %.2f" % (m.rtt(destino), minimo)))
        self.registro(res, destino, esperados, ciclos)

    def registro(self, res, destino, esperados, ciclos):
        """Una línea por cambio, y a su hora. El «desconocido» del arranque puede salir o no."""
        visto = res.sondeo[destino]
        if visto and visto[0][1] == "desconocido":
            visto = visto[1:]
        antes, cambios = "desconocido", []
        for k, e in enumerate(esperados):
            if e != antes:
                cambios.append((k, e))
                antes = e
        self.assertEqual([e for _t, e in visto], [e for _k, e in cambios], "%s: cambios registrados.\n%s" % (destino, res.ver(destino)))
        for (t, e), (k, _e) in zip(visto, cambios):
            self.assertTrue(-0.3 <= t - ciclos[k] <= ASENTADO_S, "%s: «%s» se registró a los %.1f s de empezar el ciclo %d.\n%s"
                            % (destino, e, t - ciclos[k], k + 1, res.ver(destino)))

    def seguir_guion(self, ident):
        """Un caso entero contra su guion: los seis destinos."""
        res, d = self.servicio(ident), CASOS[ident]
        n = d["fin"]["ciclo"]
        for destino in DESTINOS:
            if destino == "nornas":
                self.seguir(res, destino, d["_nornas"] or "B" * n)
                continue
            g = d["_guion"][destino]
            acciones = [g[min(i, len(g) - 1)] for i in range(n)]
            self.seguir(res, destino, "".join("B" if es_buena(a) else "F" for a in acciones), retrasos=[retraso(a) for a in acciones])
        return res

    def sin_huecos(self, res):
        """Un destino que ya se publicó se sigue publicando en todas las lecturas, también a mitad de un ciclo."""
        for destino in DESTINOS:
            visto = False
            for m in [m for m in res.muestras if m.buena]:
                self.assertFalse(visto and m.arriba(destino) is None, "%s deja de publicarse en %.1f s, con los sondeos a su "
                                 "ritmo.\n%s" % (destino, m.t, res.ver(destino)))
                visto = visto or m.arriba(destino) is not None

    def exigir_ritmo(self, res, horas, cada, que):
        saltos = [b - a for a, b in zip(horas, horas[1:])]
        self.assertGreaterEqual(len(saltos), 2, "%s: muy pocas veces (%s).\n%s" % (que, ["%.1f" % x for x in horas], res.ver()))
        margen = cada * MARGEN_CICLO_S / CICLO_S
        medio = sum(saltos) / len(saltos)
        self.assertTrue(all(cada - 1.5 * margen <= x <= cada + 1.5 * margen for x in saltos) and abs(medio - cada) <= 0.6 * margen,
                        "%s: se esperaba cada %d s, de inicio a inicio; se vio en %s.\n%s"
                        % (que, cada, ["%.1f" % x for x in horas], res.ver()))

    def unidad(self):
        e = _entorno()
        if e.motivo_unidad:
            self.fail(e.motivo_unidad)
        return e.unidad

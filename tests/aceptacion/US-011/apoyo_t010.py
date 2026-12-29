"""Apoyo común de las pruebas de aceptación protegidas de T-010 (HIG-283): el cliente del resumen de Hlidskjalf.

Contiene:

- el ORÁCULO: estados, fallos, límites y plazos, con el origen de cada valor;
- los ejemplos del resumen v2 y su esquema (copias de yggdrasil, en `ejemplos/`), y qué se espera de cada campo que
  falta o cambia de tipo, que se deduce recorriendo el esquema;
- el entorno de Docker: compila una vez `vanaheimd` y la sonda del dominio, desconecta la red y ejecuta a la vez todos
  los casos con `banco_t010.py` dentro del contenedor.

El oráculo sale de:

- ADR-0006, punto 6: las nueve reglas del cliente del resumen (X1 de T-010, Jeremi, 2026-12-27);
- AC-101, AC-110, AC-112 y AC-113, y la obligación de prueba de AC-110 (vanaheim.yaml);
- la definición de hecho de T-010 (plan-construccion.yaml);
- el esquema hlidskjalf-resumen-v2 de yggdrasil;
- la interfaz acordada del binario y del dominio, resumida en el README de este directorio.

Nunca de una implementación: cuando se escribió no existía ninguna. Lo que decidió el evaluador está marcado en el
README y lo valida Jeremi en CP-2.1.

Variables de entorno: las de T-001 (VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER, VANAHEIM_IMAGEN_RUST).

El token de cada caso se genera al azar en cada ejecución. Ningún mensaje de estas pruebas lo enseña: todo lo que sale
del contenedor pasa por `ocultar` antes de llegar a un mensaje.
"""

import atexit
import base64
import copy
import json
import os
import re
import secrets
import shutil
import string
import sys
import tempfile
import time
import unittest
import uuid

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "US-001"))

import apoyo_t001 as T1  # noqa: E402

raiz, ruta, rel, leer = T1.raiz, T1.ruta, T1.rel, T1.leer
docker_exe, ejecutar = T1.docker_exe, T1.ejecutar

# --------------------------------------------------------------------------------------------- oráculo

#: Entregables sin los que no se puede compilar nada.
CRATE = ("crates", "vanaheimd")
MODULO_ESTADO = ("crates", "dominio", "src", "estado")
EJEMPLO_CONF = ("deploy", "vanaheimd", "vanaheimd.conf.ejemplo")
BINARIO = "vanaheimd"

#: AC-101 y la interfaz: estado -> texto de la cabecera. None solo con «sin autorización» (AC-112).
TEXTOS = {"NORMAL": "NORMAL", "DEGRADADA": "DEGRADADA", "CRITICA": "CRITICA", "SIN_DATOS": "SIN DATOS",
          None: "sin autorización"}
ESTADOS = ("NORMAL", "DEGRADADA", "CRITICA", "SIN_DATOS")
FALLOS = ("sin_configurar", "token_invalido", "sin_autorizacion", "sin_respuesta", "http", "ilegible")

#: Fallos del propio Pi, que se conocen sin preguntar a Nornas. Sustituyen a un 401 anterior (CP-2.1, 2026-12-27).
LOCALES = ("sin_configurar", "token_invalido")

VIGENCIA_S = 60  # AC-110 y ADR-0006: con 60 s justos vale; por encima, SIN DATOS
CICLO_S = 5  # ADR-0006: una petición cada 5 s
PLAZO_S = 3  # ADR-0006: 3 s de plazo, en total
MAXIMO_BYTES = 262144  # ADR-0006: 256 KB
TOKEN_MINIMO = 32  # ADR-0006
TEXTO_MAXIMO = 300  # ADR-0006

#: Caracteres que no se ven o que invierten el texto: se quitan como los de control (CP-2.1, Jeremi, 2026-12-27).
INVISIBLES = frozenset(chr(c) for a, b in (
    (0x00AD, 0x00AD), (0x034F, 0x034F), (0x061C, 0x061C), (0x115F, 0x1160), (0x180B, 0x180F), (0x200B, 0x200F),
    (0x2028, 0x202E), (0x2060, 0x206F), (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFEFF, 0xFEFF), (0xFFA0, 0xFFA0),
    (0xFFF9, 0xFFFB), (0xE0000, 0xE0FFF)) for c in range(a, b + 1))

#: Holguras para un PC cargado. Ninguna alcanza al fallo que se quiere ver: un plazo por lectura tarda 20 s o más, y un
#: ciclo contado desde el final de la petición se va a 7 u 8 s.
PLAZO_MINIMO_VISTO = 2.5
PLAZO_MAXIMO_VISTO = 5.5
RETRASO_REGISTRO = 2.5

#: Campo que identifica cada elemento de una lista (interfaz). Sin él, el elemento se quita.
IDENTIFICADORES = {"wan": "wan", "disco": "disco", "fs": "punto", "respaldo": "nombre", "servicio": "nombre",
                   "otro_host": "nombre", "incidente": "id", "alerta": "nombre", "alerta_v1": "nombre",
                   "frescura": "fuente"}

RE_LINEA = re.compile(r"^resumen: estado=(NORMAL|DEGRADADA|CRITICA|SIN_DATOS|SIN_AUTORIZACION) "
                      r"fallo=(ninguno|%s)(?:\s.*)?$" % "|".join(FALLOS))
#: Las líneas del sondeo local y de /metrics (T-011) y la del socket de estado (T-012) comparten stderr con las del resumen.
#: Aquí solo se mira su forma; lo que dicen lo comprueban las pruebas de US-012 y US-015.
RE_LINEA_T011 = re.compile(r"^(?:sondeo: destino=(?:midgard|nidavellir|dns_midgard|nornas|internet_1|internet_2) "
                           r"estado=(?:arriba|caido|desconocido|sin_configurar)|metricas: estado=(?:escuchando|sin_puerto)|"
                           r"socket: estado=(?:escuchando|sin_socket))"
                           r"(?:\s.*)?$")

# --------------------------------------------------------------------------------------------- ejemplos y esquema


def _json(nombre):
    with open(os.path.join(AQUI, "ejemplos", nombre), encoding="utf-8") as h:
        return json.load(h)


ESQUEMA = _json("hlidskjalf-resumen-v2.schema.json")
PARTES = tuple(ESQUEMA["properties"])
#: Lo que añadió T-021 (HIG-295), por la parte en la que va. El esquema lo exige, pero un Nornas anterior no lo manda: que falte no
#: deja nada incompleto. Los campos de dentro de cada uno sí son obligatorios, como todos.
DE_T021 = {"": ("pia",), "host": ("cpu_pct", "memoria_pct", "actualizacion"), "hosts": ("respaldos", "cpu_pct", "memoria_pct", "actualizacion")}
_EJEMPLOS = {n: _json(n + ".json") for n in ("critica", "degradada", "sin-datos")}


def ejemplo(nombre="critica", **cambios):
    """Copia de un ejemplo, con las partes de primer nivel que se quieran cambiar."""
    d = copy.deepcopy(_EJEMPLOS[nombre])
    d.update(cambios)
    return d


def anterior(d):
    """El mismo resumen, de un Nornas anterior a T-021."""
    d = {k: v for k, v in copy.deepcopy(d).items() if k not in DE_T021[""]}
    for parte, h in [("host", d["host"])] + [("hosts", x) for x in d["hosts"]]:
        for k in DE_T021[parte]:
            del h[k]
    return d


def con_estado(estado, motivo=None, **cambios):
    return ejemplo(estado_global={"estado": estado, "motivo": motivo}, **cambios)


def _resolver(s):
    """(subesquema, nombre de $defs o None)."""
    nombre = None
    while "$ref" in s:
        nombre = s["$ref"].rsplit("/", 1)[1]
        s = ESQUEMA["$defs"][nombre]
    return s, nombre


def _de_otro_tipo(s):
    """Un valor cuyo tipo JSON no admite el subesquema."""
    s, _ = _resolver(s)
    alternativas = [_resolver(a)[0] for a in s.get("anyOf", [s])]
    tipos = set()
    for a in alternativas:
        t = a.get("type") or ("string" if isinstance((a.get("enum") or [None])[0], str) else "integer")
        tipos.update([t] if isinstance(t, str) else t)
    if "string" in tipos:
        return 7
    if tipos & {"number", "integer"}:
        return "12"  # un número entre comillas sigue siendo un texto
    if "boolean" in tipos:
        return 1
    return "otra cosa"  # objetos y listas


class CampoRoto:
    """Un campo del ejemplo que se quita o se cambia de tipo, y el resumen que se espera."""

    def __init__(self, ruta_campo, enviado, esperado, parte, clase, incompletas):
        self.ruta, self.enviado, self.esperado, self.parte, self.clase = ruta_campo, enviado, esperado, parte, clase
        self.incompletas = incompletas

    def __repr__(self):
        return "%s (%s)" % (self.ruta, self.clase)


def _en(d, camino):
    for c in camino:
        d = d[c]
    return d


def campos_rotos():
    """Para cada campo obligatorio del esquema, en su primera aparición dentro del ejemplo «critica»: el mismo resumen
    sin el campo, y con el campo de otro tipo."""
    base = ejemplo("critica")
    vistos, res = set(), []

    def recorrer(s, valor, camino, clave):
        s, nombre = _resolver(s)
        if "anyOf" in s:
            s = next(a for a in (_resolver(x)[0] for x in s["anyOf"]) if a.get("type") != "null")
        if isinstance(valor, list):
            for i, v in enumerate(valor):
                recorrer(s["items"], v, camino + [i], clave + "[]")
            return
        if not isinstance(valor, dict):
            return
        for campo in s.get("required", []):
            sub = s["properties"][campo]
            if valor.get(campo) is not None:
                recorrer(sub, valor[campo], camino + [campo], clave + "." + campo)
            if not camino or (clave, campo) in vistos:  # las partes enteras tienen su propia prueba
                continue
            en_lista = isinstance(camino[-1], int)
            if IDENTIFICADORES.get(nombre) == campo and not en_lista:
                continue  # README, sin fijar: una alerta suelta (la de un aviso o un silencio) sin nombre
            vistos.add((clave, campo))
            identifica = en_lista and IDENTIFICADORES.get(nombre) == campo
            for clase in ("falta", "otro tipo"):
                enviado, esperado = copy.deepcopy(base), copy.deepcopy(base)
                if clase == "falta":
                    del _en(enviado, camino)[campo]
                else:
                    _en(enviado, camino)[campo] = _de_otro_tipo(sub)
                if identifica:
                    del _en(esperado, camino[:-1])[camino[-1]]
                else:
                    _en(esperado, camino)[campo] = None
                puede_faltar = clase == "falta" and campo in DE_T021.get(clave.strip(".[]"), ())
                res.append(CampoRoto((clave + "." + campo).lstrip("."), enviado, esperado, camino[0], clase, [] if puede_faltar else [camino[0]]))

    recorrer(ESQUEMA, base, [], "")
    return res


# --------------------------------------------------------------------------------------------- secretos

ALFABETO = string.ascii_letters + string.digits
_VENTANA = 8


def nuevo_token(largo=48):
    return "".join(secrets.choice(ALFABETO) for _ in range(largo))


def _ventanas(secretos):
    return {s[i:i + _VENTANA] for s in secretos for i in range(len(s) - _VENTANA + 1)}


def contiene_secreto(texto, secretos):
    """True si aparece un secreto o un trozo suyo de 8 caracteres seguidos o más."""
    return any(v in texto for v in _ventanas(secretos))


def ocultar(texto, secretos):
    for s in sorted((s for s in secretos if len(s) >= _VENTANA), key=len, reverse=True):
        texto = texto.replace(s, "«secreto»")
    if not contiene_secreto(texto, secretos):
        return texto
    marcados = [False] * len(texto)
    for v in _ventanas(secretos):
        i = texto.find(v)
        while i >= 0:
            marcados[i:i + _VENTANA] = [True] * _VENTANA
            i = texto.find(v, i + 1)
    return "".join("▒" if m else c for c, m in zip(texto, marcados))


# --------------------------------------------------------------------------------------------- casos

CASOS = {}
_SECRETOS = {}


def b64(datos):
    return base64.b64encode(datos.encode("utf-8") if isinstance(datos, str) else datos).decode("ascii")


def conf(texto="resumen = {URL}\n", modo=0o644):
    """vanaheimd.conf. {URL} es la dirección del Nornas falso del caso; {AJENO}, la de otro servidor."""
    return {"datos": b64(texto), "modo": modo, "gid": 0}


def token(valor, modo=0o640, **mas):
    """hlidskjalf.token, de root:vanaheim con 0640, como en el Pi."""
    return dict({"datos": b64(valor), "modo": modo}, **mas)


def r(cuerpo=None, estado=200, **mas):
    """Una respuesta del Nornas falso. `cuerpo`: objeto (se serializa), texto o bytes."""
    if cuerpo is None:
        cuerpo = b""
    elif not isinstance(cuerpo, (bytes, str)):
        cuerpo = json.dumps(cuerpo, ensure_ascii=False)
    d = dict({"estado": estado, "cuerpo": b64(cuerpo)}, **mas)
    if "motivo" in d:
        d["motivo"] = b64(d["motivo"])
    d["cabeceras"] = [[k, b64(v)] for k, v in d.get("cabeceras", [])]
    return d


def caso(ident, respuestas=None, valor_token=None, secretos=(), args=("--resumen",), **mas):
    """Registra un caso. Todos se ejecutan juntos la primera vez que una prueba pide un resultado."""
    if ident in CASOS:
        raise ValueError("caso repetido: " + ident)
    valor = valor_token if valor_token is not None else nuevo_token()
    d = dict({"id": ident, "args": list(args), "conf": conf(), "token": token(valor),
              "respuestas": respuestas if respuestas is not None else [r(ejemplo())]}, **mas)
    CASOS[ident] = d
    _SECRETOS[ident] = [s for s in [valor] + list(secretos) if s]
    return ident


def bucle(ident, respuestas=None, fin=None, tope=30, **mas):
    """Un caso del servicio, sin argumentos: corre hasta `fin` y se para con SIGTERM."""
    return caso(ident, respuestas, args=(), fin=fin, tope=tope, lento=True, **mas)


class Resultado:
    """Lo que se vio en un caso. `json`, `lineas` y `ver()` llegan con los secretos ya ocultos; `fuga` dice si había
    alguno."""

    def __init__(self, ident, d):
        self.ident = ident
        self.error = d.get("error")
        if self.error:
            return
        sec = _SECRETOS[ident]
        self.rc, self.vivo, self.agotado, self.segundos = d["rc"], d["vivo"], d["agotado"], d["segundos"]
        self.inicio, self.final = d["inicio"], d["final"]
        self.enviados, self.conexiones, self.pendientes = d["enviados"], d["conexiones"], d["pendientes"]
        self.peticiones = d["peticiones"]
        crudo = base64.b64decode(d["salida"])
        texto = crudo.decode("utf-8", errors="replace")
        self.utf8 = texto.encode("utf-8") == crudo
        lineas = [(t, base64.b64decode(x).decode("utf-8", errors="replace")) for t, x in d["errores"]]
        todo = texto + "\0" + "".join(x for _t, x in lineas)
        self.controles = sorted({"U+%04X" % ord(c) for c in todo.replace("\0", "", 1)
                                 if c != "\n" and (ord(c) < 32 or 127 <= ord(c) < 160 or c in INVISIBLES)})
        self.fuga = contiene_secreto(todo, sec)
        self.salida = ocultar(texto, sec)
        self.lineas = [(t, ocultar(x.rstrip("\n"), sec)) for t, x in lineas if x.strip()]
        self.json, self.error_json = None, None
        try:
            original = json.loads(texto)
            for cadena in cadenas(original):
                self.fuga = self.fuga or contiene_secreto(cadena, sec)
            # Sobre el objeto ya leído: tras «\u0041» un secreto no se ve en el texto.
            self.json = _mapear(original, lambda s: ocultar(s, sec))
        except ValueError as e:
            self.error_json = type(e).__name__

    def de(self, servidor):
        return [p for p in self.peticiones if p["servidor"] == servidor]

    def ver(self):
        err = "\n".join("%7.2f  %s" % x for x in self.lineas[-20:])
        return ("caso %s: rc=%s vivo=%s en %.1f s; conexiones %r\n--- stdout ---\n%s\n--- stderr ---\n%s"
                % (self.ident, self.rc, self.vivo, self.segundos, self.conexiones, self.salida[:1500], err[:3000]))


def cadenas(v):
    """Todas las cadenas de un valor JSON, claves incluidas."""
    if isinstance(v, str):
        yield v
    elif isinstance(v, list):
        for x in v:
            yield from cadenas(x)
    elif isinstance(v, dict):
        for k, x in v.items():
            yield k
            yield from cadenas(x)


def _mapear(v, f):
    if isinstance(v, str):
        return f(v)
    if isinstance(v, list):
        return [_mapear(x, f) for x in v]
    if isinstance(v, dict):
        return {f(k): _mapear(x, f) for k, x in v.items()}
    return v


def diferencias(esperado, visto, camino="resumen"):
    """Diferencias entre dos resúmenes, con los tipos JSON (1 no es true). Una parte que no se pudo leer puede venir
    como null o no venir, y lo mismo un atributo opcional del esquema (hallazgos.contador.atributos) y los campos de T-021."""
    if isinstance(esperado, dict) and isinstance(visto, dict):
        res = []
        omisibles = camino == "resumen" or camino.endswith(".atributos")
        for k in sorted(set(esperado) | set(visto)):
            de_t021 = k in DE_T021.get(re.sub(r"^resumen\.|\[\d+\]$", "", camino), ())
            if (omisibles or de_t021) and esperado.get(k) is None and visto.get(k) is None:
                continue
            if k not in visto:
                res.append("%s.%s: falta" % (camino, k))
            elif k not in esperado:
                res.append("%s.%s: sobra" % (camino, k))
            else:
                res += diferencias(esperado[k], visto[k], "%s.%s" % (camino, k))
        return res
    if isinstance(esperado, list) and isinstance(visto, list):
        if len(esperado) != len(visto):
            return ["%s: %d elementos, se esperaban %d" % (camino, len(visto), len(esperado))]
        return [x for i, (a, b) in enumerate(zip(esperado, visto)) for x in diferencias(a, b, "%s[%d]" % (camino, i))]
    if isinstance(esperado, bool) != isinstance(visto, bool) or esperado != visto:
        return ["%s: %.80r, se esperaba %.80r" % (camino, visto, esperado)]
    return []


# --------------------------------------------------------------------------------------------- Docker

SONDA_CARGO = """[package]
name = "sonda-t010"
version = "0.0.0"
edition = "2024"
publish = false

[[bin]]
name = "sonda-t010"
path = "main.rs"

[dependencies]
dominio = { path = "/src/crates/dominio" }

[workspace]
"""


def faltan_entregables():
    rutas = [ruta(*(CRATE + ("Cargo.toml",))), ruta(*MODULO_ESTADO)]
    return [p for p in rutas if not os.path.exists(p)]


def falta(*rutas):
    return "falta " + ", ".join(rel(p) for p in rutas) + " (T-010 aún no implementada o fichero mal nombrado)"


class _Entorno:
    """Se prepara una vez por proceso: compila, corta la red y ejecuta todos los casos registrados."""

    def __init__(self):
        self.nombre = "vanaheim-t010-" + uuid.uuid4().hex[:10]
        self.motivo = self.motivo_binario = self.motivo_sonda = None
        self.resultados = None

    def exec(self, orden, entrada=None, timeout=1800):
        return ejecutar([docker_exe(), "exec", "-i", self.nombre] + orden, entrada=entrada, timeout=timeout)

    def preparar(self):
        faltan = faltan_entregables()
        if faltan:
            self.motivo = falta(*faltan)
            return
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
        exe = docker_exe()
        t0 = time.time()
        # NET_ADMIN solo sirve para poner 192.0.2.1 en el lo del propio contenedor.
        rc, out = ejecutar([exe, "run", "-d", "--rm", "--init", "--name", self.nombre, "--cap-add", "NET_ADMIN",
                            "-e", "CARGO_TARGET_DIR=/tmp/target", "-e", "CARGO_TERM_COLOR=never", T1.imagen_base(),
                            "sleep", "infinity"], timeout=900)
        if rc != 0:
            raise RuntimeError("no arrancó el contenedor de Rust (%s): %s" % (T1.imagen_base(), out[-1500:]))
        tmp = tempfile.mkdtemp(prefix="vanaheim-t010-")
        try:
            shutil.copytree(raiz(), os.path.join(tmp, "src"),
                            ignore=shutil.ignore_patterns("target", ".git", "__pycache__"))
            os.mkdir(os.path.join(tmp, "sonda"))
            with open(os.path.join(tmp, "sonda", "Cargo.toml"), "w", encoding="utf-8", newline="") as h:
                h.write(SONDA_CARGO)
            shutil.copy(os.path.join(AQUI, "sonda_t010.rs"), os.path.join(tmp, "sonda", "main.rs"))
            os.mkdir(os.path.join(tmp, "banco"))
            shutil.copy(os.path.join(AQUI, "banco_t010.py"), os.path.join(tmp, "banco"))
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
        # En modo de desarrollo: un desbordamiento de la aritmética de tiempos es un pánico, no un número absurdo.
        rc, out = self.exec(["sh", "-c", "cd /sonda && CARGO_TARGET_DIR=/tmp/target-sonda cargo build --offline"])
        if rc != 0:
            self.motivo_sonda = ("dominio::estado no compila con la interfaz acordada (README, «Dominio»):\n%s"
                                 % out[-3000:])
        self._cortar_red()
        self.segundos_compilacion = time.time() - t0

    def _cortar_red(self):
        exe = docker_exe()
        rc, out = ejecutar([exe, "inspect", "-f", "{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}",
                            self.nombre], timeout=60)
        for red in out.split() if rc == 0 else []:
            ejecutar([exe, "network", "disconnect", red, self.nombre], timeout=60)
        rc, out = self.exec(["sh", "-c", "tail -n +2 /proc/net/route | wc -l"], timeout=60)
        if rc != 0 or out.strip() != "0":
            raise RuntimeError("el contenedor sigue teniendo red; estas pruebas corren sin ella: %s" % out[-300:])

    def ejecutar_casos(self):
        entrada = json.dumps({"binario": "/tmp/target/release/" + BINARIO, "casos": list(CASOS.values())})
        t0 = time.time()
        rc, out = self.exec(["python3", "/banco/banco_t010.py"], entrada=entrada, timeout=600)
        self.segundos_casos = time.time() - t0
        todos = [s for lista in _SECRETOS.values() for s in lista]
        try:
            if rc != 0:
                raise ValueError
            self.resultados = {k: Resultado(k, v) for k, v in json.loads(out).items()}
        except ValueError:
            self.motivo_binario = "entorno: el banco de pruebas falló (rc=%s): %s" % (rc, ocultar(out[-1500:], todos))

    def destruir(self):
        ejecutar([docker_exe(), "rm", "-f", self.nombre], timeout=120)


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
    return "T-010: %.0f s de compilación y %.0f s para %d casos" % (
        e.segundos_compilacion, getattr(e, "segundos_casos", 0), len(e.resultados or {}))


class ConDocker(unittest.TestCase):
    """Con VANAHEIM_SIN_DOCKER=1 se omite. Si faltan entregables, no hay Docker o no compila, falla con la causa."""

    maxDiff = 2000

    @classmethod
    def setUpClass(cls):
        if T1.sin_docker_pedido():
            raise unittest.SkipTest("VANAHEIM_SIN_DOCKER=1: se omiten a propósito las pruebas que necesitan Docker")

    def setUp(self):
        motivo = _entorno().motivo
        if motivo:
            self.fail(motivo)


class CasoDominio(ConDocker):
    """Pruebas de `dominio::estado` por medio de la sonda."""

    def setUp(self):
        super().setUp()
        if _entorno().motivo_sonda:
            self.fail(_entorno().motivo_sonda)

    def sonda(self, ordenes):
        """Lo que responde la sonda a las órdenes T y C, en orden."""
        rc, out = _entorno().exec(["/tmp/target-sonda/debug/sonda-t010"], entrada="\n".join(ordenes) + "\n", timeout=60)
        self.assertEqual(rc, 0, "dominio::estado entró en pánico:\n%s" % out[-1500:])
        return [tuple(x.split(" ")) for x in out.splitlines()]


class CasoBinario(ConDocker):
    """Pruebas de `vanaheimd` por medio del banco."""

    def setUp(self):
        super().setUp()
        e = _entorno()
        if e.motivo_binario is None and e.resultados is None:
            e.ejecutar_casos()
        if e.motivo_binario:
            self.fail(e.motivo_binario)

    def resultado(self, ident):
        res = _entorno().resultados[ident]
        self.assertIsNone(res.error, "entorno: el banco no pudo ejecutar el caso %s: %s" % (ident, res.error))
        self.assertEqual(res.pendientes, 0, "no hizo las peticiones previstas: quedaron cambios de ficheros sin hacer.\n" + res.ver())
        return res

    # --- --resumen

    def forma(self, ident):
        """Resultado de un --resumen que terminó por sí solo y escribió el objeto acordado."""
        res = self.resultado(ident)
        self.assertFalse(res.agotado, "--resumen no terminó.\n" + res.ver())
        self.assertIsInstance(res.json, dict, "stdout tiene que ser un objeto JSON (%s).\n%s" % (res.error_json, res.ver()))
        j = res.json
        for clave in ("cabecera", "fallo", "edad_s", "version", "aviso_version", "incompletas", "resumen"):
            self.assertIn(clave, j, res.ver())
        cab = j["cabecera"]
        self.assertIsInstance(cab, dict, res.ver())
        for clave in ("estado", "texto", "motivo"):
            self.assertIn(clave, cab, res.ver())
        self.assertIn(cab["estado"], TEXTOS, res.ver())
        self.assertEqual(cab["texto"], TEXTOS[cab["estado"]], "el texto no corresponde al estado.\n" + res.ver())
        self.assertIsInstance(cab["motivo"], (str, type(None)), res.ver())
        self.assertIn(j["fallo"], (None,) + FALLOS, res.ver())
        self.assertEqual(cab["estado"] is None, j["fallo"] == "sin_autorizacion",
                         "la cabecera se queda sin estado solo con sin_autorizacion.\n" + res.ver())
        self.assertIsInstance(j["aviso_version"], (str, type(None)), res.ver())
        self.assertIsInstance(j["incompletas"], list, res.ver())
        return res

    def bueno(self, ident, estado):
        """Un --resumen que recibió un 200 con un objeto JSON: código 0, sin fallo y con el estado que se espera."""
        res = self.forma(ident)
        self.assertEqual((res.rc, res.json["fallo"], res.json["cabecera"]["estado"]), (0, None, estado),
                         "se esperaba código 0, sin fallo y estado %s.\n%s" % (estado, res.ver()))
        self.assertIsInstance(res.json["resumen"], dict, res.ver())
        self.assertIn(res.json["edad_s"], (0, 1), "un resumen recién llegado tiene 0 s: la antigüedad se cuenta desde que "
                                                  "llegó, no desde `generado`.\n" + res.ver())
        return res

    def fallido(self, ident, *fallos):
        """Un --resumen sin resumen: código 1, SIN DATOS (o sin autorización), y ningún dato."""
        res = self.forma(ident)
        j = res.json
        self.assertIn(j["fallo"], fallos, "se esperaba el fallo %s.\n%s" % (" o ".join(fallos), res.ver()))
        self.assertEqual(res.rc, 1, "sin resumen, el código es 1.\n" + res.ver())
        estado = None if j["fallo"] == "sin_autorizacion" else "SIN_DATOS"
        self.assertEqual(j["cabecera"]["estado"], estado, res.ver())
        self.assertEqual((j["resumen"], j["edad_s"], j["version"], j["aviso_version"], j["incompletas"]),
                         (None, None, None, None, []), "sin resumen no hay ningún dato que enseñar.\n" + res.ver())
        return res

    def peticion_correcta(self, res):
        """Una sola petición, a la ruta configurada y con el token exacto en Authorization y en ningún otro sitio."""
        self.assertEqual(len(res.peticiones), 1, res.ver())
        p, sec = res.peticiones[0], _SECRETOS[res.ident]
        self.assertTrue(base64.b64decode(p["linea"]).startswith(b"GET /hlidskjalf/resumen HTTP/1."), "línea de la petición")
        auto = [base64.b64decode(v) for k, v in p["cabeceras"] if k == "authorization"]
        self.assertTrue(auto == [b"Bearer " + sec[0].encode("utf-8")],
                        "caso %s: se esperaba una sola cabecera Authorization con «Bearer <token>» exacto (no se enseña "
                        "lo recibido)" % res.ident)
        otras = " ".join(base64.b64decode(v).decode("latin-1") for k, v in p["cabeceras"] if k != "authorization")
        self.assertFalse(contiene_secreto(otras, sec), "el token va en otra cabecera")

    def sin_peticion(self, res):
        self.assertEqual(res.conexiones, {"nornas": 0, "ajeno": 0, "proxy": 0},
                         "no se podía enviar ninguna petición.\n" + res.ver())

    def mismo_resumen(self, res, esperado, incompletas=()):
        self.assertEqual(diferencias(esperado, res.json["resumen"]), [], "el resumen no es el que se esperaba "
                                                                          "(caso %s)" % res.ident)
        self.assertEqual(sorted(res.json["incompletas"]), sorted(incompletas), "partes incompletas (caso %s)" % res.ident)

    # --- bucle

    def transiciones(self, ident):
        """[(instante, estado, fallo)] de un caso del servicio. Comprueba lo común a todos: sigue vivo, no escribe en
        stdout, y en stderr solo hay líneas `resumen:`, ninguna repite a la anterior, y las de T-011 y T-012 bien formadas."""
        res = self.resultado(ident)
        self.assertTrue(res.vivo, "el servicio terminó por sí solo.\n" + res.ver())
        self.assertEqual(res.salida, "", "el servicio no escribe en stdout.\n" + res.ver())
        lista = []
        for t, linea in res.lineas:
            if RE_LINEA_T011.match(linea):
                continue
            m = RE_LINEA.match(linea)
            self.assertIsNotNone(m, "línea de stderr que no es un cambio de estado: %r\n%s" % (linea[:200], res.ver()))
            lista.append((t, m.group(1), m.group(2)))
        for a, b in zip(lista, lista[1:]):
            self.assertNotEqual(a[1:], b[1:], "línea repetida sin cambio de estado ni de fallo.\n" + res.ver())
        # Se admite decir al arrancar que todavía no hay datos.
        primera = res.peticiones[0].get("t_fin", res.final) if res.peticiones else res.final
        if lista and lista[0][1:] == ("SIN_DATOS", "ninguno") and lista[0][0] < primera:
            lista = lista[1:]
        return res, lista

    def exigir_transiciones(self, ident, esperadas):
        res, lista = self.transiciones(ident)
        self.assertEqual([x[1:] for x in lista], esperadas, "cambios de estado registrados.\n" + res.ver())
        return res, lista

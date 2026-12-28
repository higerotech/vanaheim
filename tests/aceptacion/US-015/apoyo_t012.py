"""Apoyo común de las pruebas de aceptación protegidas de T-012 (HIG-287): el socket de estado y el crate `ipc`.

Contiene:

- el ORÁCULO: tamaños, plazos, quién entra y qué dice cada mensaje, con el origen de cada valor;
- los guiones: qué contestan Nornas y los destinos, y qué hace cada cliente del socket;
- el entorno de Docker: compila una vez `vanaheimd` y la sonda de `ipc`, desconecta la red y ejecuta a la vez todos los
  casos con `banco_t012.py`, y mientras tanto la unidad real bajo systemd en otro contenedor.

El oráculo sale de:

- ADR-0002, puntos 2 y 5, «Reglas del socket de estado» (X1 de T-012, Jeremi, 2026-12-27);
- docs/02-design/contratos/ipc-v1.schema.json, que se lee del árbol que se comprueba, y contratos/metricas.md;
- ADR-0006, punto 6; AC-110, AC-112 y AC-153 (vanaheim.yaml); THR-027 (threat-model.md);
- la definición de hecho de T-012 (plan-construccion.yaml).

Nunca de una implementación: cuando se escribió no existía ninguna. Lo que decidió el evaluador está en el README.

Los ejemplos del resumen, los secretos y las métricas vienen de T-010 y T-011. Variables de entorno: las de T-001
(VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER, VANAHEIM_IMAGEN_RUST).
"""

import base64
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import zlib

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "US-012"))

import apoyo_t011 as T11  # noqa: E402

T1, T4, T10 = T11.T1, T11.T4, T11.T10
ruta, rel, leer, ejecutar, docker_exe = T11.ruta, T11.rel, T11.leer, T11.ejecutar, T11.docker_exe
b64, r, CASOS = T11.b64, T11.r, T11.CASOS

# --------------------------------------------------------------------------------------------- oráculo

ESQUEMA = ("docs", "02-design", "contratos", "ipc-v1.schema.json")
CRATE_IPC = ("crates", "ipc")
SOCKET = "/run/vanaheim/estado.sock"
MODO, GRUPO = 0o660, "vanaheim-lectura"  # ADR-0002, tabla de sockets
UID, GID, G_LECTURA = 990, 990, 985

ENTRADA_MAXIMA = 8 * 1024  # de Vör a vanaheimd
MENSAJE_MAXIMO = 512 * 1024  # de vanaheimd a Vör
CICLO_S = 5  # «uno cada 5 s»
VIGENCIA_S = T10.VIGENCIA_S  # AC-110
POR_USUARIO = 8
SUSCRIBIRSE_S = 2
MEMORIA_MAXIMA = T11.MEMORIA_MAXIMA

#: Holguras para un PC cargado, y decisiones del evaluador (README).
MARGEN_CICLO_S = 0.6
PRIMERO_S = 1.0  # del primer mensaje, desde que se envía la suscripción
CIERRE_S = 1.5  # de quien envía algo no previsto, desde que lo envía
CALLADA_S = (1.5, 3.3)  # cuándo se cierra a quien no se suscribe
ATASCADA_S = 16  # cuándo se ha cerrado ya a quien no lee
REINTENTO_S = 15  # del socket que no se pudo abrir, como el puerto 9472 (T-011)
ENSEGUIDA_S = 1.0  # la métrica, tras irse una sesión

# --------------------------------------------------------------------------------------------- esquema

_TIPOS = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
_ANOTACIONES = {"description", "title", "$schema", "$id", "$defs", "format"}


def _es_tipo(v, t):
    if t == "integer":
        return not isinstance(v, bool) and (isinstance(v, int) or (isinstance(v, float) and v.is_integer()))
    if t == "number":
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return isinstance(v, _TIPOS[t])


def _igual(a, b):
    return a == b and isinstance(a, bool) == isinstance(b, bool)


def validar(v, s, raiz_esquema, donde="mensaje"):
    """Errores de `v` contra el esquema `s`: la parte de JSON Schema 2020-12 que usa ipc-v1. Otra palabra es un error."""
    if s is True:
        return []
    e = []
    for clave, x in s.items():
        if clave in _ANOTACIONES:
            continue
        if clave == "$ref":
            otro = raiz_esquema
            for parte in x.lstrip("#/").split("/"):
                otro = otro[parte]
            e += validar(v, otro, raiz_esquema, donde)
        elif clave == "allOf":
            e += [y for z in x for y in validar(v, z, raiz_esquema, donde)]
        elif clave == "const":
            e += [] if _igual(v, x) else ["%s: tiene que ser %r" % (donde, x)]
        elif clave == "enum":
            e += [] if any(_igual(v, y) for y in x) else ["%s: %.60r no está entre los valores del contrato" % (donde, v)]
        elif clave == "type":
            tipos = [x] if isinstance(x, str) else x
            e += [] if any(_es_tipo(v, t) for t in tipos) else ["%s: %s en vez de %s" % (donde, type(v).__name__, x)]
        elif clave == "required":
            e += ["%s: falta %s" % (donde, k) for k in x if isinstance(v, dict) and k not in v]
        elif clave == "properties":
            e += [y for k, z in x.items() if isinstance(v, dict) and k in v for y in validar(v[k], z, raiz_esquema, donde + "." + k)]
        elif clave == "additionalProperties" and x is False:
            e += ["%s: sobra %s" % (donde, k) for k in v if k not in s.get("properties", {})] if isinstance(v, dict) else []
        elif clave == "items":
            e += [y for i, z in enumerate(v) for y in validar(z, x, raiz_esquema, "%s[%d]" % (donde, i))] if isinstance(v, list) else []
        elif clave in ("minItems", "maxItems", "maxLength"):
            mide = isinstance(v, str if clave == "maxLength" else list)
            mal = mide and (len(v) < x if clave == "minItems" else len(v) > x)
            e += ["%s: %d elementos o caracteres" % (donde, len(v))] if mal else []
        elif clave == "minimum":
            e += ["%s: %r es menor que %r" % (donde, v, x)] if _es_tipo(v, "number") and v < x else []
        else:
            raise ValueError("palabra del esquema que este validador no conoce: %s=%r" % (clave, x))
    return e


def errores_de_contrato(mensaje, tipo="estado"):
    esquema = json.loads(leer(ruta(*ESQUEMA)))
    return validar(mensaje, esquema["$defs"][tipo], esquema)


def sin_repetir(pares):
    d = dict(pares)
    if len(d) != len(pares):
        raise ValueError("clave repetida")
    return d


# --------------------------------------------------------------------------------------------- casos

#: Con qué identidad entra cada cliente: uid, gid y grupos suplementarios.
QUIEN = {
    "vor": (470, 470, [G_LECTURA]), "jalcala": (1000, 1000, [G_LECTURA]), "maria": (1001, 1001, [G_LECTURA]),
    # Los permisos del socket los dejan pasar, pero no están declarados en vanaheim-lectura.
    "root": (0, 0, []), "vanaheim": (UID, GID, [G_LECTURA]), "intruso": (1002, 1002, [G_LECTURA]),
    "de_grupo_principal": (1003, G_LECTURA, []), "sin_nombre": (4242, 4242, [G_LECTURA]),
    # A este ni siquiera el kernel.
    "ajeno": (1004, 1004, []),
}
RECHAZADOS = ("root", "vanaheim", "intruso", "de_grupo_principal", "sin_nombre")
PASSWD = {"root": 0, "vanaheim": UID, "vanaheim-acciones": 991, "vor": 470, "jalcala": 1000, "maria": 1001, "intruso": 1002,
          "ajeno": 1004}
#: «fantasma» no existe, y los otros dos grupos son para quien busque el nombre por su principio o su final.
GRUPOS = (("root", 0, ""), ("vanaheim", GID, ""), ("vanaheim-lectura-vieja", 980, "intruso"),
          (GRUPO, G_LECTURA, "vor,jalcala,maria,fantasma"), ("no-vanaheim-lectura", 981, "intruso"),
          ("vanaheim-actores", 984, "vor,intruso"))


def fichero(donde, datos):
    return {"ruta": donde, "datos": b64(datos)}


def etc_passwd(**cambios):
    d = dict(PASSWD, **cambios)
    lineas = ["%s:x:%d:%d::/:/usr/sbin/nologin" % (n, u, u) for n, u in d.items()]
    return fichero("etc/passwd", "\n".join(lineas + ["de_grupo_principal:x:1003:%d::/:/bin/sh" % G_LECTURA]) + "\n")


def etc_group(miembros="vor,jalcala,maria,fantasma", quitar=()):
    return fichero("etc/group", "".join("%s:x:%d:%s\n" % (n, g, miembros if n == GRUPO else m)
                                        for n, g, m in GRUPOS if n not in quitar))


SUSCRIBIR = b'{"v":1,"tipo":"suscribir"}\n'


def cuando(t, hacer, **datos):
    """Una acción, `t` segundos después de que aparezca el socket."""
    return dict({"cuando": {"abierto": t}, "hacer": hacer}, **datos)


def entra(t, nombre, quien="jalcala", *despues, enviar=(SUSCRIBIR,), pausa=0.0, **mas):
    """Un cliente que conecta y manda `enviar`, trozo a trozo; `despues` son pares (segundos después, datos)."""
    trozos = [[pausa if i else 0, b64(x)] for i, x in enumerate(enviar)] + [[s, b64(x)] for s, x in despues]
    return cuando(t, "entrar", nombre=nombre, quien=QUIEN[quien] if isinstance(quien, str) else quien, enviar=trozos, **mas)


def sale(t, nombre):
    return cuando(t, "salir", nombre=nombre)


def http(t, nombre):
    return cuando(t, "http", nombre=nombre)


def caso(ident, fin, acciones=(), guion=None, respuestas=None, **mas):
    """Un caso del servicio que dura `fin` segundos desde que se abre el socket (o lo que diga, si es un dict)."""
    d = {"grupos": [G_LECTURA], "umask": 0o027, "directorio": 0o1775, "ficheros": [etc_passwd(), etc_group()],
         "tope": (fin if isinstance(fin, (int, float)) else 25) + 14}
    if respuestas is not None:
        d["nornas"] = {"ip": T11.MIDGARD, "puerto": T11.PUERTO, "respuestas": respuestas}
    d.update(mas)
    fin = {"abierto": fin} if isinstance(fin, (int, float)) else fin
    return T11.caso(ident, guion, fin=fin, acciones=list(acciones), **d)


def caso_ipc(ident, ordenes, guion=(), uid=UID, usuario="vanaheim", lee=True, ficheros=None):
    """La sonda del crate `ipc` contra un servidor con ese uid, que hace lo que dice el guion. uid=None: no hay servidor.
    lee=False: el servidor no lee nada de lo que le envían."""
    CASOS[ident] = {"id": ident, "ipc": True, "ordenes": list(ordenes), "uid": uid, "usuario": usuario, "tope": 30,
                    "guion": [[p, b64(x) if p == "mandar" else x] for p, x in guion], "sonda": "/tmp/target-sonda/debug/sonda-t012",
                    "lee": lee, "ficheros": ficheros or [etc_passwd(), etc_group()]}
    return ident


def con_bytes_raros(f, *lineas, cambia=()):
    """El fichero de cuentas `f` con unas líneas de bytes delante, y con cambios (de, a) que no son UTF-8."""
    datos = base64.b64decode(f["datos"])
    for de, a in cambia:
        if datos.count(de) != 1:
            raise ValueError("%r no sale una vez en %s" % (de, f["ruta"]))
        datos = datos.replace(de, a)
    return fichero(f["ruta"], b"".join(x + b"\n" for x in lineas) + datos)


#: El nombre completo de la cuenta jalcala en Latin-1, y una cuenta que solo se parece a «vor» si se quitan los bytes que no valen.
PASSWD_RARO = con_bytes_raros(etc_passwd(), b"vor" + bytes([255]) + b":x:1002:1002::/:/bin/sh",
                              cambia=[(b"jalcala:x:1000:1000::", b"jalcala:x:1000:1000:Jos" + bytes([233]) + b":")])
GROUP_RARO = con_bytes_raros(etc_group(), b"m" + bytes([250]) + b"sica:x:990:jalcala",
                             cambia=[(b"vor,jalcala,maria,", b"vor,jos" + bytes([233]) + b",jalcala,maria,")])


# --- resúmenes de tamaño medido


def compacto(d):
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def resumen_grande(objetivo=T10.MAXIMO_BYTES - 1024):
    """Un resumen correcto que ocupa casi todo lo que admite T-010, con textos que caben en 300 caracteres."""
    d = T10.con_estado("NORMAL", servicios=[], generado="@GENERADO@")
    falta = objetivo - len(compacto(d))
    uno = len(compacto({"tipo": "unidad", "nombre": "x" * 250, "ok": 1})) + 1
    d["servicios"] = [{"tipo": "unidad", "nombre": ("servicio-%04d-" % i).ljust(250, "x"), "ok": 1} for i in range(falta // uno)]
    return d


def resumen_que_crece(ocupa):
    """(lo que se envía, lo que se espera). Cada WAN llega solo con su nombre: lo que falta sale como null, así que unos 40 KB
    de resumen admitido ocupan `ocupa` bytes una vez validados."""
    campos = T10.ESQUEMA["$defs"]["wan"]["required"]
    base = T10.con_estado("NORMAL", "MOTIVO-DEL-RESUMEN", wan=[], generado="@GENERADO@")
    lleno = lambda i: dict({c: None for c in campos}, wan="w%04d" % i)  # noqa: E731
    n = (ocupa - len(compacto(base).encode())) // (len(compacto(lleno(0))) + 1)
    return dict(base, wan=[{"wan": "w%04d" % i} for i in range(n)]), dict(base, wan=[lleno(i) for i in range(n)])


# --------------------------------------------------------------------------------------------- resultados


class Sesion:
    """Lo que vio un cliente del socket."""

    def __init__(self, nombre, d, secretos):
        self.nombre, self.t, self.error, self.enviado = nombre, d["t"], d["error"], d["enviado"]
        self.fin, self.cerrada, self.llegadas = d["fin"], d["cerrada"], d["llegadas"]
        crudo = zlib.decompress(base64.b64decode(d["datos"]))
        self.crudo, self.fuga = crudo, T10.contiene_secreto(crudo.decode("utf-8", "replace"), secretos)
        self.lineas = crudo.split(b"\n")[:-1]
        self.resto = len(crudo) - sum(len(x) + 1 for x in self.lineas)
        self.mensajes, self.ilegible = [], None  # [(hora, objeto)]
        for t, linea in zip(self.llegadas, self.lineas):
            try:
                m = json.loads(linea.decode("utf-8"), object_pairs_hook=sin_repetir)
                self.fuga = self.fuga or any(T10.contiene_secreto(x, secretos) for x in T10.cadenas(m))
                self.mensajes.append((t, m))
            except ValueError as e:
                self.ilegible = self.ilegible or "%s en %r" % (e, T10.ocultar(linea[:200].decode("utf-8", "replace"), secretos))

    def ver(self):
        cab = ["%.1f:%s/%s/%s%s" % (t, *((h.get("cabecera") or {}).get("estado"), h.get("fallo"), h.get("edad_s")),
                                    "" if h.get("resumen") else "/sin resumen")
               for t, m in self.mensajes for h in [m.get("hlidskjalf") if isinstance(m.get("hlidskjalf"), dict) else {}]]
        return "sesión %s: entra en %.1f, error=%s, fin=%s, sale=%s; mensajes %s" % (
            self.nombre, self.t, self.error, self.fin, self.cerrada, cab)


class Resultado(T11.Resultado):
    def __init__(self, ident, d):
        super().__init__(ident, d)
        if self.error:
            return
        sec = T11._SECRETOS[ident]
        for k in ("abierto", "previo", "mirado", "rafagas", "vigilado", "mudas"):
            setattr(self, k, d[k])
        self.sesiones = {k: Sesion(k, s, sec) for k, s in d["sesiones"].items()}
        self.a_mano, self.comprobado = {}, False
        for k, x in d["a_mano"].items():
            texto = base64.b64decode(x["salida"]).decode("utf-8", "replace")
            self.fuga = self.fuga or T10.contiene_secreto(texto, sec)
            self.a_mano[k] = json.loads(texto) if texto.startswith("{") else {"no es JSON": T10.ocultar(texto[:300], sec), "rc": x["rc"]}

    def ver(self, destino=None):
        extra = ["socket abierto en %s; registro: %s" % (self.abierto, self.socket)] + [s.ver() for s in self.sesiones.values()][:20]
        return super().ver(destino) + "\n--- socket ---\n" + "\n".join(extra)


class ResultadoIpc:
    """[(orden, ms, resultado)] de la sonda y lo que vio el servidor falso."""

    def __init__(self, ident, d):
        self.ident, self.error = ident, d.get("error")
        if self.error:
            return
        self.rc, self.servidor = d["rc"], d["servidor"]
        self.errores = base64.b64decode(d["errores"]).decode("utf-8", "replace")
        self.pasos = []
        for linea in base64.b64decode(d["salida"]).decode("utf-8", "replace").splitlines():
            orden, ms, resultado = linea.split(" ", 2)
            self.pasos.append((orden, int(ms), resultado))
        self.recibido = b"".join(base64.b64decode(x) for _t, x in self.servidor["recibido"])

    def ver(self):
        return "caso %s: rc=%s; pasos %s; el servidor vio %d conexiones, %r, y el cierre en %s\n%s" % (
            self.ident, self.rc, self.pasos, self.servidor["conexiones"], self.recibido[:200], self.servidor["cierre"], self.errores[-1500:])


def suma(datos):
    """FNV-1a de 64 bits, como en la sonda."""
    h = 0xCBF29CE484222325
    for x in datos:
        h = (h ^ x) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return "%d %016x" % (len(datos), h)


# --------------------------------------------------------------------------------------------- Docker


class _Entorno(T11._Entorno):
    """El de T-011, con el banco, la sonda y la prueba de la unidad de T-012."""

    def __init__(self):
        super().__init__()
        for k in ("nombre", "nombre_casa", "nombre_unidad"):
            setattr(self, k, getattr(self, k).replace("t011", "t012"))

    def _compilar(self):
        exe, t0 = docker_exe(), time.time()
        rc, out = ejecutar([exe, "run", "-d", "--rm", "--init", "--privileged", "--name", self.nombre,
                            "-e", "CARGO_TARGET_DIR=/tmp/target", "-e", "CARGO_TERM_COLOR=never", T1.imagen_base(),
                            "sleep", "infinity"], timeout=900)
        if rc != 0:
            raise RuntimeError("no arrancó el contenedor de Rust (%s): %s" % (T1.imagen_base(), out[-1500:]))
        tmp = tempfile.mkdtemp(prefix="vanaheim-t012-")
        try:
            shutil.copytree(T1.raiz(), os.path.join(tmp, "src"), ignore=shutil.ignore_patterns("target", ".git", "__pycache__"))
            for d in ("sonda", "banco"):
                os.mkdir(os.path.join(tmp, d))
            with open(os.path.join(tmp, "sonda", "Cargo.toml"), "w", encoding="utf-8", newline="") as h:
                h.write(T10.SONDA_CARGO.replace("t010", "t012").replace("dominio", "ipc"))
            # Las mismas versiones de las dependencias que en el workspace.
            shutil.copy(ruta("Cargo.lock"), os.path.join(tmp, "sonda"))
            shutil.copy(os.path.join(AQUI, "sonda_t012.rs"), os.path.join(tmp, "sonda", "main.rs"))
            for f in (os.path.join(AQUI, "banco_t012.py"), os.path.join(AQUI, "..", "US-012", "banco_t011.py"),
                      os.path.join(AQUI, "..", "US-011", "banco_t010.py")):
                shutil.copy(f, os.path.join(tmp, "banco"))
            for d in ("src", "sonda", "banco"):
                rc, out = ejecutar([exe, "cp", os.path.join(tmp, d), "%s:/%s" % (self.nombre, d)], timeout=300)
                if rc != 0:
                    raise RuntimeError("docker cp de %s falló: %s" % (d, out[-800:]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        rc, out = self.exec(["sh", "-c", "cd /src && cargo build --release --locked -p vanaheimd --bin " + T11.BINARIO])
        if rc != 0:
            self.motivo_binario = "no compila: 'cargo build --release --locked -p vanaheimd' falló:\n" + out[-3000:]
        if not os.path.exists(ruta(*CRATE_IPC, "Cargo.toml")):
            self.motivo_sonda = "falta %s (T-012 aún no implementada o fichero mal nombrado)" % "/".join(CRATE_IPC)
        else:
            rc, out = self.exec(["sh", "-c", "cd /sonda && CARGO_TARGET_DIR=/tmp/target-sonda cargo build"])
            if rc != 0:
                self.motivo_sonda = "el crate ipc no compila con la interfaz acordada (README, «Crate ipc»):\n" + out[-3000:]
        self._cortar_red(self.nombre)
        self.segundos_compilacion = time.time() - t0

    def ejecutar_casos(self):
        hilo = threading.Thread(target=self._ejecutar_unidad)
        hilo.start()
        casos = [{k: v for k, v in d.items() if not k.startswith("_")} for d in CASOS.values()
                 if not (d.get("ipc") and self.motivo_sonda)]
        t0 = time.time()
        rc, out = self.exec(["python3", "-B", "/banco/banco_t012.py"], timeout=900,
                            entrada=json.dumps({"binario": "/tmp/target/release/" + T11.BINARIO, "casos": casos}))
        hilo.join()
        self.segundos_casos = time.time() - t0
        try:
            if rc != 0:
                raise ValueError
            self.resultados = {k: (ResultadoIpc if CASOS[k].get("ipc") else Resultado)(k, v) for k, v in json.loads(out).items()}
        except ValueError:
            todos = [s for lista in T11._SECRETOS.values() for s in lista]
            self.motivo_binario = "entorno: el banco de pruebas falló (rc=%s): %s" % (rc, T10.ocultar(out[-1500:], todos))

    # --- la unidad real

    def _probar_unidad(self):
        """vanaheimd.service tal cual, con sysusers y tmpfiles reales, y la sonda de `ipc` como cliente. Devuelve lo que se vio."""
        if self.motivo_sonda:
            raise RuntimeError(self.motivo_sonda)
        exe, valor = docker_exe(), T10.nuevo_token()
        T11._SECRETOS["unidad"] = [valor]
        c = T11.ContenedorUnidad(self.nombre_unidad)
        c.preparar()
        self._cortar_red(c.nombre)
        tmp = tempfile.mkdtemp(prefix="vanaheim-t012-")
        try:
            for orden in (["cp", "%s:/tmp/target/release/vanaheimd" % self.nombre, tmp],
                          ["cp", "%s:/tmp/target-sonda/debug/sonda-t012" % self.nombre, tmp], ["cp", "%s:/banco" % self.nombre, tmp],
                          ["cp", os.path.join(tmp, "vanaheimd"), c.nombre + ":/tmp/vanaheimd"],
                          ["cp", os.path.join(tmp, "sonda-t012"), c.nombre + ":/tmp/sonda"],
                          ["cp", ruta(*T11.UNIDAD), c.nombre + ":/tmp/original.service"],
                          ["run", "-d", "--rm", "--init", "--privileged", "--name", self.nombre_casa,
                           "--network", "container:" + c.nombre, T1.imagen_base(), "sleep", "infinity"],
                          ["cp", os.path.join(tmp, "banco"), self.nombre_casa + ":/banco"]):
                rc, out = ejecutar([exe] + orden, timeout=300)
                if rc != 0:
                    raise RuntimeError("docker %s falló: %s" % (orden[0], out[-800:]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        casa = {"ips": [T11.PI, T11.MIDGARD, T11.INTERNET_1, T11.INTERNET_2], "dns": {T11.MIDGARD: ["normal"]},
                "nornas": {"ip": T11.MIDGARD, "puerto": T11.PUERTO, "respuestas": [r(compacto(resumen_grande()), exige=b64(valor))]}}
        threading.Thread(target=ejecutar, daemon=True, args=(
            [exe, "exec", "-i", self.nombre_casa, "python3", "-B", "/banco/banco_t011.py", "--casa"], json.dumps(casa), 300)).start()
        if not T4.esperar(lambda: ejecutar([exe, "exec", self.nombre_casa, "cat", "/tmp/lista"], timeout=30)[0] == 0, 30):
            raise RuntimeError("no se prepararon las direcciones de prueba")
        c.escribir("/etc/vanaheim/vanaheimd.conf", T11.texto_conf())
        c.escribir("/etc/vanaheim/hlidskjalf.token", valor + "\n", "0640")
        rc, out = c.sh("chmod 0755 /tmp/sonda; chgrp vanaheim /etc/vanaheim/hlidskjalf.token && install -m 0755 /tmp/vanaheimd "
                       "/opt/vanaheim/actual/bin/vanaheimd && systemctl start vanaheimd.service")
        res = {"arranque": (rc, out[-800:])}
        rc, out = c.sh(GUION_UNIDAD, timeout=90)
        rc_m, muestra = ejecutar([exe, "exec", self.nombre_casa, "python3", "-B", "/banco/banco_t011.py", "--muestra"], timeout=60)
        res["muestra"] = T11.Muestra(json.loads(muestra), [valor]) if rc_m == 0 else None
        res["fuga"] = T10.contiene_secreto(out, [valor])
        res["partes"] = {k: v.strip("\n") for k, v in re.findall(r"^== (\S+)\n(.*?)(?=^== |\Z)", out, re.M | re.S)}
        res["salida"] = T10.ocultar("\n".join(x[:300] for x in out.splitlines()), [valor])
        res["show"] = c.systemctl_show("vanaheimd.service", "ActiveState", "NRestarts", "DropInPaths", "FragmentPath")
        registro = [str(e.get("MESSAGE", "")) for e in c.journal("vanaheimd.service") if e.get("_COMM") == T11.BINARIO]
        res["fuga"] = res["fuga"] or T10.contiene_secreto("\0".join(registro), [valor])
        res["registro"] = [T10.ocultar(x, [valor]) for x in registro]
        return res


#: Dentro del contenedor con systemd. Cada «== nombre» abre una parte de la salida.
GUION_UNIDAD = """
S=/run/vanaheim/estado.sock
pide() { printf 'E {"v":1,"tipo":"suscribir"}\\n%s\\n' "$1"; }
espera() { i=0; while [ $i -lt 60 ] && ! [ -S $S ]; do sleep 0.25; i=$((i+1)); done; sleep 0.5; }
pid() { systemctl show -p MainPID --value vanaheimd.service; }
espera; sleep 1
echo "== igual"; cmp /tmp/original.service "$(systemctl show -p FragmentPath --value vanaheimd.service)" && echo si
echo "== socket"; stat -c '%a %U %G %F' $S; ls /run/vanaheim
echo "== carpeta"; stat -c '%a %U %G' /run/vanaheim
echo "== vor"; pide 'V 3000' | runuser -u vor -- /tmp/sonda $S vanaheim
echo "== jalcala"; pide 'V 3000' | runuser -u jalcala -- /tmp/sonda $S vanaheim
echo "== otro-servidor"; pide 'V 3000' | runuser -u vor -- /tmp/sonda $S vanaheim-acciones
echo "== root"; pide 'R 1500' | /tmp/sonda $S vanaheim
echo "== vanaheim"; pide 'R 1500' | setpriv --reuid=vanaheim --regid=vanaheim --groups=vanaheim-lectura /tmp/sonda $S vanaheim
echo "== urd"; pide 'R 1500' | runuser -u urd -- /tmp/sonda $S vanaheim
for i in 1 2 3 4 5 6 7 8; do for u in vor jalcala; do
  pide "$(printf 'R 3000\\nR 7000')" | runuser -u $u -- /tmp/sonda $S vanaheim > /tmp/sesion-$u-$i 2>&1 &
done; done
sleep 2; pide 'R 1500' | runuser -u jalcala -- /tmp/sonda $S vanaheim > /tmp/novena 2>&1
wait
echo "== novena"; cat /tmp/novena
echo "== dieciseis"; cat /tmp/sesion-*
P=$(pid)
echo "== memoria"; grep VmHWM /proc/$P/status; grep oom_kill /sys/fs/cgroup/system.slice/vanaheimd.service/memory.events
kill -9 $P
i=0; while [ $i -lt 60 ]; do N=$(pid); [ "$N" != 0 ] && [ "$N" != "$P" ] && break; sleep 0.25; i=$((i+1)); done
sleep 2
echo "== reinicio"; pide 'R 3000' | runuser -u vor -- /tmp/sonda $S vanaheim
"""

T11._Entorno = _Entorno  # las clases de prueba de T-011 usan este entorno


def tiempos():
    e = T11._ENTORNO
    if e is None or not hasattr(e, "segundos_compilacion"):
        return None
    return "T-012: %.0f s de compilación y %.0f s para %d casos y la unidad" % (
        e.segundos_compilacion, getattr(e, "segundos_casos", 0), len(e.resultados or {}))


# --------------------------------------------------------------------------------------------- clases de prueba


class CasoIpc(T11.CasoBinario):
    """Pruebas del crate `ipc` por medio de la sonda."""

    def setUp(self):
        T11.ConDocker.setUp(self)
        if T11._entorno().motivo_sonda:
            self.fail(T11._entorno().motivo_sonda)
        super().setUp()

    def sonda(self, ident):
        res = self.crudo(ident)
        self.assertEqual(res.rc, 0, "la sonda terminó mal, quizá con un pánico del crate.\n" + res.ver())
        return res


class CasoSocket(T11.CasoBinario):
    """Pruebas del socket de estado."""

    def servicio(self, ident, abre=True):
        """Resultado de un caso. Comprueba lo común: el socket, el servicio (T-011) y que todo mensaje cumple el contrato."""
        res = self.crudo(ident)
        if abre:
            self.assertIsNotNone(res.abierto, "no se abrió %s.\n%s" % (SOCKET, res.ver()))
        res = super().servicio(ident)
        if abre:
            self.assertEqual([e for _t, e in res.socket][-1:], ["escuchando"], "falta la línea «socket: estado=escuchando».\n" + res.ver())
            hay = res.mirado["final"]["hay"]
            self.assertIsNotNone(hay, "el socket desaparece con el servicio en marcha.\n" + res.ver())
            self.assertEqual((hay["socket"], hay["modo"], hay["uid"], hay["gid"]), (True, MODO, UID, G_LECTURA),
                             "dueño y permisos del socket (modo %o).\n%s" % (hay["modo"], res.ver()))
            self.assertEqual(res.mirado["final"]["lista"], ["estado.sock"], "deja otras cosas en /run/vanaheim.\n" + res.ver())
        self.assertLess(res.hwm, MEMORIA_MAXIMA, "memoria máxima por encima de MemoryMax.\n" + res.ver())
        if not res.comprobado:
            for s in res.sesiones.values():
                self.mensajes_del_contrato(res, s)
            res.comprobado = True
        return res

    def mensajes_del_contrato(self, res, s):
        self.assertFalse(s.fuga, "el token sale por el socket (caso %s, sesión %s)" % (res.ident, s.nombre))
        self.assertIsNone(s.ilegible, "una línea que no es un objeto JSON.\n" + res.ver())
        for linea, (_t, m) in zip(s.lineas, s.mensajes):
            self.assertLessEqual(len(linea), MENSAJE_MAXIMO, "mensaje de %d bytes.\n%s" % (len(linea), res.ver()))
            self.assertEqual(errores_de_contrato(m), [], "no cumple ipc-v1 (caso %s, sesión %s)" % (res.ident, s.nombre))
            self.assertEqual(sorted(x["destino"] for x in m["sondeo"]), sorted(T11.DESTINOS), "los seis destinos, una vez cada uno")
            self.assertFalse("resumen_omitido" in m and m["hlidskjalf"]["resumen"], "dice que omite el resumen y lo lleva")

    def atendida(self, res, nombre):
        """Una sesión buena: primer mensaje enseguida, después uno cada 5 s, y sigue abierta hasta que se va o acaba el caso."""
        s = res.sesiones[nombre]
        self.assertIsNone(s.error, "%s no pudo conectar.\n%s" % (nombre, res.ver()))
        self.assertTrue(s.llegadas, "%s no recibe nada.\n%s" % (nombre, res.ver()))
        self.assertLess(s.llegadas[0] - s.enviado, PRIMERO_S, "%s: el primer mensaje, al suscribirse.\n%s" % (nombre, res.ver()))
        self.assertTrue(s.fin is None or s.fin[0] >= res.final - 0.1, "se cierra la sesión %s, que no hizo nada malo.\n%s" % (nombre, res.ver()))
        saltos = [b - a for a, b in zip(s.llegadas, s.llegadas[1:])]
        self.assertTrue(all(abs(x - CICLO_S) <= MARGEN_CICLO_S for x in saltos),
                        "%s: uno cada %d s; se vio %s.\n%s" % (nombre, CICLO_S, ["%.1f" % x for x in saltos], res.ver()))
        if len(saltos) >= 3:
            self.assertLess(abs(sum(saltos) / len(saltos) - CICLO_S), MARGEN_CICLO_S / 3, "%s: el ritmo se desvía.\n%s" % (nombre, res.ver()))
        hasta = s.cerrada if s.cerrada is not None and s.cerrada < res.final else res.final
        self.assertGreater(s.llegadas[-1], hasta - CICLO_S - MARGEN_CICLO_S, "%s deja de recibir.\n%s" % (nombre, res.ver()))
        return s

    def echada(self, res, nombre, entre=(0, CIERRE_S), mensajes=0, desde=None):
        """Una sesión que cierra el servidor, sin decirle nada de más."""
        s = res.sesiones[nombre]
        self.assertIsNone(s.error, "%s no pudo ni conectar: %s.\n%s" % (nombre, s.error, res.ver()))
        self.assertTrue(s.fin is not None and s.fin[0] < res.final - 0.1, "%s sigue abierta.\n%s" % (nombre, res.ver()))
        desde = desde if desde is not None else s.enviado if s.enviado is not None and s.enviado < s.fin[0] else s.t
        self.assertTrue(entre[0] <= s.fin[0] - desde <= entre[1], "%s se cierra a los %.1f s; se esperaba entre %.1f y %.1f.\n%s"
                        % (nombre, s.fin[0] - desde, *entre, res.ver()))
        self.assertEqual((len(s.mensajes), s.resto), (mensajes, 0), "%s recibe algo que no le toca.\n%s" % (nombre, res.ver()))
        return s

    # --- métrica

    def sesiones_vor(self, m):
        return tuple(m.series.get(("vanaheim_sesiones_vor", (("origen", o),))) for o in ("consola", "ssh"))

    def cuenta(self, res, nombre, consola, ssh):
        """Lo que dice vanaheim_sesiones_vor en una petición del guion."""
        m = self.respondio(res, nombre)
        self.assertEqual(self.sesiones_vor(m), (consola, ssh), "vanaheim_sesiones_vor {consola, ssh} «%s», en %.1f s.\n%s"
                         % (nombre, m.t, res.ver()))

    # --- contenido

    def sondeo_segun(self, res, s, patrones, retrasos=None, esperados=None):
        """El `sondeo` de cada mensaje de la sesión, contra los sondeos que ya habían acabado. Salta los mensajes que caen en
        mitad de un sondeo. Devuelve cuántos ha mirado."""
        mirados = 0
        for t, m in s.mensajes:
            k = sum(c + T11.ASENTADO_S <= t for c in res.ciclos)
            if any(c - 0.3 <= t <= c + T11.ASENTADO_S for c in res.ciclos):
                continue
            mirados += 1
            por_destino = {x["destino"]: x for x in m["sondeo"]}
            for destino, patron in patrones.items():
                x = por_destino[destino]
                contexto = "%s en %.1f s, tras los sondeos «%s»: %%s; %s.\n%s" % (destino, t, patron[:k], x, res.ver(destino))
                if patron == "-":
                    self.assertEqual((x["estado"], x["latencia_ms"], x["ultimo_contacto_s"]), ("sin_configurar", None, None), contexto % "sin dirección")
                    continue
                buenos = [c for c, y in zip(res.ciclos, patron[:k]) if y == "B"]
                self.assertEqual(x["estado"], (["desconocido"] + T11.modelo(patron[:k]))[-1], contexto % "estado")
                tarda = (retrasos or {}).get(destino, 0)
                if patron[:k].endswith("B"):
                    self.assertTrue(x["latencia_ms"] is not None and tarda * 1000 - 20 <= x["latencia_ms"] <= (tarda + T11.MARGEN_RTT_S) * 1000,
                                    contexto % ("latencia en ms, y tardó %d" % (tarda * 1000)))
                else:
                    self.assertIsNone(x["latencia_ms"], contexto % "latencia sin respuesta")
                if buenos:
                    self.assertIsNotNone(x["ultimo_contacto_s"], contexto % "falta el último contacto")
                    self.assertLess(abs(x["ultimo_contacto_s"] + 0.5 - (t - buenos[-1] - tarda)), 1.3, contexto % "último contacto")
                else:
                    self.assertIsNone(x["ultimo_contacto_s"], contexto % "nunca ha respondido")
        return mirados

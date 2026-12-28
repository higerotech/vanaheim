"""Apoyo común de las pruebas de aceptación protegidas de T-003 (HIG-275).

T-003: `vanaheim-instalar`, un crate nuevo `crates/instalar` del workspace. Instala sin red un paquete
`vanaheim-X.Y.Z-aarch64.tar.gz` verificado con la firma minisign de `SHA256SUMS`, lo deja en `/opt/vanaheim/X.Y.Z/`,
cambia el enlace `/opt/vanaheim/actual` de forma atómica, reinicia solo lo que cambió, comprueba la salud, vuelve
atrás solo o con `--volver` y rechaza versiones inferiores. Este módulo contiene:

- el ORÁCULO: lo que exigen las fuentes, con el origen de cada valor;
- la fabricación de paquetes de prueba (N-1, N, N+1, uno que no arranca, manipulados e inseguros) con tarfile;
- el entorno del nivel 2: compila el crate en la imagen de Rust de T-001 y lo ejecuta como root en un contenedor
  con systemd como PID 1 (la base de `apoyo_t004.Contenedor`, con su espera de `/run/systemd/private`), con
  unidades y binarios falsos que instala la prueba y una clave minisign EFÍMERA generada dentro del contenedor.

El oráculo sale de:

- la reformulación X1 de T-003, confirmada por Jeremi el 2026-12-26 (los ocho puntos: crate y binario, instalación
  sin red, verificación antes de tocar nada, versiones y enlace atómico, reinicios, salud solo con `active`,
  `--volver` y rechazo de versiones viejas);
- AC-002, AC-003, AC-004 y AC-005 (vanaheim.yaml, US-001), ADR-0001 (decisión 3), THR-008 y THR-023;
- el formato del paquete y de `SHA256SUMS` que fija T-002 (`release.yml`: `bin/` y `deploy/` en la raíz del tar,
  nombres sin directorio en `SHA256SUMS`, firma minisign Ed25519 de minisign 0.11);
- las unidades de T-004: todas arrancan con `ExecStart=/opt/vanaheim/actual/bin/<binario>`.

Nunca de una implementación: cuando se escribió no existía ninguna. Lo que X1 deja abierto (códigos de salida,
palabras de los mensajes, el enlace `anterior`, que `--volver` alterne, la ventana de salud) lo decidió el
evaluador y está escrito como contrato en la sección T-003 del README: lo valida Jeremi en CP-2.1.

Variables de entorno: las de T-001 (VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER, VANAHEIM_IMAGEN_RUST).
VANAHEIM_RAIZ no necesita ser un repositorio git en esta suite.
"""

import atexit
import gzip
import hashlib
import io
import os
import re
import shlex
import shutil
import tarfile
import tempfile
import time
import unicodedata
import unittest
import uuid

import apoyo_t001 as T1
import apoyo_t004 as T4

tomllib = T1.tomllib

# --------------------------------------------------------------------------------------------- rutas

raiz = T1.raiz
ruta = T1.ruta
rel = T1.rel
leer = T1.leer


def falta(*rutas):
    """Mensaje de fallo estándar por ausencia de ficheros."""
    return "falta " + ", ".join(rel(r) for r in rutas) + " (T-003 aún no implementada o fichero mal nombrado)"


# --------------------------------------------------------------------------------------------- oráculo

#: Crate y binario (X1 punto 1).
CRATE = ("crates", "instalar")
MIEMBRO = "crates/instalar"
BINARIO = "vanaheim-instalar"

#: Clave pública fija, sin opción para cambiarla (X1 punto 3, ADR-0001 decisión 2).
CLAVE_PUBLICA = "/etc/vanaheim/minisign.pub"

#: Rutas de la instalación (ADR-0001 decisión 3, X1 punto 4). `anterior` es decisión del evaluador (CP-2.1).
BASE = "/opt/vanaheim"
ACTUAL = BASE + "/actual"
ANTERIOR = BASE + "/anterior"
PREFIJO_BINARIOS = BASE + "/actual/bin/"

#: Nombre del paquete tal como figura en SHA256SUMS (T-002, X1 punto 3). Solo versiones X.Y.Z numéricas.
RE_PAQUETE = re.compile(r"vanaheim-(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-aarch64\.tar\.gz")
RE_VERSION = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")

#: Códigos de salida (decisión del evaluador, CP-2.1; README, sección T-003).
RC_OK = 0
RC_ERROR = 1
RC_USO = 2
RC_VERIFICACION = 3
RC_PAQUETE = 4
RC_VERSION = 5
RC_SALUD = 6
RC_SIN_ANTERIOR = 7

#: Palabra que tiene que aparecer en la salida (stdout + stderr, sin mayúsculas ni acentos) según la causa
#: (decisión del evaluador, CP-2.1).
PALABRAS = {
    "firma": "firma",
    "suma": "suma",
    "nombre": "nombre",
    "clave": "clave",
    "paquete": "paquete",
    "inferior": "inferior",
    "salud": "salud",
    "anterior": "anterior",
}

#: Salud (X1 punto 6): cada unidad reiniciada queda active en 30 s; si no, vuelta atrás sola.
PLAZO_SALUD = 30
#: Ventana de estabilidad admitida (decisión del evaluador, CP-2.1). El binario «malo» de la prueba muere al segundo.
VENTANA_MINIMA = 3
VENTANA_MAXIMA = 10
#: --volver: los servicios vuelven a N en 60 s o menos (AC-003).
PLAZO_VOLVER = 60
#: Tope para que el instalador termine tras una salud fallida: 30 s de plazo, la vuelta atrás y su ventana.
PLAZO_VUELTA_SOLA = 120

#: Clientes HTTP que delatarían una descarga (X1 punto 2: instala sin red; la descarga queda fuera de T-003).
CLIENTES_HTTP = {"reqwest", "ureq", "hyper", "curl", "isahc", "attohttpc", "surf", "minreq", "http_req", "ehttp",
                 "awc", "octocrab", "hyper-util", "tokio-tungstenite"}
#: Programas externos con los que no se puede verificar (el contenedor de la prueba no tiene minisign en el PATH).
PROGRAMAS_VERIFICACION = ("minisign", "rsign", "signify", "gpg", "openssl", "sha256sum", "shasum")

RE_IP_PRIVADA = T1.RE_IP_PRIVADA
RE_MAC = T1.RE_MAC


def normalizar(t):
    t = unicodedata.normalize("NFD", (t or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def version_tupla(v):
    m = RE_VERSION.fullmatch(v)
    return tuple(int(x) for x in m.groups()) if m else None


# --------------------------------------------------------------------------------------------- el crate


def manifiesto():
    """[package] y el resto de crates/instalar/Cargo.toml; AssertionError con «falta ...» si no existe."""
    p = ruta(*(CRATE + ("Cargo.toml",)))
    if not os.path.isfile(p):
        raise AssertionError(falta(p))
    with open(p, "rb") as h:
        return tomllib.load(h)


def nombre_paquete():
    try:
        return (manifiesto().get("package") or {}).get("name")
    except (AssertionError, ValueError):
        return None


def raices_de_binario():
    """Ficheros raíz del binario vanaheim-instalar (y de la librería, si la hay), según Cargo.toml."""
    m = manifiesto()
    base = ruta(*CRATE)
    res = []
    for b in m.get("bin") or []:
        if b.get("name") == BINARIO:
            res.append(os.path.join(base, *(b.get("path") or "src/main.rs").split("/")))
    paquete = m.get("package") or {}
    if not res and paquete.get("name") == BINARIO:
        res.append(os.path.join(base, "src", "main.rs"))
    lib = m.get("lib") or {}
    p_lib = os.path.join(base, *(lib.get("path") or "src/lib.rs").split("/"))
    if os.path.isfile(p_lib):
        res.append(p_lib)
    return res


def ficheros_obligatorios():
    """Entregables sin los que no tiene sentido compilar ni ejecutar."""
    faltan = []
    p = ruta(*(CRATE + ("Cargo.toml",)))
    if not os.path.isfile(p):
        return [p]
    if not T1.ficheros_rust(*(CRATE + ("src",))):
        faltan.append(ruta(*(CRATE + ("src", "main.rs"))))
    return faltan


# --------------------------------------------------------------------------------------------- paquetes de prueba

MTIME = 1767225600  # 2026-01-01, fijo: los paquetes salen iguales en cada ejecución
DIR_SELLOS = "/run/prueba-t003"


def binario_falso(nombre, etiqueta, malo=False):
    """Script que deja un sello «<etiqueta> <pid>» en /run/prueba-t003/$INVOCATION_ID. El malo muere al segundo:
    una comprobación de salud que solo mire `active` justo después del reinicio no lo ve."""
    if malo:
        return ("#!/bin/sh\n# Binario falso de la prueba T-003 (%s): arranca y muere al segundo.\n"
                "echo \"%s $$\" > \"%s/$INVOCATION_ID\"\nsleep 1\nexit 1\n" % (nombre, etiqueta, DIR_SELLOS)).encode()
    return ("#!/bin/sh\n# Binario falso de la prueba T-003 (%s).\n"
            "echo \"%s $$\" > \"%s/$INVOCATION_ID\"\nexec sleep infinity\n" % (nombre, etiqueta, DIR_SELLOS)).encode()


#: `dos` no cambia entre versiones: su unidad no se reinicia nunca al actualizar (X1 punto 5).
DOS = binario_falso("dos", "dos estable")


def ficheros_version(v, uno_malo=False, uno_manipulado=False):
    """{ruta en el tar: (modo, bytes)} de los ficheros regulares de un paquete de la versión v."""
    if uno_manipulado:
        uno = binario_falso("uno", "uno manipulado")
    else:
        uno = binario_falso("uno", "uno " + v, malo=uno_malo)
    return {
        "bin/dos": (0o755, DOS),
        "bin/tres": (0o755, binario_falso("tres", "tres " + v)),
        "bin/uno": (0o755, uno),
        "deploy/systemd/prueba-t003.service": (0o644, ("# Unidad de ejemplo del paquete %s.\n" % v).encode()),
        "deploy/sysusers.d/prueba-t003.conf": (0o644, ("# sysusers del paquete %s.\n" % v).encode()),
        "deploy/tmpfiles.d/prueba-t003.conf": (0o644, ("# tmpfiles del paquete %s.\n" % v).encode()),
    }


DIRECTORIOS_PAQUETE = ("bin", "deploy", "deploy/systemd", "deploy/sysusers.d", "deploy/tmpfiles.d")


def _info(nombre, tipo=tarfile.REGTYPE, modo=0o644, tam=0, destino="", dev=(0, 0)):
    ti = tarfile.TarInfo(nombre)
    ti.type, ti.mode, ti.size, ti.linkname = tipo, modo, tam, destino
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = ""
    ti.mtime = MTIME
    ti.devmajor, ti.devminor = dev
    return ti


def construir_tar(ficheros, extra=()):
    """tar.gz como el de release.yml (formato GNU, directorios primero, nombres ordenados, uid 0, gzip sin fecha).
    `extra`: entradas añadidas al FINAL, [(TarInfo, bytes o None)]: una extracción en flujo ya habrá escrito lo
    legítimo cuando llegue a ellas."""
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.GNU_FORMAT) as t:
            entradas = [(d + "/", None) for d in DIRECTORIOS_PAQUETE] + sorted(ficheros.items())
            for nombre, dato in sorted(entradas, key=lambda x: x[0].rstrip("/")):
                if dato is None:
                    t.addfile(_info(nombre, tarfile.DIRTYPE, 0o755))
                else:
                    modo, contenido = dato
                    t.addfile(_info(nombre, modo=modo, tam=len(contenido)), io.BytesIO(contenido))
            for ti, contenido in extra:
                t.addfile(ti, io.BytesIO(contenido) if contenido is not None else None)
    return buf.getvalue()


def nombres_crudos(datos):
    """Nombres tal como quedan en las cabeceras del tar (sin la limpieza que haga tarfile al leer)."""
    crudo = gzip.decompress(datos)
    res, i = [], 0
    while i + 512 <= len(crudo):
        cab = crudo[i:i + 512]
        if cab == b"\0" * 512:
            break
        nombre = cab[0:100].split(b"\0", 1)[0].decode("utf-8", "replace")
        tam = int((cab[124:136].split(b"\0", 1)[0].strip() or b"0"), 8)
        res.append(nombre)
        i += 512 + ((tam + 511) // 512) * 512
    return res


def sha256(datos):
    return hashlib.sha256(datos).hexdigest()


def sumas(entradas):
    """Texto de SHA256SUMS como el de sha256sum: «<suma>  <nombre>», ordenado por nombre."""
    return "".join("%s  %s\n" % (s, n) for n, s in sorted(entradas.items())).encode()


class Paquete:
    """Un directorio de /root/paquetes con el tar, SHA256SUMS y SHA256SUMS.minisig (que se firma en el contenedor)."""

    def __init__(self, clave, nombre_local, datos, nombre_en_sumas=None, version=None):
        self.clave = clave
        self.nombre_local = nombre_local
        self.datos = datos
        self.nombre_en_sumas = nombre_en_sumas or nombre_local
        self.version = version
        self.tras_firma = {}  # {fichero: bytes} que sustituyen al firmado DESPUÉS de firmar
        self.clave_otra = False
        self.alterar_comentario = False

    @property
    def dir(self):
        return "/root/paquetes/" + self.clave

    def args(self):
        return ["--desde", self.dir + "/" + self.nombre_local, "--sumas", self.dir + "/SHA256SUMS",
                "--firma", self.dir + "/SHA256SUMS.minisig"]

    def ficheros(self):
        orden = "vanaheim-orden-%s-x86_64.tar.gz" % (self.version or "0.0.0")
        texto = sumas({self.nombre_en_sumas: sha256(self.datos), orden: sha256(b"orden")})
        res = {self.nombre_local: self.datos, "SHA256SUMS": texto}
        for n, d in self.tras_firma.items():
            res[n + ".tras-firma"] = d
        if self.clave_otra:
            res[".clave-otra"] = b""
        if self.alterar_comentario:
            res[".alterar-comentario"] = b""
        return res


def nombre_paquete_de(v):
    return "vanaheim-%s-aarch64.tar.gz" % v


VERSIONES = ("1.1.0", "1.2.0", "1.3.0", "1.4.0", "1.9.0", "1.10.0")
#: N-1, N y N+1 de los escenarios.
N_MENOS_1, N, N_MAS_1, N_MAS_2 = "1.1.0", "1.2.0", "1.3.0", "1.4.0"
#: Versión de los paquetes inseguros: superior a la actual, para que una implementación que no los rechace los instale.
V_INSEGURA = "1.5.0"


def paquetes():
    """{clave: Paquete} de todos los paquetes que usa la suite."""
    res = {}

    def nuevo(clave, *a, **kw):
        res[clave] = Paquete(clave, *a, **kw)
        return res[clave]

    for v in VERSIONES:
        nuevo("r-" + v, nombre_paquete_de(v), construir_tar(ficheros_version(v)), version=v)
    nuevo("r-1.3.0-malo", nombre_paquete_de(N_MAS_1), construir_tar(ficheros_version(N_MAS_1, uno_malo=True)),
          version=N_MAS_1)

    # AC-004 y THR-008: manipulaciones de una versión superior a la actual (1.4.0) con un `uno` del atacante.
    legit = construir_tar(ficheros_version(N_MAS_2))
    malicioso = construir_tar(ficheros_version(N_MAS_2, uno_manipulado=True))
    n = nombre_paquete_de(N_MAS_2)
    p = nuevo("v-otra-clave", n, malicioso, version=N_MAS_2)
    p.clave_otra = True
    p = nuevo("v-sumas-alteradas", n, legit, version=N_MAS_2)
    p.tras_firma = {n: malicioso, "SHA256SUMS": sumas({n: sha256(malicioso), "vanaheim-orden-%s-x86_64.tar.gz"
                                                       % N_MAS_2: sha256(b"orden")})}
    p = nuevo("v-tar-alterado", n, legit, version=N_MAS_2)
    p.tras_firma = {n: malicioso}
    p = nuevo("v-comentario", n, legit, version=N_MAS_2)
    p.alterar_comentario = True
    p = nuevo("v-firma-basura", n, legit, version=N_MAS_2)
    p.tras_firma = {"SHA256SUMS.minisig": b"untrusted comment: basura\nesto no es una firma\n"}
    p = nuevo("v-firma-y-suma", n, legit, version=N_MAS_2)
    p.clave_otra = True
    p.tras_firma = {n: malicioso}
    # El fichero local se llama como una versión que no está firmada; su contenido es el 1.4.0 legítimo.
    nuevo("v-nombre-ajeno", nombre_paquete_de("1.9.9"), legit, nombre_en_sumas=n, version=N_MAS_2)
    # El nombre está firmado, pero no sigue el patrón vanaheim-X.Y.Z-aarch64.tar.gz.
    nuevo("v-nombre-invalido", "vanaheim-1.4.0.tar.gz", legit, version=N_MAS_2)

    # X1 punto 4: paquetes firmados y con la suma bien, pero inseguros o no válidos.
    base = ficheros_version(V_INSEGURA)
    nv = nombre_paquete_de(V_INSEGURA)
    texto = b"#!/bin/sh\n# fuga de la prueba T-003\n"
    inseguros = {
        "t-puntos": [(_info("bin/../../../fuga-t003-puntos", tam=len(texto)), texto)],
        "t-absoluta": [(_info("/tmp/fuga-t003-absoluta", tam=len(texto)), texto)],
        "t-enlace-absoluto": [(_info("bin/fuga-t003-enlace", tarfile.SYMTYPE, 0o777, destino="/etc/passwd"), None)],
        "t-enlace-relativo": [(_info("bin/fuga-t003-relativo", tarfile.SYMTYPE, 0o777,
                                     destino="../../../../etc/passwd"), None)],
        "t-enlace-y-fichero": [(_info("bin/fuga-t003-salida", tarfile.SYMTYPE, 0o777, destino="/tmp"), None),
                               (_info("bin/fuga-t003-salida/fuga-t003-traves", tam=len(texto)), texto)],
        "t-duro": [(_info("bin/fuga-t003-duro", tarfile.LNKTYPE, 0o644, destino="/etc/passwd"), None)],
        "t-fifo": [(_info("bin/fuga-t003-fifo", tarfile.FIFOTYPE, 0o644), None)],
        "t-dispositivo": [(_info("bin/fuga-t003-dispositivo", tarfile.CHRTYPE, 0o666, dev=(1, 3)), None)],
    }
    for clave, extra in inseguros.items():
        nuevo(clave, nv, construir_tar(base, extra), version=V_INSEGURA)
    nuevo("t-basura", nv, b"esto no es un tar.gz\n" * 64, version=V_INSEGURA)
    return res


# --------------------------------------------------------------------------------------------- unidades falsas

UNIDADES = {
    # nombre: (ExecStart, se arranca en el estado de partida)
    "prueba-t003-uno": (PREFIJO_BINARIOS + "uno", True),
    # Con argumentos: ExecStart también «apunta» a bin/uno (X1 punto 5).
    "prueba-t003-unob": (PREFIJO_BINARIOS + "uno --modo b", True),
    "prueba-t003-dos": (PREFIJO_BINARIOS + "dos", True),
    # Inactiva: su binario cambia en cada versión, pero no se arranca nunca (X1 punto 5: arrancar es T-007).
    "prueba-t003-tres": (PREFIJO_BINARIOS + "tres", False),
    # Ajena a /opt/vanaheim: no se toca nunca.
    "prueba-t003-ajena": ("/usr/local/bin/prueba-t003-ajena", True),
}
ACTIVAS = [u for u, (_e, a) in UNIDADES.items() if a]
UNIDAD_INACTIVA = "prueba-t003-tres"


def texto_unidad(nombre, exec_start):
    # Restart y los límites de arranque como los de producción (T-004), con RestartSec corto para ir rápido: el
    # binario malo puede acabar en failed por start-limit-hit, y la vuelta atrás tiene que poder rearrancarlo.
    # [Install] como las de T-004: T-007 las habilita, así que en el Pi una unidad inactiva está cargada.
    return ("[Unit]\nDescription=Prueba T-003 (%s)\nStartLimitIntervalSec=10s\nStartLimitBurst=5\n\n"
            "[Service]\nType=simple\nExecStart=%s\nRestart=on-failure\nRestartSec=1s\n\n"
            "[Install]\nWantedBy=multi-user.target\n" % (nombre, exec_start))


# --------------------------------------------------------------------------------------------- Docker

MINISIGN = "/usr/local/lib/prueba-t003-minisign"


def dockerfile():
    # minisign y strace solo para la prueba. minisign sale del PATH: el instalador verifica por sí mismo.
    return (
        "FROM debian:bookworm\n"
        "RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends systemd "
        "systemd-sysv dbus minisign strace && rm -rf /var/lib/apt/lists/* && mv /usr/bin/minisign %s && "
        "%s -v\n" % (MINISIGN, MINISIGN)
    )


def imagen():
    return "vanaheim-t003-systemd:" + hashlib.sha256(dockerfile().encode("utf-8")).hexdigest()[:12]


docker_exe = T1.docker_exe
ejecutar = T1.ejecutar
sin_docker_pedido = T1.sin_docker_pedido
docker_disponible = T1.docker_disponible


def compilar(destino):
    """Compila vanaheim-instalar (release, --locked) en la imagen de Rust de T-001 sobre una COPIA del árbol y deja
    el binario en `destino` (host). Devuelve los segundos que tardó."""
    exe = docker_exe()
    nombre = "vanaheim-t003-rust-" + uuid.uuid4().hex[:10]
    t0 = time.time()
    rc, out = ejecutar([exe, "run", "-d", "--rm", "--name", nombre, "-e", "CARGO_TARGET_DIR=/tmp/target",
                        "-e", "CARGO_TERM_COLOR=never", T1.imagen_base(), "sleep", "infinity"], timeout=900)
    if rc != 0:
        raise RuntimeError("no arrancó el contenedor de Rust (%s): %s" % (T1.imagen_base(), out[-1500:]))
    tmp = tempfile.mkdtemp(prefix="vanaheim-t003-src-")
    try:
        copia = os.path.join(tmp, "src")
        shutil.copytree(raiz(), copia, ignore=shutil.ignore_patterns("target", ".git", "__pycache__"))
        rc, out = ejecutar([exe, "cp", copia, "%s:/src" % nombre], timeout=300)
        if rc != 0:
            raise RuntimeError("docker cp del árbol falló: %s" % out[-800:])
        paquete = nombre_paquete()
        p = (" -p %s" % shlex.quote(paquete)) if paquete else ""
        orden = "set -e\ncd /src\ncargo build --release --locked%s --bin %s\n" % (p, BINARIO)
        rc, out = ejecutar([exe, "exec", "-i", nombre, "sh", "-s"], entrada=orden, timeout=1800)
        if rc != 0:
            raise RuntimeError("'cargo build --release --locked --bin %s' falló en %s (¿Cargo.lock sin el crate, o "
                               "sin red para descargar dependencias?):\n%s" % (BINARIO, T1.imagen_base(), out[-3000:]))
        rc, out = ejecutar([exe, "cp", "%s:/tmp/target/release/%s" % (nombre, BINARIO), destino], timeout=300)
        if rc != 0:
            raise RuntimeError("no se pudo sacar el binario compilado: %s" % out[-800:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        ejecutar([exe, "rm", "-f", nombre], timeout=120)
    return time.time() - t0


class Resultado:
    """Una ejecución del instalador en el contenedor."""

    def __init__(self, args, rc, salida, segundos, traza=None, lector=None):
        self.args, self.rc, self.salida, self.segundos = args, rc, salida, segundos
        self.traza = traza or []
        self.lector = lector

    def dice(self, palabra):
        return normalizar(palabra) in normalizar(self.salida)

    def __repr__(self):
        return "vanaheim-instalar %s -> rc=%s en %.1f s\n--- salida ---\n%s" % (
            " ".join(self.args), self.rc, self.segundos, self.salida[-2500:])


#: Llamadas al sistema que importan para la atomicidad de `actual`. El ? deja pasar las que no existen en la
#: arquitectura (en aarch64 no hay unlink, rename ni symlink).
LLAMADAS_TRAZA = "?rename,?renameat,?renameat2,?unlink,?unlinkat,?symlink,?symlinkat,?link,?linkat,?rmdir"


class Contenedor(T4.Contenedor):
    """debian:bookworm con systemd como PID 1, el instalador compilado, las unidades falsas y los paquetes firmados
    con una clave minisign efímera que nace dentro del contenedor y muere con él."""

    def __init__(self):
        super().__init__()
        self.nombre = "vanaheim-t003-" + uuid.uuid4().hex[:10]
        self.paquetes = {}

    def preparar(self, binario, paquetes_):
        exe = docker_exe()
        rc, out = ejecutar([exe, "build", "-q", "-t", imagen(), "-"], entrada=dockerfile(), timeout=900)
        if rc != 0:
            raise RuntimeError("no se pudo construir la imagen %s (¿sin red para apt?): %s" % (imagen(), out[-1500:]))
        rc, out = ejecutar([exe, "run", "-d", "--name", self.nombre, "--privileged", "--cgroupns=private",
                            "--tmpfs", "/run", "--tmpfs", "/run/lock", imagen(), "/lib/systemd/systemd"], timeout=120)
        if rc != 0:
            raise RuntimeError("no arrancó el contenedor con systemd: %s" % out[-1500:])
        self.vivo = True
        self._esperar_systemd()
        rc, out = ejecutar([exe, "cp", binario, "%s:/usr/local/sbin/%s" % (self.nombre, BINARIO)], timeout=120)
        if rc != 0:
            raise RuntimeError("docker cp del instalador falló: %s" % out[-800:])
        for u, (exec_start, _a) in UNIDADES.items():
            self.escribir("/etc/systemd/system/%s.service" % u, texto_unidad(u, exec_start))
        self.escribir("/usr/local/bin/prueba-t003-ajena", binario_falso("ajena", "ajena").decode(), "0755")
        self.paquetes = paquetes_
        tmp = tempfile.mkdtemp(prefix="vanaheim-t003-paq-")
        try:
            raiz_p = os.path.join(tmp, "paquetes")
            for clave, p in paquetes_.items():
                d = os.path.join(raiz_p, clave)
                os.makedirs(d)
                for n, datos in p.ficheros().items():
                    with open(os.path.join(d, n), "wb") as h:
                        h.write(datos)
            rc, out = ejecutar([exe, "cp", raiz_p, "%s:/root/paquetes" % self.nombre], timeout=300)
            if rc != 0:
                raise RuntimeError("docker cp de los paquetes falló: %s" % out[-800:])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        script = (
            "set -e\nchmod 0755 /usr/local/sbin/%(b)s\nM=%(m)s\n"
            "mkdir -p /root/claves /etc/vanaheim /root/prueba-t003\ncd /root/claves\n"
            "$M -G -W -p confianza.pub -s confianza.key >/dev/null\n"
            "$M -G -W -p otra.pub -s otra.key >/dev/null\n"
            "install -m 0644 confianza.pub %(pub)s\n"
            "for d in /root/paquetes/*/; do\n"
            "  cd \"$d\"\n  k=confianza\n  if [ -e .clave-otra ]; then k=otra; fi\n"
            "  $M -S -s /root/claves/$k.key -m SHA256SUMS -t 'vanaheim prueba T-003' >/dev/null\n"
            "  for f in *.tras-firma; do if [ -e \"$f\" ]; then mv \"$f\" \"${f%%.tras-firma}\"; fi; done\n"
            "  if [ -e .alterar-comentario ]; then sed -i '3s/.*/trusted comment: comentario alterado/' "
            "SHA256SUMS.minisig; fi\n"
            "  rm -f .clave-otra .alterar-comentario\ndone\n"
            "rm -f /root/claves/confianza.key /root/claves/otra.key\n"
            "systemctl daemon-reload\n"
            # Habilitada y nunca arrancada por el instalador: cargada e inactiva, visible en list-units --all.
            "systemctl enable %(tres)s 2>&1\n"
        ) % {"b": BINARIO, "m": MINISIGN, "pub": CLAVE_PUBLICA, "tres": UNIDAD_INACTIVA}
        rc, out = self.sh(script, timeout=300)
        if rc != 0:
            raise RuntimeError("no se pudieron firmar los paquetes de prueba (rc=%d): %s" % (rc, out[-2000:]))
        # Comprobación del propio montaje: la firma de confianza verifica con minisign y la de la otra clave no.
        rc, out = self.sh("cd /root/paquetes/r-1.2.0 && %s -Vm SHA256SUMS -p %s >/dev/null && "
                          "cd /root/paquetes/v-otra-clave && ! %s -Vm SHA256SUMS -p %s >/dev/null 2>&1"
                          % (MINISIGN, CLAVE_PUBLICA, MINISIGN, CLAVE_PUBLICA))
        if rc != 0:
            raise RuntimeError("entorno: las firmas de prueba no verifican como se esperaba con minisign: %s" % out)

    # --- ejecuciones

    def instalador(self, args, traza=False, lector=False, timeout=300):
        d = "/root/prueba-t003"
        argv = " ".join(shlex.quote(a) for a in args)
        partes = ["D=%s; mkdir -p $D; rm -rf $D/traza.* $D/parar $D/lector $D/salida" % d]
        if lector:
            # Lector concurrente: cuenta las veces que /opt/vanaheim/actual/bin/uno no es ejecutable.
            partes.append("( n=0; f=0; while [ ! -e $D/parar ]; do n=$((n+1)); "
                          "if [ ! -x %s/bin/uno ]; then f=$((f+1)); fi; done; echo \"$n $f\" > $D/lector ) &"
                          % ACTUAL)
            partes.append("sleep 0.5")
        partes.append("inicio=$(date +%s.%N)")
        if traza:
            partes.append("strace -ff -qq -s 4096 -o $D/traza -e trace=%s /usr/local/sbin/%s %s < /dev/null > $D/salida 2>&1; rc=$?"
                          % (LLAMADAS_TRAZA, BINARIO, argv))
        else:
            partes.append("/usr/local/sbin/%s %s < /dev/null > $D/salida 2>&1; rc=$?" % (BINARIO, argv))
        partes.append("fin=$(date +%s.%N)")
        if lector:
            partes.append("sleep 0.3; touch $D/parar; wait")
        partes.append("echo \"@@rc=$rc\"; echo \"@@t=$inicio $fin\"")
        if lector:
            partes.append("echo \"@@lector=$(cat $D/lector 2>/dev/null)\"")
        partes.append("echo @@salida; cat $D/salida")
        if traza:
            partes.append("echo @@traza; cat $D/traza.* 2>/dev/null")
        rc_exec, out = self.sh("\n".join(partes) + "\n", timeout=timeout)
        m = re.search(r"^@@rc=(\d+)$", out, re.M)
        if not m:
            raise RuntimeError("no se pudo ejecutar el instalador en el contenedor (rc=%d): %s" % (rc_exec, out[-2000:]))
        rc = int(m.group(1))
        t = re.search(r"^@@t=([\d.]+) ([\d.]+)$", out, re.M)
        segundos = float(t.group(2)) - float(t.group(1)) if t else -1.0
        cuerpo = out.split("@@salida\n", 1)[1] if "@@salida\n" in out else ""
        salida, traza_txt = (cuerpo.split("@@traza\n", 1) + [""])[:2] if traza else (cuerpo, "")
        lect = None
        ml = re.search(r"^@@lector=(\d+) (\d+)$", out, re.M)
        if ml:
            lect = (int(ml.group(1)), int(ml.group(2)))
        return Resultado(args, rc, salida, segundos, traza_txt.splitlines(), lect)

    # --- observación

    def unidades(self):
        """{unidad: {ActiveState, SubState, InvocationID, MainPID, NRestarts, Sello}}."""
        partes = []
        for u in UNIDADES:
            partes.append("echo '@@%s'; systemctl show -p ActiveState -p SubState -p InvocationID -p MainPID "
                          "-p NRestarts %s; i=$(systemctl show -p InvocationID --value %s); "
                          "if [ -n \"$i\" ] && [ -f %s/$i ]; then echo \"Sello=$(cat %s/$i)\"; fi"
                          % (u, u, u, DIR_SELLOS, DIR_SELLOS))
        _rc, out = self.sh("\n".join(partes) + "\n", timeout=120)
        res, actual = {}, None
        for l in out.splitlines():
            if l.startswith("@@"):
                actual = l[2:].strip()
                res[actual] = {}
            elif actual and "=" in l:
                k, v = l.split("=", 1)
                res[actual][k] = v.strip()
        return res

    def corre(self, u, info=None):
        """Etiqueta del binario que corre la unidad («uno 1.3.0»), o None si no está active/running con su sello."""
        i = (info or self.unidades()).get(u, {})
        sello = i.get("Sello", "").rsplit(" ", 1)
        if (i.get("ActiveState") == "active" and i.get("SubState") == "running" and len(sello) == 2
                and sello[1] == i.get("MainPID")):
            return sello[0]
        return None

    def esperar_corriendo(self, u, etiqueta, plazo):
        fin = time.time() + plazo
        ultimo = None
        while time.time() < fin:
            ultimo = self.corre(u)
            if ultimo == etiqueta:
                return True, ultimo
            time.sleep(0.5)
        return False, ultimo

    def instantanea(self):
        """Lista de líneas que describen /opt/vanaheim (entradas, tipos, modos, dueños, tamaños, fechas con
        nanosegundos, destinos de enlaces y SHA-256), /etc/vanaheim, /tmp, /var/tmp, /etc/passwd y el estado de las
        unidades falsas (ActiveState, SubState, InvocationID, MainPID, NRestarts)."""
        script = (
            "for d in /opt/vanaheim /etc/vanaheim /tmp /var/tmp; do if [ -e \"$d\" ]; then "
            "find \"$d\" -printf 'E %y %m %U:%G %s %T@ %p -> %l\\n'; fi; done | LC_ALL=C sort\n"
            "for d in /opt/vanaheim /etc/vanaheim; do if [ -e \"$d\" ]; then find \"$d\" -type f -exec sha256sum {} +; "
            "fi; done | LC_ALL=C sort | sed 's/^/H /'\n"
            "sha256sum /etc/passwd | sed 's/^/H /'\n"
        )
        for u in UNIDADES:
            script += ("printf 'U %s %%s\\n' \"$(systemctl show -p ActiveState -p SubState -p InvocationID -p MainPID "
                       "-p NRestarts %s | LC_ALL=C sort | tr '\\n' ' ')\"\n" % (u, u))
        rc, out = self.sh(script, timeout=120)
        if rc != 0:
            raise RuntimeError("no se pudo tomar la instantánea: %s" % out[-1500:])
        return [l for l in out.splitlines() if l[:2] in ("E ", "H ", "U ")]

    def fugas(self):
        """Rutas con «fuga-t003» en todo el sistema de ficheros del contenedor (raíz, /run y /tmp)."""
        _rc, out = self.sh("find / /run /tmp -xdev -name 'fuga-t003*' -print 2>/dev/null; true", timeout=120)
        return sorted(set(l.strip() for l in out.splitlines() if l.strip()))

    def leer_enlace(self, p):
        rc, out = self.sh("if [ -L '%s' ]; then readlink '%s'; else echo '@@no-enlace'; fi" % (p, p))
        v = out.strip().splitlines()[-1] if out.strip() else ""
        return None if v == "@@no-enlace" else v

    def entradas_base(self):
        _rc, out = self.sh("if [ -d %s ]; then ls -A1 %s; fi" % (BASE, BASE))
        return sorted(l.strip() for l in out.splitlines() if l.strip())

    def contenido_version(self, v):
        """{ruta relativa: (tipo, modo, dueño, sha256)} de /opt/vanaheim/<v> (find -P: sin seguir enlaces)."""
        d = "%s/%s" % (BASE, v)
        _rc, out = self.sh("if [ -d '%s' ]; then cd '%s' && find . -mindepth 1 -printf '%%y %%m %%U:%%G %%P\\n' && "
                           "find . -type f -exec sha256sum {} +; fi" % (d, d))
        res, sumas_ = {}, {}
        for l in out.splitlines():
            m = re.fullmatch(r"([a-z]) (\d+) (\d+:\d+) (.+)", l)
            if m:
                res[m.group(4)] = [m.group(1), int(m.group(2), 8), m.group(3), None]
                continue
            m = re.fullmatch(r"([0-9a-f]{64})  \./(.+)", l)
            if m:
                sumas_[m.group(2)] = m.group(1)
        for k, s in sumas_.items():
            if k in res:
                res[k][3] = s
        return {k: tuple(v) for k, v in res.items()}

    def restablecer(self, versiones):
        """Estado de partida: /opt/vanaheim vacío, la clave de confianza en su sitio, la primera versión instalada con
        el propio instalador, las unidades activas arrancadas y, después, cada versión siguiente instalada en orden.
        RuntimeError si algo de eso falla."""
        lista = " ".join(UNIDADES)
        script = (
            "systemctl stop %(l)s 2>/dev/null; systemctl reset-failed %(l)s 2>/dev/null\n"
            "rm -rf %(b)s %(s)s && mkdir -p %(b)s %(s)s && chmod 0755 %(b)s\n"
            "install -m 0644 /root/claves/confianza.pub %(pub)s\n"
            "rm -rf /root/prueba-t003 && mkdir -p /root/prueba-t003\n"
            "find / /run /tmp -xdev -name 'fuga-t003*' -exec rm -rf {} + 2>/dev/null; true\n"
        ) % {"l": lista, "b": BASE, "s": DIR_SELLOS, "pub": CLAVE_PUBLICA}
        rc, out = self.sh(script, timeout=120)
        if rc != 0:
            raise RuntimeError("no se pudo limpiar el estado: %s" % out[-1500:])
        primera = versiones[0]
        r = self.instalador(self.paquetes["r-" + primera].args())
        if r.rc != 0:
            raise RuntimeError("la primera instalación (%s en un /opt/vanaheim vacío) tiene que terminar con 0: %r"
                               % (primera, r))
        rc, out = self.sh("systemctl start %s" % " ".join(ACTIVAS), timeout=120)
        if rc != 0:
            raise RuntimeError("no arrancaron las unidades falsas con %s instalada: %s" % (primera, out[-1500:]))
        for u, e in (("prueba-t003-uno", "uno " + primera), ("prueba-t003-dos", "dos estable"),
                     ("prueba-t003-ajena", "ajena")):
            ok, visto = self.esperar_corriendo(u, e, 20)
            if not ok:
                raise RuntimeError("%s no corre '%s' tras la primera instalación (visto: %r)" % (u, e, visto))
        # La inactiva ya corrió alguna vez y alguien la paró: tiene InvocationID y tiene que seguir parada.
        rc, out = self.sh("systemctl start %s && sleep 0.5 && systemctl stop %s" % (UNIDAD_INACTIVA, UNIDAD_INACTIVA),
                          timeout=120)
        if rc != 0:
            raise RuntimeError("no se pudo arrancar y parar %s: %s" % (UNIDAD_INACTIVA, out[-1500:]))
        for v in versiones[1:]:
            r = self.instalador(self.paquetes["r-" + v].args())
            if r.rc != 0:
                raise RuntimeError("la instalación de %s para preparar el estado de partida falló: %r" % (v, r))
            ok, visto = self.esperar_corriendo("prueba-t003-uno", "uno " + v, 20)
            if not ok:
                raise RuntimeError("tras instalar %s, prueba-t003-uno no corre 'uno %s' (visto: %r)" % (v, v, visto))


# --------------------------------------------------------------------------------------------- comparaciones


def destino_es(enlace, version):
    """True si el destino de un enlace de /opt/vanaheim nombra el directorio de `version` (relativo o absoluto)."""
    return enlace is not None and enlace.rstrip("/") in (version, "%s/%s" % (BASE, version), "./" + version)


DIRECTORIOS_CON_FECHA_LIBRE = (BASE, "/tmp", "/var/tmp")


def relajar(lineas):
    """Quita de una instantánea las líneas de los directorios /opt/vanaheim, /tmp y /var/tmp en sí (su fecha y su
    tamaño cambian si se crea y se borra un temporal dentro), y nada más."""
    res = []
    for l in lineas:
        m = re.match(r"E d \S+ \S+ \S+ \S+ (.+) -> $", l)
        if m and m.group(1) in DIRECTORIOS_CON_FECHA_LIBRE:
            continue
        res.append(l)
    return res


def diferencias(antes, despues):
    a, d = set(antes), set(despues)
    return {"desaparecen": sorted(a - d)[:20], "aparecen": sorted(d - a)[:20]}


def llamadas(traza):
    """[(llamada, [argumentos entre comillas], resultado)] de una traza de strace."""
    res = []
    for l in traza:
        m = re.match(r"\s*(?:\d+\s+)?(\w+)\((.*)\)\s+=\s+(-?\d+)", l)
        if not m:
            continue
        cadenas = re.findall(r'"((?:[^"\\]|\\.)*)"', m.group(2))
        res.append((m.group(1), cadenas, int(m.group(3))))
    return res


def base_de(p):
    return p.rstrip("/").rsplit("/", 1)[-1]


# --------------------------------------------------------------------------------------------- entorno compartido


class _Entorno:
    """Se prepara una vez por proceso: el binario compilado y el contenedor con systemd. Lo comparten todas las
    clases del nivel 2; cada escenario parte de `restablecer`."""

    def __init__(self):
        self.c = None
        self.motivo = None
        self.tmp = tempfile.mkdtemp(prefix="vanaheim-t003-")
        self.segundos_compilacion = None

    def preparar(self):
        try:
            binario = os.path.join(self.tmp, BINARIO)
            self.segundos_compilacion = compilar(binario)
            self.c = Contenedor()
            self.c.preparar(binario, paquetes())
        except RuntimeError as e:
            self.motivo = "no se pudo preparar el entorno de T-003: %s" % e
            self.destruir()

    def destruir(self):
        if self.c is not None:
            self.c.destruir()
        shutil.rmtree(self.tmp, ignore_errors=True)


_ENTORNO = None


def entorno():
    """El entorno compartido; RuntimeError con la causa si no se pudo preparar (se recuerda para las demás clases)."""
    global _ENTORNO
    if _ENTORNO is None:
        _ENTORNO = _Entorno()
        _ENTORNO.preparar()
        atexit.register(destruir_entorno)
    if _ENTORNO.motivo:
        raise RuntimeError(_ENTORNO.motivo)
    return _ENTORNO


def destruir_entorno():
    global _ENTORNO
    if _ENTORNO is not None:
        _ENTORNO.destruir()
        if not _ENTORNO.motivo:
            _ENTORNO.motivo = "el entorno de T-003 ya se destruyó"


class CasoT003(unittest.TestCase):
    """Base del nivel 2: cada clase es un escenario que se ejecuta UNA vez (`escenario`) y sus pruebas comprueban
    aspectos distintos del resultado.

    - VANAHEIM_SIN_DOCKER=1 -> skip explícito de toda la clase.
    - Faltan entregables -> cada prueba falla con «falta ...».
    - Docker no disponible, o no compila, o no se puede preparar el estado de partida -> cada prueba falla con la causa.
    """

    motivo = None
    c = None

    @classmethod
    def setUpClass(cls):
        if sin_docker_pedido():
            raise unittest.SkipTest("VANAHEIM_SIN_DOCKER=1: se omiten a propósito las pruebas que necesitan Docker")
        faltan = ficheros_obligatorios()
        if faltan:
            cls.motivo = falta(*faltan)
            return
        ok, detalle = docker_disponible()
        if not ok:
            cls.motivo = ("Docker no está disponible (%s). Estas pruebas lo necesitan; para omitirlas a propósito "
                          "fija VANAHEIM_SIN_DOCKER=1." % detalle)
            return
        try:
            cls.c = entorno().c
            cls.escenario()
        except RuntimeError as e:
            cls.motivo = "no se pudo preparar el escenario %s: %s" % (cls.__name__, e)

    @classmethod
    def escenario(cls):
        """Gancho: prepara el estado y ejecuta lo que el escenario mide."""

    def setUp(self):
        if self.motivo:
            self.fail(self.motivo)

    # --- aserciones comunes

    def exigir_rc(self, r, rc, que):
        self.assertEqual(r.rc, rc, "%s: el instalador debe terminar con %d (contrato T-003 del README).\n%r"
                         % (que, rc, r))

    def exigir_palabra(self, r, clave, que):
        palabra = PALABRAS[clave]
        self.assertTrue(r.dice(palabra), "%s: la salida debe decir la causa con la palabra «%s» (contrato T-003 del "
                                         "README).\n%r" % (que, palabra, r))

    def exigir_igual(self, antes, despues, que, relajada=False):
        if relajada:
            antes, despues = relajar(antes), relajar(despues)
        self.assertEqual(sorted(antes), sorted(despues),
                         "%s: no puede cambiar nada (árbol de /opt/vanaheim con fechas, enlaces, sumas, /etc/vanaheim, "
                         "/tmp, /var/tmp e InvocationID de las unidades): %r" % (que, diferencias(antes, despues)))

    def exigir_inactiva(self, antes, despues, que):
        """La unidad inactiva (habilitada, arrancada y parada antes) sigue parada y con el mismo InvocationID."""
        u = UNIDAD_INACTIVA
        self.assertEqual((despues[u].get("ActiveState"), despues[u].get("InvocationID")),
                         ("inactive", antes[u].get("InvocationID")),
                         "%s: %s estaba inactiva y no se arranca (X1 punto 5: arrancar unidades es T-007): antes %r, "
                         "después %r" % (que, u, antes[u], despues[u]))

    def exigir_solo_versiones(self, versiones, que):
        esperado = sorted(list(versiones) + ["actual"] + (["anterior"] if len(versiones) > 1 else []))
        visto = self.c.entradas_base()
        self.assertEqual(visto, esperado, "%s: en %s solo pueden quedar los directorios de versión, 'actual' y "
                                          "'anterior'; nada de temporales ni candados (X1 punto 4, contrato T-003)"
                         % (que, BASE))

    def exigir_contenido(self, v, que):
        """El directorio de la versión tiene los ficheros regulares del paquete, con su contenido, su bit de
        ejecución y dueño root."""
        visto = self.c.contenido_version(v)
        esperado = ficheros_version(v)
        malos = []
        for n, (modo, datos) in esperado.items():
            e = visto.get(n)
            if e is None:
                malos.append("%s: no está" % n)
                continue
            tipo, m, dueno, s = e
            if tipo != "f":
                malos.append("%s: tipo %s, no fichero regular" % (n, tipo))
            if s != sha256(datos):
                malos.append("%s: contenido distinto del paquete" % n)
            if bool(m & 0o111) != bool(modo & 0o111):
                malos.append("%s: modo %o (en el paquete %o)" % (n, m, modo))
            if dueno != "0:0":
                malos.append("%s: dueño %s, no root" % (n, dueno))
        self.assertEqual(malos, [], "%s: %s/%s no tiene el contenido del paquete %s (X1 punto 4)"
                         % (que, BASE, v, nombre_paquete_de(v)))

"""Ensayo local de release.yml en Docker, para el nivel 2 de las pruebas de T-002 (HIG-272).

Ejecuta los trabajos del workflow que corren en un evento simulado (push a main, tag o pull_request), en orden de
`needs`, cada uno en un contenedor nuevo, como un runner de GitHub:

- `actions/checkout` copia el árbol en /src y hace un commit (y el tag, si toca); hasta entonces /src está vacío.
- `actions/upload-artifact` y `actions/download-artifact` se emulan con un almacén en el anfitrión: los trabajos solo
  comparten lo que suben y bajan. Cualquier otra acción se omite y se anota.
- Los `run:` se ejecutan de verdad (bash -eo pipefail), con las expresiones ${{ }} resueltas, GITHUB_ENV,
  GITHUB_PATH, GITHUB_OUTPUT y las salidas de los trabajos.
- Lo que no se puede ejecutar aquí se sustituye por imitaciones en /runner/imitaciones, delante en el PATH:
  `cargo zigbuild` (deja en target/<triple>/release/ la salida de una compilación: la librería `dominio` y, según el
  caso, binarios falsos de verdad: ELF aarch64 que piden GLIBC <= 2.36 o 2.38, y ELF estáticos x86_64 y ARM de 32
  bits; para la guarda de binarios, también un guion de shell, un fichero vacío o uno sin permiso de ejecución),
  `rustup`, `pip` y `python -m pip` (no hacen nada), `apt-get` (no hace nada: minisign ya está en la imagen),
  `sudo` (ejecuta la orden: el contenedor ya es root) y `gh` (anota la llamada; `gh release create` comprueba que
  cada asset existe y lo copia a /runner/publicado). `minisign` es el real (el que instale el workflow, o el 0.11
  de Debian 12, el del Pi); una envoltura anota cada llamada.
- Solo si el caso pide una AVERÍA, una envoltura de `tar` cambia el paquete al crearlo (el resto de llamadas van al tar
  real): le quita un programa, lo vacía, le quita el permiso de ejecución, lo cambia por un enlace o por otra
  arquitectura, o añade uno. El empaquetado de hoy no produce esas averías: es un fallo INYECTADO, para probar que la
  guarda mira el .tar.gz final y no target/ ni la carpeta de preparación. Cada avería hecha queda en el registro.
- El secreto MINISIGN_SECRET_KEY es una clave EFÍMERA que genera la prueba, y solo llega a los trabajos con
  environment release en el evento tag, como en GitHub. Un trabajo con environment release fuera del tag falla:
  el environment está limitado a tags v*.

Nada sale del contenedor salvo los artefactos, lo publicado y los registros, que van a un directorio temporal del
anfitrión que la prueba borra. Nunca toca el repositorio ni la red de GitHub (salvo las descargas que haga el
propio workflow, p. ej. minisign).
"""

import fnmatch
import hashlib
import json
import os
import re
import shutil
import tempfile
import unittest
import uuid

import apoyo_t001 as T1
import apoyo_t002 as A

# --------------------------------------------------------------------------------------------- imagen

#: ziglang de PyPI, el mismo wheel y hash que fija ci.yml: compila los binarios falsos (aarch64 con la glibc pedida).
ZIG = "ziglang==0.17.1 --hash=sha256:ea6cc5d87b033cf0aedfbc8f9549a908cae6c50ac31f1698188fa48a74524b54"
FALSOS = {
    # nombre: (target de zig, programa en C). strlcpy entró en glibc 2.38: el binario pide GLIBC_2.38.
    "aarch64-236": ("aarch64-linux-gnu.2.36", ["#include <stdio.h>", "int main(void){puts(\"vanaheim\"); return 0;}"]),
    "aarch64-238": ("aarch64-linux-gnu.2.38", ["#include <string.h>", "#include <stddef.h>",
                                               "size_t (*volatile f)(char *, const char *, size_t) = strlcpy;",
                                               "int main(void){char b[8]; return (int)f(b, \"ab\", sizeof b) - 2;}"]),
    "x86_64-musl": ("x86_64-linux-musl", ["#include <stdio.h>", "int main(void){puts(\"orden\"); return 0;}"]),
    # ARM de 32 bits: el error de target más fácil de cometer para un Raspberry Pi.
    "arm-musl": ("arm-linux-musleabihf", ["#include <stdio.h>", "int main(void){puts(\"arm\"); return 0;}"]),
}
#: Contenidos falsos que no se compilan: los escribe la imitación de cargo.
SIN_COMPILAR = {"vacio": "", "guion": "#!/bin/sh\necho vanaheim\n"}


def dockerfile():
    lineas = [
        "FROM %s" % T1.imagen_base(),
        "RUN apt-get update && apt-get install -y --no-install-recommends jq minisign python3-yaml python3-pip sudo "
        "xz-utils zstd && rm -rf /var/lib/apt/lists/*",
        "RUN set -eu; echo '%s' > /tmp/zig.txt; python3 -m pip install --break-system-packages --quiet "
        "--require-hashes --only-binary=:all: --no-deps -r /tmp/zig.txt" % ZIG,
    ]
    for nombre, (target, programa) in sorted(FALSOS.items()):
        eco = "; ".join("echo '%s' >> /tmp/%s.c" % (l, nombre) for l in programa)
        lineas.append("RUN set -eu; mkdir -p /opt/falsos; %s; python3 -m ziglang cc -target %s -O0 -fno-builtin -s "
                      "-o /opt/falsos/%s /tmp/%s.c" % (eco, target, nombre, nombre))
    lineas.append("RUN readelf -V /opt/falsos/aarch64-238 | grep -q GLIBC_2.38 && minisign -v")
    return "\n".join(lineas) + "\n"


def imagen():
    import hashlib as _h
    return "vanaheim-t002-ensayo:" + _h.sha256(dockerfile().encode("utf-8")).hexdigest()[:12]


def construir_imagen():
    rc, out = T1.ejecutar([T1.docker_exe(), "build", "-q", "-t", imagen(), "-"], entrada=dockerfile(), timeout=1800)
    if rc != 0:
        raise RuntimeError("no se pudo construir la imagen %s desde %s (¿sin red para apt o PyPI?): %s"
                           % (imagen(), T1.imagen_base(), out[-1500:]))


# --------------------------------------------------------------------------------------------- programas del runner

LANZADOR = r'''#!/usr/bin/python3
import glob, json, os, subprocess, sys

def leer(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as h:
            return h.read()
    except FileNotFoundError:
        return ""

def paso(d):
    n = d["n"]
    os.makedirs("/runner/estado", exist_ok=True)
    os.makedirs("/runner/pasos", exist_ok=True)
    ficheros = {k: "/runner/estado/%s_%d" % (k, n) for k in ("env", "path", "output", "summary")}
    for f in ficheros.values():
        open(f, "w").close()
    guion = "/runner/pasos/paso_%d" % n
    with open(guion, "w", encoding="utf-8", newline="") as h:
        h.write(d["guion"])
    env = dict(os.environ)
    env.update(d["env"])
    env.update(GITHUB_ENV=ficheros["env"], GITHUB_PATH=ficheros["path"], GITHUB_OUTPUT=ficheros["output"],
               GITHUB_STEP_SUMMARY=ficheros["summary"])
    shell = d.get("shell") or "bash"
    if shell == "bash":
        args = ["bash", "--noprofile", "--norc", "-eo", "pipefail", guion]
    elif shell == "sh":
        args = ["sh", "-e", guion]
    elif shell in ("python", "python3"):
        args = ["python3", guion]
    elif "{0}" in shell:
        args = [a.replace("{0}", guion) for a in shell.split()]
    else:
        args = [shell, guion]
    sys.stdout.flush()
    if not os.path.isdir(d["cwd"]):
        print("working-directory inexistente: %s" % d["cwd"])
        rc = 1
    else:
        rc = subprocess.run(args, cwd=d["cwd"], env=env, stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT).returncode
    res = {k: leer(f) for k, f in ficheros.items()}
    res["rc"] = rc
    sys.stdout.write("\n@@ENSAYO@@" + json.dumps(res) + "\n")

def buscar(d):
    base, res, fuera, raices = d["base"], [], [], []
    for pat in d["patrones"]:
        neg = pat.startswith("!")
        p = os.path.expanduser(pat[1:] if neg else pat)
        completo = p if os.path.isabs(p) else os.path.join(base, p)
        if not neg:
            partes, fijas = completo.split("/"), []
            for x in partes:
                if any(c in x for c in "*?["):
                    break
                fijas.append(x)
            fija = "/".join(fijas) or "/"
            if len(fijas) == len(partes):
                raices.append(fija if os.path.isdir(fija) else os.path.dirname(fija))
            else:
                raices.append(fija)
        hallados = []
        for h in glob.glob(completo, recursive=True):
            if os.path.isdir(h):
                for r, _s, fs in os.walk(h):
                    hallados += [os.path.join(r, f) for f in fs]
            elif os.path.isfile(h):
                hallados.append(h)
        (fuera if neg else res).extend(os.path.normpath(x) for x in hallados)
    print(json.dumps({"ficheros": sorted(set(res) - set(fuera)), "raices": raices}))

d = json.load(sys.stdin)
{"paso": paso, "buscar": buscar}[d["modo"]](d)
'''

_COMUN = r'''#!/usr/bin/python3
import json, os, shutil, subprocess, sys

def registrar(nombre, d):
    os.makedirs("/runner/registro", exist_ok=True)
    d["trabajo"] = os.environ.get("ENSAYO_TRABAJO", "")
    with open("/runner/registro/%s.jsonl" % nombre, "a", encoding="utf-8") as h:
        h.write(json.dumps(d) + "\n")
'''

IMITACIONES = {
    "cargo": _COMUN + r'''
RLIB = b"!<arch>\n" + b"lib.rmeta/      0           0     0     644     8         `\n" + b"rustmeta"

def compilar(args):
    target, tdir, perfil = None, os.environ.get("CARGO_TARGET_DIR") or "target", "debug"
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--target" and i + 1 < len(args):
            target = args[i + 1]; i += 1
        elif a.startswith("--target="):
            target = a.split("=", 1)[1]
        elif a == "--target-dir" and i + 1 < len(args):
            tdir = args[i + 1]; i += 1
        elif a.startswith("--target-dir="):
            tdir = a.split("=", 1)[1]
        elif a in ("--release", "-r"):
            perfil = "release"
        elif a == "--profile" and i + 1 < len(args):
            perfil = "release" if args[i + 1] == "release" else args[i + 1]; i += 1
        i += 1
    triple = target.split(".")[0] if target else "x86_64-unknown-linux-gnu"
    d = os.path.join(tdir, triple, perfil)
    for sub in ("deps", "build", ".fingerprint", "incremental", "examples"):
        os.makedirs(os.path.join(d, sub), exist_ok=True)
    with open(os.path.join(d, "libdominio.rlib"), "wb") as h:
        h.write(RLIB)
    with open(os.path.join(d, "deps", "libdominio-0123456789abcdef.rlib"), "wb") as h:
        h.write(RLIB)
    with open(os.path.join(d, "libdominio.d"), "w") as h:
        h.write("%s/libdominio.rlib: crates/dominio/src/lib.rs\n" % d)
    with open("/runner/caso.json") as h:
        caso = json.load(h)
    for nombre, fuente, *modo in caso.get("binarios", {}).get(triple, []):
        destino = os.path.join(d, nombre)
        if fuente in caso.get("sin_compilar", {}):
            with open(destino, "w") as h:
                h.write(caso["sin_compilar"][fuente])
        else:
            shutil.copyfile("/opt/falsos/" + fuente, destino)
        os.chmod(destino, modo[0] if modo else 0o755)
    registrar("cargo", {"orden": "zigbuild", "target": target, "dir": d, "cwd": os.getcwd()})

args = sys.argv[1:]
if args and args[0].startswith("+"):
    args = args[1:]
if args and args[0] == "zigbuild":
    compilar(args[1:]); sys.exit(0)
if args and args[0] in ("install", "binstall"):
    registrar("cargo", {"orden": args[0], "args": args}); sys.exit(0)
os.execv("/usr/local/cargo/bin/cargo", ["/usr/local/cargo/bin/cargo"] + sys.argv[1:])
''',
    "rustup": _COMUN + r'''
registrar("rustup", {"args": sys.argv[1:]})
''',
    "pip": _COMUN + r'''
registrar("pip", {"args": sys.argv[1:]})
''',
    "apt-get": _COMUN + r'''
registrar("apt", {"args": sys.argv[1:]})
''',
    "python3": _COMUN + r'''
a = sys.argv[1:]
if a[:2] == ["-m", "pip"]:
    registrar("pip", {"args": a}); sys.exit(0)
os.execv("/usr/bin/python3", ["/usr/bin/python3"] + a)
''',
    "sudo": _COMUN + r'''
a = sys.argv[1:]
while a and a[0].startswith("-"):
    a = a[2:] if a[0] in ("-u", "-g") else a[1:]
if not a:
    sys.exit(0)
os.execvp(a[0], a)
''',
    "gh": _COMUN + r'''
a = sys.argv[1:]
CON_VALOR = {"-t", "--title", "-n", "--notes", "-F", "--notes-file", "--target", "-R", "--repo",
             "--discussion-category", "--notes-start-tag", "-A", "--clobber-unused"}
if a[:2] in (["release", "create"], ["release", "upload"]):
    pos, i = [], 2
    while i < len(a):
        x = a[i]
        if x in CON_VALOR:
            i += 2; continue
        if x.startswith("-"):
            i += 1; continue
        pos.append(x); i += 1
    tag, activos = (pos[0] if pos else ""), pos[1:]
    os.makedirs("/runner/publicado", exist_ok=True)
    nombres = []
    for f in activos:
        f = f.split("#", 1)[0]
        if not os.path.isfile(f):
            print("gh (ensayo): no existe el asset %s" % f, file=sys.stderr); sys.exit(1)
        destino = os.path.join("/runner/publicado", os.path.basename(f))
        if os.path.exists(destino) and a[1] == "create":
            print("gh (ensayo): asset repetido %s" % f, file=sys.stderr); sys.exit(1)
        shutil.copyfile(f, destino)
        nombres.append(os.path.basename(f))
    registrar("gh", {"orden": "release " + a[1], "tag": tag, "activos": nombres, "args": a})
    sys.exit(0)
registrar("gh", {"orden": " ".join(a[:2]), "args": a})
if a[:2] == ["release", "view"]:
    print("release not found", file=sys.stderr); sys.exit(1)
''',
    "minisign": _COMUN + r'''
yo = os.path.realpath(__file__)
real = None
for d in os.environ.get("PATH", "").split(":"):
    c = os.path.join(d, "minisign")
    if os.path.isfile(c) and os.access(c, os.X_OK) and os.path.realpath(c) != yo:
        real = c; break
if real is None:
    print("minisign: no encontrado", file=sys.stderr); sys.exit(127)
args = sys.argv[1:]
p = subprocess.run([real] + args, close_fds=False)
reg = {"args": args, "rc": p.returncode, "cwd": os.getcwd(), "real": real}
banderas, opciones, k = set(), {}, 0
while k < len(args):
    t = args[k]
    if t.startswith("-") and len(t) > 1 and not t.startswith("--"):
        j = 1
        while j < len(t):
            if t[j] in "pPsxctm":
                v = t[j + 1:] or (args[k + 1] if k + 1 < len(args) else "")
                if not t[j + 1:]:
                    k += 1
                opciones.setdefault(t[j], v); break
            banderas.add(t[j]); j += 1
    k += 1
if p.returncode == 0 and "G" in banderas:
    pub = opciones.get("p") or "minisign.pub"
    sec = opciones.get("s") or os.path.expanduser("~/.minisign/minisign.key")
    for clave, f in (("pub", pub), ("sec", sec)):
        try:
            with open(f, encoding="utf-8") as h:
                reg[clave] = h.read()
        except OSError:
            pass
registrar("minisign", reg)
sys.exit(p.returncode)
''',
}
#: Envoltura de tar que solo se instala en los casos con avería: {"tipo", "programa", "otro"}.
TAR_CON_AVERIA = _COMUN + r'''
import gzip, io, re, tarfile

REAL = "/usr/bin/tar"
a = sys.argv[1:]

def crea(a):
    if "--create" in a:
        return True
    if any(x.startswith("-") and not x.startswith("--") and "c" in re.split("[CfTXbHVI]", x[1:])[0] for x in a):
        return True
    return bool(a) and re.fullmatch("[A-Za-z]+", a[0]) is not None and "c" in a[0]

def destino(a):
    for i, x in enumerate(a):
        if x.startswith("--file="):
            return x.split("=", 1)[1]
        corta = x.startswith("-") and not x.startswith("--") and x.endswith("f")
        if (corta or x == "--file" or (i == 0 and re.fullmatch("[A-Za-z]*f", x))) and i + 1 < len(a):
            return a[i + 1]
    return "-"

def averiar(datos, av):
    comprimido = datos[:2] == bytes([0x1F, 0x8B])
    crudo = gzip.decompress(datos) if comprimido else datos
    salida, hecho = io.BytesIO(), False
    with tarfile.open(fileobj=io.BytesIO(crudo), mode="r:") as t:
        ms = [(m, t.extractfile(m).read() if m.isreg() else None) for m in t.getmembers()]
    partes = [m.name.split("/") for m, _d in ms]
    if not any(p[-2:-1] == ["bin"] or p[-1] == "bin" for p in partes):
        return datos, False
    with tarfile.open(fileobj=salida, mode="w", format=tarfile.GNU_FORMAT) as n:
        for m, d in ms:
            if m.name.split("/")[-2:] == ["bin", av["programa"]]:
                hecho = True
                if av["tipo"] == "quitar":
                    continue
                if av["tipo"] == "sin-permiso":
                    m.mode &= ~0o111
                elif av["tipo"] == "vaciar":
                    d, m.size = b"", 0
                elif av["tipo"] == "otra-arquitectura":
                    d = open("/opt/falsos/x86_64-musl", "rb").read()
                    m.size = len(d)
                elif av["tipo"] == "enlace":
                    m.type, m.linkname, m.size, d = tarfile.SYMTYPE, av["otro"], 0, None
                elif av["tipo"] == "ajeno":
                    x = tarfile.TarInfo(m.name.rsplit("/", 1)[0] + "/" + av["otro"])
                    x.mode, x.mtime, x.size = m.mode, m.mtime, len(d)
                    n.addfile(x, io.BytesIO(d))
                else:
                    sys.exit("tar (ensayo): averia desconocida " + av["tipo"])
            n.addfile(m, io.BytesIO(d) if d is not None else None)
    if not hecho:
        return datos, False
    r = salida.getvalue()
    return (gzip.compress(r, mtime=0) if comprimido else r), True

if not crea(a):
    os.execv(REAL, [REAL] + a)
with open("/runner/caso.json") as h:
    av = json.load(h)["averia"]
f = destino(a)
p = subprocess.run([REAL] + a, stdout=subprocess.PIPE if f == "-" else None)
if p.returncode:
    sys.exit(p.returncode)
if f == "-":
    datos, hecho = averiar(p.stdout, av)
    sys.stdout.buffer.write(datos)
    sys.stdout.buffer.flush()
else:
    # -C y -f: tar abre el fichero de -f desde el directorio inicial.
    with open(f, "rb") as h:
        datos, hecho = averiar(h.read(), av)
    with open(f, "wb") as h:
        h.write(datos)
if hecho:
    registrar("averia", av)
'''

#: Alias que apuntan a la misma imitación.
ALIAS = {"cargo-zigbuild": None, "pip3": "pip", "apt": "apt-get", "python": "python3"}

#: cargo-zigbuild invocado directamente: `cargo-zigbuild zigbuild ...` o `cargo-zigbuild build ...`.
IMITACIONES["cargo-zigbuild"] = IMITACIONES["cargo"].replace(
    'if args and args[0] == "zigbuild":', 'if args and args[0] in ("zigbuild", "build"):')

PATH_BASE = "/usr/local/cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
SHA_FALSO = "1" * 40


# --------------------------------------------------------------------------------------------- resultado


class Resultado:
    def __init__(self):
        self.trabajos = {}
        self.log = []
        self.violaciones = []
        self.fallos = []  # pasos que fallaron, en orden: {"trabajo", "indice", "paso" (el del YAML), "salida"}
        self.estado_pasos = []  # textos de GITHUB_ENV, GITHUB_OUTPUT y GITHUB_STEP_SUMMARY
        self.registros = {"gh": [], "minisign": [], "cargo": [], "pip": [], "apt": [], "rustup": [], "averia": []}
        self.dir = None

    @property
    def artefactos(self):
        return os.path.join(self.dir, "artefactos")

    @property
    def publicado(self):
        return os.path.join(self.dir, "publicado")

    def exito(self):
        return not self.violaciones and all(r != "failure" for r in self.trabajos.values())

    def texto_log(self, cola=6000):
        t = "\n".join(self.log)
        return t[-cola:]

    def primer_fallo(self):
        """El primer paso que falló en el run, o None: es la causa; lo que venga después es consecuencia."""
        return self.fallos[0] if self.fallos else None

    def publicaciones(self):
        return [g for g in self.registros["gh"] if g.get("orden", "").startswith("release ")]


# --------------------------------------------------------------------------------------------- ensayo


def _escribir(p, texto):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="") as h:
        h.write(texto)


def cambiar_version(arbol, version):
    """Pone [workspace.package].version (y la de los paquetes del workspace en Cargo.lock) en una copia."""
    p = os.path.join(arbol, "Cargo.toml")
    texto = T1.leer(p)
    seccion, salida = "", []
    for l in texto.split("\n"):
        s = l.strip()
        if s.startswith("["):
            seccion = s
        if seccion == "[workspace.package]" and re.match(r"^version\s*=", s):
            l = 'version = "%s"' % version
        salida.append(l)
    _escribir(p, "\n".join(salida))
    lock = os.path.join(arbol, "Cargo.lock")
    if os.path.isfile(lock):
        bloques = T1.leer(lock).split("[[package]]")
        nuevos = [bloques[0]]
        for b in bloques[1:]:
            if "\nsource = " not in b:
                b = re.sub(r'(?m)^version = "[^"]*"$', 'version = "%s"' % version, b, count=1)
            nuevos.append(b)
        _escribir(lock, "[[package]]".join(nuevos))


class Ensayo:
    """Un run simulado de release.yml.

    contexto: 'main', 'tag' o 'pr'. version: la de Cargo.toml en la copia (None: la del árbol). tag: nombre del tag
    (solo en 'tag'). binarios: {triple: [(nombre, falso[, modo])]} que deja `cargo zigbuild` (modo 0o755 si no se da).
    secreto: texto de la clave secreta efímera (solo llega a environment release en 'tag'). clave_publica: texto que
    sustituye a deploy/minisign.pub en la copia. averia: {"tipo", "programa", "otro"} que se inyecta al crear el tar.
    """

    def __init__(self, release, contexto, version=None, tag=None, binarios=None, secreto=None, clave_publica=None,
                 averia=None):
        self.r = release
        self.c = contexto
        self.version = version
        self.tag = tag
        self.binarios = binarios or {}
        self.secreto = secreto
        self.clave_publica = clave_publica
        self.averia = averia
        self.res = Resultado()
        self.salidas = {}

    # --- preparación

    def _preparar(self):
        self.res.dir = tempfile.mkdtemp(prefix="vanaheim-t002-")
        self.arbol = os.path.join(self.res.dir, "arbol")
        shutil.copytree(A.raiz(), self.arbol, ignore=shutil.ignore_patterns("target", ".git", "__pycache__"))
        if self.version:
            cambiar_version(self.arbol, self.version)
        if self.clave_publica is not None:
            _escribir(os.path.join(self.arbol, *A.CLAVE_PUBLICA), self.clave_publica)
        self.runner = os.path.join(self.res.dir, "runner")
        _escribir(os.path.join(self.runner, "lanzar.py"), LANZADOR)
        _escribir(os.path.join(self.runner, "caso.json"),
                  json.dumps({"binarios": self.binarios, "sin_compilar": SIN_COMPILAR, "averia": self.averia}))
        if self.averia:
            _escribir(os.path.join(self.runner, "imitaciones", "tar"), TAR_CON_AVERIA)
        for nombre, codigo in IMITACIONES.items():
            _escribir(os.path.join(self.runner, "imitaciones", nombre), codigo)
        for alias, destino in ALIAS.items():
            if destino:
                _escribir(os.path.join(self.runner, "imitaciones", alias), IMITACIONES[destino])
        os.makedirs(self.res.artefactos)
        os.makedirs(self.res.publicado)
        v = self.version or A.version_cargo() or "0.0.0"
        if self.c == "tag":
            self.github = {"event_name": "push", "ref": "refs/tags/" + self.tag, "ref_name": self.tag,
                           "ref_type": "tag", "base_ref": "", "head_ref": ""}
        else:
            self.github = {k: x.format(v=v) for k, x in A.CONTEXTOS[self.c].items()}
        self.github.update(repository="higerotech/vanaheim", repository_owner="higerotech", sha=SHA_FALSO,
                           workspace="/src", token="ghs_ensayo", run_id="1", run_number="1", actor="ensayo",
                           server_url="https://github.com", event={})

    # --- contextos

    def _raiz(self, jid, env, fila, pasos=None, estado=None, needs=None):
        r = A.Ctx(None)
        g = A.Ctx(None, self.github)
        g["job"] = jid
        r["github"] = g
        r["env"] = A.Ctx("", env)
        r["matrix"] = A.Ctx(None, fila)
        r["runner"] = A.Ctx(None, {"temp": "/runner/temp", "os": "Linux", "arch": "X64", "name": "ensayo",
                                   "tool_cache": "/opt/hostedtoolcache"})
        con_secreto = self.c == "tag" and (self.r.entorno_de(jid) or "").lower() == A.ENTORNO_RELEASE
        r["secrets"] = A.Ctx("", {"GITHUB_TOKEN": "ghs_ensayo", A.SECRETO: (self.secreto or "") if con_secreto else ""})
        r["vars"] = A.Ctx("")
        r["inputs"] = A.Ctx(None)
        r["steps"] = A.Ctx(None, pasos or {})
        r["needs"] = A.Ctx(None, needs or {})
        r["strategy"] = A.Ctx(None)
        r["job"] = A.Ctx(None, {"status": "success"})
        r["__estado__"] = estado or {"success": True, "failure": False, "always": True, "cancelled": False}
        return r

    def _sustituir(self, texto, raiz_ctx, donde):
        try:
            return A.sustituir_expresiones(texto, raiz_ctx)
        except A.ErrorExpresion as e:
            raise RuntimeError("%s: %s (el ensayo no sabe resolverla)" % (donde, e))

    # --- docker

    def _docker(self, *args, entrada=None, timeout=600):
        return T1.ejecutar([T1.docker_exe()] + list(args), entrada=entrada, timeout=timeout)

    def _exec(self, nombre, orden, timeout=600):
        return self._docker("exec", "-i", nombre, "sh", "-s", entrada="set -e\n" + orden + "\n", timeout=timeout)

    def _lanzar(self, nombre, datos, timeout=900):
        return self._docker("exec", "-i", nombre, "/usr/bin/python3", "/runner/lanzar.py", entrada=json.dumps(datos),
                            timeout=timeout)

    # --- run

    def ejecutar(self):
        self._preparar()
        hechos = {}
        pendientes = list(self.r.jobs)
        while pendientes:
            listos = [j for j in pendientes if all(n in hechos or n not in self.r.jobs for n in self.r.necesita(j))]
            if not listos:
                self.res.violaciones.append("ciclo en needs: %s" % pendientes)
                break
            for jid in listos:
                pendientes.remove(jid)
                hechos[jid] = self._trabajo(jid)
                self.res.trabajos[jid] = hechos[jid]
        return self.res

    def _trabajo(self, jid):
        job = self.r.jobs[jid]
        needs = {}
        for n in self.r.necesita(jid):
            needs[n] = A.Ctx(None, {"result": self.res.trabajos.get(n, "skipped"),
                                    "outputs": A.Ctx(None, self.salidas.get(n, {}))})
        resultados = [x["result"] for x in needs.values()]
        estado = {"success": all(x == "success" for x in resultados), "failure": any(x == "failure" for x in resultados),
                  "always": True, "cancelled": False}
        if not self.r.dispara(self.c if self.c != "tag" else "tag"):
            return "skipped"
        try:
            corre = A.evaluar_condicion(job.get("if"), self._raiz(jid, T1.entorno(self.r.wf), {}, estado=estado,
                                                                  needs=needs))
        except A.ErrorExpresion as e:
            raise RuntimeError("trabajo '%s': %s" % (jid, e))
        if not corre:
            self.res.log.append("== trabajo '%s': se omite (if/needs)" % jid)
            return "skipped"
        if (self.r.entorno_de(jid) or "").lower() == A.ENTORNO_RELEASE and self.c != "tag":
            self.res.violaciones.append("el trabajo '%s' usa el environment release en %s; el environment solo admite "
                                        "tags v*" % (jid, A.NOMBRE_CONTEXTO[self.c]))
            return "failure"
        resultado = "success"
        for fila in A.filas(job):
            if self._fila(jid, job, fila, needs) != "success":
                resultado = "failure"
        return resultado

    def _fila(self, jid, job, fila, needs):
        nombre = "vanaheim-t002-" + uuid.uuid4().hex[:10]
        rc, out = self._docker("run", "-d", "--rm", "--name", nombre, imagen(), "sleep", "infinity", timeout=120)
        if rc != 0:
            raise RuntimeError("no arrancó el contenedor: %s" % out[-800:])
        try:
            for origen, destino in ((self.arbol, "/runner-arbol"), (self.runner, "/runner")):
                rc, out = self._docker("cp", origen, "%s:%s" % (nombre, destino), timeout=300)
                if rc != 0:
                    raise RuntimeError("docker cp falló: %s" % out[-800:])
            rc, out = self._exec(nombre, "chmod 755 /runner/imitaciones/* /runner/lanzar.py; "
                                         "mkdir -p /src /runner/temp /runner/registro /runner/publicado")
            if rc != 0:
                raise RuntimeError("no se pudo preparar /runner: %s" % out[-800:])
            return self._pasos(nombre, jid, job, fila, needs)
        finally:
            self._recoger(nombre)
            self._docker("rm", "-f", nombre, timeout=120)

    def _recoger(self, nombre):
        tmp = os.path.join(self.res.dir, "recogida-" + nombre)
        os.makedirs(tmp, exist_ok=True)
        for sub in ("registro", "publicado"):
            self._docker("cp", "%s:/runner/%s" % (nombre, sub), os.path.join(tmp, sub), timeout=300)
        reg = os.path.join(tmp, "registro")
        if os.path.isdir(reg):
            for f in sorted(os.listdir(reg)):
                clave = f.rsplit(".", 1)[0]
                for l in T1.leer(os.path.join(reg, f)).splitlines():
                    if l.strip():
                        self.res.registros.setdefault(clave, []).append(json.loads(l))
        pub = os.path.join(tmp, "publicado")
        if os.path.isdir(pub):
            for f in os.listdir(pub):
                shutil.copyfile(os.path.join(pub, f), os.path.join(self.res.publicado, f))
        shutil.rmtree(tmp, ignore_errors=True)

    def _pasos(self, nombre, jid, job, fila, needs):
        env_base = {}
        raiz0 = self._raiz(jid, {}, fila, needs=needs)
        for k, v in T1.entorno(self.r.wf).items():
            env_base[k] = self._sustituir(v, raiz0, "env del workflow")
        for k, v in T1.entorno(job).items():
            env_base[k] = self._sustituir(v, self._raiz(jid, env_base, fila, needs=needs), "env del trabajo '%s'" % jid)
        env_github, caminos, pasos_ctx, fallo = {}, [], {}, False
        defaults = ((self.r.wf.get("defaults") or {}).get("run") or {})
        defaults_job = ((job.get("defaults") or {}).get("run") or {})
        for i, paso in enumerate(T1.pasos(job)):
            donde = "trabajo '%s'%s, paso %d '%s'" % (jid, (" %s" % fila) if fila else "", i + 1,
                                                      paso.get("name") or paso.get("uses") or "")
            env = dict(env_base)
            env.update(env_github)
            estado = {"success": not fallo, "failure": fallo, "always": True, "cancelled": False}
            raiz_ctx = self._raiz(jid, env, fila, pasos_ctx, estado, needs)
            for k, v in (paso.get("env") or {}).items() if isinstance(paso.get("env"), dict) else []:
                env[str(k)] = self._sustituir(T1.a_texto(v), raiz_ctx, donde)
            raiz_ctx = self._raiz(jid, env, fila, pasos_ctx, estado, needs)
            try:
                corre = A.evaluar_condicion(paso.get("if"), raiz_ctx)
            except A.ErrorExpresion as e:
                raise RuntimeError("%s: %s" % (donde, e))
            pid = str(paso.get("id") or "")
            if not corre:
                if pid:
                    pasos_ctx[pid] = A.Ctx(None, {"outputs": A.Ctx(None), "outcome": "skipped", "conclusion": "skipped"})
                continue
            con = {str(k): self._sustituir(T1.a_texto(v), raiz_ctx, donde)
                   for k, v in (paso.get("with") or {}).items()} if isinstance(paso.get("with"), dict) else {}
            salidas, ok, salida = {}, True, ""
            if paso.get("uses"):
                ok = self._accion(nombre, jid, donde, str(paso["uses"]), con)
            elif isinstance(paso.get("run"), str):
                guion = self._sustituir(paso["run"], raiz_ctx, donde)
                shell = str(paso.get("shell") or defaults_job.get("shell") or defaults.get("shell") or "bash")
                wd = paso.get("working-directory") or defaults_job.get("working-directory") or defaults.get("working-directory")
                cwd = "/src" if not wd else (wd if str(wd).startswith("/") else "/src/" + str(wd))
                env_paso = {"CI": "true", "GITHUB_ACTIONS": "true", "GITHUB_WORKSPACE": "/src", "HOME": "/root",
                            "GITHUB_EVENT_NAME": self.github["event_name"], "GITHUB_REF": self.github["ref"],
                            "GITHUB_REF_NAME": self.github["ref_name"], "GITHUB_REF_TYPE": self.github["ref_type"],
                            "GITHUB_SHA": SHA_FALSO, "GITHUB_REPOSITORY": "higerotech/vanaheim",
                            "GITHUB_REPOSITORY_OWNER": "higerotech", "GITHUB_RUN_ID": "1", "GITHUB_JOB": jid,
                            "GITHUB_HEAD_REF": self.github["head_ref"], "GITHUB_BASE_REF": self.github["base_ref"],
                            "GITHUB_SERVER_URL": "https://github.com", "RUNNER_TEMP": "/runner/temp",
                            "RUNNER_OS": "Linux", "RUNNER_ARCH": "X64", "ENSAYO_TRABAJO": jid,
                            "PATH": ":".join(["/runner/imitaciones"] + caminos[::-1] + [PATH_BASE])}
                env_paso.update(env)
                rc, out = self._lanzar(nombre, {"modo": "paso", "n": i, "guion": guion, "shell": shell, "cwd": cwd,
                                                "env": env_paso, "trabajo": jid})
                pos = out.rfind("@@ENSAYO@@")
                if pos < 0:
                    self.res.log.append("== %s: el lanzador no devolvió estado (rc=%d)\n%s" % (donde, rc, out[-3000:]))
                    ok = False
                else:
                    datos = json.loads(out[pos + len("@@ENSAYO@@"):].strip().splitlines()[0])
                    self.res.log.append("== %s (rc=%d)\n%s" % (donde, datos["rc"], out[:pos].rstrip()))
                    self.res.estado_pasos += [datos["env"], datos["output"], datos["summary"]]
                    env_github.update(_leer_fichero_de_variables(datos["env"]))
                    caminos += [l.strip() for l in datos["path"].splitlines() if l.strip()]
                    salidas = _leer_fichero_de_variables(datos["output"])
                    ok, salida = datos["rc"] == 0, out[:pos]
            if pid:
                pasos_ctx[pid] = A.Ctx(None, {"outputs": A.Ctx(None, salidas), "outcome": "success" if ok else "failure",
                                              "conclusion": "success" if ok else "failure"})
            if not ok:
                fallo = True
                self.res.fallos.append({"trabajo": jid, "indice": i, "paso": paso, "salida": salida})
        raiz_fin = self._raiz(jid, env_base, fila, pasos_ctx, None, needs)
        outs = job.get("outputs") if isinstance(job.get("outputs"), dict) else {}
        self.salidas[jid] = {str(k): self._sustituir(T1.a_texto(v), raiz_fin, "outputs del trabajo '%s'" % jid)
                             for k, v in outs.items()}
        return "failure" if fallo else "success"

    def _accion(self, nombre, jid, donde, uses, con):
        accion = uses.split("@", 1)[0].lower()
        if accion == "actions/checkout":
            orden = ("cp -a /runner-arbol/. /src/ && cd /src && git init -q && git add -A && "
                     "git -c user.email=ensayo@example.invalid -c user.name=ensayo commit -q -m ensayo")
            if self.c == "tag":
                orden += " && git tag %s" % self.tag
            rc, out = self._exec(nombre, orden)
            self.res.log.append("== %s: checkout emulado (rc=%d) %s" % (donde, rc, out[-500:]))
            return rc == 0
        if accion == A.ACCION_SUBIR:
            return self._subir(nombre, donde, con)
        if accion == A.ACCION_BAJAR:
            return self._bajar(nombre, donde, con)
        self.res.log.append("== %s: acción %s no emulada; se omite" % (donde, uses))
        return True

    def _subir(self, nombre, donde, con):
        nombre_art = con.get("name") or "artifact"
        patrones = [l.strip() for l in (con.get("path") or "").splitlines() if l.strip()]
        rc, out = self._lanzar(nombre, {"modo": "buscar", "base": "/src", "patrones": patrones})
        try:
            hallado = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            self.res.log.append("== %s: upload-artifact no pudo buscar: %s" % (donde, out[-500:]))
            return False
        ficheros = hallado["ficheros"]
        destino = os.path.join(self.res.artefactos, nombre_art)
        if os.path.exists(destino):
            self.res.log.append("== %s: ya existe un artefacto '%s' (upload-artifact falla)" % (donde, nombre_art))
            return False
        if not ficheros:
            si_no = (con.get("if-no-files-found") or "warn").lower()
            self.res.log.append("== %s: upload-artifact '%s' sin ficheros (%s)" % (donde, nombre_art, si_no))
            return si_no != "error"
        raiz_art = os.path.commonpath(hallado["raices"]) if hallado["raices"] else "/"
        os.makedirs(destino)
        for f in ficheros:
            relativo = os.path.relpath(f, raiz_art)
            if relativo.startswith(".."):
                relativo = os.path.basename(f)
            local = os.path.join(destino, *relativo.split("/"))
            os.makedirs(os.path.dirname(local), exist_ok=True)
            rc, out = self._docker("cp", "%s:%s" % (nombre, f), local, timeout=300)
            if rc != 0:
                self.res.log.append("== %s: no se pudo copiar %s: %s" % (donde, f, out[-300:]))
                return False
        self.res.log.append("== %s: upload-artifact '%s': %s" % (donde, nombre_art, [os.path.relpath(f, raiz_art)
                                                                                    for f in ficheros]))
        return True

    def _bajar(self, nombre, donde, con):
        ruta_dest = con.get("path") or "/src"
        if not ruta_dest.startswith("/"):
            ruta_dest = "/src/" + ruta_dest
        disponibles = sorted(os.listdir(self.res.artefactos))
        if con.get("name"):
            nombres = [con["name"]]
            if con["name"] not in disponibles:
                self.res.log.append("== %s: no existe el artefacto '%s'" % (donde, con["name"]))
                return False
        else:
            patron = con.get("pattern") or "*"
            nombres = [n for n in disponibles if fnmatch.fnmatchcase(n, patron)]
        juntar = bool(con.get("name")) or str(con.get("merge-multiple") or "").lower() == "true"
        for n in nombres:
            destino = ruta_dest if juntar else ruta_dest.rstrip("/") + "/" + n
            rc, out = self._exec(nombre, "mkdir -p '%s'" % destino)
            rc2, out2 = self._docker("cp", os.path.join(self.res.artefactos, n) + os.sep + ".", "%s:%s" % (nombre, destino),
                                     timeout=300)
            if rc != 0 or rc2 != 0:
                self.res.log.append("== %s: download-artifact falló: %s %s" % (donde, out[-300:], out2[-300:]))
                return False
        self.res.log.append("== %s: download-artifact %s -> %s" % (donde, nombres, ruta_dest))
        return True

    def limpiar(self):
        if self.res.dir:
            shutil.rmtree(self.res.dir, ignore_errors=True)


def _leer_fichero_de_variables(texto):
    """KEY=VALUE y KEY<<DELIM ... DELIM, como GITHUB_ENV y GITHUB_OUTPUT."""
    res, lineas, i = {}, texto.split("\n"), 0
    while i < len(lineas):
        l = lineas[i]
        m = re.match(r"^([^=<\s]+)<<(.+)$", l)
        if m:
            fin, valor, i = m.group(2), [], i + 1
            while i < len(lineas) and lineas[i] != fin:
                valor.append(lineas[i])
                i += 1
            res[m.group(1)] = "\n".join(valor)
        elif "=" in l:
            k, v = l.split("=", 1)
            res[k] = v
        i += 1
    return res


# --------------------------------------------------------------------------------------------- utilidades


def contenedor_auxiliar(ficheros, orden, timeout=300):
    """Copia {nombre: bytes} a /v de un contenedor de la imagen y ejecuta `orden` allí. Devuelve (rc, salida)."""
    nombre = "vanaheim-t002-aux-" + uuid.uuid4().hex[:8]
    tmp = tempfile.mkdtemp(prefix="vanaheim-t002-aux-")
    try:
        d = os.path.join(tmp, "v")
        os.makedirs(d)
        for n, contenido in ficheros.items():
            with open(os.path.join(d, n), "wb") as h:
                h.write(contenido)
        rc, out = T1.ejecutar([T1.docker_exe(), "run", "-d", "--rm", "--name", nombre, imagen(), "sleep", "infinity"],
                              timeout=120)
        if rc != 0:
            raise RuntimeError("no arrancó el contenedor auxiliar: %s" % out[-500:])
        try:
            rc, out = T1.ejecutar([T1.docker_exe(), "cp", d, "%s:/v" % nombre], timeout=120)
            if rc != 0:
                raise RuntimeError("docker cp falló: %s" % out[-500:])
            return T1.ejecutar([T1.docker_exe(), "exec", "-i", nombre, "sh", "-s"], entrada="cd /v\n" + orden + "\n",
                               timeout=timeout)
        finally:
            T1.ejecutar([T1.docker_exe(), "rm", "-f", nombre], timeout=120)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def generar_clave_efimera():
    """(pública, secreta) de una clave minisign Ed25519 sin contraseña, generada en un contenedor. La secreta solo
    vive en memoria y en los temporales del ensayo, que se borran."""
    rc, out = contenedor_auxiliar({}, "minisign -G -W -p /tmp/p -s /tmp/s >/dev/null && cat /tmp/p && echo @@@ && cat /tmp/s")
    if rc != 0 or "@@@" not in out:
        raise RuntimeError("no se pudo generar la clave efímera (rc=%d)" % rc)
    pub, sec = out.split("@@@", 1)
    return pub.strip() + "\n", sec.strip() + "\n"


def contenido_de_ficheros(directorio):
    """{ruta relativa: bytes} de todos los ficheros, con el contenido de cada miembro de los .tar.gz."""
    import tarfile
    res = {}
    for d, _s, fs in os.walk(directorio):
        for f in fs:
            p = os.path.join(d, f)
            relativo = os.path.relpath(p, directorio).replace(os.sep, "/")
            with open(p, "rb") as h:
                res[relativo] = h.read()
            if f.endswith((".tar.gz", ".tgz")):
                try:
                    with tarfile.open(p, "r:gz") as t:
                        for m in t.getmembers():
                            if m.isfile():
                                res[relativo + "!" + m.name] = t.extractfile(m).read()
                except (tarfile.TarError, OSError, EOFError):
                    pass
    return res


def miembros(p):
    import tarfile
    with tarfile.open(p, "r:gz") as t:
        return [(m.name, m.mode, m.isfile()) for m in t.getmembers()]


def programas_del_tar(p):
    """{nombre: descripción} de lo que hay en bin/ del paquete (sin directorios). La descripción es "ok" si es un
    fichero normal, ejecutable, no vacío y ELF de 64 bits para ARM (X1 2026-12-28, regla 3); si no, el motivo."""
    import tarfile
    res = {}
    with tarfile.open(p, "r:gz") as t:
        for m in t.getmembers():
            partes = [x for x in m.name.split("/") if x not in ("", ".")]
            if len(partes) < 2 or partes[0] != "bin" or m.isdir():
                continue
            nombre = "/".join(partes[1:])
            if nombre in res:
                res[nombre] = "repetido"
                continue
            if not m.isreg():
                res[nombre] = "no es un fichero normal"
                continue
            cabecera = t.extractfile(m).read(20)
            if not m.mode & 0o100:
                res[nombre] = "sin permiso de ejecución (%o)" % m.mode
            elif m.size == 0:
                res[nombre] = "vacío"
            elif cabecera[:6] != b"\x7fELF\x02\x01" or int.from_bytes(cabecera[18:20], "little") != A.EM_AARCH64:
                res[nombre] = "no es un ELF de 64 bits para ARM"
            else:
                res[nombre] = "ok"
    return res


def sha256(p):
    with open(p, "rb") as h:
        return hashlib.sha256(h.read()).hexdigest()


class CasoConDockerT002(unittest.TestCase):
    """Base del nivel 2: la imagen se construye una vez por clase.

    - VANAHEIM_SIN_DOCKER=1 -> skip explícito de toda la clase.
    - Faltan entregables -> cada prueba falla con «falta ...».
    - Docker no disponible o la imagen no se construye -> cada prueba falla con la causa.
    """

    motivo = None
    r = None
    necesita = (A.RELEASE,)

    @classmethod
    def setUpClass(cls):
        if T1.sin_docker_pedido():
            raise unittest.SkipTest("VANAHEIM_SIN_DOCKER=1: se omiten a propósito las pruebas que necesitan Docker")
        faltan = [A.ruta(*p) for p in cls.necesita if not os.path.exists(A.ruta(*p))]
        if faltan:
            cls.motivo = A.falta(*faltan)
            return
        try:
            cls.r = A.Release()
        except AssertionError as e:
            cls.motivo = str(e)
            return
        ok, detalle = T1.docker_disponible()
        if not ok:
            cls.motivo = ("Docker no está disponible (%s). Estas pruebas lo necesitan; para omitirlas a propósito fija "
                          "VANAHEIM_SIN_DOCKER=1." % detalle)
            return
        try:
            construir_imagen()
        except RuntimeError as e:
            cls.motivo = str(e)

    def setUp(self):
        if self.motivo:
            self.fail(self.motivo)

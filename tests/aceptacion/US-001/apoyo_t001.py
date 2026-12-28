"""Apoyo común de las pruebas de aceptación protegidas de T-001 (HIG-271).

T-001: workspace de Rust con el crate `dominio`, Cargo.lock versionado, AGENTS.md, el CI (.github/workflows/ci.yml)
y deny.toml. Este módulo contiene:

- el ORÁCULO: lo que exigen las fuentes, con el origen de cada valor;
- lectores de TOML (tomllib), YAML (pyyaml) y código Rust (sin comentarios ni literales);
- un analizador mínimo del workflow de GitHub Actions (disparadores, permisos, `uses:`, órdenes de `run:` con la
  matriz y el entorno resueltos);
- el manejo del contenedor Docker con la imagen oficial de Rust para el nivel ejecutable.

El oráculo sale de:

- docs/01-requirements/vanaheim.yaml: AC-006 (la suite de T-004 en el CI), RNF-105 (Cargo.lock, cargo deny y cargo
  audit en el CI), MU-009 y THR-016 (cadena de suministro) y dod_base (CI verde y determinista con fmt, clippy
  -D warnings, test y audit; gitleaks limpio; sin supresiones de lint sin justificar; ejemplos RFC 5737);
- ADR-0001 (cargo-zigbuild, targets aarch64-unknown-linux-gnu.2.36 y x86_64-unknown-linux-musl, Cargo.lock, deny y
  audit), architecture.md (principio 2: `dominio` sin E/S), threat-model.md (THR-016);
- la reformulación X1 de T-001, confirmada por Jeremi el 2026-12-25.

Nunca de una implementación: cuando se escribió no existía ninguna. Si un valor de aquí cambia, cambia el contrato:
lo valida el responsable (CP-2.1).

Variables de entorno (las mismas que T-004, más una):

- VANAHEIM_RAIZ: raíz del árbol que se comprueba (por defecto, la del repositorio). Debe ser un repositorio git.
- VANAHEIM_SIN_DOCKER=1: omite (skip explícito) las pruebas que necesitan Docker. Sin ella, si Docker falta, FALLAN.
- VANAHEIM_DOCKER: ejecutable de Docker (por defecto, "docker").
- VANAHEIM_IMAGEN_RUST: imagen base del nivel ejecutable (por defecto, "rust:1-bookworm").
"""

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unicodedata
import unittest
import uuid

try:
    import tomllib  # Python 3.11 o posterior
except ImportError:  # pragma: no cover
    tomllib = None

try:
    import yaml
except ImportError:  # pragma: no cover
    yaml = None

# --------------------------------------------------------------------------------------------- rutas

RAIZ_REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def raiz():
    return os.path.abspath(os.environ.get("VANAHEIM_RAIZ") or RAIZ_REPO)


def ruta(*partes):
    return os.path.join(raiz(), *partes)


def rel(p):
    """Ruta relativa a la raíz, con barras normales, para los mensajes."""
    return os.path.relpath(p, raiz()).replace(os.sep, "/")


def falta(*rutas):
    """Mensaje de fallo estándar por ausencia de ficheros."""
    return "falta " + ", ".join(rel(r) for r in rutas) + " (T-001 aún no implementada o fichero mal nombrado)"


# --------------------------------------------------------------------------------------------- oráculo

#: Ficheros que entrega T-001 (reformulación X1).
CARGO_TOML = ("Cargo.toml",)
CARGO_LOCK = ("Cargo.lock",)
DOMINIO = ("crates", "dominio")
AGENTS = ("AGENTS.md",)
CI = (".github", "workflows", "ci.yml")
DENY = ("deny.toml",)

#: Miembro obligatorio del workspace (X1, architecture.md principio 2).
MIEMBRO_DOMINIO = "crates/dominio"
EDICION = "2024"  # X1
#: La edición 2024 se estabilizó en Rust 1.85: una rust-version menor es incoherente con la edición.
RUST_MINIMA_EDICION_2024 = (1, 85)

#: Licencia del repositorio: LICENSE es la GPL-3.0. Los crates propios del workspace la declaran (w05). deny.toml la
#: admite SOLO para ellos: con `[licenses.private] ignore = true` y `publish = false` en cada crate propio, o con una
#: `[[licenses.exceptions]]` limitada a cada crate propio. Nunca en `[licenses] allow` (CP-2.1, Jeremi, 2026-12-25).
LICENCIAS_DEL_REPO = {"GPL-3.0-only", "GPL-3.0-or-later", "GPL-3.0"}

#: Licencias que una DEPENDENCIA puede tener: solo permisivas (CP-2.1, Jeremi, 2026-12-25). Es una lista CERRADA:
#: deny.toml puede admitir un subconjunto, nunca algo fuera de ella. Quedan fuera todas las copyleft (LGPL, MPL-2.0,
#: GPL de cualquier versión, también GPL-2.0-or-later, y AGPL) y además Apache-1.1, BSD-4-Clause, MPL-1.1, EPL, CDDL,
#: OpenSSL, SSPL, BUSL, CDLA, WTFPL y cualquier licencia propietaria.
LICENCIAS_PERMITIDAS_DEPENDENCIAS = {
    "0BSD", "Apache-2.0", "Apache-2.0 WITH LLVM-exception", "BSD-2-Clause", "BSD-3-Clause", "BSL-1.0",
    "CC0-1.0", "ISC", "MIT", "MIT-0", "NCSA", "Unicode-3.0", "Unicode-DFS-2016", "Unlicense", "Zlib",
}

#: Índices de crates.io que deny.toml puede admitir (X1: "solo crates.io como fuente").
REGISTROS_CRATES_IO = {"https://github.com/rust-lang/crates.io-index", "sparse+https://index.crates.io/"}
#: Base de datos de avisos admitida (RustSec, la de cargo audit).
BASES_DE_AVISOS = {"https://github.com/rustsec/advisory-db", "https://github.com/rustsec/advisory-db.git"}

#: Crates que hacen E/S y no pueden aparecer en `dominio` ni en su cierre de dependencias (architecture.md,
#: principio 2: la E/S queda en adaptadores en el borde: GPIO, ssh, HTTP, SQLite, serie y journald). Lista de
#: ejemplos, no exhaustiva; decisión del evaluador para CP-2.1.
CRATES_DE_E_S = {
    "tokio", "tokio-util", "async-std", "smol", "mio", "hyper", "reqwest", "ureq", "axum", "actix-web", "warp",
    "tower-http", "rusqlite", "libsqlite3-sys", "sqlx", "diesel", "gpiocdev", "gpio-cdev", "rppal", "sysfs_gpio",
    "serialport", "tokio-serial", "mio-serial", "socket2", "nix", "ssh2", "russh", "openssh", "thrussh",
    "libsystemd", "systemd", "sd-notify", "zbus", "dbus", "tracing-journald", "notify",
}
#: Módulos de std que son E/S (o leen el entorno del proceso): `dominio` no los usa. fs, net y process salen de
#: X1; env, os e io los añade el evaluador (leer variables de entorno, descriptores y flujos también es E/S).
MODULOS_STD_DE_E_S = ("fs", "net", "process", "env", "os", "io")

#: Targets de cargo-zigbuild (ADR-0001, decisión 1).
TARGETS = ("aarch64-unknown-linux-gnu.2.36", "x86_64-unknown-linux-musl")
#: Ramas en las que el CI corre en push (X1).
RAMAS_PUSH = ("develop", "main")
#: Suite protegida de T-004 (AC-006): orden exacta de X1.
SUITE_T004 = "tests/aceptacion/US-001/ejecutar_t004.py"
#: Nivel estático de esta suite, que el CI ejecuta con VANAHEIM_SIN_DOCKER=1 (CP-2.1, Jeremi, 2026-12-25).
SUITE_T001 = "tests/aceptacion/US-001/ejecutar_t001.py"

#: Órdenes del CI. Cada expresión reconoce el segmento de shell que lanza la herramienta (cargo +toolchain incluido).
ORDENES = {
    "fmt": r"\bcargo\s+(?:\+\S+\s+)?fmt\b",
    "clippy": r"\bcargo\s+(?:\+\S+\s+)?clippy\b",
    "test": r"\bcargo\s+(?:\+\S+\s+)?test\b",
    "deny": r"\bcargo(?:\s+(?:\+\S+\s+)?|-)deny\b",
    "audit": r"\bcargo(?:\s+(?:\+\S+\s+)?|-)audit\b",
    "zigbuild": r"\bcargo(?:\s+(?:\+\S+\s+)?|-)zigbuild\b",
    "gitleaks": r"(?:^|[\s/])gitleaks\s+(?:detect|git|dir|protect|stdin)\b",
    "t004": r"\bpython3?\s+(?:\./)?" + re.escape(SUITE_T004) + r"\b",
    "t001": r"\bpython3?\s+(?:\./)?" + re.escape(SUITE_T001) + r"\b",
}
_RE_INSTALACION = re.compile(r"\b(?:pip3?|pipx|uv\s+pip|uv\s+tool|cargo|apt-get|apt|brew|npm)\s+(?:install|binstall|add)\b")

#: Acciones que equivalen a una orden (si se usan, fijadas por SHA como todas).
ACCIONES_DENY = ("embarkstudios/cargo-deny-action",)
ACCIONES_AUDIT = ("rustsec/audit-check", "actions-rust-lang/audit")
ACCION_GITLEAKS_PROHIBIDA = "gitleaks/gitleaks-action"

#: Variables de entorno que fijan la toolchain de Rust.
VARIABLES_TOOLCHAIN = ("RUSTUP_TOOLCHAIN", "RUST_TOOLCHAIN", "RUST_VERSION", "TOOLCHAIN", "MSRV")

#: Expresiones de datos reales que no pueden aparecer (dod_base: sin datos reales de la casa; ejemplos RFC 5737).
#: IPv4 privadas completas (10/8, 172.16/12, 192.168/16) y direcciones MAC.
RE_IP_PRIVADA = re.compile(
    r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3})\b")
RE_MAC = re.compile(r"\b[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}\b")
#: Prefijo que AGENTS.md debe prohibir (X1). Se compone para no dejar la cadena literal en el repo.
PREFIJO_PRIVADO = "192." + "168."

# --------------------------------------------------------------------------------------------- lectores


def leer(p):
    with open(p, encoding="utf-8") as h:
        return h.read()


def exigir(*partes):
    """Ruta de un entregable; AssertionError con el mensaje estándar si no existe."""
    p = ruta(*partes)
    if not os.path.exists(p):
        raise AssertionError(falta(p))
    return p


def cargar_toml(*partes):
    if tomllib is None:
        raise AssertionError("entorno: estas pruebas necesitan Python 3.11 o posterior (tomllib)")
    p = exigir(*partes)
    try:
        with open(p, "rb") as h:
            return tomllib.load(h)
    except tomllib.TOMLDecodeError as e:
        raise AssertionError("%s no es TOML válido: %s" % (rel(p), e))


def cargar_yaml(*partes):
    if yaml is None:
        raise AssertionError("entorno: estas pruebas necesitan pyyaml (pip install pyyaml)")
    p = exigir(*partes)
    try:
        datos = yaml.safe_load(leer(p))
    except yaml.YAMLError as e:
        raise AssertionError("%s no es YAML válido: %s" % (rel(p), e))
    if not isinstance(datos, dict):
        raise AssertionError("%s no es un workflow (se esperaba un mapa en la raíz)" % rel(p))
    return datos


def normalizar_texto(t):
    """Minúsculas y sin acentos, para buscar reglas en prosa."""
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def git(*args):
    try:
        p = subprocess.run(["git", "-C", raiz()] + list(args), capture_output=True, timeout=60)
    except FileNotFoundError:
        return 127, "no se encuentra git"
    return p.returncode, (p.stdout + p.stderr).decode("utf-8", errors="replace")


# --------------------------------------------------------------------------------------------- Rust


def limpiar_rust(texto):
    """Sustituye comentarios (también los de documentación y los anidados) y el contenido de los literales de
    cadena y de carácter por espacios. Conserva los saltos de línea y la longitud."""
    res = list(texto)
    i, n = 0, len(texto)

    def borrar(a, b):
        for k in range(a, b):
            if res[k] != "\n":
                res[k] = " "

    while i < n:
        c = texto[i]
        if texto.startswith("//", i):
            j = texto.find("\n", i)
            j = n if j < 0 else j
            borrar(i, j)
            i = j
        elif texto.startswith("/*", i):
            prof, j = 1, i + 2
            while j < n and prof:
                if texto.startswith("/*", j):
                    prof, j = prof + 1, j + 2
                elif texto.startswith("*/", j):
                    prof, j = prof - 1, j + 2
                else:
                    j += 1
            borrar(i, j)
            i = j
        elif c == "r" and re.match(r'r#*"', texto[i:i + 300]) and (i == 0 or not (texto[i - 1].isalnum() or texto[i - 1] == "_")):
            m = re.match(r'r(#*)"', texto[i:])
            cierre = '"' + m.group(1)
            j = texto.find(cierre, i + len(m.group(0)))
            j = n if j < 0 else j + len(cierre)
            borrar(i + len(m.group(0)), max(i + len(m.group(0)), j - len(cierre)))
            i = j
        elif c == '"':
            j = i + 1
            while j < n and texto[j] != '"':
                j += 2 if texto[j] == "\\" else 1
            borrar(i + 1, min(j, n))
            i = j + 1
        elif c == "'":
            m = re.match(r"'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]+\}|.)|[^\\'\n])'", texto[i:])
            if m:
                borrar(i + 1, i + len(m.group(0)) - 1)
                i += len(m.group(0))
            else:
                i += 1  # lifetime o etiqueta
        else:
            i += 1
    return "".join(res)


def ficheros_rust(*partes):
    base = ruta(*partes)
    res = []
    for d, subdirs, fs in os.walk(base):
        subdirs[:] = [s for s in subdirs if s not in ("target", ".git")]
        res += [os.path.join(d, f) for f in sorted(fs) if f.endswith(".rs")]
    return sorted(res)


def tramo_equilibrado(texto, inicio, abre, cierra):
    """Desde texto[inicio] == abre, devuelve el índice justo detrás de su cierre."""
    prof = 0
    for k in range(inicio, len(texto)):
        if texto[k] == abre:
            prof += 1
        elif texto[k] == cierra:
            prof -= 1
            if prof == 0:
                return k + 1
    return len(texto)


def atributos(limpio):
    """[(pos, texto)] de todos los atributos #[...] y #![...] de un código ya limpio."""
    res = []
    for m in re.finditer(r"#!?\s*\[", limpio):
        a = m.end() - 1
        b = tramo_equilibrado(limpio, a, "[", "]")
        res.append((m.start(), limpio[m.start():b]))
    return res


def atributos_internos_iniciales(limpio):
    """Atributos internos (#![...]) que encabezan el fichero, antes del primer elemento."""
    res, i = [], 0
    while True:
        m = re.compile(r"\s*#!\s*\[").match(limpio, i)
        if not m:
            return res
        b = tramo_equilibrado(limpio, m.end() - 1, "[", "]")
        res.append(limpio[m.start():b].strip())
        i = b


def usos_std_de_e_s(limpio):
    """Módulos de E/S de std que aparecen en un código ya limpio: rutas std::x y grupos use std::{...}."""
    mods = "|".join(MODULOS_STD_DE_E_S)
    hallados = set(m.group(1) for m in re.finditer(r"\bstd\s*::\s*(%s)\b" % mods, limpio))
    for m in re.finditer(r"\bstd\s*::\s*\{", limpio):
        b = tramo_equilibrado(limpio, m.end() - 1, "{", "}")
        grupo = limpio[m.end() - 1:b]
        hallados |= set(x.group(1) for x in re.finditer(r"[{,]\s*(%s)\b" % mods, grupo))
    return hallados


# --------------------------------------------------------------------------------------------- Cargo


class Workspace:
    """Cargo.toml raíz y crates/dominio/Cargo.toml, con la herencia de [workspace.package] resuelta."""

    def __init__(self):
        self.raiz = cargar_toml(*CARGO_TOML)
        self.ws = self.raiz.get("workspace")
        if not isinstance(self.ws, dict):
            raise AssertionError("Cargo.toml no declara [workspace] (X1: workspace de Cargo con crates/dominio)")
        self.dominio = cargar_toml(*(DOMINIO + ("Cargo.toml",)))
        self.paquete = self.dominio.get("package") or {}

    def efectivo(self, campo):
        """Valor efectivo de un campo de [package] de dominio (resuelve `campo.workspace = true`)."""
        v = self.paquete.get(campo)
        if isinstance(v, dict) and v.get("workspace") is True:
            return (self.ws.get("package") or {}).get(campo)
        return v

    def miembros(self):
        return [str(m).strip().rstrip("/").replace("\\", "/") for m in self.ws.get("members") or []]

    def incluye_dominio(self):
        excl = [str(m).strip().rstrip("/") for m in self.ws.get("exclude") or []]
        if MIEMBRO_DOMINIO in excl:
            return False
        return any(m == MIEMBRO_DOMINIO or fnmatch.fnmatchcase(MIEMBRO_DOMINIO, m) for m in self.miembros())


def crates_propios():
    """{nombre: publish efectivo} de los crates del workspace (miembros, con los globs expandidos, y el paquete raíz
    si lo hay). publish efectivo resuelve `publish.workspace = true`; None si no se declara (publicable)."""
    import glob

    ws = Workspace()
    res = {}

    def publish_de(paquete):
        v = paquete.get("publish")
        if isinstance(v, dict) and v.get("workspace") is True:
            return (ws.ws.get("package") or {}).get("publish")
        return v

    if isinstance(ws.raiz.get("package"), dict):
        res[ws.raiz["package"].get("name")] = publish_de(ws.raiz["package"])
    excl = {str(m).strip().rstrip("/") for m in ws.ws.get("exclude") or []}
    for m in ws.miembros():
        for d in sorted(glob.glob(os.path.join(raiz(), *m.split("/")))):
            relativo = os.path.relpath(d, raiz()).replace(os.sep, "/")
            manif = os.path.join(d, "Cargo.toml")
            if relativo in excl or not os.path.isfile(manif):
                continue
            with open(manif, "rb") as h:
                paquete = (tomllib.load(h).get("package") or {})
            res[paquete.get("name")] = publish_de(paquete)
    return res


def nombre_de_excepcion(exc):
    """Nombre del crate de una [[licenses.exceptions]] (`crate` o `name`, sin la versión)."""
    n = str((exc or {}).get("crate") or (exc or {}).get("name") or "")
    return re.split(r"[@:\s]", n, maxsplit=1)[0]


def tablas_de_dependencias(manifiesto):
    """[(nombre_tabla, {crate: especificación})] de todas las tablas de dependencias, también por target."""
    res = []
    for clave in ("dependencies", "dev-dependencies", "build-dependencies"):
        if isinstance(manifiesto.get(clave), dict):
            res.append((clave, manifiesto[clave]))
    for t, cuerpo in (manifiesto.get("target") or {}).items():
        for clave in ("dependencies", "dev-dependencies", "build-dependencies"):
            if isinstance((cuerpo or {}).get(clave), dict):
                res.append(("target.%s.%s" % (t, clave), cuerpo[clave]))
    return res


def nombre_real(crate, espec):
    """Nombre en crates.io de una dependencia (tiene en cuenta `package = "..."`)."""
    if isinstance(espec, dict) and espec.get("package"):
        return str(espec["package"])
    return crate


def cierre_en_lock(lock, inicio):
    """Nombres de todos los paquetes alcanzables desde `inicio` en Cargo.lock (normales, de desarrollo y de build:
    el lock no los distingue)."""
    paquetes = lock.get("package") or []
    por_nombre = {}
    for p in paquetes:
        por_nombre.setdefault(p.get("name"), []).append(p)
    vistos, pendientes, nombres = set(), [p for p in por_nombre.get(inicio, [])], set()
    while pendientes:
        p = pendientes.pop()
        clave = (p.get("name"), p.get("version"))
        if clave in vistos:
            continue
        vistos.add(clave)
        nombres.add(p.get("name"))
        for d in p.get("dependencies") or []:
            partes = str(d).split()
            candidatos = por_nombre.get(partes[0], [])
            if len(partes) > 1:
                candidatos = [c for c in candidatos if c.get("version") == partes[1]] or candidatos
            pendientes.extend(candidatos)
    return nombres


def version_tupla(v):
    m = re.fullmatch(r"(\d+)\.(\d+)(?:\.(\d+))?", str(v).strip())
    if not m:
        return None
    return tuple(int(x) for x in m.groups() if x is not None)


# --------------------------------------------------------------------------------------------- workflow


def disparadores(wf):
    """{evento: configuración} del bloque `on:` (pyyaml lee la clave `on` como True)."""
    on = wf.get("on", wf.get(True))
    if isinstance(on, str):
        return {on: None}
    if isinstance(on, list):
        return {str(e): None for e in on}
    if isinstance(on, dict):
        return {str(k): v for k, v in on.items()}
    return {}


def coincide_rama(rama, patrones):
    for p in patrones or []:
        p = str(p)
        if p.startswith("!"):
            continue
        if p in ("*", "**") or fnmatch.fnmatchcase(rama, p):
            return True
    return False


def trabajos(wf):
    j = wf.get("jobs")
    return j if isinstance(j, dict) else {}


def pasos(job):
    s = job.get("steps") if isinstance(job, dict) else None
    return [p for p in s if isinstance(p, dict)] if isinstance(s, list) else []


def a_texto(v):
    if v is True:
        return "true"
    if v is False:
        return "false"
    return "" if v is None else str(v)


def entorno(*bloques):
    res = {}
    for b in bloques:
        e = b.get("env") if isinstance(b, dict) else None
        if isinstance(e, dict):
            res.update({str(k): a_texto(v) for k, v in e.items()})
    return res


def matriz(job):
    """{clave: [valores]} de strategy.matrix (los `include` se aplanan)."""
    m = ((job.get("strategy") or {}) if isinstance(job, dict) else {}).get("matrix")
    res = {}
    if not isinstance(m, dict):
        return res
    for k, v in m.items():
        if k == "include" and isinstance(v, list):
            for entrada in v:
                if isinstance(entrada, dict):
                    for kk, vv in entrada.items():
                        res.setdefault(str(kk), []).append(a_texto(vv) if not isinstance(vv, (list, dict)) else json.dumps(vv))
        elif k == "exclude":
            continue
        elif isinstance(v, list):
            res.setdefault(str(k), []).extend(a_texto(x) if not isinstance(x, (list, dict)) else json.dumps(x) for x in v)
        else:
            res.setdefault(str(k), []).append(a_texto(v))
    return res


_RE_EXPR = re.compile(r"\$\{\{\s*(matrix|env)\.([A-Za-z0-9_-]+)\s*\}\}")
_RE_VAR = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")


def expandir(texto, env, mat, limite=64):
    """Variantes de `texto` con ${{ matrix.x }}, ${{ env.X }}, $X y ${X} sustituidos (una por valor de matriz)."""
    variantes = [texto]
    for _ in range(4):
        cambio, nuevas = False, []
        for t in variantes:
            t2 = _RE_VAR.sub(lambda m: env.get(m.group(1) or m.group(2), m.group(0)), t)
            m = _RE_EXPR.search(t2)
            if not m:
                nuevas.append(t2)
                cambio = cambio or (t2 != t)
                continue
            cambio = True
            tipo, clave = m.groups()
            valores = (mat.get(clave) or [""]) if tipo == "matrix" else [env.get(clave, "")]
            for v in valores:
                nuevas.append(t2[:m.start()] + v + t2[m.end():])
        variantes = nuevas[:limite]
        if not cambio:
            break
    return variantes


def lineas_logicas(run):
    """Líneas de un `run:` con las continuaciones de barra invertida unidas."""
    unido = re.sub(r"\\[ \t]*\r?\n", " ", run)
    return [l.strip() for l in unido.splitlines() if l.strip() and not l.strip().startswith("#")]


def segmentos(linea):
    return [s.strip() for s in re.split(r"&&|\|\||;|\|", linea) if s.strip()]


def es_instalacion(seg):
    return bool(_RE_INSTALACION.search(seg))


class Orden:
    """Una línea lógica de un `run:` (o una acción equivalente), ya expandida."""

    def __init__(self, id_trabajo, trabajo, paso, linea, env, run, sintetica=False):
        self.id_trabajo = id_trabajo
        self.trabajo = trabajo
        self.paso = paso
        self.linea = linea
        self.env = env
        self.run = run
        self.sintetica = sintetica
        self.segmentos = segmentos(linea)

    def donde(self):
        nombre = self.paso.get("name") or self.paso.get("uses") or "paso sin nombre"
        return "trabajo '%s', paso '%s'" % (self.id_trabajo, nombre)


class Workflow:
    """ci.yml analizado: disparadores, permisos, `uses:` y órdenes."""

    def __init__(self):
        self.ruta = exigir(*CI)
        self.wf = cargar_yaml(*CI)
        self.ordenes = []
        for jid, job in trabajos(self.wf).items():
            if not isinstance(job, dict):
                continue
            mat = matriz(job)
            for paso in pasos(job):
                env = entorno(self.wf, job, paso)
                run = paso.get("run")
                if isinstance(run, str):
                    for variante in expandir(run, env, mat):
                        for linea in lineas_logicas(variante):
                            self.ordenes.append(Orden(jid, job, paso, linea, env, variante))
                uses = str(paso.get("uses") or "")
                accion = uses.split("@", 1)[0].lower()
                con = paso.get("with") if isinstance(paso.get("with"), dict) else {}
                if accion in ACCIONES_DENY:
                    texto = "cargo deny %s %s" % (a_texto(con.get("arguments")), a_texto(con.get("command")) or "check")
                    for v in expandir(texto, env, mat):
                        self.ordenes.append(Orden(jid, job, paso, v, env, v, sintetica=True))
                if accion in ACCIONES_AUDIT:
                    texto = "cargo audit" + (" --ignore %s" % a_texto(con.get("ignore")) if con.get("ignore") else "")
                    self.ordenes.append(Orden(jid, job, paso, texto, env, texto, sintetica=True))

    def segmentos_de(self, orden_id):
        """[(Orden, segmento)] de los segmentos que lanzan la herramienta (sin contar instalaciones)."""
        rx = re.compile(ORDENES[orden_id])
        res = []
        for o in self.ordenes:
            for s in o.segmentos:
                if rx.search(s) and not es_instalacion(s):
                    res.append((o, s))
        return res

    def usos(self):
        """[(dónde, uses)] de todos los `uses:` (pasos y workflows reutilizables)."""
        res = []
        for jid, job in trabajos(self.wf).items():
            if not isinstance(job, dict):
                continue
            if job.get("uses"):
                res.append(("trabajo '%s'" % jid, str(job["uses"])))
            for k, paso in enumerate(pasos(job)):
                if paso.get("uses"):
                    res.append(("trabajo '%s', paso %d" % (jid, k + 1), str(paso["uses"])))
        return res


def toolchains(w):
    """[(dónde, valor)] de cada toolchain de Rust que el workflow fija o instala."""
    res = []
    for jid, job in trabajos(w.wf).items():
        if not isinstance(job, dict):
            continue
        mat = matriz(job)
        cont = job.get("container")
        imagen = cont.get("image") if isinstance(cont, dict) else cont
        if isinstance(imagen, str) and re.match(r"^(?:docker\.io/(?:library/)?)?rust:", imagen):
            for v in expandir(imagen, entorno(w.wf, job), mat):
                res.append(("trabajo '%s', container" % jid, v.split(":", 1)[1].split("-")[0]))
        for paso in pasos(job):
            env = entorno(w.wf, job, paso)
            con = paso.get("with") if isinstance(paso.get("with"), dict) else {}
            if "toolchain" in con:
                for v in expandir(a_texto(con["toolchain"]), env, mat):
                    res.append(("trabajo '%s', with.toolchain" % jid, v))
            for var in VARIABLES_TOOLCHAIN:
                if var in (paso.get("env") or {}) or var in (job.get("env") or {}) or var in (w.wf.get("env") or {}):
                    for v in expandir(env.get(var, ""), env, mat):
                        res.append(("trabajo '%s', env %s" % (jid, var), v))
    for o in w.ordenes:
        for s in o.segmentos:
            for m in re.finditer(r"\brustup\s+(?:toolchain\s+install|install|default|override\s+set|update)\s+((?:-\S+\s+)*)([^\s-]\S*)", s):
                res.append((o.donde(), m.group(2)))
            for m in re.finditer(r"--toolchain[=\s]+(\S+)", s):
                res.append((o.donde(), m.group(1)))
            for m in re.finditer(r"\bcargo\s+\+(\S+)", s):
                res.append((o.donde(), m.group(1)))
    vistos, unicos = set(), []
    for d, v in res:
        v = v.strip().strip("'\"")
        if (d, v) not in vistos:
            vistos.add((d, v))
            unicos.append((d, v))
    return unicos


def targets_zigbuild(w):
    res = set()
    for _o, s in w.segmentos_de("zigbuild"):
        for m in re.finditer(r"--target(?:=|\s+)(\S+)", s):
            res.add(m.group(1).strip("'\""))
    return res


def volcado(obj):
    """Texto de un fragmento del workflow (sin comentarios), para búsquedas literales."""
    return json.dumps(obj, ensure_ascii=False, default=str)


def texto_de_trabajo(wf, job):
    """Los `run:` y los valores de env (del workflow, del trabajo y de sus pasos) de un trabajo, uno por línea."""
    partes = list(entorno(wf, job).values())
    for paso in pasos(job):
        partes += list(entorno(paso).values())
        if isinstance(paso.get("run"), str):
            partes.append(paso["run"])
        if isinstance(paso.get("with"), dict):
            partes += [a_texto(v) for v in paso["with"].values()]
    return "\n".join(partes)


def verdadero(v):
    if v is True:
        return True
    if isinstance(v, str) and v.strip():
        return v.strip().lower() not in ("false", "${{ false }}", "0")
    return False


# --------------------------------------------------------------------------------------------- Docker

IMAGEN_BASE = "rust:1-bookworm"

#: cargo-deny para el nivel ejecutable: binario oficial de la release, verificado por SHA-256. Las sumas se
#: comprobaron el 2026-12-25 por tres vías que coinciden: el fichero .sha256 publicado en la release, el `digest`
#: de la API de GitHub y sha256sum del fichero descargado.
CARGO_DENY_VERSION = "0.22.3"
CARGO_DENY_SHA256 = {
    "x86_64": "f035cdae94653ba549241b4ef9e442b35649e9f7f5c1ee462381571763a9ff8c",
    "aarch64": "7058ed596d0c395c793f8b9da2a5f9c1701bcf80988bead0e3774b30fc15b68d",
}


def imagen_base():
    return os.environ.get("VANAHEIM_IMAGEN_RUST") or IMAGEN_BASE


def dockerfile():
    v = CARGO_DENY_VERSION
    url = "https://github.com/EmbarkStudios/cargo-deny/releases/download/%s/cargo-deny-%s-$t.tar.gz" % (v, v)
    return (
        "FROM %s\n" % imagen_base()
        + "RUN rustup component add rustfmt clippy\n"
        + "RUN set -eu; arch=$(uname -m); case \"$arch\" in"
        + " x86_64) t=x86_64-unknown-linux-musl; s=%s;;" % CARGO_DENY_SHA256["x86_64"]
        + " aarch64) t=aarch64-unknown-linux-musl; s=%s;;" % CARGO_DENY_SHA256["aarch64"]
        + " *) echo \"arquitectura no soportada: $arch\"; exit 1;; esac;"
        + " curl -fsSL --proto '=https' --tlsv1.2 -o /tmp/cd.tar.gz \"%s\";" % url
        + " echo \"$s  /tmp/cd.tar.gz\" | sha256sum -c -;"
        + " mkdir /tmp/cd; tar -xzf /tmp/cd.tar.gz -C /tmp/cd --strip-components=1;"
        + " install -m 0755 /tmp/cd/cargo-deny /usr/local/cargo/bin/cargo-deny; rm -rf /tmp/cd /tmp/cd.tar.gz;"
        + " cargo deny --version\n"
    )


def imagen():
    return "vanaheim-t001-rust:" + hashlib.sha256(dockerfile().encode("utf-8")).hexdigest()[:12]


def docker_exe():
    return os.environ.get("VANAHEIM_DOCKER") or "docker"


def sin_docker_pedido():
    return os.environ.get("VANAHEIM_SIN_DOCKER") == "1"


def ejecutar(args, entrada=None, timeout=120):
    # En bytes: en modo texto, Windows convertiría los \n en \r\n.
    datos = entrada.encode("utf-8") if entrada is not None else None
    try:
        p = subprocess.run(args, input=datos, capture_output=True, timeout=timeout)
        salida = (p.stdout or b"") + (p.stderr or b"")
        return p.returncode, salida.decode("utf-8", errors="replace").replace("\r\n", "\n")
    except FileNotFoundError as e:
        return 127, str(e)
    except subprocess.TimeoutExpired:
        return 124, "tiempo agotado (%ss): %s" % (timeout, " ".join(args))


def docker_disponible():
    exe = docker_exe()
    if shutil.which(exe) is None and not os.path.isfile(exe):
        return False, "no se encuentra el ejecutable '%s'" % exe
    rc, out = ejecutar([exe, "version", "--format", "{{.Server.Version}}"], timeout=60)
    if rc != 0:
        return False, "'%s version' devolvió %d: %s" % (exe, rc, out.strip()[-400:])
    return True, out.strip()


def ficheros_obligatorios():
    """Entregables sin los que no tiene sentido compilar."""
    rutas = [ruta(*CARGO_TOML), ruta(*CARGO_LOCK), ruta(*(DOMINIO + ("Cargo.toml",))),
             ruta(*(DOMINIO + ("src", "lib.rs"))), ruta(*DENY)]
    return [r for r in rutas if not os.path.exists(r)]


class ContenedorRust:
    """Contenedor de la imagen de Rust (con rustfmt, clippy y cargo-deny) con una COPIA del árbol en /src.

    El árbol se copia sin target/ ni .git/: las pruebas no escriben nunca en el repositorio."""

    def __init__(self):
        self.nombre = "vanaheim-t001-" + uuid.uuid4().hex[:10]
        self.vivo = False

    def preparar(self):
        exe = docker_exe()
        rc, out = ejecutar([exe, "build", "-q", "-t", imagen(), "-"], entrada=dockerfile(), timeout=900)
        if rc != 0:
            raise RuntimeError("no se pudo construir la imagen %s desde %s (¿sin red para rustup o para descargar "
                               "cargo-deny?): %s" % (imagen(), imagen_base(), out[-1500:]))
        rc, out = ejecutar([exe, "run", "-d", "--rm", "--name", self.nombre, "-e", "CARGO_TARGET_DIR=/tmp/target",
                            "-e", "CARGO_TERM_COLOR=never", imagen(), "sleep", "infinity"], timeout=120)
        if rc != 0:
            raise RuntimeError("no arrancó el contenedor: %s" % out[-1500:])
        self.vivo = True
        tmp = tempfile.mkdtemp(prefix="vanaheim-t001-")
        try:
            copia = os.path.join(tmp, "src")
            shutil.copytree(raiz(), copia, ignore=shutil.ignore_patterns("target", ".git", "__pycache__"))
            # /src no existe en la imagen: docker cp crea /src con el contenido de la copia.
            rc, out = ejecutar([exe, "cp", copia, "%s:/src" % self.nombre], timeout=300)
            if rc != 0:
                raise RuntimeError("docker cp del árbol falló: %s" % out[-800:])
            rc, out = self.sh("test -f Cargo.toml", timeout=60)
            if rc != 0:
                raise RuntimeError("la copia del árbol no quedó en /src del contenedor: %s" % out[-800:])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def sh(self, orden, timeout=900):
        return ejecutar([docker_exe(), "exec", "-i", self.nombre, "sh", "-s"], entrada="set -e\ncd /src\n" + orden + "\n",
                        timeout=timeout)

    def destruir(self):
        if self.vivo:
            ejecutar([docker_exe(), "rm", "-f", self.nombre], timeout=120)
            self.vivo = False


class CasoConDocker(unittest.TestCase):
    """Base del nivel ejecutable: un contenedor por clase; cada prueba FALLA con la causa si no se pudo preparar.

    - VANAHEIM_SIN_DOCKER=1 -> skip explícito de toda la clase, con su motivo.
    - Faltan entregables -> cada prueba falla con "falta ...".
    - Docker no disponible -> cada prueba falla diciendo cómo omitirlas a propósito.
    """

    contenedor = None
    motivo = None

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
        cls.contenedor = ContenedorRust()
        try:
            cls.contenedor.preparar()
        except RuntimeError as e:
            cls.motivo = "no se pudo preparar el contenedor de prueba: %s" % e
            cls.contenedor.destruir()

    @classmethod
    def tearDownClass(cls):
        if cls.contenedor is not None:
            cls.contenedor.destruir()

    def setUp(self):
        if self.motivo:
            self.fail(self.motivo)

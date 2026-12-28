"""Apoyo común de las pruebas de aceptación protegidas de T-002 (HIG-272).

T-002: release firmada. Entrega `.github/workflows/release.yml`, `deploy/minisign.pub` y el runbook
`docs/05-deployment/release.md`. Este módulo contiene:

- el ORÁCULO: lo que exigen las fuentes, con el origen de cada valor;
- un evaluador de expresiones de GitHub Actions (`if:` y `${{ }}`), con lógica de tres valores: verdadero, falso o
  desconocido. Con él se sabe qué trabajos y pasos corren en cada evento (push a main, tag, pull_request);
- el modelo del workflow: trabajos, pasos, filas de la matriz, órdenes de `run:` y subidas de artefactos;
- lectores de las órdenes que importan aquí: minisign, sha256sum, tar y gh.

El oráculo sale de:

- la reformulación X1 de T-002, confirmada por Jeremi el 2026-12-26 (tres disparadores, environment `release`,
  secreto MINISIGN_SECRET_KEY sin contraseña, `gh release create` sin acciones de terceros, ensayo con clave efímera
  en los PR, permisos, GLIBC 2.36, contenido de los paquetes, formato de la clave pública, runbook);
- ADR-0001 (decisiones 1 y 2: cargo-zigbuild, targets, nombres de los assets, firma desde el environment `release`,
  `/etc/vanaheim/minisign.pub`), AC-001 y RNF-105 (vanaheim.yaml), THR-008 y THR-016 (threat-model.md);
- la X1 de la guarda de binarios, confirmada por Jeremi el 2026-12-28 (siete reglas: lista BINARIOS_AARCH64, paquete
  exacto en los tags, comprobación del .tar.gz final en `compilar`, main y los PR sin cambios, lista contra el código);
- las reglas de cadena de suministro que T-001 exige a ci.yml, que X1 extiende a release.yml.

Nunca de una implementación: cuando se escribió no existía ninguna. Las decisiones del evaluador donde X1 no llega
llevan la marca «decisión del evaluador (CP-2.1)». Si un valor de aquí cambia, cambia el contrato: lo valida el
responsable (CP-2.1).

Variables de entorno: las mismas que T-001 (VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER,
VANAHEIM_IMAGEN_RUST). VANAHEIM_RAIZ no necesita ser un repositorio git en esta suite.
"""

import base64
import binascii
import fnmatch
import glob
import json
import os
import re
import shlex
import unicodedata

import apoyo_t001 as T1

tomllib = T1.tomllib
yaml = T1.yaml

# --------------------------------------------------------------------------------------------- rutas

raiz = T1.raiz
ruta = T1.ruta
rel = T1.rel
leer = T1.leer


def falta(*rutas):
    """Mensaje de fallo estándar por ausencia de ficheros."""
    return "falta " + ", ".join(rel(r) for r in rutas) + " (T-002 aún no implementada o fichero mal nombrado)"


def exigir(*partes):
    p = ruta(*partes)
    if not os.path.exists(p):
        raise AssertionError(falta(p))
    return p


# --------------------------------------------------------------------------------------------- oráculo

#: Entregables de T-002 (alcance_permitido del contrato y X1).
RELEASE = (".github", "workflows", "release.yml")
CLAVE_PUBLICA = ("deploy", "minisign.pub")
DIR_DESPLIEGUE = ("docs", "05-deployment")
RUNBOOK = ("docs", "05-deployment", "release.md")

#: Secreto con la clave secreta minisign, sin contraseña (X1; pregunta de Jeremi del 2026-12-26).
SECRETO = "MINISIGN_SECRET_KEY"
#: Único otro secreto que release.yml puede leer: el token del propio run, para `gh` (decisión del evaluador).
SECRETOS_PERMITIDOS = {SECRETO, "GITHUB_TOKEN"}
#: Environment de GitHub que guarda el secreto, limitado a tags v* (X1, ADR-0001 decisión 2).
ENTORNO_RELEASE = "release"

#: Targets de cargo-zigbuild (ADR-0001 decisión 1, X1).
TARGETS = T1.TARGETS
TRIPLE_AARCH64 = "aarch64-unknown-linux-gnu"
TRIPLE_X86_64 = "x86_64-unknown-linux-musl"
#: Directorio donde cargo-zigbuild deja los binarios aarch64 con --release: lo fija la herramienta (quita el sufijo
#: .2.36 del target). La comprobación de GLIBC mira ahí (decisión del evaluador, CP-2.1).
SALIDA_AARCH64 = "target/aarch64-unknown-linux-gnu/release"
SALIDA_X86_64 = "target/x86_64-unknown-linux-musl/release"
#: Ningún binario aarch64 puede pedir una versión de GLIBC posterior a esta (X1, ADR-0001: Debian 12).
GLIBC_MAXIMA = "2.36"

#: Nombres de los assets (ADR-0001 decisión 2, X1).
PAQUETE_AARCH64 = "vanaheim-{v}-aarch64.tar.gz"
PAQUETE_ORDEN = "vanaheim-orden-{v}-x86_64.tar.gz"
SUMAS = "SHA256SUMS"
FIRMA = "SHA256SUMS.minisig"
BINARIO_ORDEN = "vanaheim-orden"
#: Guarda de binarios (X1 del 2026-12-28). Variable `env` de nivel workflow con los programas que debe llevar el
#: paquete del Pi, separados por espacios (regla 1), y trabajo donde va la comprobación (regla 4).
LISTA_BINARIOS = "BINARIOS_AARCH64"
TRABAJO_COMPILAR = "compilar"
#: Los programas que ya existían al escribir la regla 1. La lista crece con el código (vor, T-020): lo que manda es la
#: comparación con el workspace (b01), y esto solo prueba que el lector del workspace los encuentra.
PROGRAMAS_X1 = ("vanaheim-instalar", "vanaheimd")
#: Programas del workspace que no van en el paquete del Pi (regla 7).
FUERA_DEL_PAQUETE_DEL_PI = {BINARIO_ORDEN}
#: e_machine de ELF para ARM de 64 bits (EM_AARCH64) y clase ELF de 64 bits (regla 3).
EM_AARCH64 = 183
#: El paquete aarch64 lleva deploy/: unidades de systemd, sysusers.d y tmpfiles.d (X1).
DIRS_DEPLOY = ("systemd", "sysusers.d", "tmpfiles.d")

#: Formato de la clave pública minisign (X1): dos líneas; la segunda, base64 de 42 bytes que empieza por "Ed"
#: (algoritmo Ed25519, 8 bytes de id de clave y 32 de clave). minisign 2 usa por defecto otro algoritmo (SLH-DSA)
#: con otro prefijo: la clave de Vanaheim es Ed25519.
LONGITUD_CLAVE_PUBLICA = 42
PREFIJO_ED25519 = b"Ed"
#: Una clave SECRETA minisign Ed25519 decodifica a 158 bytes y también empieza por "Ed" (minisign.c). Se compone
#: para que la cadena del comentario no aparezca literal en este fichero.
LONGITUD_CLAVE_SECRETA = 158
COMENTARIO_NO_FIABLE = "untrusted " + "comment:"

#: Suite de esta tarea; su nivel estático puede correr en el trabajo de pull_request (propuesta del evaluador para
#: CP-2.1: ci.yml está fuera del alcance de T-002).
SUITE_T002 = "tests/aceptacion/US-001/ejecutar_t002.py"

#: Acciones de publicación de terceros: X1 exige `gh release create`.
ACCIONES_PUBLICACION_PROHIBIDAS = (
    "softprops/action-gh-release", "ncipollo/release-action", "actions/create-release",
    "actions/upload-release-asset", "svenstaro/upload-release-action", "marvinpinto/action-automatic-releases",
    "taiki-e/upload-rust-binary-action", "goreleaser/goreleaser-action", "release-drafter/release-drafter",
    "googleapis/release-please-action", "johnwbyrd/update-release", "meeDamian/github-release",
)
#: Acciones que admite el trabajo que publica: solo las de GitHub para traer el código y los artefactos.
ACCIONES_EN_PUBLICACION = ("actions/checkout", "actions/download-artifact", "actions/upload-artifact")
ACCION_SUBIR = "actions/upload-artifact"
ACCION_BAJAR = "actions/download-artifact"

#: Datos reales que no pueden aparecer (dod_base, AGENTS.md).
RE_IP_PRIVADA = T1.RE_IP_PRIVADA
RE_MAC = T1.RE_MAC

# --------------------------------------------------------------------------------------------- lectores


def cargar_yaml(*partes):
    exigir(*partes)
    return T1.cargar_yaml(*partes)


def version_cargo(contenido=None):
    """[workspace.package].version de Cargo.toml, o None."""
    try:
        if contenido is None:
            with open(ruta("Cargo.toml"), "rb") as h:
                datos = tomllib.load(h)
        else:
            datos = tomllib.loads(contenido)
    except (OSError, ValueError, AttributeError):
        return None
    v = ((datos.get("workspace") or {}).get("package") or {}).get("version")
    return str(v) if v else None


def normalizar_texto(t):
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


# --------------------------------------------------------------------------------------------- expresiones


class _Desconocido:
    def __repr__(self):
        return "<desconocido>"


DESC = _Desconocido()


class Ctx(dict):
    """Contexto de expresiones; una clave que falta vale `defecto` (DESC en el análisis estático)."""

    def __init__(self, defecto=None, *args, **kw):
        super().__init__(*args, **kw)
        self.defecto = defecto


class ErrorExpresion(Exception):
    pass


_RE_TOKEN = re.compile(r"""\s*(?:
    (?P<num>\d+(?:\.\d+)?)
  | (?P<cad>'(?:[^']|'')*')
  | (?P<op>==|!=|<=|>=|&&|\|\||[!<>()\[\],.*])
  | (?P<id>[A-Za-z_][A-Za-z0-9_-]*)
)""", re.X)


def tokenizar(texto):
    res, i = [], 0
    while i < len(texto):
        if not texto[i:].strip():
            break
        m = _RE_TOKEN.match(texto, i)
        if not m or m.end() == i:
            raise ErrorExpresion("no entiendo %r en la expresión %r" % (texto[i:i + 20], texto))
        i = m.end()
        if m.group("num") is not None:
            res.append(("lit", float(m.group("num"))))
        elif m.group("cad") is not None:
            res.append(("lit", m.group("cad")[1:-1].replace("''", "'")))
        elif m.group("op") is not None:
            res.append(("op", m.group("op")))
        else:
            w = m.group("id")
            if w == "true":
                res.append(("lit", True))
            elif w == "false":
                res.append(("lit", False))
            elif w == "null":
                res.append(("lit", None))
            else:
                res.append(("id", w))
    return res


class _Analizador:
    def __init__(self, texto):
        self.texto = texto
        self.t = tokenizar(texto)
        self.i = 0

    def ver(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def tomar(self, op=None):
        tok = self.ver()
        if tok == (None, None):
            raise ErrorExpresion("la expresión %r termina antes de tiempo" % self.texto)
        if op is not None and tok != ("op", op):
            raise ErrorExpresion("se esperaba %r en la expresión %r" % (op, self.texto))
        self.i += 1
        return tok

    def expr(self):
        a = self.y()
        while self.ver() == ("op", "||"):
            self.tomar()
            a = ("o", a, self.y())
        return a

    def y(self):
        a = self.igual()
        while self.ver() == ("op", "&&"):
            self.tomar()
            a = ("y", a, self.igual())
        return a

    def igual(self):
        a = self.comp()
        while self.ver() in (("op", "=="), ("op", "!=")):
            op = self.tomar()[1]
            a = ("cmp", op, a, self.comp())
        return a

    def comp(self):
        a = self.unario()
        while self.ver() in (("op", "<"), ("op", "<="), ("op", ">"), ("op", ">=")):
            op = self.tomar()[1]
            a = ("cmp", op, a, self.unario())
        return a

    def unario(self):
        if self.ver() == ("op", "!"):
            self.tomar()
            return ("no", self.unario())
        return self.sufijo()

    def sufijo(self):
        a = self.primario()
        while True:
            tok = self.ver()
            if tok == ("op", "."):
                self.tomar()
                s = self.tomar()
                if s == ("op", "*"):
                    a = ("todos", a)
                elif s[0] == "id":
                    a = ("prop", a, s[1])
                elif s[0] == "lit" and s[1] in (True, False, None):
                    a = ("prop", a, {True: "true", False: "false", None: "null"}[s[1]])
                else:
                    raise ErrorExpresion("propiedad no válida en %r" % self.texto)
            elif tok == ("op", "["):
                self.tomar()
                k = self.expr()
                self.tomar("]")
                a = ("indice", a, k)
            else:
                return a

    def primario(self):
        tok = self.tomar()
        if tok[0] == "lit":
            return ("lit", tok[1])
        if tok == ("op", "("):
            e = self.expr()
            self.tomar(")")
            return e
        if tok[0] == "id":
            if self.ver() == ("op", "("):
                self.tomar()
                args = []
                if self.ver() != ("op", ")"):
                    args.append(self.expr())
                    while self.ver() == ("op", ","):
                        self.tomar()
                        args.append(self.expr())
                self.tomar(")")
                return ("llamada", tok[1].lower(), args)
            return ("ctx", tok[1])
        raise ErrorExpresion("expresión inesperada en %r" % self.texto)


def analizar(texto):
    a = _Analizador(texto)
    e = a.expr()
    if a.i != len(a.t):
        raise ErrorExpresion("sobra texto en la expresión %r" % texto)
    return e


def verdad(v):
    """Veracidad de GitHub: false, 0, '' y null son falsos. DESC sigue siendo DESC."""
    if v is DESC:
        return DESC
    if v is True:
        return True
    if v is None or v is False:
        return False
    if isinstance(v, (int, float)):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ""
    return True


def _num(v):
    if v is None or v is False:
        return 0.0
    if v is True:
        return 1.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return 0.0
        try:
            return float(int(s, 16)) if s.lower().startswith("0x") else float(s)
        except ValueError:
            return float("nan")
    return float("nan")


def a_cadena(v):
    """Cómo queda un valor al sustituir ${{ }} en un texto."""
    if v is None:
        return ""
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, float):
        if v == v and v not in (float("inf"), float("-inf")) and v == int(v):
            return str(int(v))
        return repr(v)
    if isinstance(v, (dict, list)):
        return json.dumps(v)
    return str(v)


def _comparar(op, a, b):
    if a is DESC or b is DESC:
        return DESC
    if isinstance(a, str) and isinstance(b, str):
        x, y = a.lower(), b.lower()
    elif isinstance(a, (dict, list)) or isinstance(b, (dict, list)):
        x, y = id(a), id(b)
    elif type(a) is type(b) and a is not None:
        x, y = a, b
    else:
        x, y = _num(a), _num(b)
    try:
        return {"==": x == y, "!=": x != y, "<": x < y, "<=": x <= y, ">": x > y, ">=": x >= y}[op]
    except TypeError:
        return False


def _prop(obj, nombre):
    if obj is DESC:
        return DESC
    if isinstance(obj, dict):
        for k in obj:
            if str(k).lower() == str(nombre).lower():
                return obj[k]
        return obj.defecto if isinstance(obj, Ctx) else None
    if isinstance(obj, list):
        return [_prop(x, nombre) for x in obj]
    return None


def _llamar(nombre, args, raiz_ctx):
    estado = raiz_ctx.get("__estado__") or {}
    if nombre in ("success", "failure", "always", "cancelled"):
        por_defecto = {"always": True, "cancelled": False}.get(nombre, DESC)
        return estado.get(nombre, por_defecto)
    vals = [evaluar(a, raiz_ctx) for a in args]
    if nombre == "hashfiles":
        return DESC
    if any(v is DESC for v in vals):
        return DESC
    if nombre in ("startswith", "endswith") and len(vals) == 2:
        a, b = a_cadena(vals[0]).lower(), a_cadena(vals[1]).lower()
        return a.startswith(b) if nombre == "startswith" else a.endswith(b)
    if nombre == "contains" and len(vals) == 2:
        if isinstance(vals[0], list):
            return any(_comparar("==", x, vals[1]) is True for x in vals[0])
        return a_cadena(vals[1]).lower() in a_cadena(vals[0]).lower()
    if nombre == "format" and vals:
        def trozo(m):
            if m.group(0) == "{{":
                return "{"
            if m.group(0) == "}}":
                return "}"
            k = int(m.group(1)) + 1
            return a_cadena(vals[k]) if k < len(vals) else ""
        return re.sub(r"\{\{|\}\}|\{(\d+)\}", trozo, a_cadena(vals[0]))
    if nombre == "join" and vals:
        sep = a_cadena(vals[1]) if len(vals) > 1 else ","
        return sep.join(a_cadena(x) for x in vals[0]) if isinstance(vals[0], list) else a_cadena(vals[0])
    if nombre == "tojson" and vals:
        return json.dumps(vals[0], indent=2)
    if nombre == "fromjson" and vals:
        try:
            return json.loads(a_cadena(vals[0]))
        except ValueError:
            raise ErrorExpresion("fromJSON de un texto que no es JSON: %r" % vals[0])
    raise ErrorExpresion("función desconocida o mal llamada: %s" % nombre)


def evaluar(nodo, raiz_ctx):
    tipo = nodo[0]
    if tipo == "lit":
        return nodo[1]
    if tipo == "ctx":
        return _prop(raiz_ctx, nodo[1])
    if tipo == "prop":
        return _prop(evaluar(nodo[1], raiz_ctx), nodo[2])
    if tipo == "todos":
        o = evaluar(nodo[1], raiz_ctx)
        if o is DESC:
            return DESC
        return list(o.values()) if isinstance(o, dict) else (o if isinstance(o, list) else [])
    if tipo == "indice":
        o = evaluar(nodo[1], raiz_ctx)
        k = evaluar(nodo[2], raiz_ctx)
        if o is DESC or k is DESC:
            return DESC
        if isinstance(o, list):
            try:
                return o[int(_num(k))]
            except (IndexError, ValueError):
                return None
        return _prop(o, a_cadena(k))
    if tipo == "llamada":
        return _llamar(nodo[1], nodo[2], raiz_ctx)
    if tipo == "no":
        v = verdad(evaluar(nodo[1], raiz_ctx))
        return DESC if v is DESC else (not v)
    if tipo == "y":
        a = evaluar(nodo[1], raiz_ctx)
        va = verdad(a)
        if va is False:
            return a
        b = evaluar(nodo[2], raiz_ctx)
        if va is DESC:
            return b if verdad(b) is False else DESC
        return b
    if tipo == "o":
        a = evaluar(nodo[1], raiz_ctx)
        va = verdad(a)
        if va is True:
            return a
        b = evaluar(nodo[2], raiz_ctx)
        if va is DESC:
            return b if verdad(b) is True else DESC
        return b
    if tipo == "cmp":
        return _comparar(nodo[1], evaluar(nodo[2], raiz_ctx), evaluar(nodo[3], raiz_ctx))
    raise ErrorExpresion("nodo desconocido %r" % (nodo,))


_RE_ESTADO = re.compile(r"\b(?:success|failure|always|cancelled)\s*\(")


def texto_condicion(cond):
    """Texto de la expresión de un `if:`; None si es una cadena con ${{ }} intercalado (GitHub la evalúa como un
    texto no vacío: siempre verdadera)."""
    if cond is True or cond is False:
        return "true" if cond else "false"
    if isinstance(cond, (int, float)):
        return a_cadena(float(cond))
    s = str(cond).strip()
    m = re.fullmatch(r"\$\{\{(.*)\}\}", s, re.S)
    if m and "${{" not in m.group(1) and "}}" not in m.group(1):
        return m.group(1)
    if "${{" in s:
        return None
    return s


def evaluar_condicion(cond, raiz_ctx):
    """True, False o None (no se sabe) para un `if:` (None si no hay `if`: vale success())."""
    if cond is None:
        expr = "success()"
    else:
        t = texto_condicion(cond)
        if t is None:
            return True
        expr = t if _RE_ESTADO.search(t) else "success() && (%s)" % t
    v = verdad(evaluar(analizar(expr), raiz_ctx))
    return None if v is DESC else bool(v)


_RE_EXPRESION = re.compile(r"\$\{\{(.*?)\}\}", re.S)


def sustituir_expresiones(texto, raiz_ctx):
    """Sustituye cada ${{ }} de un texto; ErrorExpresion si alguna no se puede resolver."""
    def una(m):
        v = evaluar(analizar(m.group(1)), raiz_ctx)
        if v is DESC:
            raise ErrorExpresion("no se puede resolver ${{%s}}" % m.group(1))
        return a_cadena(v)
    return _RE_EXPRESION.sub(una, texto)


# --------------------------------------------------------------------------------------------- disparadores

#: Los eventos que se simulan. 'tag' usa la versión de Cargo.toml.
CONTEXTOS = {
    "main": {"event_name": "push", "ref": "refs/heads/main", "ref_name": "main", "ref_type": "branch",
             "base_ref": "", "head_ref": ""},
    "tag": {"event_name": "push", "ref": "refs/tags/v{v}", "ref_name": "v{v}", "ref_type": "tag",
            "base_ref": "", "head_ref": ""},
    "pr": {"event_name": "pull_request", "ref": "refs/pull/7/merge", "ref_name": "7/merge", "ref_type": "branch",
           "base_ref": "develop", "head_ref": "feat/prueba"},
    "pr-main": {"event_name": "pull_request", "ref": "refs/pull/8/merge", "ref_name": "8/merge",
                "ref_type": "branch", "base_ref": "main", "head_ref": "release/9.9.9"},
}
NOMBRE_CONTEXTO = {"main": "push a main", "tag": "push del tag vX.Y.Z", "pr": "pull_request a develop",
                   "pr-main": "pull_request a main"}


def glob_a_regex(patron):
    """Patrón de filtro de GitHub (ramas y tags) a expresión regular: * no cruza '/', ** sí, ? y + afectan al
    carácter anterior, [] es una clase."""
    out, i = "", 0
    while i < len(patron):
        c = patron[i]
        if patron.startswith("**", i):
            out += ".*"
            i += 2
            continue
        if c == "*":
            out += "[^/]*"
        elif c in "?+":
            out += c
        elif c == "[":
            j = patron.find("]", i)
            if j < 0:
                out += re.escape(c)
            else:
                out += patron[i:j + 1]
                i = j + 1
                continue
        elif c == "\\" and i + 1 < len(patron):
            out += re.escape(patron[i + 1])
            i += 2
            continue
        else:
            out += re.escape(c)
        i += 1
    try:
        return re.compile(out)
    except re.error:
        return re.compile(r"(?!)")


def coincide_filtro(nombre, patrones):
    if isinstance(patrones, str):
        patrones = [patrones]
    res = False
    for p in patrones or []:
        p = str(p)
        neg = p.startswith("!")
        if glob_a_regex(p[1:] if neg else p).fullmatch(nombre):
            res = not neg
    return res


# --------------------------------------------------------------------------------------------- matriz y texto


def filas(job):
    """Combinaciones de strategy.matrix (al menos una, vacía)."""
    m = ((job.get("strategy") or {}) if isinstance(job, dict) else {}).get("matrix")
    if not isinstance(m, dict):
        return [{}]
    dims = {str(k): v for k, v in m.items() if k not in ("include", "exclude") and isinstance(v, list)}
    base = [{}]
    for k, vals in dims.items():
        base = [dict(r, **{k: v}) for r in base for v in vals]
    filas_ = [dict(r) for r in base] if dims else []
    for inc in m.get("include") or []:
        if not isinstance(inc, dict):
            continue
        inc = {str(k): v for k, v in inc.items()}
        casan = [i for i, r in enumerate(base) if dims and all(r.get(k) == v for k, v in inc.items() if k in dims)]
        if casan:
            for i in casan:
                for k, v in inc.items():
                    if k not in dims:
                        filas_[i][k] = v
        else:
            filas_.append(dict(inc))
    for exc in m.get("exclude") or []:
        if isinstance(exc, dict):
            filas_ = [r for r in filas_ if not all(r.get(str(k)) == v for k, v in exc.items())]
    return filas_ or [{}]


def entorno_resuelto(wf, job, paso, fila):
    """env del workflow, del trabajo y del paso, con ${{ matrix.x }} sustituido (los valores con otras expresiones
    se conservan tal cual)."""
    env = T1.entorno(wf, job, paso)
    return {k: expandir(v, {}, fila) for k, v in env.items()}


def expandir(texto, env, fila):
    """Sustituye ${{ matrix.x }}, ${{ env.X }}, $X y ${X} (de env) y normaliza runner.temp y github.workspace."""
    t = texto
    for _ in range(5):
        previo = t
        t = re.sub(r"\$\{\{\s*matrix\.([A-Za-z0-9_-]+)\s*\}\}",
                   lambda m: a_cadena(fila[m.group(1)]) if m.group(1) in fila else m.group(0), t)
        t = re.sub(r"\$\{\{\s*env\.([A-Za-z0-9_]+)\s*\}\}", lambda m: env.get(m.group(1), m.group(0)), t)
        t = re.sub(r"\$\{\{\s*runner\.temp\s*\}\}", "$RUNNER_TEMP", t)
        t = re.sub(r"\$\{\{\s*github\.workspace\s*\}\}", "$GITHUB_WORKSPACE", t)
        t = T1._RE_VAR.sub(lambda m: env.get(m.group(1) or m.group(2), m.group(0)), t)
        if t == previo:
            break
    return t


_RE_ASIGNACION = re.compile(r"^(?:export\s+|local\s+|readonly\s+|declare\s+(?:-\S+\s+)*)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$")


def variables_de_run(run):
    """{nombre: valor} de las asignaciones simples de shell de un bloque run (la última gana)."""
    res = {}
    for linea in T1.lineas_logicas(run):
        for seg in T1.segmentos(linea):
            m = _RE_ASIGNACION.match(seg.strip())
            if not m:
                continue
            v = m.group(2).strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            elif v.startswith("$(") or v.startswith("("):
                continue
            else:
                v = v.split()[0] if v.split() else ""
            res[m.group(1)] = v
    return res


def normalizar_ruta(p, variables=None, env=None):
    """Ruta comparable: sin comillas, con las variables conocidas sustituidas, ${X} como $X, sin ./ inicial ni
    $GITHUB_WORKSPACE/ y sin barra final."""
    if p is None:
        return None
    t = str(p).strip().strip("\"'")
    t = re.sub(r"\$\{\{\s*runner\.temp\s*\}\}", "$RUNNER_TEMP", t)
    t = re.sub(r"\$\{\{\s*github\.workspace\s*\}\}", "$GITHUB_WORKSPACE", t)
    for _ in range(5):
        previo = t
        t = re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", r"$\1", t)
        for fuente in (variables or {}, env or {}):
            t = re.sub(r"\$([A-Za-z_][A-Za-z0-9_]*)",
                       lambda m: str(fuente[m.group(1)]).strip("\"'") if m.group(1) in fuente else m.group(0), t)
        if t == previo:
            break
    t = re.sub(r"\$\{\{\s*runner\.temp\s*\}\}", "$RUNNER_TEMP", t)
    t = re.sub(r"\$\{\{\s*github\.workspace\s*\}\}", "$GITHUB_WORKSPACE", t)
    t = re.sub(r"/{2,}", "/", t)
    for pref in ("$GITHUB_WORKSPACE/", "./"):
        while t.startswith(pref):
            t = t[len(pref):]
    if t in ("$GITHUB_WORKSPACE", "."):
        return ""
    return t.rstrip("/") if len(t) > 1 else t


def base_de_patron(p):
    """Parte fija de un patrón de ruta (sin /*, /** ni el resto tras el primer comodín)."""
    partes = p.split("/")
    fijas = []
    for x in partes:
        if any(c in x for c in "*?["):
            break
        fijas.append(x)
    return "/".join(fijas)


def cubre(entrada, objetivo):
    """¿Sube la entrada `entrada` (de upload-artifact, ya normalizada) el fichero `objetivo`?"""
    if not entrada or not objetivo:
        return entrada == "" and bool(objetivo) and not objetivo.startswith(("$", "/", "~"))
    if entrada == objetivo or fnmatch.fnmatchcase(objetivo, entrada):
        return True
    if not any(c in entrada for c in "*?["):
        return objetivo.startswith(entrada.rstrip("/") + "/")
    base = base_de_patron(entrada)
    return bool(base) and entrada.endswith(("/*", "/**")) and objetivo.startswith(base + "/")


def tokens_shell(seg):
    try:
        return shlex.split(seg, posix=True)
    except ValueError:
        return seg.split()


# --------------------------------------------------------------------------------------------- minisign


class Minisign:
    """Una invocación de minisign: banderas (G, S, V, W, E...) y opciones con valor (p, s, m, x, P, c, t)."""

    def __init__(self, banderas, opciones):
        self.banderas = banderas
        self.opciones = opciones

    def __getitem__(self, k):
        return self.opciones.get(k)

    def tiene(self, b):
        return b in self.banderas


def leer_minisign(args):
    """Minisign de una lista de argumentos (sin el nombre del programa); getopt de minisign."""
    banderas, opciones = set(), {}
    k = 0
    while k < len(args):
        t = args[k]
        if t.startswith("-") and len(t) > 1 and not t.startswith("--"):
            j = 1
            while j < len(t):
                ch = t[j]
                if ch in "pPsxctm":
                    resto = t[j + 1:]
                    if resto:
                        val = resto
                    else:
                        val = args[k + 1] if k + 1 < len(args) else ""
                        k += 1
                    opciones.setdefault(ch, val)
                    break
                banderas.add(ch)
                j += 1
        k += 1
    return Minisign(banderas, opciones)


def minisign_de_segmento(seg):
    """Minisign de un segmento de shell que lanza minisign, o None."""
    toks = tokens_shell(seg)
    for i, t in enumerate(toks):
        if t == "minisign" or t.endswith("/minisign"):
            return leer_minisign(toks[i + 1:])
    return None


def es_sustitucion_de_proceso(valor):
    return str(valor or "").startswith(("<(", "/dev/fd/", "/proc/self/fd/", "/dev/stdin"))


#: Prefijos de una ruta fuera del espacio de trabajo del runner (decisión del evaluador, CP-2.1: la clave secreta
#: no se escribe en $GITHUB_WORKSPACE, de donde salen los artefactos y los assets).
FUERA_DEL_WORKSPACE = ("$RUNNER_TEMP", "/tmp/", "/dev/shm/", "$HOME/", "~/")


def decodificar_clave(linea):
    try:
        return base64.b64decode(linea.strip(), validate=True)
    except (binascii.Error, ValueError):
        return None


# --------------------------------------------------------------------------------------------- modelo


class Paso:
    """Un paso de un trabajo en una fila de la matriz."""

    def __init__(self, jid, job, fila, indice, paso, env):
        self.jid = jid
        self.job = job
        self.fila = fila
        self.indice = indice
        self.paso = paso
        self.env = env
        run = paso.get("run")
        self.run_crudo = run if isinstance(run, str) else ""
        self.run = expandir(self.run_crudo, env, fila)
        self.variables = variables_de_run(self.run)
        self.uses = str(paso.get("uses") or "")
        self.accion = self.uses.split("@", 1)[0].lower()
        self.con = paso.get("with") if isinstance(paso.get("with"), dict) else {}

    def donde(self):
        nombre = self.paso.get("name") or self.paso.get("uses") or "paso %d" % (self.indice + 1)
        fila = (" [%s]" % ", ".join("%s=%s" % kv for kv in sorted(self.fila.items()))) if self.fila else ""
        return "trabajo '%s'%s, paso '%s'" % (self.jid, fila, nombre)

    def rutas_subidas(self):
        """Entradas normalizadas de `path:` si el paso es actions/upload-artifact."""
        if self.accion != ACCION_SUBIR:
            return []
        txt = expandir(T1.a_texto(self.con.get("path")), self.env, self.fila)
        return [normalizar_ruta(l, None, self.env) for l in txt.splitlines() if l.strip() and not l.strip().startswith("!")]


class Orden:
    """Una línea lógica de un `run:`, ya expandida."""

    def __init__(self, paso, linea):
        self.paso = paso
        self.jid = paso.jid
        self.linea = linea
        self.segmentos = T1.segmentos(linea)
        self.env = paso.env
        self.run = paso.run
        self.trabajo = paso.job

    def donde(self):
        return self.paso.donde()


class Release:
    """release.yml analizado."""

    def __init__(self):
        self.ruta = exigir(*RELEASE)
        self.texto = leer(self.ruta)
        self.wf = cargar_yaml(*RELEASE)
        self.jobs = {str(k): v for k, v in T1.trabajos(self.wf).items() if isinstance(v, dict)}
        self.version = version_cargo() or "0.0.0"
        self.pasos = []
        self.ordenes = []
        for jid, job in self.jobs.items():
            for fila in filas(job):
                for i, p in enumerate(T1.pasos(job)):
                    info = Paso(jid, job, fila, i, p, entorno_resuelto(self.wf, job, p, fila))
                    self.pasos.append(info)
                    for linea in T1.lineas_logicas(info.run):
                        self.ordenes.append(Orden(info, linea))
        self._memo = {}

    # --- disparadores y condiciones

    def dispara(self, c):
        on = T1.disparadores(self.wf)
        g = {k: v.format(v=self.version) for k, v in CONTEXTOS[c].items()}
        if g["event_name"] == "push":
            if "push" not in on:
                return False
            cfg = on["push"] if isinstance(on["push"], dict) else {}
            con_tags = "tags" in cfg or "tags-ignore" in cfg
            con_ramas = "branches" in cfg or "branches-ignore" in cfg
            if g["ref_type"] == "tag":
                if "tags" in cfg:
                    return coincide_filtro(g["ref_name"], cfg["tags"])
                if "tags-ignore" in cfg:
                    return not coincide_filtro(g["ref_name"], cfg["tags-ignore"])
                return not con_ramas
            if "branches" in cfg:
                return coincide_filtro(g["ref_name"], cfg["branches"])
            if "branches-ignore" in cfg:
                return not coincide_filtro(g["ref_name"], cfg["branches-ignore"])
            return not con_tags
        if "pull_request" not in on:
            return False
        cfg = on["pull_request"] if isinstance(on["pull_request"], dict) else {}
        if "branches" in cfg:
            return coincide_filtro(g["base_ref"], cfg["branches"])
        if "branches-ignore" in cfg:
            return not coincide_filtro(g["base_ref"], cfg["branches-ignore"])
        return True

    def contexto(self, c, env=None, fila=None, needs=None, success=DESC):
        r = Ctx(DESC)
        g = Ctx(DESC, {k: v.format(v=self.version) for k, v in CONTEXTOS[c].items()})
        g.update(repository="higerotech/vanaheim", repository_owner="higerotech", server_url="https://github.com")
        r["github"] = g
        r["env"] = Ctx("", {k: (DESC if "${{" in v else v) for k, v in (env or {}).items()})
        r["matrix"] = Ctx(None, fila or {})
        r["runner"] = Ctx(DESC, {"os": "Linux", "arch": "X64"})
        r["needs"] = Ctx(None, {n: Ctx(DESC, {"result": "success" if e is True else ("skipped" if e is False else DESC)})
                                for n, e in (needs or {}).items()})
        r["__estado__"] = {"success": success, "failure": False, "always": True, "cancelled": False}
        return r

    def necesita(self, jid):
        n = self.jobs.get(jid, {}).get("needs")
        if isinstance(n, str):
            return [n]
        return [str(x) for x in n] if isinstance(n, list) else []

    def ancestros(self, jid, vistos=None):
        vistos = set() if vistos is None else vistos
        for n in self.necesita(jid):
            if n not in vistos:
                vistos.add(n)
                self.ancestros(n, vistos)
        return vistos

    def estado_trabajo(self, jid, c):
        """True si el trabajo corre en el contexto, False si no, None si no se sabe."""
        clave = (jid, c)
        if clave in self._memo:
            return self._memo[clave]
        self._memo[clave] = None  # ciclo: desconocido
        if not self.dispara(c):
            self._memo[clave] = False
            return False
        needs = {n: (self.estado_trabajo(n, c) if n in self.jobs else False) for n in self.necesita(jid)}
        if all(e is True for e in needs.values()):
            success = True
        elif any(e is False for e in needs.values()):
            success = False
        else:
            success = DESC
        job = self.jobs[jid]
        try:
            r = evaluar_condicion(job.get("if"), self.contexto(c, T1.entorno(self.wf), None, needs, success))
        except ErrorExpresion as e:
            raise AssertionError("trabajo '%s': %s" % (jid, e))
        self._memo[clave] = r
        return r

    def estado_paso(self, paso, c):
        j = self.estado_trabajo(paso.jid, c)
        if j is False:
            return False
        try:
            r = evaluar_condicion(paso.paso.get("if"), self.contexto(c, paso.env, paso.fila, {}, True))
        except ErrorExpresion as e:
            raise AssertionError("%s: %s" % (paso.donde(), e))
        if j is True:
            return r
        return False if r is False else None

    def estado_orden(self, o, c):
        return self.estado_paso(o.paso, c)

    # --- utilidades

    def entorno_de(self, jid):
        e = self.jobs[jid].get("environment")
        if isinstance(e, dict):
            e = e.get("name")
        return str(e).strip() if e is not None else None

    def usos(self):
        res = []
        for jid, job in self.jobs.items():
            if job.get("uses"):
                res.append(("trabajo '%s'" % jid, str(job["uses"])))
            for k, p in enumerate(T1.pasos(job)):
                if p.get("uses"):
                    res.append(("trabajo '%s', paso %d" % (jid, k + 1), str(p["uses"])))
        return res

    def segmentos(self, rx):
        """[(Orden, segmento)] cuyo segmento casa con rx."""
        r = re.compile(rx)
        return [(o, s) for o in self.ordenes for s in o.segmentos if r.search(s)]

    def con_estado(self, pares, c):
        """[(Orden, segmento, estado)] con el estado de cada orden en el contexto."""
        return [(o, s, self.estado_orden(o, c)) for o, s in pares]

    def usa_secreto(self, jid):
        return bool(RE_SECRETO.search(T1.volcado(self.jobs[jid])))

    def trabajos_secretos(self):
        """Trabajos con environment release o que leen el secreto."""
        return sorted(j for j in self.jobs
                      if self.usa_secreto(j) or (self.entorno_de(j) or "").lower() == ENTORNO_RELEASE)

    def trabajos_que_publican(self):
        return sorted({o.jid for o, _s in self.segmentos(RX_GH_RELEASE)})


RE_SECRETO = re.compile(r"secrets\s*(?:\.\s*%s\b|\[\s*'%s'\s*\])" % (SECRETO, SECRETO), re.I)

#: Órdenes que se buscan en el workflow.
RX_MINISIGN = r"(?:^|[\s/])minisign(?:\s|$)"
RX_GH_RELEASE = r"\bgh\s+release\s+(?:create|upload)\b"
RX_GH_CREATE = r"\bgh\s+release\s+create\b"
RX_ZIGBUILD = T1.ORDENES["zigbuild"]
RX_SHA256 = r"\b(?:sha256sum|shasum\s+-a\s*256)\b"
RX_TAR = r"(?:^|[\s/])tar(?:\s|$)"
#: Herramientas cuyas órdenes son comprobaciones: su fallo no se puede silenciar con || (THR-016, X1).
RX_HERRAMIENTAS = (r"(?:^|[\s/])(?:minisign|sha256sum|shasum|cargo|cargo-zigbuild|readelf|objdump|gh|tar|curl|wget|"
                   r"rustup|python3?|pip3?|install)(?:\s|$)")


def compara_tag_y_cargo(run):
    """¿Menciona el `run:` el tag del evento y la versión de Cargo.toml? (v01 y n06)."""
    return bool(re.search(r"GITHUB_REF_NAME|GITHUB_REF\b|github\.ref_name|github\.ref\b", run)
                and re.search(r"Cargo\.toml|cargo\s+(?:metadata|pkgid|read-manifest)", run))


def es_tar_que_crea(seg):
    toks = tokens_shell(seg)
    for i, t in enumerate(toks):
        if t == "tar" or t.endswith("/tar"):
            resto = toks[i + 1:]
            if not resto:
                return False
            if "--create" in resto:
                return True
            for x in resto:
                if x.startswith("-") and not x.startswith("--") and "c" in x[1:]:
                    return True
            primero = resto[0]
            return not primero.startswith("-") and "c" in primero and re.fullmatch(r"[A-Za-z]+", primero) is not None
    return False


_RE_GENERA_SUMAS = re.compile(
    r"\b(?:sha256sum|shasum\s+-a\s*256)\b([^>|;&]*?)\s*(?:>>?\s*|\|\s*tee\s+(?:-a\s+)?)([\"']?[^\s;|&]*SHA256SUMS[\"']?)(?=\s|$|;|&|\|)")


def generaciones_de_sumas(o):
    """[(argumentos, destino)] de las órdenes de la línea que escriben un fichero SHA256SUMS."""
    res = []
    for m in _RE_GENERA_SUMAS.finditer(o.linea):
        args = [a for a in tokens_shell(m.group(1)) if a not in ("--",)]
        if any(a in ("-c", "--check") for a in args):
            continue
        res.append(([a for a in args if not a.startswith("-")], m.group(2).strip("\"'")))
    return res


def directorio_de_orden(o):
    """Directorio de trabajo de la línea: working-directory del paso y el último `cd` anterior en el mismo run."""
    wd = o.paso.paso.get("working-directory") or ((o.trabajo.get("defaults") or {}).get("run") or {}).get("working-directory")
    d = normalizar_ruta(expandir(str(wd), o.env, o.paso.fila), o.paso.variables, o.env) if wd else ""
    for linea in T1.lineas_logicas(o.run):
        if linea == o.linea:
            break
        for seg in T1.segmentos(linea):
            m = re.match(r"^cd\s+(\S+)\s*$", seg)
            if m:
                nuevo = normalizar_ruta(m.group(1), o.paso.variables, o.env)
                d = nuevo if nuevo.startswith(("$", "/", "~")) or not d else d + "/" + nuevo
    return d


def unir(d, p):
    p = normalizar_ruta(p)
    if not d or p.startswith(("$", "/", "~")):
        return p
    return d.rstrip("/") + "/" + p


# --------------------------------------------------------------------------------------------- programas del workspace


def _leer_manifiesto(p):
    try:
        with open(p, "rb") as h:
            return tomllib.load(h)
    except (OSError, ValueError) as e:
        raise AssertionError("no se puede leer %s: %s" % (p.replace(os.sep, "/"), e))


def _dependencias_por_ruta(manifiesto, directorio, base, comunes):
    """Directorios de las dependencias `path = "..."` de un manifiesto, también las heredadas del workspace."""
    tablas = [manifiesto] + [t for t in (manifiesto.get("target") or {}).values() if isinstance(t, dict)]
    res = []
    for t in tablas:
        for clave in ("dependencies", "dev-dependencies", "build-dependencies"):
            for nombre, espec in (t.get(clave) or {}).items():
                donde = directorio
                if isinstance(espec, dict) and espec.get("workspace") is True:
                    espec, donde = comunes.get(nombre), base
                if isinstance(espec, dict) and isinstance(espec.get("path"), str):
                    res.append(os.path.join(donde, espec["path"]))
    return res


def paquetes_del_workspace(base):
    """Directorios de los paquetes del workspace de `base`, con las reglas de Cargo: la raíz si tiene [package], los
    `members` (con comodines) menos los `exclude`, y las dependencias por ruta de los miembros que estén dentro."""
    base = os.path.abspath(base)
    raiz_ = _leer_manifiesto(os.path.join(base, "Cargo.toml"))
    ws = raiz_.get("workspace") or {}
    excluidos = [os.path.normpath(os.path.join(base, str(x))) for x in ws.get("exclude") or []]
    pendientes = [base] if isinstance(raiz_.get("package"), dict) else []
    explicitos = set()
    for m in ws.get("members") or []:
        hallados = sorted(glob.glob(os.path.join(base, str(m))))
        if not hallados:
            raise AssertionError("el miembro %r del workspace no existe en %s" % (m, base.replace(os.sep, "/")))
        for d in hallados:
            if os.path.isfile(os.path.join(d, "Cargo.toml")):
                pendientes.append(d)
                if not any(c in str(m) for c in "*?["):
                    explicitos.add(os.path.normpath(d))
    res = []
    while pendientes:
        d = os.path.normpath(pendientes.pop(0))
        dentro = d == base or d.startswith(base + os.sep)
        excluido = any(d == e or d.startswith(e + os.sep) for e in excluidos) and d not in explicitos
        if d in res or not dentro or excluido or not os.path.isfile(os.path.join(d, "Cargo.toml")):
            continue
        res.append(d)
        pendientes += _dependencias_por_ruta(_leer_manifiesto(os.path.join(d, "Cargo.toml")), d, base,
                                             ws.get("dependencies") or {})
    return res


def programas_del_paquete_cargo(directorio):
    """Nombres de los programas (targets bin) de un paquete de Cargo, sin ejecutar cargo: los [[bin]] del manifiesto
    más, salvo `autobins = false`, los que Cargo descubre solo: src/main.rs (con el nombre del paquete),
    src/bin/X.rs y src/bin/X/main.rs, si ningún [[bin]] usa ya ese nombre o ese fichero."""
    manifiesto = _leer_manifiesto(os.path.join(directorio, "Cargo.toml"))
    paquete = manifiesto.get("package") or {}
    declarados = manifiesto.get("bin") or []
    nombres, ficheros = [], set()
    for b in declarados:
        if not isinstance(b, dict) or not b.get("name"):
            raise AssertionError("[[bin]] sin name en %s" % directorio.replace(os.sep, "/"))
        if b.get("required-features"):
            # Sin esas features, `cargo zigbuild --workspace` no lo compila: aquí no se adivina, se pregunta.
            raise AssertionError("[[bin]] %s de %s usa required-features y esta prueba no sabe si se compila: decídelo en "
                                 "CP-2.1" % (b["name"], directorio.replace(os.sep, "/")))
        nombres.append(str(b["name"]))
        if b.get("path"):
            ficheros.add(os.path.normpath(os.path.join(directorio, str(b["path"]))))
    if paquete.get("autobins") is not False:
        descubiertos = [(str(paquete.get("name") or ""), os.path.join(directorio, "src", "main.rs"))]
        carpeta = os.path.join(directorio, "src", "bin")
        for x in sorted(os.listdir(carpeta)) if os.path.isdir(carpeta) else []:
            if x.startswith("."):
                continue
            if x.endswith(".rs"):
                descubiertos.append((x[:-3], os.path.join(carpeta, x)))
            else:
                descubiertos.append((x, os.path.join(carpeta, x, "main.rs")))
        for nombre, fichero in descubiertos:
            if os.path.isfile(fichero) and nombre not in nombres and os.path.normpath(fichero) not in ficheros:
                nombres.append(nombre)
    return nombres


def programas_del_workspace(base=None):
    """Programas que `cargo zigbuild --workspace` compila en el árbol `base` (por defecto, VANAHEIM_RAIZ), ordenados,
    sin los que no van en el paquete del Pi (regla 7)."""
    res = set()
    for d in paquetes_del_workspace(base or raiz()):
        res.update(programas_del_paquete_cargo(d))
    return sorted(res - FUERA_DEL_PAQUETE_DEL_PI)


def comparar_lista(lista, programas):
    """(olvidados, sobrantes): programas del código que faltan en la lista, y nombres de la lista sin programa."""
    return sorted(set(programas) - set(lista)), sorted(set(lista) - set(programas))


_RE_LISTA = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*(?: +[A-Za-z0-9_][A-Za-z0-9_-]*)*")


def leer_lista_binarios(wf):
    """Nombres de BINARIOS_AARCH64, del `env` de nivel workflow. AssertionError si falta o no tiene el formato."""
    env = wf.get("env") if isinstance(wf.get("env"), dict) else {}
    if LISTA_BINARIOS not in env:
        raise AssertionError("falta %s en el env de nivel workflow de release.yml: la lista de programas que debe llevar el "
                             "paquete del Pi (X1 2026-12-28, regla 1)" % LISTA_BINARIOS)
    v = env[LISTA_BINARIOS]
    if not isinstance(v, str) or not _RE_LISTA.fullmatch(v.strip()):
        raise AssertionError("%s debe ser un texto literal con los nombres separados por espacios (X1 2026-12-28); es %r"
                             % (LISTA_BINARIOS, v))
    return v.split()


# --------------------------------------------------------------------------------------------- ficheros del árbol

_DIRECTORIOS_OMITIDOS = {".git", "target", "node_modules", "__pycache__"}


def ficheros_del_arbol():
    res = []
    for d, subdirs, fs in os.walk(raiz()):
        subdirs[:] = [s for s in subdirs if s not in _DIRECTORIOS_OMITIDOS]
        res += [os.path.join(d, f) for f in fs]
    return sorted(res)


def ficheros_entregados():
    """Ficheros que entrega T-002 y existen."""
    res = [ruta(*RELEASE), ruta(*CLAVE_PUBLICA)]
    base = ruta(*DIR_DESPLIEGUE)
    for d, _subdirs, fs in os.walk(base):
        res += [os.path.join(d, f) for f in fs]
    return [f for f in res if os.path.isfile(f)]


_RE_BASE64_LARGO = re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")


def parece_clave_secreta(contenido):
    """Motivo si el texto contiene una clave secreta minisign; None si no."""
    for linea in contenido.splitlines():
        if linea.startswith(COMENTARIO_NO_FIABLE) and "secret key" in linea.lower():
            return "comentario de clave secreta minisign"
    for m in _RE_BASE64_LARGO.finditer(contenido):
        b = decodificar_clave(m.group(0))
        if b is not None and len(b) == LONGITUD_CLAVE_SECRETA and b[:2] == PREFIJO_ED25519:
            return "línea base64 de 158 bytes con prefijo Ed (clave secreta minisign)"
    return None

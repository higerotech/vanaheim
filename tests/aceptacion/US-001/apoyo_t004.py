"""Apoyo común de las pruebas de aceptación protegidas de T-004 (HIG-279).

Contiene:

- el ORÁCULO: lo que los AC y el diseño exigen (tabla de servicios, usuarios, grupos, límites);
- parsers mínimos de unidades de systemd, sysusers.d(5) y tmpfiles.d(5), solo con la biblioteca estándar;
- el manejo del contenedor Docker con systemd 252 (debian:bookworm) para los niveles 2 y 3.

El oráculo sale de:

- AC-006 y AC-014 (docs/01-requirements/vanaheim.yaml);
- ADR-0002 (endurecimiento), ADR-0003 (shell de vor), ADR-0004 (llaves en ~vanaheim-acciones/.ssh);
- architecture.md (tabla de contenedores: usuario, grupos, puertos y MemoryMax);
- la interfaz acordada con Jeremi en la reformulación X1 de T-004.

Nunca de una implementación. Si un valor de aquí cambia, cambia el contrato: lo valida el responsable (CP-2.1).

Variables de entorno:

- VANAHEIM_RAIZ: raíz donde buscar deploy/ (por defecto, la raíz del repositorio).
- VANAHEIM_SIN_DOCKER=1: omite (skip explícito) las pruebas que necesitan Docker. Sin ella, si Docker falta, FALLAN.
- VANAHEIM_DOCKER: ejecutable de Docker (por defecto, "docker").
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import time
import unittest
import uuid

# --------------------------------------------------------------------------------------------- rutas

RAIZ_REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))


def raiz():
    return os.path.abspath(os.environ.get("VANAHEIM_RAIZ") or RAIZ_REPO)


def ruta(*partes):
    return os.path.join(raiz(), *partes)


def rel(p):
    """Ruta relativa a la raíz, con barras normales, para los mensajes."""
    return os.path.relpath(p, raiz()).replace(os.sep, "/")


# --------------------------------------------------------------------------------------------- oráculo

#: Servicios de T-004 (architecture.md, tabla de contenedores; interfaz X1). No hay unidad de radio todavía (R6).
#: - usuario: User= exacto (AC-006: cada servicio con su propio usuario).
#: - memoria: MemoryMax exacto (tabla de contenedores; AC-014).
#: - grupos_permitidos: grupos suplementarios que puede tener, además del suyo propio (mínimo privilegio).
#: - grupos_obligatorios: grupos en los que DEBE estar (sysusers o SupplementaryGroups=).
#: - dispositivos: DeviceAllow= exacto (ADR-0002 punto 4).
#: - estado: necesita escribir en /var/lib/<usuario> (ADR-0002, ADR-0005, ADR-0006, architecture.md).
#: - socket: crea un socket en /run/vanaheim, así que necesita escribir allí (ADR-0002 punto 2).
SERVICIOS = {
    "vanaheimd": {
        "usuario": "vanaheim", "memoria": "30M", "puerto": 9472,
        "grupos_permitidos": {"vanaheim-lectura"},
        "grupos_obligatorios": set(),
        "dispositivos": set(), "estado": False, "socket": True,
    },
    "vanaheim-acciones": {
        # 32M y no los 20M de la tabla de architecture.md: argon2id con m = 19 MiB (ADR-0002 punto 6) dejaba 144 KB
        # libres con 20M y acciones moriría por OOM en cada PIN. Decisión de Jeremi en el CP de la revisión del
        # PR #8, 2026-12-25; architecture.md se corrige en un PR de documentación aparte. AC-011 no cambia.
        "usuario": "vanaheim-acciones", "memoria": "32M", "puerto": 9473,
        # systemd-journal: ADR-0002 punto 3, acciones lee el evento "Accepted publickey" de sshd en el journal.
        # vanaheim-energia-cliente: único cliente del socket de energía (CP-2.1, Jeremi, 2026-12-25).
        "grupos_permitidos": {"vanaheim-actores", "systemd-journal", "vanaheim-energia-cliente"},
        "grupos_obligatorios": {"vanaheim-energia-cliente"},
        "dispositivos": set(), "estado": True, "socket": True,
    },
    "vanaheim-energia": {
        "usuario": "vanaheim-energia", "memoria": "15M", "puerto": 9474,
        # gpio: el grupo del sistema dueño de /dev/gpiochip0 en el Pi (medido el 2026-12-25); AC-006 lo nombra.
        # vanaheim-energia-cliente: para poner ese grupo a energia.sock (o lo hace una .socket con SocketGroup=).
        "grupos_permitidos": {"vanaheim-gpio", "gpio", "vanaheim-energia-cliente"},
        "grupos_obligatorios": {"vanaheim-gpio"},
        "dispositivos": {"/dev/gpiochip0"}, "estado": True, "socket": True,
    },
    "urd": {
        "usuario": "urd", "memoria": "30M", "puerto": 9475,
        "grupos_permitidos": {"dialout"},
        "grupos_obligatorios": {"dialout"},
        "dispositivos": {"/dev/urd"}, "estado": True, "socket": False,
    },
    "vanaheim-gna": {
        "usuario": "vanaheim-gna", "memoria": "15M", "puerto": 9476,
        "grupos_permitidos": {"systemd-journal"},
        "grupos_obligatorios": {"systemd-journal"},
        "dispositivos": set(), "estado": True, "socket": False,
    },
}

#: Usuarios de sistema que declara sysusers (interfaz X1).
USUARIOS = ["vor", "vanaheim", "vanaheim-acciones", "vanaheim-energia", "urd", "vanaheim-gna", "vanaheim-radio"]

#: Grupos suplementarios permitidos a los usuarios que no son de un servicio de T-004.
GRUPOS_PERMITIDOS_OTROS = {
    "vor": {"vanaheim-lectura", "vanaheim-actores"},
    "vanaheim-radio": set(),  # R6: sin unidad todavía; cualquier grupo para el RTL2832 llega con su tarea.
}

#: Grupos propios de Vanaheim y sus miembros exactos (ADR-0002, tabla de sockets; architecture.md).
GRUPOS_MIEMBROS_EXACTOS = {
    "vanaheim-lectura": {"vor", "jalcala"},
    "vanaheim-actores": {"vor", "jalcala"},
    "vanaheim-gpio": {"vanaheim-energia"},
}

#: Grupos que dan acceso a los pines (AC-006 "grupo gpio"; THR-005 "vanaheim-gpio").
GRUPOS_GPIO = {"gpio", "vanaheim-gpio"}

#: Grupo del socket de energía (CP-2.1 de T-004, Jeremi, 2026-12-25): energia.sock pasa a 0660 con este grupo y
#: SO_PEERCRED sigue comprobando el uid de acciones como segunda capa. Miembros admitidos: solo acciones, o acciones
#: y energía (si es el servidor quien pone el grupo al socket; con una unidad .socket y SocketGroup= no hace falta).
GRUPO_CLIENTE_ENERGIA = "vanaheim-energia-cliente"
MIEMBROS_CLIENTE_ENERGIA = ({"vanaheim-acciones"}, {"vanaheim-acciones", "vanaheim-energia"})

SHELL_VOR = "/opt/vanaheim/actual/bin/vor"  # ADR-0003 e interfaz X1
SHELLS_SIN_LOGIN = {"-", "/usr/sbin/nologin", "/sbin/nologin", "/bin/false", "/usr/bin/false"}
PREFIJO_BINARIOS = "/opt/vanaheim/actual/bin/"  # ADR-0001
MEMORIA_SLICE_VOR = "35M"  # architecture.md: MemoryMax=35M en user-<uid de vor>.slice
DIR_LLAVES = "/var/lib/vanaheim-acciones"  # ADR-0002 punto 6, ADR-0004, architecture.md
DIR_SSH = DIR_LLAVES + "/.ssh"
RUN = "/run/vanaheim"

#: Restart= que reinician tras un kill por OOM según systemd.service(5), tabla "Exit causes and the effect of the
#: Restart= settings". systemd 252 termina la unidad con Result=oom-kill (OOMPolicy=stop por defecto):
#: on-failure, on-abnormal y always reinician en ese caso; on-abort solo con "unclean signal" (no con oom-kill),
#: y no, on-success y on-watchdog no reinician.
RESTART_ACEPTADOS = {"on-failure", "on-abnormal", "always"}

#: Umbral de systemd-analyze security (exposición 0,0 a 10,0). Ver README.
UMBRAL_EXPOSICION = 2.0

FAMILIAS_PERMITIDAS = {"AF_UNIX", "AF_INET", "AF_INET6"}

CLAVES_EXEC = ("ExecStart", "ExecStartPre", "ExecStartPost", "ExecReload", "ExecStop", "ExecStopPost",
               "ExecCondition")
CLAVES_RUTAS = ("ReadWritePaths", "ReadOnlyPaths", "BindPaths", "BindReadOnlyPaths", "ExecPaths",
                "WorkingDirectory", "RootDirectory", "TemporaryFileSystem")
CLAVES_DIRECTORIOS = {
    "StateDirectory": "/var/lib/", "CacheDirectory": "/var/cache/", "LogsDirectory": "/var/log/",
    "ConfigurationDirectory": "/etc/", "RuntimeDirectory": "/run/",
}

# --------------------------------------------------------------------------------------------- utilidades


def a_bool(valor):
    if valor is None:
        return None
    v = valor.strip().lower()
    if v in ("yes", "true", "on", "1", "y", "t"):
        return True
    if v in ("no", "false", "off", "0", "n", "f"):
        return False
    return None


_SUFIJOS = {"": 1, "B": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4, "P": 1024 ** 5,
            "E": 1024 ** 6}


def a_bytes(valor):
    """Tamaño de systemd (base 1024, como parse_size()). Devuelve int, o None si no es un tamaño absoluto."""
    if valor is None:
        return None
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*([KMGTPEB]?)\s*", valor)
    if not m:
        return None  # infinity, porcentajes y basura no son un límite exacto
    return int(round(float(m.group(1)) * _SUFIJOS[m.group(2)]))


def dividir(valor):
    try:
        return shlex.split(valor)
    except ValueError:
        return valor.split()


def bajo(ruta_hija, ruta_padre):
    """True si ruta_hija es ruta_padre o está debajo."""
    h = ruta_hija.rstrip("/") or "/"
    p = ruta_padre.rstrip("/") or "/"
    return h == p or h.startswith(p + "/") or p == "/"


def limpiar_ruta(token):
    """Quita los prefijos '-' y '+' de ReadWritePaths= y similares, y el ':destino[:opciones]' de BindPaths=."""
    t = token.lstrip("-+")
    if ":" in t:
        t = t.split(":", 1)[0]
    return t


def falta(*rutas):
    """Mensaje de fallo estándar por ausencia de ficheros."""
    return "falta " + ", ".join(rel(r) for r in rutas) + " (T-004 aún no implementada o fichero mal nombrado)"


# --------------------------------------------------------------------------------------------- unidades


class Unidad:
    """Unidad de systemd ya fusionada con sus drop-ins, conservando claves repetidas y su orden."""

    def __init__(self, nombre, ficheros):
        self.nombre = nombre
        self.ficheros = ficheros
        self.secciones = {}
        self.texto = ""
        for f in ficheros:
            with open(f, encoding="utf-8") as h:
                contenido = h.read()
            self.texto += contenido + "\n"
            self._leer(contenido)

    def _leer(self, contenido):
        seccion = None
        logicas = []
        acumulada = ""
        for cruda in contenido.splitlines():
            linea = cruda.rstrip("\r")
            limpia = linea.strip()
            if acumulada and (limpia.startswith("#") or limpia.startswith(";")):
                continue  # systemd ignora comentarios dentro de una continuación
            if linea.endswith("\\"):
                acumulada += linea[:-1] + " "
                continue
            logicas.append(acumulada + linea)
            acumulada = ""
        if acumulada:
            logicas.append(acumulada)
        for linea in logicas:
            s = linea.strip()
            if not s or s.startswith("#") or s.startswith(";"):
                continue
            if s.startswith("[") and s.endswith("]"):
                seccion = s[1:-1].strip()
                self.secciones.setdefault(seccion, [])
                continue
            if "=" not in s or seccion is None:
                continue
            clave, valor = s.split("=", 1)
            self.secciones[seccion].append((clave.strip(), valor.strip()))

    def asignaciones(self, clave, seccion="Service"):
        """Valores de una clave de lista tras el último reseteo (asignación vacía)."""
        valores = []
        for k, v in self.secciones.get(seccion, []):
            if k == clave:
                if v == "":
                    valores = []
                else:
                    valores.append(v)
        return valores

    def todas(self, clave, seccion="Service"):
        return [v for k, v in self.secciones.get(seccion, []) if k == clave]

    def ultimo(self, clave, seccion="Service"):
        """Valor efectivo de una clave escalar: gana la última; la vacía vuelve al valor por defecto (None)."""
        valor = None
        for k, v in self.secciones.get(seccion, []):
            if k == clave:
                valor = v if v != "" else None
        return valor

    def tokens(self, clave, seccion="Service"):
        res = []
        for v in self.asignaciones(clave, seccion):
            res.extend(dividir(v))
        return res

    def capacidades(self, clave):
        """Conjunto efectivo de CapabilityBoundingSet=/AmbientCapabilities=.

        Devuelve None si no se fija (sin límite), ("solo", S) o ("todas_menos", E). Semántica de systemd.exec(5):
        la asignación vacía resetea al conjunto vacío; las líneas se unen; '~' resta (sobre "todas" si no había
        nada fijado).
        """
        estado = None
        for k, v in self.secciones.get("Service", []):
            if k != clave:
                continue
            if v == "":
                estado = ("solo", set())
                continue
            items = set(v.lstrip("~").split())
            if v.startswith("~"):
                if estado is None:
                    estado = ("todas_menos", items)
                elif estado[0] == "solo":
                    estado = ("solo", estado[1] - items)
                else:
                    estado = ("todas_menos", estado[1] | items)
            else:
                if estado is None:
                    estado = ("solo", items)
                elif estado[0] == "solo":
                    estado = ("solo", estado[1] | items)
                else:
                    estado = ("todas_menos", estado[1] - items)
        return estado

    def lista_filtro(self, clave):
        """(modo, positivas, efectivo) de RestrictAddressFamilies=/SystemCallFilter=.

        modo: None, 'permitir' o 'denegar'. En 'permitir', positivas son las entradas añadidas sin '~' tras el último
        reseteo y efectivo es lo que queda tras restar las '~'. En 'denegar', ambos son la lista denegada.
        """
        modo, conjunto, positivas = None, set(), set()
        for k, v in self.secciones.get("Service", []):
            if k != clave:
                continue
            if v == "":
                modo, conjunto, positivas = None, set(), set()
                continue
            if v.strip() == "none":
                modo, conjunto, positivas = "permitir", set(), set()
                continue
            negada = v.startswith("~")
            items = {i.split(":", 1)[0] for i in v.lstrip("~").split()}
            if modo is None:
                modo = "denegar" if negada else "permitir"
                conjunto = set(items)
                if not negada:
                    positivas |= items
            elif modo == "permitir":
                if negada:
                    conjunto -= items
                else:
                    conjunto |= items
                    positivas |= items
            else:
                if negada:
                    conjunto |= items
                else:
                    conjunto -= items
        return modo, (positivas if modo == "permitir" else conjunto), conjunto

    def grupos(self):
        """Grupos que la unidad da al proceso: Group= y SupplementaryGroups=."""
        res = set(self.tokens("SupplementaryGroups"))
        g = self.ultimo("Group")
        if g:
            res.add(g)
        return res

    def exec_lineas(self):
        """[(clave, prefijos, argv)] de todas las Exec*= efectivas."""
        res = []
        for clave in CLAVES_EXEC:
            for v in self.asignaciones(clave):
                m = re.match(r"^([@\-:+!|]*)(.*)$", v)
                prefijos, resto = m.group(1), m.group(2)
                res.append((clave, prefijos, dividir(resto)))
        return res

    def rutas_que_alcanza(self):
        """[(clave, ruta)] de las claves que dan acceso a rutas del sistema de ficheros."""
        res = []
        for clave in CLAVES_RUTAS:
            for t in self.tokens(clave):
                res.append((clave, limpiar_ruta(t)))
        for clave, base in CLAVES_DIRECTORIOS.items():
            for t in self.tokens(clave):
                res.append((clave, base + t.split(":", 1)[0].strip("/")))
        return res

    def rutas_escribibles(self):
        res = [limpiar_ruta(t) for t in self.tokens("ReadWritePaths")]
        for clave, base in CLAVES_DIRECTORIOS.items():
            res += [base + t.split(":", 1)[0].strip("/") for t in self.tokens(clave)]
        return res


def dir_systemd():
    return ruta("deploy", "systemd")


def fichero_unidad(nombre):
    return os.path.join(dir_systemd(), nombre + ".service")


def cargar_unidad(nombre):
    """Carga deploy/systemd/<nombre>.service y sus drop-ins. Lanza AssertionError si falta."""
    principal = fichero_unidad(nombre)
    if not os.path.isfile(principal):
        raise AssertionError(falta(principal))
    ficheros = [principal]
    dropins = principal + ".d"
    if os.path.isdir(dropins):
        ficheros += [os.path.join(dropins, f) for f in sorted(os.listdir(dropins)) if f.endswith(".conf")]
    return Unidad(nombre, ficheros)


def todas_las_unidades_de_servicio():
    """Todas las *.service de deploy/systemd (las esperadas y cualquier otra que aparezca)."""
    d = dir_systemd()
    if not os.path.isdir(d):
        raise AssertionError(falta(d))
    nombres = sorted(f[:-len(".service")] for f in os.listdir(d) if f.endswith(".service"))
    if not nombres:
        raise AssertionError("deploy/systemd/ no contiene ninguna unidad .service; " + falta(fichero_unidad("vanaheimd")))
    return {n: cargar_unidad(n) for n in nombres}


def dropins_slice():
    """[(uid, ruta_dir)] de los directorios user-<uid>.slice.d en deploy/systemd."""
    d = dir_systemd()
    if not os.path.isdir(d):
        raise AssertionError(falta(d))
    res = []
    for f in sorted(os.listdir(d)):
        m = re.fullmatch(r"user-(\d+)\.slice\.d", f)
        if m and os.path.isdir(os.path.join(d, f)):
            res.append((int(m.group(1)), os.path.join(d, f)))
    return res


def cargar_slice(ruta_dir):
    confs = [os.path.join(ruta_dir, f) for f in sorted(os.listdir(ruta_dir)) if f.endswith(".conf")]
    if not confs:
        raise AssertionError("el drop-in %s no tiene ningún .conf" % rel(ruta_dir))
    return Unidad(os.path.basename(ruta_dir)[:-2], confs)


# --------------------------------------------------------------------------------------------- sysusers


class SysUsers:
    """Declaraciones de deploy/sysusers.d/*.conf (sysusers.d(5) de systemd 252)."""

    def __init__(self, ficheros):
        self.ficheros = ficheros
        self.usuarios = {}   # nombre -> dict(id, gecos, home, shell, uid, grupo_primario, fichero)
        self.grupos = {}     # nombre -> dict(id)
        self.miembros = []   # (usuario, grupo)
        for f in ficheros:
            with open(f, encoding="utf-8") as h:
                for n, cruda in enumerate(h, 1):
                    s = cruda.strip()
                    if not s or s.startswith("#"):
                        continue
                    campos = dividir(s)
                    while len(campos) < 6:
                        campos.append("-")
                    tipo, nombre, ident, gecos, home, shell = campos[:6]
                    t = tipo[0]
                    if t == "u":
                        uid, primario = ident, nombre
                        if ":" in ident:
                            uid, primario = ident.split(":", 1)
                        self.usuarios[nombre] = {
                            "id": ident, "uid": uid, "grupo_primario": primario, "gecos": gecos,
                            "home": home, "shell": shell, "fichero": "%s:%d" % (rel(f), n)}
                        self.grupos.setdefault(primario, {"id": ident})
                    elif t == "g":
                        self.grupos[nombre] = {"id": ident}
                    elif t == "m":
                        self.miembros.append((nombre, ident))

    def miembros_de(self, grupo):
        res = {u for u, g in self.miembros if g == grupo}
        res |= {u for u, d in self.usuarios.items() if d["grupo_primario"] == grupo and u != grupo}
        return res

    def grupos_de(self, usuario):
        res = {g for u, g in self.miembros if u == usuario}
        d = self.usuarios.get(usuario)
        if d and d["grupo_primario"] != usuario:
            res.add(d["grupo_primario"])
        return res


def cargar_sysusers():
    d = ruta("deploy", "sysusers.d")
    ficheros = sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".conf")) if os.path.isdir(d) else []
    if not ficheros:
        raise AssertionError(falta(os.path.join(d, "*.conf")))
    return SysUsers(ficheros)


# --------------------------------------------------------------------------------------------- tmpfiles


class TmpFiles:
    """Líneas de deploy/tmpfiles.d/*.conf (tmpfiles.d(5))."""

    def __init__(self, ficheros):
        self.ficheros = ficheros
        self.lineas = []  # dict(tipo, ruta, modo, usuario, grupo, origen)
        for f in ficheros:
            with open(f, encoding="utf-8") as h:
                for n, cruda in enumerate(h, 1):
                    s = cruda.strip()
                    if not s or s.startswith("#"):
                        continue
                    campos = dividir(s)
                    while len(campos) < 5:
                        campos.append("-")
                    self.lineas.append({
                        "tipo": campos[0], "letra": campos[0][0], "ruta": campos[1].rstrip("/") or "/",
                        "modo": campos[2], "usuario": campos[3], "grupo": campos[4],
                        "origen": "%s:%d" % (rel(f), n)})

    def directorios(self):
        return [l for l in self.lineas if l["letra"] in "dDvqQ"]


def a_modo(texto):
    """Modo octal de tmpfiles ('0700', '~0700', ':0700'); None si es '-' o inválido."""
    t = texto.lstrip("~:")
    if not re.fullmatch(r"[0-7]{3,4}", t):
        return None
    return int(t, 8)


def cargar_tmpfiles():
    d = ruta("deploy", "tmpfiles.d")
    ficheros = sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".conf")) if os.path.isdir(d) else []
    if not ficheros:
        raise AssertionError(falta(os.path.join(d, "*.conf")))
    return TmpFiles(ficheros)


def ficheros_obligatorios():
    """Rutas que deben existir para que tenga sentido levantar el contenedor."""
    faltan = [fichero_unidad(n) for n in SERVICIOS if not os.path.isfile(fichero_unidad(n))]
    for sub in ("sysusers.d", "tmpfiles.d"):
        d = ruta("deploy", sub)
        if not (os.path.isdir(d) and any(f.endswith(".conf") for f in os.listdir(d))):
            faltan.append(os.path.join(d, "*.conf"))
    return faltan


# --------------------------------------------------------------------------------------------- Docker

IMAGEN = "vanaheim-t004-systemd:bookworm"
DOCKERFILE = (
    "FROM debian:bookworm\n"
    "RUN apt-get update \\\n"
    " && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends systemd systemd-sysv dbus gpiod \\\n"
    " && rm -rf /var/lib/apt/lists/*\n"
)

#: Script de prueba que se pone en el lugar de ExecStart para el nivel 3. Consume $1 bytes en el propio proceso
#: principal (la sustitución de órdenes de dash guarda la cadena entera) y, si nadie lo mata, se queda vivo.
CONSUMIDOR = (
    "#!/bin/sh\n"
    "# Prueba de AC-014 (T-004): consume $1 bytes en el proceso principal; si sobrevive, se queda dormido.\n"
    "v=$(head -c \"$1\" /dev/zero | tr -c 'a' 'a')\n"
    "echo \"vanaheim-prueba: sobreviví con ${#v} bytes\"\n"
    "exec sleep infinity\n"
)
DORMIR = "#!/bin/sh\n# Prueba de AC-006 (T-004): ocupa el lugar del binario real.\nexec sleep infinity\n"
STUB = "#!/bin/sh\n# Sustituto de un binario de Vanaheim para las pruebas de T-004.\nexit 0\n"

RUTA_CONSUMIDOR = PREFIJO_BINARIOS + "prueba-consumir-memoria"
RUTA_DORMIR = PREFIJO_BINARIOS + "prueba-dormir"

INSTALAR = r"""set -e
getent group gpio >/dev/null || groupadd -r gpio
id jalcala >/dev/null 2>&1 || useradd -m -s /bin/bash jalcala
mkdir -p /etc/sysusers.d /etc/tmpfiles.d /etc/systemd/system
for f in /fuente-deploy/sysusers.d/*.conf; do install -m 0644 "$f" /etc/sysusers.d/; done
for f in /fuente-deploy/tmpfiles.d/*.conf; do install -m 0644 "$f" /etc/tmpfiles.d/; done
for f in /fuente-deploy/systemd/*; do
  if [ -f "$f" ]; then install -m 0644 "$f" /etc/systemd/system/; fi
  if [ -d "$f" ]; then
    d=/etc/systemd/system/$(basename "$f"); mkdir -p "$d"
    for g in "$f"/*.conf; do [ -f "$g" ] && install -m 0644 "$g" "$d/"; done
  fi
done
systemd-sysusers
systemd-tmpfiles --create
"""


def docker_exe():
    return os.environ.get("VANAHEIM_DOCKER") or "docker"


def sin_docker_pedido():
    return os.environ.get("VANAHEIM_SIN_DOCKER") == "1"


def ejecutar(args, entrada=None, timeout=120):
    # En bytes: en modo texto, Windows convertiría los \n de los scripts en \r\n y sh dentro del contenedor fallaría.
    datos = entrada.encode("utf-8") if entrada is not None else None
    try:
        p = subprocess.run(args, input=datos, capture_output=True, timeout=timeout)
        salida = (p.stdout or b"") + (p.stderr or b"")
        return p.returncode, salida.decode("utf-8", errors="replace").replace("\r\n", "\n")
    except FileNotFoundError as e:
        return 127, str(e)
    except subprocess.TimeoutExpired as e:
        return 124, "tiempo agotado (%ss): %s" % (timeout, " ".join(args))


def docker_disponible():
    exe = docker_exe()
    if shutil.which(exe) is None and not os.path.isfile(exe):
        return False, "no se encuentra el ejecutable '%s'" % exe
    rc, out = ejecutar([exe, "version", "--format", "{{.Server.Version}}"], timeout=60)
    if rc != 0:
        return False, "'%s version' devolvió %d: %s" % (exe, rc, out.strip()[-400:])
    return True, out.strip()


class Contenedor:
    """Contenedor debian:bookworm con systemd 252 como PID 1 y el deploy/ de VANAHEIM_RAIZ instalado."""

    def __init__(self):
        self.nombre = "vanaheim-t004-" + uuid.uuid4().hex[:10]
        self.vivo = False

    #: docker exec deja sus procesos en la raíz del cgroup del contenedor. Con cgroup v2, un cgroup con procesos no
    #: puede activar controladores para sus hijos: si systemd reorganiza el árbol mientras hay un docker exec vivo
    #: en la raíz, el controlador memory no llega a las unidades y MemoryMax no se aplica (visto en la validación).
    #: Cada exec se muda primero a un cgroup hermano propio.
    PRELUDIO = ("mkdir -p /sys/fs/cgroup/vanaheim-pruebas 2>/dev/null; "
                "echo $$ > /sys/fs/cgroup/vanaheim-pruebas/cgroup.procs 2>/dev/null; ")

    def sh(self, script, timeout=120, entrada=None):
        """Ejecuta un script de sh dentro del contenedor (por stdin, sin problemas de comillas)."""
        if entrada is None:
            return ejecutar([docker_exe(), "exec", "-i", self.nombre, "sh", "-c", self.PRELUDIO + "exec sh -s"],
                            entrada=script, timeout=timeout)
        return ejecutar([docker_exe(), "exec", "-i", self.nombre, "sh", "-c", self.PRELUDIO + script],
                        entrada=entrada, timeout=timeout)

    def controlador_memoria(self):
        """True si systemd tiene activo el controlador memory para sus hijos en la raíz del contenedor."""
        _, out = self.sh("cat /sys/fs/cgroup/cgroup.subtree_control")
        return "memory" in out.split()

    def escribir(self, ruta_dentro, contenido, modo="0644"):
        rc, out = self.sh("mkdir -p \"$(dirname '%s')\" && cat > '%s' && chmod %s '%s'"
                          % (ruta_dentro, ruta_dentro, modo, ruta_dentro), entrada=contenido)
        if rc != 0:
            raise RuntimeError("no pude escribir %s en el contenedor: %s" % (ruta_dentro, out))

    def preparar(self, stubs_exec=True):
        exe = docker_exe()
        rc, out = ejecutar([exe, "build", "-q", "-t", IMAGEN, "-"], entrada=DOCKERFILE, timeout=900)
        if rc != 0:
            raise RuntimeError("no se pudo construir la imagen %s (¿sin red para apt?): %s" % (IMAGEN, out[-1500:]))
        rc, out = ejecutar([exe, "run", "-d", "--name", self.nombre, "--privileged", "--cgroupns=private",
                            "--tmpfs", "/run", "--tmpfs", "/run/lock", IMAGEN, "/lib/systemd/systemd"], timeout=120)
        if rc != 0:
            raise RuntimeError("no arrancó el contenedor con systemd: %s" % out[-1500:])
        self.vivo = True
        self._esperar_systemd()
        rc, out = ejecutar([exe, "cp", ruta("deploy"), "%s:/fuente-deploy" % self.nombre], timeout=120)
        if rc != 0:
            raise RuntimeError("docker cp de deploy/ falló: %s" % out[-800:])
        rc, out = self.sh(INSTALAR, timeout=180)
        if rc != 0:
            raise RuntimeError("la instalación de sysusers/tmpfiles/unidades falló (rc=%d):\n%s" % (rc, out[-3000:]))
        self.salida_instalacion = out
        if stubs_exec:
            self._stubs()
        self.escribir(RUTA_CONSUMIDOR, CONSUMIDOR, "0755")
        self.escribir(RUTA_DORMIR, DORMIR, "0755")
        for _intento in range(5):
            rc, out = self.sh("systemctl daemon-reload", timeout=120)
            if rc != 0:
                raise RuntimeError("daemon-reload falló: %s" % out)
            if self.controlador_memoria():
                break
            time.sleep(1)
        else:
            raise RuntimeError("entorno: systemd no activó el controlador memory en el cgroup del contenedor; "
                               "MemoryMax no se aplicaría y la prueba no diría nada de las unidades")

    def _corriendo(self):
        rc, out = ejecutar([docker_exe(), "inspect", "-f", "{{.State.Running}}", self.nombre], timeout=60)
        return rc == 0 and out.strip() == "true"

    def diagnostico(self):
        """Estado del contenedor para un fallo de entorno: docker inspect, PID 1 y las últimas líneas de su log."""
        exe = docker_exe()
        _, estado = ejecutar([exe, "inspect", "-f",
                              "status={{.State.Status}} running={{.State.Running}} exit={{.State.ExitCode}} "
                              "oom={{.State.OOMKilled}} error={{.State.Error}}", self.nombre], timeout=60)
        _, comm = ejecutar([exe, "exec", self.nombre, "cat", "/proc/1/comm"], timeout=60)
        _, logs = ejecutar([exe, "logs", "--tail", "60", self.nombre], timeout=60)
        return ("\n--- docker inspect: %s\n--- /proc/1/comm: %s\n--- docker logs --tail 60:\n%s"
                % (estado.strip(), comm.strip(), logs.rstrip()))

    def _esperar_systemd(self, plazo=90):
        """Espera a que systemd (PID 1) atienda en su bus privado y llegue a running o degraded.

        systemctl falla al instante con "Failed to connect to bus" si PID 1 aún no ha creado /run/systemd/private:
        is-system-running --wait no espera a eso. Primero se espera al socket, vigilando que el contenedor siga
        vivo; luego se llama a is-system-running --wait con el plazo que quede, reintentando si el bus aún no está.
        """
        fin = time.time() + plazo
        while True:
            if not self._corriendo():
                raise RuntimeError("el contenedor con systemd murió antes de estar listo" + self.diagnostico())
            _, out = self.sh("test -S /run/systemd/private && echo bus-listo || echo bus-ausente", timeout=60)
            if out.strip().endswith("bus-listo"):
                break
            if time.time() >= fin:
                raise RuntimeError("systemd no creó /run/systemd/private en %d s" % plazo + self.diagnostico())
            time.sleep(1)
        estado, out = "", ""
        while True:
            resto = max(5, int(fin - time.time()))
            _, out = self.sh("timeout %d systemctl is-system-running --wait 2>&1 || true" % resto, timeout=resto + 60)
            estado = out.strip().splitlines()[-1] if out.strip() else ""
            if estado in ("running", "degraded"):
                return
            if "Failed to connect to bus" not in out or time.time() >= fin or not self._corriendo():
                break
            time.sleep(1)
        raise RuntimeError("systemd no llegó a running en el contenedor (estado '%s'): %s%s"
                           % (estado, out[-800:], self.diagnostico()))

    def _stubs(self):
        """Crea un ejecutable 'exit 0' en cada ruta absoluta de Exec*= que no exista en el contenedor."""
        rutas = set()
        for unidad in todas_las_unidades_de_servicio().values():
            for _clave, _pref, argv in unidad.exec_lineas():
                if argv and argv[0].startswith("/"):
                    rutas.add(argv[0])
        for r in sorted(rutas):
            rc, _ = self.sh("test -e '%s'" % r)
            if rc != 0:
                self.escribir(r, STUB, "0755")

    def systemctl_show(self, unidad, *props):
        rc, out = self.sh("systemctl show %s %s" % (" ".join("-p " + p for p in props), unidad))
        res = {}
        for l in out.splitlines():
            if "=" in l:
                k, v = l.split("=", 1)
                res[k] = v
        return res

    def journal(self, unidad):
        rc, out = self.sh("journalctl -u %s -o json --no-pager" % unidad, timeout=60)
        entradas = []
        for l in out.splitlines():
            l = l.strip()
            if l.startswith("{"):
                try:
                    entradas.append(json.loads(l))
                except ValueError:
                    pass
        return entradas

    def destruir(self):
        if self.vivo:
            ejecutar([docker_exe(), "rm", "-f", self.nombre], timeout=120)
            self.vivo = False


class CasoConDocker(unittest.TestCase):
    """Base de los niveles 2 y 3: un contenedor por clase; cada prueba FALLA con la causa si no se pudo preparar.

    - VANAHEIM_SIN_DOCKER=1 -> skip explícito de toda la clase, con su motivo.
    - Faltan ficheros de deploy -> cada prueba falla con "falta deploy/...".
    - Docker no disponible -> cada prueba falla diciendo cómo omitirlas a propósito.
    """

    contenedor = None
    motivo = None
    stubs_exec = True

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
        cls.contenedor = Contenedor()
        try:
            cls.contenedor.preparar(stubs_exec=cls.stubs_exec)
            cls.preparar_clase()
        except (RuntimeError, AssertionError) as e:
            cls.motivo = "no se pudo preparar el contenedor de prueba: %s" % e

    @classmethod
    def preparar_clase(cls):
        """Gancho para preparación adicional de cada clase."""

    @classmethod
    def tearDownClass(cls):
        if cls.contenedor is not None:
            cls.contenedor.destruir()

    def setUp(self):
        if self.motivo:
            self.fail(self.motivo)


def esperar(condicion, timeout, intervalo=0.5):
    fin = time.time() + timeout
    ultimo = None
    while time.time() < fin:
        ultimo = condicion()
        if ultimo:
            return ultimo
        time.sleep(intervalo)
    return ultimo

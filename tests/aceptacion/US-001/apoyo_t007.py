"""Apoyo común de las pruebas de aceptación protegidas de T-007 (HIG-321).

T-007: la misma orden de instalar una versión (`vanaheim-instalar --desde --sumas --firma`) crea además los usuarios y
los directorios, instala las unidades de systemd y las arranca; y `--volver` repone las definiciones. Este módulo
contiene:

- el ORÁCULO: códigos, palabras, plazos y el estado que se espera de cada unidad;
- la fabricación de paquetes: el `deploy/` REAL del repositorio (unidades, sysusers.d, tmpfiles.d y el drop-in de
  user-470.slice) con binarios falsos, porque los servicios todavía no existen;
- el entorno del nivel 2: el instalador compilado, en contenedores con systemd como PID 1, uno por escenario y hasta
  A_LA_VEZ a la vez.

El oráculo sale de la reformulación X1 de T-007 (Jeremi, 2026-12-26; plan de construcción 0.2.10), ADR-0001 1.0.1
(decisión 3), ADR-0002, AC-006 y las unidades de T-004. Nunca de una implementación: cuando se escribió no existía
ninguna. Lo que X1 deja abierto lo decidió el evaluador y está en la sección T-007 del README, validado
por Jeremi en CP-2.1 (2026-12-26).

Reutiliza sin cambiarlos apoyo_t001 (lectores), apoyo_t003 (compilación, tar, firma, resultado de una ejecución) y
apoyo_t004 (contenedor con systemd y oráculo de AC-006).

Variables de entorno: las de T-001 (VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER, VANAHEIM_IMAGEN_RUST).
"""

import atexit
import concurrent.futures
import os
import re
import shlex
import shutil
import tempfile
import threading
import time
import unittest
import uuid

import apoyo_t001 as T1
import apoyo_t003 as T3
import apoyo_t004 as T4

# --------------------------------------------------------------------------------------------- oráculo

BASE, ACTUAL, ANTERIOR = T3.BASE, T3.ACTUAL, T3.ANTERIOR
PREFIJO = T3.PREFIJO_BINARIOS
RC_OK, RC_ERROR, RC_VERIFICACION, RC_VERSION, RC_SALUD = (T3.RC_OK, T3.RC_ERROR, T3.RC_VERIFICACION, T3.RC_VERSION,
                                                          T3.RC_SALUD)
RC_SIN_ANTERIOR = T3.RC_SIN_ANTERIOR
#: X1 punto 1: precondición del Pi incumplida, el mismo código que en T-005.
RC_PRECONDICION = 8

#: Palabra que la salida tiene que contener con el código 8 (evaluador; validado por Jeremi, CP-2.1, 2026-12-26).
PALABRA_MEMORIA, PALABRA_JALCALA, PALABRA_UID = "memory", "jalcala", "470"

UID_VOR = "470"
PLAZO_VOLVER = T3.PLAZO_VOLVER
PLAZO_VUELTA_SOLA = T3.PLAZO_VUELTA_SOLA

#: Los cinco servicios reales de T-004 (AC-006), con su usuario y sus grupos.
SERVICIOS = T4.SERVICIOS
REALES = tuple(SERVICIOS)
SLICE = "user-470.slice"
DROPIN_SLICE = "user-470.slice.d/50-vanaheim-vor.conf"
MIB = 1024 * 1024

#: N y N+1 de los escenarios, y una versión anterior a las dos que solo trae el instalador, como las de hoy.
VACIA, N, N1 = "1.0.0", "1.1.0", "1.2.0"
#: La que se ordena después de cortar N -> N+1 a mitad.
N2 = "1.3.0"

# Unidades añadidas por la prueba para los casos que los cinco servicios reales no cubren. Su texto es el de
# vanaheim-gna.service (usuario y endurecimiento incluidos) con otro ExecStart.
PARADA = "vanaheim-t007-parada"  # Jeremi la paró; sigue habilitada
APAGADA = "vanaheim-t007-apagada"  # Jeremi la paró y la deshabilitó
SUELTA = "vanaheim-t007-suelta"  # Jeremi la deshabilitó, pero sigue en marcha
FUERA = "vanaheim-t007-fuera"  # N+1 trae su unidad, pero no su binario; en marcha y deshabilitada
RETIRADA = "vanaheim-t007-retirada"  # N+1 no trae ni la unidad ni el binario; parada y habilitada
TAPADA = "vanaheim-t007-tapada"  # Jeremi la enmascaró
SIN_BINARIO = "vanaheim-radio"  # llega la unidad antes que el binario
DE_FUERA = "vanaheim-t007-de-fuera"  # su ExecStart no está en /opt/vanaheim/actual/bin/
EXTRA = (PARADA, APAGADA, SUELTA, FUERA, RETIRADA, TAPADA)
#: La deja --preparar (T-005). Se llama vanaheim-*, pero no viene en el paquete: el instalador no la toca.
CORTAFUEGOS = "vanaheim-cortafuegos"

OBSERVADAS = REALES + EXTRA + (SIN_BINARIO, DE_FUERA, CORTAFUEGOS)

USUARIO_NUEVO = "vanaheim-t007"  # lo añade el sysusers.d de N+1
DIR_NUEVO = "/var/lib/vanaheim-t007"  # lo añade el tmpfiles.d de N+1

raiz, ruta, rel, leer = T1.raiz, T1.ruta, T1.rel, T1.leer
sha256 = T3.sha256
destino_es = T3.destino_es

# --------------------------------------------------------------------------------------------- paquetes de prueba


def deploy_real():
    """{ruta relativa a deploy/: bytes} de lo que release.yml mete en el paquete: systemd, sysusers.d y tmpfiles.d."""
    res = {}
    for d in ("systemd", "sysusers.d", "tmpfiles.d"):
        base = ruta("deploy", d)
        for dirpath, _subdirs, fs in os.walk(base):
            for f in sorted(fs):
                p = os.path.join(dirpath, f)
                with open(p, "rb") as h:
                    # Un checkout de Windows puede traer CRLF; en la release son LF.
                    datos = h.read().replace(b"\r\n", b"\n")
                res[os.path.relpath(p, ruta("deploy")).replace(os.sep, "/")] = datos
    return res


SOCKET_ESTADO = "/run/vanaheim/estado.sock"

#: Lo que hace el vanaheimd falso con su socket (HIG-369): lo abre como el de verdad (quita el abandonado, no el que
#: contesta), lo deja en su sitio al morir y a quien conecta le cierra sin decirle nada. En perl, que ya está en la imagen.
#: Sin comillas simples: va dentro de unas de sh. Modos:
#:
#: - abre: desde que arranca. Es el de todos los paquetes de T-007; los demás son de T-081.
#: - tarde: a los `segundos`.
#: - nunca: sigue en marcha sin abrirlo.
#: - una-vez: lo abre en su primer arranque y en los siguientes no.
#: - y-muere: como una-vez, pero ese primer arranque termina con error a los 2 s.
SERVIDOR_ESTADO = r"""
use strict; use Socket; $| = 1;
my ($ruta, $modo, $segundos) = @ARGV; my $primera = "$ruta-prueba-primera";
print "prueba-t081 arranca\n"; $SIG{TERM} = sub { print "prueba-t081 para\n"; exit 0 };
if ($modo eq "una-vez" || $modo eq "y-muere") {
  if (-e $primera) { $modo = "nunca" } else { open(my $f, ">", $primera) or die "no se pudo dejar la marca: $!" }
}
if ($modo eq "nunca") { sleep 3600 while 1 }
my $desde = time; while ((my $queda = $desde + $segundos - time) > 0) { sleep $queda }
my $s;
sub abrir {
  socket($s, PF_UNIX, SOCK_STREAM, 0) or return 0;
  if (-e $ruta) {
    return 0 if connect($s, sockaddr_un($ruta)) or !$!{ECONNREFUSED} or !unlink $ruta;
    socket($s, PF_UNIX, SOCK_STREAM, 0) or return 0;
  }
  return bind($s, sockaddr_un($ruta)) && chmod(0660, $ruta) && listen($s, 16);
}
sleep 1 until abrir();
$SIG{ALRM} = sub { exit 1 }; alarm 2 if $modo eq "y-muere";
while (1) { my $c; close $c if accept($c, $s) }
"""


def binario_falso(nombre, etiqueta, malo=False, socket="abre", segundos=0):
    """Script que se queda en marcha y deja en el entorno de su proceso (que root lee en /proc) qué versión corre y
    qué puede hacer desde dentro de su unidad real: listar el .ssh de acciones y crear un fichero en /run/vanaheim.
    Muere al segundo si es el malo o si la definición de la unidad pone PRUEBA_T007_MUERE. El de vanaheimd abre además su
    socket (`socket` y `segundos`, ver SERVIDOR_ESTADO)."""
    sigue = "sleep infinity"
    if nombre == "vanaheimd":
        sigue = "perl -e '%s' %s %s %d" % (SERVIDOR_ESTADO, SOCKET_ESTADO, socket, segundos)
    return ("""#!/bin/sh
# Binario falso de la prueba T-007.
if [ -n "%(malo)s$PRUEBA_T007_MUERE" ]; then sleep 1; exit 1; fi
ssh=no
if ls -A /var/lib/vanaheim-acciones/.ssh >/dev/null 2>&1; then ssh=si; fi
run=no
f=/run/vanaheim/prueba-t007-$$
if ( : > "$f" ) 2>/dev/null; then run=si; rm -f "$f"; fi
exec env PRUEBA_T007_CORRE="%(etiqueta)s" PRUEBA_T007_SSH=$ssh PRUEBA_T007_RUN=$run %(sigue)s
""" % {"malo": "si" if malo else "", "etiqueta": "%s %s" % (nombre, etiqueta), "sigue": sigue}).encode()


def con_directivas(texto, directivas):
    """La unidad con más directivas al final de [Service]."""
    a = b"\n[Install]\n"
    if texto.count(a) != 1:
        raise RuntimeError("entorno: una unidad de deploy/systemd no tiene exactamente una sección [Install]")
    return texto.replace(a, b"\n" + directivas.encode() + b"\n[Install]\n")


def unidad_extra(nombre, exec_start=None):
    """Una unidad más, con el texto de vanaheim-gna.service y otro ExecStart."""
    t = deploy_real()["systemd/vanaheim-gna.service"].decode("utf-8")
    t, n = re.subn(r"(?m)^ExecStart=.*$", lambda _m: "ExecStart=" + (exec_start or PREFIJO + nombre), t)
    if n != 1:
        raise RuntimeError("entorno: vanaheim-gna.service no tiene un solo ExecStart")
    return re.sub(r"(?m)^Description=.*$", lambda _m: "Description=Prueba T-007 (%s)" % nombre, t).encode()


def contenido(version, binarios, extra=(), sin_unidad=(), directivas=None, malos=(), slice_vor=None, sysusers="",
              tmpfiles=""):
    """{ruta en el tar: (modo, bytes)} de un paquete como el de release.yml.

    - binarios: {nombre: etiqueta}; una etiqueta igual en dos versiones da el mismo binario.
    - extra: {nombre: bytes} de unidades añadidas; sin_unidad: unidades reales que el paquete no trae.
    - directivas: {unidad: texto} que se añade a su [Service]; slice_vor: MemoryMax del drop-in de user-470.slice.
    - sysusers, tmpfiles: líneas añadidas a los ficheros reales."""
    res = {"bin/vanaheim-instalar": (0o755, ("#!/bin/sh\n# instalador %s\n" % version).encode())}
    for b, etiqueta in binarios.items():
        res["bin/" + b] = (0o755, binario_falso(b, etiqueta, malo=b in malos))
    for p, datos in deploy_real().items():
        if p in ["systemd/%s.service" % u for u in sin_unidad]:
            continue
        if p == "sysusers.d/vanaheim.conf":
            datos += sysusers.encode()
        if p == "tmpfiles.d/vanaheim.conf":
            datos += tmpfiles.encode()
        if p == "systemd/" + DROPIN_SLICE and slice_vor:
            datos, n = re.subn(rb"(?m)^MemoryMax=.*$", lambda _m: b"MemoryMax=" + slice_vor.encode(), datos)
            if n != 1:
                raise RuntimeError("entorno: %s no tiene un solo MemoryMax" % DROPIN_SLICE)
        res["deploy/" + p] = (0o644, datos)
    for u, datos in dict(extra).items():
        res["deploy/systemd/%s.service" % u] = (0o644, datos)
    for u, d in (directivas or {}).items():
        clave = "deploy/systemd/%s.service" % u
        res[clave] = (0o644, con_directivas(res[clave][1], d))
    return res


def contenidos():
    """{clave: (versión, contenido)} de los paquetes de la suite."""
    completa = {u: N for u in REALES}
    sueltas = {SIN_BINARIO: unidad_extra(SIN_BINARIO), DE_FUERA: unidad_extra(DE_FUERA, "/usr/bin/sleep infinity")}

    def extra(u):
        # Una con argumentos: su ExecStart también es de /opt/vanaheim/actual/bin/.
        return unidad_extra(u, PREFIJO + u + " --modo b" if u == SUELTA else None)

    # acciones no cambia nunca: ni su binario ni su definición.
    n = {"vanaheimd": N, "vanaheim-acciones": "estable", "vanaheim-energia": "estable", "vanaheim-gna": N}
    n.update({u: N for u in EXTRA})
    # N+1: cambia el binario de vanaheimd; de energía, solo la definición; llega urd; gná y RETIRADA se van; FUERA
    # conserva la unidad sin su binario.
    n1 = {"vanaheimd": N1, "vanaheim-acciones": "estable", "vanaheim-energia": "estable", "urd": N1}
    n1.update({u: N1 for u in (PARADA, APAGADA, SUELTA, TAPADA)})
    marca = "Environment=PRUEBA_T007_DEF=%s\n" % N1
    kw1 = dict(extra={u: extra(u) for u in EXTRA if u != RETIRADA}, sin_unidad=("vanaheim-gna",),
               directivas={"vanaheim-energia": marca, PARADA: marca, APAGADA: marca}, slice_vor="40M",
               sysusers="u %s - \"Prueba T-007\" - /usr/sbin/nologin\n" % USUARIO_NUEVO,
               tmpfiles="d %s 0750 %s %s -\n" % (DIR_NUEVO, USUARIO_NUEVO, USUARIO_NUEVO))

    def mas(**kw):
        return dict(kw1, **kw)

    n2 = {b: N2 if etiqueta == N1 else etiqueta for b, etiqueta in n1.items()}
    muere = dict(kw1["directivas"], **{"vanaheim-energia": marca + "Environment=PRUEBA_T007_MUERE=si\n"})
    return {
        "vacia": (VACIA, contenido(VACIA, {})),
        "completa": (N, contenido(N, completa, extra=sueltas)),
        "completa-mala": (N, contenido(N, completa, extra=sueltas, malos=("urd",))),
        "n": (N, contenido(N, n, extra={u: extra(u) for u in EXTRA})),
        "n1": (N1, contenido(N1, n1, **kw1)),
        "n2": (N2, contenido(N2, n2, **kw1)),
        "solo-definicion": (N1, contenido(N1, n, extra={u: extra(u) for u in EXTRA},
                                          directivas={"vanaheim-energia": marca})),
        "n1-binario": (N1, contenido(N1, n1, **mas(malos=("vanaheimd",)))),
        "n1-nueva": (N1, contenido(N1, n1, **mas(malos=("urd",)))),
        "n1-definicion": (N1, contenido(N1, n1, **mas(directivas=muere))),
        "n1-sysusers": (N1, contenido(N1, n1, **mas(sysusers="z linea-mala-t007\n"))),
        "n1-tmpfiles": (N1, contenido(N1, n1, **mas(tmpfiles="zz /linea-mala-t007 - - -\n"))),
    }


_CONTENIDOS = {}


def contenido_de(clave):
    if not _CONTENIDOS:
        _CONTENIDOS.update(contenidos())
    return _CONTENIDOS[clave]


def definicion(clave, u):
    """SHA-256 de la unidad `u` tal como viene en el paquete, o None si el paquete no la trae."""
    e = contenido_de(clave)[1].get("deploy/systemd/%s.service" % u)
    return sha256(e[1]) if e else None


def paquetes():
    contenido_de("n")
    res = {}
    for clave, (v, f) in _CONTENIDOS.items():
        con_dir = dict(f)
        con_dir["deploy/systemd/user-470.slice.d/"] = None
        res[clave] = T3.Paquete(clave, T3.nombre_paquete_de(v), T3.construir_tar(con_dir), version=v)
    mala = T3.Paquete("otra-clave", res["completa"].nombre_local, res["completa"].datos, version=N)
    mala.clave_otra = True
    res["otra-clave"] = mala
    return res


# --------------------------------------------------------------------------------------------- Docker

A_LA_VEZ = 8

ejecutar, docker_exe = T1.ejecutar, T1.docker_exe

#: Datos y configuración que el instalador no puede tocar (X1 punto 6). Ningún contenido es un secreto.
DATOS_ETC = {
    "/etc/vanaheim/prueba-t007.toml": "sondeo = \"192.0.2.10\"\n",
    "/etc/systemd/system/vanaheimd.service.d/90-local.conf": "[Service]\nEnvironment=PRUEBA_T007_LOCAL=si\n",
    "/etc/systemd/system/vanaheim-gna.service.d/90-local.conf": "[Service]\nEnvironment=PRUEBA_T007_LOCAL=si\n",
    "/etc/systemd/system/urd.service.d/90-local.conf": "[Service]\nEnvironment=PRUEBA_T007_LOCAL=si\n",
    "/etc/systemd/system/user-470.slice.d/90-local.conf": "[Slice]\nTasksMax=123\n",
}
DATOS_VAR = {
    "/var/lib/vanaheim-acciones/pin-de-prueba": "vanaheim-acciones",
    "/var/lib/vanaheim-acciones/.ssh/llave-de-prueba": "vanaheim-acciones",
    "/var/lib/vanaheim-energia/estado-de-prueba": "vanaheim-energia",
    "/var/lib/vanaheim-gna/cursor-de-prueba": "vanaheim-gna",
    "/var/lib/urd/lecturas-de-prueba": "urd",
}

DIRS_UNIDADES = ("/etc/systemd", "/usr/lib/systemd", "/usr/local/lib/systemd", "/run/systemd/system",
                 "/run/systemd/transient")
DIRS_CONF = tuple(d + "/" + x for d in ("/etc", "/usr/lib", "/usr/local/lib", "/run")
                  for x in ("sysusers.d", "tmpfiles.d"))
#: Lo que no puede cambiar cuando la orden no toca nada: con tipo, modo, dueño, tamaño, fecha, enlace y SHA-256.
ARBOLES = ("/opt/vanaheim", "/etc/vanaheim", "/run/vanaheim", "/var/lib/vanaheim*", "/var/lib/urd", "/etc/passwd",
           "/etc/group", "/etc/shadow", "/etc/gshadow") + DIRS_UNIDADES + DIRS_CONF

PROPIEDADES = ("LoadState", "ActiveState", "SubState", "UnitFileState", "InvocationID", "MainPID", "NRestarts",
               "FragmentPath", "NeedDaemonReload", "MemoryMax")

#: MESSAGE_ID del catálogo de systemd para «Started ...»: cuenta los arranques aunque la unidad se descargue.
MENSAJE_ARRANCADA = "39f53479d3a045ac8e11786248231fbf"


DIR_CORTE = "/root/prueba-t007-corte"
SYSTEMCTL_REAL = "/usr/local/lib/prueba-t007-systemctl"
#: Hace de systemctl mientras se espera un punto en el que el instalador arranca unidades: en vez de arrancarlas, o justo
#: después de arrancarlas (rearrancado), mata al instalador. En los de la vuelta atrás solo cuenta un arranque con
#: `actual` ya de vuelta, después de otro con `actual` en la versión nueva.
SYSTEMCTL_QUE_CORTA = """#!/bin/sh
D=%(d)s
arranca=; ahora=; habilita=
for a in "$@"; do case "$a" in
  start|restart|try-restart|reload-or-restart|try-reload-or-restart) arranca=1;;
  enable|reenable) habilita=1;;
  --now) ahora=1;;
esac; done
if [ -n "$arranca" ] || { [ -n "$ahora" ] && [ -n "$habilita" ]; }; then
  corta=1
  case "$(cat $D/punto)" in rearran*)
    if [ "$(basename "$(readlink %(actual)s)")" = "$(cat $D/version)" ]; then : > $D/ida; corta=
    elif [ ! -e $D/ida ]; then corta=; fi;;
  esac
  if [ -n "$corta" ]; then
    if [ "$(cat $D/punto)" = rearrancado ]; then %(real)s "$@"; fi
    kill -9 "$(cat $D/pid)"; : > $D/cortado; exit 1
  fi
fi
exec %(real)s "$@"
""" % {"d": DIR_CORTE, "actual": ACTUAL, "real": SYSTEMCTL_REAL}

#: Puntos de corte que se reconocen por una orden de arranque a systemctl.
PUNTOS_SYSTEMCTL = ("arranque", "rearranque", "rearrancado")


class Contenedor(T3.Contenedor):
    """debian:bookworm con systemd como PID 1 que hace de Pi, sin ningún usuario ni unidad de Vanaheim (salvo la del
    cortafuegos, que deja --preparar)."""

    def __init__(self):
        super().__init__()
        self.nombre = "vanaheim-t007-" + uuid.uuid4().hex[:10]

    def preparar(self, binario, paquetes_, jalcala=True):
        exe = docker_exe()
        rc, out = ejecutar([exe, "run", "-d", "--name", self.nombre, "--privileged", "--cgroupns=private",
                            "--tmpfs", "/run", "--tmpfs", "/run/lock", T3.imagen(), "/lib/systemd/systemd"], timeout=120)
        if rc != 0:
            raise RuntimeError("entorno: no arrancó el contenedor con systemd: %s" % out[-1500:])
        self.vivo = True
        self._esperar_systemd()
        self.paquetes = paquetes_
        tmp = tempfile.mkdtemp(prefix="vanaheim-t007-paq-")
        try:
            raiz_p = os.path.join(tmp, "paquetes")
            for clave, p in paquetes_.items():
                d = os.path.join(raiz_p, clave)
                os.makedirs(d)
                for n, datos in p.ficheros().items():
                    with open(os.path.join(d, n), "wb") as h:
                        h.write(datos)
            for origen, destino in ((binario, "/usr/local/sbin/" + T3.BINARIO), (raiz_p, "/root/paquetes")):
                rc, out = ejecutar([exe, "cp", origen, "%s:%s" % (self.nombre, destino)], timeout=300)
                if rc != 0:
                    raise RuntimeError("entorno: docker cp falló: %s" % out[-800:])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        partes = [
            "set -e", "chmod 0755 /usr/local/sbin/%s" % T3.BINARIO, "M=%s" % T3.MINISIGN,
            "mkdir -p /root/claves /etc/vanaheim /root/prueba-t003", "cd /root/claves",
            "$M -G -W -p confianza.pub -s confianza.key >/dev/null", "$M -G -W -p otra.pub -s otra.key >/dev/null",
            "install -m 0644 confianza.pub %s" % T3.CLAVE_PUBLICA,
            "for d in /root/paquetes/*/; do cd \"$d\"; k=confianza; if [ -e .clave-otra ]; then k=otra; fi",
            "$M -S -s /root/claves/$k.key -m SHA256SUMS -t 'vanaheim prueba T-007' >/dev/null",
            "rm -f .clave-otra; done", "rm -f /root/claves/confianza.key /root/claves/otra.key",
            "cd /root/paquetes/n && $M -Vm SHA256SUMS -p %s >/dev/null" % T3.CLAVE_PUBLICA,
            # El cortafuegos de T-005: oneshot habilitada, fuera del paquete.
            "printf '[Unit]\\nDescription=Cortafuegos (T-005)\\n[Service]\\nType=oneshot\\nRemainAfterExit=yes\\n"
            "ExecStart=/bin/true\\n[Install]\\nWantedBy=multi-user.target\\n' > /etc/systemd/system/%s.service"
            % CORTAFUEGOS,
            "systemctl daemon-reload", "systemctl enable --now %s >/dev/null 2>&1" % CORTAFUEGOS,
        ]
        if jalcala:
            partes.append("useradd -m -u 1000 -s /bin/bash jalcala")
        for p, texto in DATOS_ETC.items():
            partes.append("mkdir -p \"$(dirname %s)\"; printf '%%s' %s > %s" % (p, shlex.quote(texto), p))
        rc, out = self.sh("\n".join(partes) + "\n", timeout=300)
        if rc != 0:
            raise RuntimeError("entorno: no se pudo dejar el estado de partida (rc=%d): %s" % (rc, out[-2000:]))
        rc, out = self.sh("cat /sys/fs/cgroup/cgroup.controllers")
        if "memory" not in out.split():
            raise RuntimeError("entorno: el Docker de esta máquina no da el controlador memory al contenedor (%s): el "
                               "instalador tendría que negarse siempre" % out.strip())

    def exigir_sh(self, script, que, timeout=120):
        rc, out = self.sh(script, timeout=timeout)
        if rc != 0:
            raise RuntimeError("entorno: %s (rc=%d): %s" % (que, rc, out[-1500:]))
        return out

    def quitar_memoria(self):
        """El kernel del Pi sin cgroup_enable=memory: cgroup.controllers sin `memory`. Se tapa el fichero con otro; el
        instalador lee la ruta de siempre, sin ningún gancho de pruebas."""
        self.exigir_sh("echo 'cpuset cpu io pids' > /run/prueba-t007-controladores && mount --bind "
                       "/run/prueba-t007-controladores /sys/fs/cgroup/cgroup.controllers && "
                       "! grep -qw memory /sys/fs/cgroup/cgroup.controllers", "no se pudo tapar cgroup.controllers")

    def devolver_memoria(self):
        self.exigir_sh("umount /sys/fs/cgroup/cgroup.controllers && grep -qw memory "
                       "/sys/fs/cgroup/cgroup.controllers", "no se pudo destapar cgroup.controllers")

    def sembrar_datos(self):
        """Un fichero en cada directorio de estado, del usuario del servicio."""
        self.exigir_sh("set -e\n" + "".join(
            "if [ -d \"$(dirname %(p)s)\" ]; then echo 'dato de prueba' > %(p)s; chown %(u)s: %(p)s; chmod 0600 %(p)s; "
            "fi\n" % {"p": p, "u": u} for p, u in DATOS_VAR.items()), "no se pudieron dejar los datos de prueba")

    def instalar(self, clave, timeout=300):
        return self.instalador(self.paquetes[clave].args(), timeout=timeout)

    def volver(self):
        return self.instalador(["--volver"], timeout=PLAZO_VOLVER + 120)

    def instalar_con_senales(self, clave):
        """Instala y, desde que aparece el directorio de la versión nueva, manda al instalador SIGHUP (se corta la
        sesión ssh), SIGTERM y SIGINT cada 0,2 s hasta que termina. Devuelve (Resultado, señales enviadas)."""
        p = self.paquetes[clave]
        argv = " ".join(shlex.quote(a) for a in p.args())
        out = self.exigir_sh(
            "D=/root/prueba-t007; rm -rf $D; mkdir -p $D\n"
            "( sh -c 'echo $$ > '$D'/pid; exec /usr/local/sbin/%s \"$@\"' x %s < /dev/null > $D/salida 2>&1; "
            "echo $? > $D/rc.tmp; mv $D/rc.tmp $D/rc ) &\n"
            "n=0; i=0\n"
            "while [ ! -e $D/rc ] && [ $i -lt 900 ]; do i=$((i+1))\n"
            "  if [ -d %s/%s ]; then for s in HUP TERM INT; do kill -$s $(cat $D/pid) 2>/dev/null && n=$((n+1)); "
            "done; fi\n  sleep 0.2\ndone\n"
            "echo \"@@rc=$(cat $D/rc 2>/dev/null) @@n=$n\"; echo @@salida; cat $D/salida\n"
            % (T3.BINARIO, argv, BASE, p.version), "no se pudo lanzar la orden con señales", timeout=300)
        m = re.search(r"@@rc=(\d*) @@n=(\d+)", out)
        if not m or not m.group(1):
            raise RuntimeError("la orden con señales no terminó: %s" % out[-1500:])
        return T3.Resultado(p.args(), int(m.group(1)), out.split("@@salida\n", 1)[-1], -1.0), int(m.group(2))

    def cortar(self, args, punto, version, corriente=False):
        """Lanza el instalador y lo mata con SIGKILL en `punto`; con `corriente`, después cae también todo lo demás
        (reiniciar). Sin ganchos: los puntos se reconocen por lo que se ve desde fuera. `version` es aquella a la que
        va la orden.

        - temporal: acaba de aparecer algo nuevo en /opt/vanaheim (la versión a medio extraer, por ejemplo);
        - directorio: está /opt/vanaheim/<version> y `actual` todavía no apunta ahí;
        - enlaces: `actual` acaba de pasar a <version>;
        - arranque: el instalador va a arrancar o reiniciar la primera unidad, que no llega a arrancar;
        - salud: vanaheimd acaba de arrancar con el binario de <version>;
        - vuelta: `actual` pasó a <version> y acaba de volver atrás;
        - rearranque: en esa vuelta atrás, el instalador va a rearrancar las unidades, que no llegan a hacerlo;
        - rearrancado: lo mismo, justo después de que systemctl las rearranque.

        En temporal, directorio, enlaces y vuelta, strace alarga cada cambio de nombre, para llegar a tiempo de cortar ahí."""
        if punto not in ("temporal", "directorio", "enlaces", "salud", "vuelta") + PUNTOS_SYSTEMCTL:
            raise ValueError(punto)
        orden = "sh -c 'echo $$ > %s/pid; exec /usr/local/sbin/%s \"$@\"' x %s" % (
            DIR_CORTE, T3.BINARIO, " ".join(shlex.quote(a) for a in args))
        if punto != "salud" and punto not in PUNTOS_SYSTEMCTL:
            ll = "?rename,?renameat,?renameat2"
            orden = "strace -f -qq -o /dev/null -e trace=%s -e inject=%s:delay_enter=%d:delay_exit=300000 %s" % (
                ll, ll, 300000 if punto == "temporal" else 1, orden)
        es = "[ \"$(basename \"$(readlink %s)\")\" = %s ]" % (ACTUAL, version)
        espera = {
            "temporal": "[ \"$(ls -A %s 2>/dev/null)\" != \"$habia\" ]" % BASE,
            "directorio": "[ -d %s/%s ]" % (BASE, version),
            "enlaces": es,
            "salud": "tr '\\0' '\\n' 2>/dev/null < /proc/$(systemctl show -p MainPID --value vanaheimd)/environ | "
                     "grep -qx 'PRUEBA_T007_CORRE=vanaheimd %s' && sleep 0.3" % version,
            "vuelta": "{ if %s; then ida=1; fi; [ -n \"$ida\" ] && ! %s; }" % (es, es),
        }.get(punto, "[ -e $D/cortado ]")
        guion = "D=%s; rm -rf $D; mkdir -p $D; ida=; habia=$(ls -A %s 2>/dev/null)\n" % (DIR_CORTE, BASE)
        if punto in PUNTOS_SYSTEMCTL:
            guion += "echo %s > $D/punto; echo %s > $D/version\n" % (punto, version)
            guion += "mv /usr/bin/systemctl %s && printf '%%s' %s > /usr/bin/systemctl && chmod 0755 " \
                     "/usr/bin/systemctl || exit 9\n" % (SYSTEMCTL_REAL, shlex.quote(SYSTEMCTL_QUE_CORTA))
        guion += (
            "( %s < /dev/null > $D/salida 2>&1; echo $? > $D/rc.tmp; mv $D/rc.tmp $D/rc ) &\n"
            "fin=$(( $(date +%%s) + 120 ))\n"
            "while [ ! -e $D/rc ] && [ $(date +%%s) -lt $fin ]; do\n"
            "  if %s; then break; fi; sleep 0.01\ndone\n"
            "kill -9 $(cat $D/pid) 2>/dev/null; wait\n" % (orden, espera))
        if punto in PUNTOS_SYSTEMCTL:
            guion += "mv -f %s /usr/bin/systemctl\n" % SYSTEMCTL_REAL
        guion += "echo \"@@rc=$(cat $D/rc)\"; echo @@salida; cat $D/salida\n"
        out = self.exigir_sh(guion, "no se pudo cortar la orden", timeout=300)
        m = re.search(r"@@rc=(\d+)", out)
        if not m:
            raise RuntimeError("entorno: la orden que había que cortar no terminó: %s" % out[-1500:])
        r = T3.Resultado(args, int(m.group(1)), out.split("@@salida\n", 1)[-1], -1.0)
        if r.rc != 137:
            raise NoCumple("había que cortar la orden en el punto «%s», pero terminó antes por su cuenta: %r" % (punto, r))
        actual = self.leer_enlace(ACTUAL)
        if punto not in PUNTOS_SYSTEMCTL and destino_es(actual, version) != (punto in ("enlaces", "salud")):
            raise RuntimeError("entorno: el corte en el punto «%s» llegó tarde: actual -> %s" % (punto, actual))
        if corriente:
            self.reiniciar()

    def reiniciar(self):
        """Como un corte de luz: mata systemd y lo relanza con el mismo disco y /run vacío."""
        self.exigir_sh("touch /run/prueba-t007-marca; sync", "no se pudo dejar la marca")
        rc, out = ejecutar([docker_exe(), "restart", "-t", "0", self.nombre], timeout=180)
        if rc != 0:
            raise RuntimeError("entorno: docker restart falló: %s" % out[-1500:])
        self._esperar_systemd(plazo=120)
        self.exigir_sh("[ ! -e /run/prueba-t007-marca ]", "/run no se vació al reiniciar")

    # --- observación

    def estado(self):
        """{unidad: {propiedades de systemctl show, Definicion (SHA-256 del fichero de la unidad), Arranques, y del
        proceso principal: CORRE, DEF, LOCAL, SSH, RUN, Uid, Gid, Groups, Cap*, NoNewPrivs y memory.max}}."""
        guion = (
            "for u in %s; do echo \"@@$u\"; systemctl show %s $u.service\n"
            "f=$(systemctl show -p FragmentPath --value $u.service)\n"
            "if [ -f \"$f\" ]; then echo \"Definicion=$(sha256sum < \"$f\" | cut -d' ' -f1)\"; fi\n"
            "echo \"Arranques=$(journalctl -q --no-pager -o cat UNIT=$u.service MESSAGE_ID=%s | wc -l)\"\n"
            "p=$(systemctl show -p MainPID --value $u.service)\n"
            "if [ \"${p:-0}\" != 0 ] && [ -d /proc/$p ]; then\n"
            "  tr '\\0' '\\n' < /proc/$p/environ | sed -n 's/^PRUEBA_T007_//p'\n"
            "  sed -n -E 's/^(Uid|Gid|Groups|Cap...|NoNewPrivs):[[:space:]]*/\\1=/p' /proc/$p/status\n"
            "  echo \"memory.max=$(cat /sys/fs/cgroup$(cut -d: -f3- /proc/$p/cgroup)/memory.max 2>/dev/null)\"\n"
            "fi; done\n" % (" ".join(OBSERVADAS), " ".join("-p " + p for p in PROPIEDADES), MENSAJE_ARRANCADA))
        rc, out = self.sh("journalctl --sync 2>/dev/null\n" + guion, timeout=180)
        res, actual = {}, None
        for l in out.splitlines():
            if l.startswith("@@"):
                actual = l[2:].strip()
                res[actual] = {}
            elif actual and "=" in l:
                k, v = l.split("=", 1)
                res[actual][k] = v.strip()
        if set(res) != set(OBSERVADAS):
            raise RuntimeError("entorno: no se pudo observar las unidades (rc=%d): %s" % (rc, out[-1500:]))
        return res

    def slice_vor(self):
        """MemoryMax, MemorySwapMax y TasksMax que systemd aplicaría a la sesión de vor."""
        return self.systemctl_show(SLICE, "MemoryMax", "MemorySwapMax", "TasksMax")

    def ficheros_de_unidades(self):
        """Ficheros y enlaces de Vanaheim en los directorios de systemd, sin lo que es de Jeremi: sus drop-ins
        (90-local.conf) y la unidad del cortafuegos."""
        _rc, out = self.sh("find %s ! -type d \\( -path '*vanaheim*' -o -path '*urd.service*' -o -path '*user-470*' "
                           "\\) -print 2>/dev/null" % " ".join(DIRS_UNIDADES))
        return sorted(l for l in out.splitlines() if l.startswith("/") and not l.endswith("/90-local.conf")
                      and CORTAFUEGOS not in l)

    def datos(self):
        """Lo que el instalador no puede tocar: /etc/vanaheim, los drop-ins de Jeremi y los datos de /var/lib."""
        lista = " ".join(list(DATOS_ETC) + list(DATOS_VAR) + ["/etc/systemd/system/%s.service" % CORTAFUEGOS])
        _rc, out = self.sh("for f in %s; do if [ -e $f ]; then stat -c '%%n %%a %%U:%%G %%y' $f; sha256sum $f; fi; "
                           "done" % lista)
        return sorted(out.splitlines())

    def cuentas(self):
        """{nombre: (uid, shell)} de /etc/passwd y {grupo: {miembros}} de /etc/group."""
        out = self.exigir_sh("cat /etc/passwd; echo @@; cat /etc/group", "no se pudieron leer las cuentas")
        p, g = out.split("@@\n", 1)
        us = {c[0]: (c[2], c[6]) for c in (l.split(":") for l in p.splitlines()) if len(c) == 7}
        gs = {c[0]: {m for m in c[3].split(",") if m} for c in (l.split(":") for l in g.splitlines()) if len(c) == 4}
        return us, gs

    def instantanea(self):
        script = (
            "for d in %s; do if [ -e \"$d\" ]; then find \"$d\" -printf 'E %%y %%m %%U:%%G %%s %%T@ %%p -> %%l\\n'; "
            "find \"$d\" -type f -exec sha256sum {} +; fi; done | LC_ALL=C sort -u\n"
            "echo '@@unidades'\nfor u in %s; do echo \"U $u $(systemctl show %s $u.service | tr '\\n' ' ')\"; done\n"
            % (" ".join(ARBOLES), " ".join(OBSERVADAS), " ".join("-p " + p for p in PROPIEDADES)))
        rc, out = self.sh(script, timeout=120)
        if rc != 0 or "@@unidades" not in out:
            raise RuntimeError("entorno: no se pudo tomar la instantánea: %s" % out[-1500:])
        return out.splitlines()

    def enlaces(self):
        return self.leer_enlace(ACTUAL), self.leer_enlace(ANTERIOR)


diferencias = T3.diferencias

# --------------------------------------------------------------------------------------------- escenarios


class _Entorno:
    """Se prepara una vez por proceso: el binario compilado, la imagen con systemd y los paquetes."""

    def __init__(self):
        self.motivo = None
        self.tmp = tempfile.mkdtemp(prefix="vanaheim-t007-")
        self.binario = os.path.join(self.tmp, T3.BINARIO)
        self.paquetes = None
        atexit.register(shutil.rmtree, self.tmp, True)
        try:
            T3.compilar(self.binario)
            rc, out = ejecutar([docker_exe(), "build", "-q", "-t", T3.imagen(), "-"], entrada=T3.dockerfile(),
                               timeout=900)
            if rc != 0:
                raise RuntimeError("no se pudo construir la imagen %s (¿sin red para apt?): %s"
                                   % (T3.imagen(), out[-1500:]))
            self.paquetes = paquetes()
        except RuntimeError as e:
            self.motivo = "no se pudo preparar el entorno de T-007: %s" % e


_ENTORNO = None
_REGISTRADOS = []
_FUTUROS = {}


def registrar(pruebas):
    """Registra los escenarios de una TestSuite, para lanzarlos todos en paralelo con la primera clase."""
    for x in pruebas:
        if isinstance(x, unittest.TestSuite):
            registrar(x)
        elif isinstance(x, CasoT007) and type(x) not in _REGISTRADOS:
            _REGISTRADOS.append(type(x))


class NoCumple(Exception):
    """El instalador no dejó el estado del que parte el resto del escenario: falta comportamiento, no entorno."""


_CERROJO_RUTAS = threading.Lock()
_RUTAS = {}


def rutas_del_instalador():
    """{"unidad": dónde deja el instalador urd.service, "slice": dónde deja el drop-in de user-470.slice}. La ruta la elige
    quien implementa: se averigua una vez, instalando en un contenedor aparte y preguntando a systemd."""
    with _CERROJO_RUTAS:
        if not _RUTAS:
            c = Contenedor()
            try:
                c.preparar(_ENTORNO.binario, _ENTORNO.paquetes)
                r = c.instalar("completa")
                unidad = c.systemctl_show("urd.service", "FragmentPath").get("FragmentPath", "")
                dropins = [p for p in c.systemctl_show(SLICE, "DropInPaths").get("DropInPaths", "").split()
                           if "/%s.d/" % SLICE in p and not p.endswith("/90-local.conf")]
                _RUTAS["error"] = None
                if r.rc != RC_OK or not unidad or len(dropins) != 1:
                    _RUTAS["error"] = ("la primera instalación tiene que terminar con 0 e instalar urd.service y el "
                                       "drop-in de %s; quedan %r y %r: %r" % (SLICE, unidad, dropins, r))
                else:
                    _RUTAS.update(unidad=unidad, slice=dropins[0])
            finally:
                c.destruir()
        if _RUTAS["error"]:
            raise NoCumple(_RUTAS["error"])
        return _RUTAS


class CasoT007(unittest.TestCase):
    """Base del nivel 2: cada clase es un escenario que corre UNA vez, en su propio contenedor, y sus pruebas
    comprueban aspectos distintos de lo observado. Los escenarios corren a la vez, hasta A_LA_VEZ.

    - VANAHEIM_SIN_DOCKER=1 -> skip explícito.
    - Docker no disponible o no compila -> cada prueba falla y lo dice («entorno»).
    - El instalador no deja el estado de partida -> cada prueba falla con «no cumple».
    """

    motivo = None

    @classmethod
    def setUpClass(cls):
        global _ENTORNO
        if T1.sin_docker_pedido():
            raise unittest.SkipTest("VANAHEIM_SIN_DOCKER=1: se omiten a propósito las pruebas que necesitan Docker")
        if _ENTORNO is None:
            ok, detalle = T1.docker_disponible()
            if not ok:
                cls.motivo = ("Docker no está disponible (%s). Estas pruebas lo necesitan; para omitirlas a propósito "
                              "fija VANAHEIM_SIN_DOCKER=1." % detalle)
                return
            _ENTORNO = _Entorno()
        if _ENTORNO.motivo:
            cls.motivo = _ENTORNO.motivo
            return
        if not _FUTUROS and _REGISTRADOS:
            pool = concurrent.futures.ThreadPoolExecutor(max_workers=A_LA_VEZ)
            for c in sorted(_REGISTRADOS, key=lambda c: (-c.DURA, c.__name__)):
                _FUTUROS[c] = pool.submit(c._correr)
            pool.shutdown(wait=False)
        if cls in _FUTUROS:
            _FUTUROS[cls].result()
        else:
            cls._correr()

    #: Segundos que dura, más o menos: los más largos empiezan antes.
    DURA = 20
    JALCALA = True

    @classmethod
    def _correr(cls):
        c = cls.c = Contenedor()
        try:
            cls.antes()
            c.preparar(_ENTORNO.binario, cls.paquetes(), jalcala=cls.JALCALA)
            cls.escenario(c)
        except NoCumple as e:
            cls.motivo = "no cumple: %s" % e
        except RuntimeError as e:
            cls.motivo = "no se pudo ejecutar el escenario %s: %s" % (cls.__name__, e)
        finally:
            c.destruir()

    @classmethod
    def antes(cls):
        """Gancho: lo que haga falta averiguar antes de crear el contenedor del escenario."""

    @classmethod
    def paquetes(cls):
        """Gancho: {clave: Paquete} que se copian y se firman en el contenedor. Tiene que estar «n»."""
        return _ENTORNO.paquetes

    @classmethod
    def escenario(cls, c):
        """Gancho: prepara el estado, ejecuta y observa. Al terminar, el contenedor se borra."""

    def setUp(self):
        if self.motivo:
            self.fail(self.motivo)

    # --- pasos comunes

    @staticmethod
    def partir_de(c, clave, unidades):
        """Instala `clave` y exige que las unidades queden en marcha, con el binario de esa versión."""
        r = c.instalar(clave)
        if r.rc != RC_OK:
            raise NoCumple("instalar el paquete «%s» para partir de él tiene que terminar con 0: %r" % (clave, r))
        e = c.estado()
        malas = {u: resumen(e[u]) for u in unidades if not en_marcha(e[u])}
        if malas:
            raise NoCumple("X1 puntos 2 y 3: tras instalar el paquete «%s», sus unidades tienen que estar instaladas y en "
                           "marcha; no lo están: %r" % (clave, malas))
        c.sembrar_datos()
        return e

    @classmethod
    def partir_de_n(cls, c):
        """N instalada y las decisiones de Jeremi sobre sus unidades (ver las constantes)."""
        cls.partir_de(c, "n", ("vanaheimd", "vanaheim-acciones", "vanaheim-energia", "vanaheim-gna") + EXTRA)
        c.exigir_sh("systemctl stop %s %s 2>&1 && systemctl disable --now %s 2>&1 && systemctl disable %s %s 2>&1"
                    % (PARADA, RETIRADA, APAGADA, SUELTA, FUERA), "no se pudieron parar y deshabilitar unidades")
        e = c.estado()
        esperado = {PARADA: ("inactive", "enabled"), RETIRADA: ("inactive", "enabled"),
                    APAGADA: ("inactive", "disabled"), SUELTA: ("active", "disabled"), FUERA: ("active", "disabled")}
        visto = {u: (e[u].get("ActiveState"), e[u].get("UnitFileState")) for u in esperado}
        if visto != esperado:
            raise NoCumple("X1 punto 3: las unidades nuevas quedan habilitadas; tras pararlas y deshabilitarlas a mano se "
                           "esperaba %r y se ve %r" % (esperado, visto))
        return e

    # --- aserciones comunes

    def exigir_rc(self, r, rc, que):
        self.assertEqual(r.rc, rc, "%s: el instalador tiene que terminar con %d (contrato T-007 del README).\n%r"
                         % (que, rc, r))

    def exigir_palabra(self, r, palabra, que):
        self.assertTrue(r.dice(palabra), "%s: la salida tiene que decir la causa con «%s» (contrato T-007).\n%r"
                        % (que, palabra, r))

    def exigir_igual(self, antes, despues, que):
        self.assertEqual(sorted(antes), sorted(despues), "%s: no puede cambiar nada: %r"
                         % (que, diferencias(antes, despues)))

    def exigir_enlaces(self, enlaces, actual, anterior, que):
        ok = (destino_es(enlaces[0], actual) if actual else enlaces[0] is None) and (
            destino_es(enlaces[1], anterior) if anterior else enlaces[1] is None)
        self.assertTrue(ok, "%s: actual -> %s y anterior -> %s; están en %r" % (que, actual, anterior, enlaces))

    def exigir_en_marcha(self, e, unidades, etiqueta, que):
        for u in unidades:
            with self.subTest(unidad=u):
                self.assertTrue(en_marcha(e[u]), "%s: %s tiene que estar en marcha: %r" % (que, u, resumen(e[u])))
                self.assertEqual(e[u].get("CORRE"), "%s %s" % (u, etiqueta), "%s: %s no corre el binario de su "
                                 "versión" % (que, u))

    def exigir_definicion(self, e, unidades, clave, que):
        """La unidad que carga systemd es, byte a byte, la del paquete, y ya se recargó."""
        for u in unidades:
            with self.subTest(unidad=u):
                self.assertEqual((e[u].get("LoadState"), e[u].get("Definicion"), e[u].get("NeedDaemonReload")),
                                 ("loaded", definicion(clave, u), "no"),
                                 "%s: la definición de %s tiene que ser la del paquete, con systemd recargado: %r"
                                 % (que, u, resumen(e[u])))

    def exigir_habilitada(self, e, unidades, valor, que):
        for u in unidades:
            with self.subTest(unidad=u):
                self.assertEqual(e[u].get("UnitFileState"), valor, "%s: %s tiene que estar %s" % (que, u, valor))

    def exigir_quitada(self, e, ficheros, unidades, que):
        for u in unidades:
            with self.subTest(unidad=u):
                self.assertEqual((e[u].get("LoadState"), e[u].get("ActiveState")), ("not-found", "inactive"),
                                 "%s: %s tiene que quedar parada y sin definición: %r" % (que, u, resumen(e[u])))
                restos = [f for f in ficheros if u + ".service" in f]
                self.assertEqual(restos, [], "%s: quedan ficheros o enlaces de %s" % (que, u))

    def exigir_intacta(self, antes, despues, unidades, que):
        """No se tocó: el mismo proceso de la misma invocación, y habilitada como estaba."""
        campos = ("ActiveState", "InvocationID", "MainPID", "NRestarts", "UnitFileState", "Arranques")
        for u in unidades:
            with self.subTest(unidad=u):
                self.assertEqual({k: despues[u].get(k) for k in campos}, {k: antes[u].get(k) for k in campos},
                                 "%s: %s no se toca" % (que, u))

    def exigir_no_arrancada(self, antes, despues, unidades, que):
        for u in unidades:
            with self.subTest(unidad=u):
                self.assertEqual((despues[u].get("ActiveState"), despues[u].get("Arranques")),
                                 ("inactive", antes[u].get("Arranques")),
                                 "%s: Jeremi paró %s y no puede volver a arrancar, ni un momento: %r"
                                 % (que, u, resumen(despues[u])))

    def exigir_slice(self, s, mib, que):
        self.assertEqual((s.get("MemoryMax"), s.get("MemorySwapMax"), s.get("TasksMax")), (str(mib * MIB), "0", "123"),
                         "%s: %s tiene que tener MemoryMax=%dM y MemorySwapMax=0 (drop-in del paquete) y TasksMax=123 "
                         "(drop-in de Jeremi)" % (que, SLICE, mib))


def en_marcha(i):
    return (i.get("LoadState"), i.get("ActiveState"), i.get("SubState")) == ("loaded", "active", "running")


def resumen(i):
    return {k: v for k, v in i.items() if k in PROPIEDADES + ("CORRE", "DEF", "LOCAL", "Arranques")}


# --------------------------------------------------------------------------------------------- permisos de /run/vanaheim

DIR_RUN = "/run/vanaheim"
#: Los tres que crean su socket ahí (ADR-0002, punto 2): {unidad: usuario}.
SERVIDORES = {u: d["usuario"] for u, d in SERVICIOS.items() if d["socket"]}
#: Segundos que se espera a que un cliente pueda conectar, desde que termina la orden (evaluador). Con los 5 de la salud,
#: no llega a los 15 del reintento de vanaheimd.
PLAZO_CONECTAR = 5

#: El tmpfiles.d de las versiones 0.2.1 y 0.2.2, tal cual, sin comentarios. Es lo que hay instalado en el Pi.
TMPFILES_022 = """\
d      /run/vanaheim                      1755 root               root               -
a+     /run/vanaheim                      -    -                  -                  -    u:vanaheim:rwx,u:vanaheim-acciones:rwx,u:vanaheim-energia:rwx
d      /var/lib/vanaheim-acciones         0700 vanaheim-acciones  vanaheim-acciones  -
d      /var/lib/vanaheim-acciones/.ssh    0700 vanaheim-acciones  vanaheim-acciones  -
d      /var/lib/vanaheim-energia          0750 vanaheim-energia   vanaheim-energia   -
d      /var/lib/urd                       0750 urd                urd                -
d      /var/lib/vanaheim-gna              0750 vanaheim-gna       vanaheim-gna       -
"""

#: Quién puede qué en /run/vanaheim, probándolo de verdad. Cada servidor actúa desde dentro de su unidad: el espacio de
#: montaje, el usuario y los grupos de su proceso (nsenter y setpriv). Las demás cuentas, todas las de /etc/passwd menos
#: root, con sus grupos declarados.
SONDA_PERMISOS = r"""
D=%(d)s; X=$D/prueba-t007-permiso; SERVIDORES="%(servidores)s"
prepara() {  # $1: unidad:usuario
  u=${1%%:*}; us=${1#*:}; P=$(systemctl show -p MainPID --value $u.service)
  G=$(awk '/^Groups:/ { $1 = ""; gsub(/^ +| +$/, ""); gsub(/ +/, ","); print }' /proc/$P/status 2>/dev/null)
  if [ -n "$G" ]; then G="--groups=$G"; else G=--clear-groups; fi
}
servidor() { nsenter -t $P -m -- setpriv --reuid=$us --regid=$us $G sh -c "$1" 2>&1 | tr '\n' ' '; }
echo "dir=$(stat -c '%%U %%a %%F' $D 2>&1)"
echo "vivo=$(stat -c %%U $D/prueba-t007-vivo 2>&1)"
for s in $SERVIDORES; do prepara $s
  if [ "$P" = 0 ]; then echo "crea $us=su servicio no está en marcha"; continue; fi
  echo "crea $us=$(servidor ": > $X-$us && echo si")"
  # Visto desde fuera: si alguien borró y volvió a crear el directorio, el servicio sigue escribiendo en el viejo.
  [ -e $X-$us ] && echo "se-ve $us=si" || echo "se-ve $us=no"
  [ -e $X-$us ] || install -o $us -g $us -m 0640 /dev/null $X-$us
done
for s in $SERVIDORES; do prepara $s; [ "$P" = 0 ] && continue
  for otro in $SERVIDORES; do o=${otro#*:}; [ $o = $us ] && continue
    servidor "rm -f $X-$o" > /dev/null
    [ -e $X-$o ] || { echo "borra-ajeno $us=$o"; install -o $o -g $o -m 0640 /dev/null $X-$o; }
  done
done
for us in $(cut -d: -f1 /etc/passwd); do
  case " root %(usuarios)s " in *" $us "*) continue;; esac
  setpriv --reuid=$us --regid=$(id -g $us) --init-groups sh -c ": > $X-intruso; rm -f $X-vanaheim*" > /dev/null 2>&1
  [ -e $X-intruso ] && { echo "intruso $us=crea"; rm -f $X-intruso; }
  for s in $SERVIDORES; do o=${s#*:}
    [ -e $X-$o ] || { echo "intruso $us=borra el de $o"; install -o $o -g $o -m 0640 /dev/null $X-$o; }
  done
  echo "probado $us=si"
done
for s in $SERVIDORES; do prepara $s; [ "$P" = 0 ] && continue
  echo "quita $us=$(servidor "rm -f $X-$us && echo si")"
done
rm -f $X-*
""" % {"d": DIR_RUN, "servidores": " ".join("%s:%s" % x for x in SERVIDORES.items()),
       "usuarios": " ".join(SERVIDORES.values())}


def permisos_run(c):
    """[(clave, valor)] de SONDA_PERMISOS."""
    out = c.exigir_sh(SONDA_PERMISOS, "no se pudieron probar los permisos de %s" % DIR_RUN)
    return [tuple(x.strip() for x in l.split("=", 1)) for l in out.splitlines() if "=" in l]


def servidores_escriben(permisos):
    d = dict(permisos)
    return all(d.get("%s %s" % (que, us)) == "si" for que in ("crea", "quita") for us in SERVIDORES.values())


def dejar_escribir(c):
    """Repone la máscara de la ACL. Solo se usa cuando un paso ya ha fallado, para juzgar el siguiente por sí mismo."""
    c.exigir_sh("chmod g+w %s" % DIR_RUN, "no se pudo reponer la máscara")


def repetir_tmpfiles(c):
    """`systemd-tmpfiles --create` sin argumentos: aplica todo lo instalado, también lo de Vanaheim. Su código no se mira:
    en el contenedor puede fallar por ficheros de la distribución."""
    c.sh("/usr/bin/systemd-tmpfiles --create")


# --- vanaheimd de verdad

#: Un cliente de estado.sock: dice qué proceso escucha al otro lado (SO_PEERCRED: el que llamó a listen) y el primer
#: mensaje que recibe. En perl, que ya está en la imagen.
CLIENTE_ESTADO = r"""
use strict; use Socket qw(:DEFAULT SO_PEERCRED);
$SIG{PIPE} = 'IGNORE'; $SIG{ALRM} = sub { print "mensaje=\n"; exit };
socket(my $s, PF_UNIX, SOCK_STREAM, 0) or die "socket: $!";
connect($s, sockaddr_un($ARGV[0])) or do { print "error=$!\n"; exit };
my ($pid) = unpack('i3', getsockopt($s, SOL_SOCKET, SO_PEERCRED));
print "pid=$pid\n"; alarm 4;
syswrite($s, qq({"v":1,"tipo":"suscribir"}\n));
my $l = <$s>; print "mensaje=", $l // '', "\n";
"""
CLIENTES = ("vor", "jalcala")

VIEJA_REAL = "1.0.5"


def compilar_vanaheimd(destino):
    """Como apoyo_t003.compilar, con `vanaheimd`."""
    exe, nombre = docker_exe(), "vanaheim-t007-rust-" + uuid.uuid4().hex[:10]
    rc, out = ejecutar([exe, "run", "-d", "--rm", "--name", nombre, "-e", "CARGO_TARGET_DIR=/tmp/target",
                        "-e", "CARGO_TERM_COLOR=never", T1.imagen_base(), "sleep", "infinity"], timeout=900)
    if rc != 0:
        raise RuntimeError("no arrancó el contenedor de Rust (%s): %s" % (T1.imagen_base(), out[-1500:]))
    tmp = tempfile.mkdtemp(prefix="vanaheim-t007-src-")
    try:
        copia = os.path.join(tmp, "src")
        shutil.copytree(raiz(), copia, ignore=shutil.ignore_patterns("target", ".git", "__pycache__"))
        for orden, plazo in (
                (["cp", copia, nombre + ":/src"], 300),
                (["exec", nombre, "sh", "-c", "cd /src && cargo build --release --locked -p vanaheimd --bin vanaheimd"], 1800),
                (["cp", nombre + ":/tmp/target/release/vanaheimd", destino], 300)):
            rc, out = ejecutar([exe] + orden, timeout=plazo)
            if rc != 0:
                raise RuntimeError("no se pudo compilar vanaheimd (%s): %s" % (orden[0], out[-3000:]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        ejecutar([exe, "rm", "-f", nombre], timeout=120)


def paquetes_reales(vanaheimd):
    """{clave: Paquete} con `vanaheimd` de verdad y los otros servidores falsos. De una versión a la siguiente cambian el binario
    de vanaheimd (unos bytes al final, que no se ejecutan) y el tmpfiles.d: «real-vieja» trae el de la 0.2.2 y «real-n1»,
    el del repositorio con un directorio más, para que --volver tenga que aplicar otro."""
    def paquete(clave, version, tmpfiles=None, mas=""):
        f = contenido(version, {u: "estable" for u in SERVIDORES}, tmpfiles=mas)
        f["bin/vanaheimd"] = (0o755, vanaheimd + ("\nprueba T-007 %s\n" % version).encode())
        if tmpfiles:
            f = {p: x for p, x in f.items() if not p.startswith("deploy/tmpfiles.d/")}
            f["deploy/tmpfiles.d/vanaheim.conf"] = (0o644, tmpfiles.encode())
        f["deploy/systemd/user-470.slice.d/"] = None
        return T3.Paquete(clave, T3.nombre_paquete_de(version), T3.construir_tar(f), version=version)

    return {"real-vieja": paquete("real-vieja", VIEJA_REAL, TMPFILES_022), "real-n": paquete("real-n", N),
            "real-n1": paquete("real-n1", N1, mas="d %s 0750 root root -\n" % DIR_NUEVO)}


def conectar_estado(c):
    """{principal, programa, vor, jalcala, registro}: el proceso de vanaheimd, qué binario corre y lo que ve cada cliente
    en estado.sock. Insiste hasta que los dos conectan o pasa PLAZO_CONECTAR."""
    guion = ("P=$(systemctl show -p MainPID --value vanaheimd.service)\necho \"principal=$P\"\n"
             "echo \"programa=$(readlink /proc/$P/exe)\"\n"
             "for q in %s; do echo \"@@$q\"; setpriv --reuid=$q --regid=$(id -g $q) --init-groups "
             "perl /usr/local/lib/prueba-t007-cliente.pl %s 2>&1; done\n" % (" ".join(CLIENTES), SOCKET_ESTADO))
    fin = time.time() + PLAZO_CONECTAR
    while True:
        tarde = time.time() >= fin
        partes = c.exigir_sh(guion, "no se pudo lanzar el cliente").split("@@")
        res = dict(l.split("=", 1) for l in partes[0].splitlines() if "=" in l)
        for x in partes[1:]:
            quien, _, cuerpo = x.partition("\n")
            res[quien.strip()] = dict(l.split("=", 1) for l in cuerpo.splitlines() if "=" in l)
        if tarde or all(res[q].get("pid") == res["principal"] for q in CLIENTES):
            break
        time.sleep(0.5)
    res["registro"] = [l for l in c.sh("journalctl -q --no-pager -o cat _PID=%s" % res["principal"])[1].splitlines()
                       if l.startswith("socket:")]
    return res

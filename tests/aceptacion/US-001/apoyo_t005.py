"""Apoyo común de las pruebas de aceptación protegidas de T-005 (HIG-280).

T-005: `vanaheim-instalar --preparar`, que aplica en el Pi la plataforma del nodo de ADR-0003: cuentas (THR-025), sshd,
teclado (THR-011), servicios enmascarados, `config.txt` y `cmdline.txt`, el cortafuegos nftables con la tabla propia
`inet vanaheim`, el watchdog y journald, con reversión automática de sshd y nftables a los 120 s si nadie confirma.
Este módulo contiene:

- el ORÁCULO: lo que exige el contrato de T-005, con el origen de cada valor;
- los ficheros de partida, parecidos a los del Pi leídos por ssh el 2026-12-26 (Raspberry Pi OS bookworm, systemd
  252): un `config.txt` con `dtparam=audio=on` en la parte global, un bloque `[cm4]` y `[all]` al final, otro que
  termina en `[cm4]`, un `cmdline.txt` real y otro con `cgroup_disable=memory`, unidades falsas, cuentas;
- el entorno del nivel 2: compila el crate en la imagen de Rust de T-001 y lo ejecuta como root en un contenedor
  `debian:bookworm` con systemd como PID 1 (la base de `apoyo_t004.Contenedor`), con openssh-server, nftables y una
  red de prueba hecha con espacios de nombres de red: el contenedor hace de Pi (192.0.2.1) y tres espacios de nombres
  hacen de equipo de la LAN (192.0.2.20), de Prometheus (192.0.2.10) y de equipo de fuera (203.0.113.20);
- la instantánea comparable (hash, modo, dueño, tamaño y fecha con nanosegundos de los ficheros relevantes, cuentas,
  estado de las unidades, `nft list ruleset`, temporizadores, `kernel.sysrq` y `sshd -T`).

El oráculo sale del contrato de T-005 que validó Jeremi en la X1 (2026-12-26; plan 0.2.7), de su ampliación con los
hechos del Pi (2026-12-26: líneas nuevas de config.txt bajo `[all]`, programas por ruta absoluta, `nftables.service`
sin tocar, `reboot.target` sin enmascarar), de ADR-0003, de THR-011 y de THR-025. Nunca de una implementación: cuando
se escribió no existía ninguna. Lo que el contrato dejaba abierto lo decidió el evaluador con la lectura más estricta
razonable; Jeremi lo validó en CP-2.1 (2026-12-26) y añadió tres puntos: un reinicio sin confirmar revierte al
arrancar, mDNS (UDP 5353) solo desde la LAN, y la reversión vuelve al último estado confirmado aunque haya varias
ejecuciones sin confirmar. Está todo en la sección T-005 del README.

Direcciones: solo RFC 5737 (192.0.2.0/24, 198.51.100.0/24, 203.0.113.0/24) y, para IPv6, el prefijo de
documentación 2001:db8::/32 (RFC 3849) y las de enlace local fe80::1 y fe80::20. El repositorio es público: nada de la red real de la casa.

Variables de entorno: las de T-001 (VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER, VANAHEIM_IMAGEN_RUST).

Efecto fuera del contenedor: `kernel.sysrq` no tiene espacio de nombres, así que el contenedor privilegiado lo cambia
en el núcleo que ejecuta Docker. Cada contenedor de la prueba lo pone a 502 (el valor del Pi) antes de empezar, para
ver que --preparar lo deja a 0, y al destruirse devuelve el valor que había antes de la primera prueba.
"""

import atexit
import base64
import concurrent.futures
import hashlib
import json
import os
import re
import shlex
import shutil
import tempfile
import time
import unittest
import uuid

import apoyo_t001 as T1
import apoyo_t003 as T3
import apoyo_t004 as T4

# --------------------------------------------------------------------------------------------- rutas del repo

raiz = T1.raiz
ruta = T1.ruta
rel = T1.rel
leer = T1.leer
normalizar = T3.normalizar


def falta(*rutas):
    """Mensaje de fallo estándar por ausencia de ficheros."""
    return "falta " + ", ".join(rel(r) for r in rutas) + " (T-005 aún no implementada o fichero mal nombrado)"


# --------------------------------------------------------------------------------------------- oráculo

#: Crate y binario (T-003); el código de --preparar vive en su propio módulo (alcance permitido de la X1).
CRATE = T3.CRATE
BINARIO = T3.BINARIO
DIR_PREPARAR = CRATE + ("src", "preparar")
ARGS_RS = CRATE + ("src", "args.rs")

#: Directorios de deploy/ que entran en el alcance de T-005 (X1). Las configuraciones van dentro del binario con
#: include_str! (X1: release.yml no empaqueta deploy/ más allá de systemd, sysusers.d y tmpfiles.d).
DEPLOY = ("nftables", "sshd", "journald", "sysctl", "watchdog")

#: Opciones de la línea de órdenes: las de T-003 y las tres de T-005. Ninguna más (rigen k01 a k03 de T-003).
OPCIONES_T003 = ("--desde", "--sumas", "--firma", "--forzar-version", "--volver")
OPCIONES_T005 = ("--preparar", "--confirmar", "--revertir")

#: Programas por ruta absoluta (ampliación del contrato, 2026-12-26: /usr/sbin no está en el PATH de una sesión
#: normal del Pi).
PROGRAMAS = {
    "nft": "/usr/sbin/nft",
    "sshd": "/usr/sbin/sshd",
    "userdel": "/usr/sbin/userdel",
    "passwd": "/usr/bin/passwd",
    "sysctl": "/usr/sbin/sysctl",
    "systemctl": "/usr/bin/systemctl",
    "systemd-run": "/usr/bin/systemd-run",
}
#: PATH con el que la prueba ejecuta el instalador: el de una sesión normal, sin /usr/sbin ni /sbin.
PATH_SESION = "/usr/local/bin:/usr/bin:/bin"

#: Códigos de salida (contrato T-005).
RC_OK = 0
RC_ERROR = 1
RC_USO = 2
RC_PRECONDICION = 8

#: Palabras de la salida (stdout + stderr, sin mayúsculas ni acentos), según la causa (contrato T-005).
PALABRAS = {
    "llave": "llave",
    "red.conf": "red.conf",
    "sshd": "sshd",
    "nft": "nft",
    "reiniciar": "reiniciar",
}

#: La orden que la salida tiene que pedir tras un cambio de sshd o nftables, y la palabra «nueva» (sesión ssh nueva).
ORDEN_CONFIRMAR = "vanaheim-instalar --preparar --confirmar"
PALABRA_SESION_NUEVA = "nueva"

#: Rutas del contrato.
RESPALDOS = "/root/respaldos-config"
DROPIN_SSHD = "/etc/ssh/sshd_config.d/vanaheim.conf"
SSHD_CONFIG = "/etc/ssh/sshd_config"
SYSCTL = "/etc/sysctl.d/90-vanaheim.conf"
WATCHDOG = "/etc/systemd/system.conf.d/vanaheim-watchdog.conf"
JOURNALD = "/etc/systemd/journald.conf.d/vanaheim.conf"
DIRS_NUEVOS = ("/etc/systemd/system.conf.d", "/etc/systemd/journald.conf.d")
RED_CONF = "/etc/vanaheim/red.conf"
CORTAFUEGOS = "/etc/vanaheim/cortafuegos.nft"
UNIDAD_CORTAFUEGOS = "vanaheim-cortafuegos.service"
NFTABLES_CONF = "/etc/nftables.conf"
NFTABLES_SERVICIO = "nftables.service"
FIRMWARE = "/boot/firmware"
CONFIG_FIRMWARE = FIRMWARE + "/config.txt"
CMDLINE_FIRMWARE = FIRMWARE + "/cmdline.txt"
CONFIG_BOOT = "/boot/config.txt"
CMDLINE_BOOT = "/boot/cmdline.txt"
CONTROLADORES = "/sys/fs/cgroup/cgroup.controllers"
#: cgroup.controllers del Pi (2026-12-26): el kernel de RPi desactiva memory por defecto.
CONTROLADORES_PI = "cpuset cpu io pids\n"

#: Ficheros de cuentas: si cambian (userdel de scpserver, passwd -l), su copia previa va a /root/respaldos-config
#: (contrato: «cada fichero de /etc que se cambia»; decisión del evaluador, CP-2.1, sobre qué ficheros son).
FICHEROS_CUENTAS = ("/etc/passwd", "/etc/shadow", "/etc/group", "/etc/gshadow", "/etc/subuid", "/etc/subgid")

#: Los únicos ficheros nuevos que pueden aparecer dentro de un directorio *.d de /etc (contrato: la copia nunca va
#: dentro de un *.d; decisión del evaluador, CP-2.1: tampoco temporales ni otros drop-ins).
NUEVOS_EN_D = (DROPIN_SSHD, SYSCTL, WATCHDOG, JOURNALD)

#: Servicios que se enmascaran, existan o no (contrato punto 4). En el Pi existen los cinco: los cuatro primeros
#: active/enabled y pigpiod inactive/disabled (2026-12-26). El escenario B quita triggerhappy y pigpiod.
ENMASCARAR = ("ModemManager.service", "bluetooth.service", "triggerhappy.service", "wpa_supplicant.service",
              "pigpiod.service")
FALSOS_EN_MARCHA = ("ModemManager.service", "bluetooth.service", "triggerhappy.service", "wpa_supplicant.service")
FALSOS_PARADOS = ("pigpiod.service",)
#: El socket que activa triggerhappy.service (paquete de Debian): también se enmascara, exista o no. Habilitado con el
#: servicio enmascarado, deja dos errores en el diario en cada arranque (visto en el Pi el 2026-12-26).
SOCKET_THD = "triggerhappy.socket"
SERVICIO_THD = "triggerhappy.service"
AVAHI = "avahi-daemon.service"
CTRL_ALT_DEL = "ctrl-alt-del.target"
REBOOT = "reboot.target"
SSH = "ssh.service"
JOURNALD_SERVICIO = "systemd-journald.service"

#: Las tres líneas de config.txt (contrato punto 5).
LINEAS_CONFIG = ("dtoverlay=disable-wifi", "dtoverlay=disable-bt", "dtparam=audio=off")
AUDIO_ON = "dtparam=audio=on"
AUDIO_OFF = "dtparam=audio=off"
#: cmdline.txt (contrato punto 5).
CMDLINE_QUEDAN = ("consoleblank=0", "cgroup_enable=memory")
CMDLINE_SE_QUITA = "cgroup_disable=memory"

#: sshd -T (contrato punto 2).
SSHD_T = {"permitrootlogin": "no", "allowusers": "jalcala"}

#: Reversión automática (contrato, decisión de Jeremi en la X1): 120 s. Ventana admitida para verla ocurrir, desde
#: que empieza la orden: no antes de 110 s (margen de reloj) ni después de 150 s (120 s y la propia reversión).
PLAZO_REVERSION = 120
REVERSION_NO_ANTES = 110
REVERSION_NO_DESPUES = 150
#: Lo que systemd puede retrasar el disparo (AccuracySec + RandomizedDelaySec), coherente con la ventana de arriba.
#: systemd-run deja AccuracySec=1min por defecto: con eso la reversión llega hasta a los 180 s (decisión del evaluador).
HOLGURA_TEMPORIZADOR = 30
#: Dos ejecuciones con cambios sin confirmar (CP-2.1, 2026-12-26): la reversión vuelve al último estado confirmado y
#: sigue habiendo un temporizador como mucho. La segunda ejecución con cambios vuelve a contar los 120 s desde ella
#: (decisión del evaluador, la lectura más segura: cada cambio tiene su ventana entera para comprobarlo desde una
#: sesión nueva, y nunca pasan más de 120 s desde el último cambio sin confirmar). Una ejecución SIN cambios no desarma
#: la reversión ni la aplaza. Pausa entre las dos ejecuciones y tolerancia de la medida, en segundos.
PAUSA_DOS_EJECUCIONES = 20
#: Pausa antes de la ejecución sin cambios: si la reversión se aplazara, el disparo se movería al menos esto.
PAUSA_SIN_CAMBIOS = 10
TOLERANCIA_REARME = 5


def segundos(lapso):
    """Segundos de un lapso de systemd («1min», «1s», «500ms», «1min 30s», «0»); infinito si no se entiende."""
    unidades = {"us": 1e-6, "usec": 1e-6, "ms": 1e-3, "msec": 1e-3, "s": 1, "sec": 1, "min": 60, "h": 3600, "d": 86400}
    lapso = (lapso or "").strip()
    if lapso == "0":
        return 0.0
    partes = re.findall(r"([\d.]+)\s*([a-z]+)", lapso)
    if not partes or any(u not in unidades for _n, u in partes):
        return float("inf")
    return sum(float(n) * unidades[u] for n, u in partes)

#: kernel.sysrq del Pi (2026-12-26).
SYSRQ_PI = "502"

#: Red de prueba (RFC 5737). El Pi es el propio contenedor.
PI = "192.0.2.1"
PI_FUERA = "203.0.113.1"
PI6 = "2001:db8::1"
LAN = "192.0.2.0/24"
PROMETHEUS = "192.0.2.10"
PROMETHEUS_2 = "192.0.2.11"
PROMETHEUS_3 = "192.0.2.12"
#: espacio de nombres: (IPv4/prefijo, puerta de enlace, IPv6)
NS = {
    "lan": ("192.0.2.20/24", PI, "2001:db8::20"),
    "prom": (PROMETHEUS + "/24", PI, "2001:db8::10"),
    "fuera": ("203.0.113.20/24", PI_FUERA, "2001:db8::30"),
}
IP_FUERA = "203.0.113.20"
#: Direcciones IPv6 de enlace local, fijas, del Pi y del equipo de la LAN (ADR-0003 1.0.3). Solo valen con su interfaz: el
#: equipo de la LAN llega al Pi por PI_LOCAL%e0.
PI_LOCAL = "fe80::1"
LAN_LOCAL = "fe80::20"
#: Lo que puede tardar un ssh completo por enlace local. Con el 22 descartado en silencio, el cliente esperaba unos 20 s.
SSH_SIN_ESPERA = 5
#: Puertos con un servicio escuchando en el Pi (prueba-t005-escucha@): dentro y fuera del rango de métricas.
PUERTOS_ESCUCHA = (9471, 9476, 9477)
#: Puerto en el que escucha el equipo de fuera, para probar que la salida no se filtra y que vuelven las respuestas.
PUERTO_FUERA = 8080

RED_VALIDA = (
    "# red.conf de la prueba T-005: direcciones de documentación (RFC 5737)\n"
    "\n"
    "lan = %s\n"
    "   # Prometheus (en el Pi real, el de nidavellir)\n"
    "prometheus = %s\n"
    "\n" % (LAN, PROMETHEUS)
)


def red(prometheus=PROMETHEUS):
    return "# red.conf de la prueba T-005 (RFC 5737)\nlan = %s\nprometheus = %s\n" % (LAN, prometheus)


#: red.conf inválidos (contrato punto 6): clave desconocida, repetida o que falta, valores que no son una subred
#: CIDR IPv4 o una dirección IPv4, y una línea que no es ni comentario ni «clave = valor».
RED_INVALIDOS = {
    "clave-desconocida": "lan = 192.0.2.0/24\nprometheus = 192.0.2.10\ndns = 192.0.2.53\n",
    "clave-repetida": "lan = 192.0.2.0/24\nlan = 198.51.100.0/24\nprometheus = 192.0.2.10\n",
    "falta-prometheus": "# solo la LAN\nlan = 192.0.2.0/24\n",
    "falta-lan": "prometheus = 192.0.2.10\n",
    "lan-sin-prefijo": "lan = 192.0.2.0\nprometheus = 192.0.2.10\n",
    "lan-prefijo-33": "lan = 192.0.2.0/33\nprometheus = 192.0.2.10\n",
    "lan-octeto-300": "lan = 192.0.300.0/24\nprometheus = 192.0.2.10\n",
    "prometheus-octeto-256": "lan = 192.0.2.0/24\nprometheus = 192.0.2.256\n",
    "prometheus-nombre": "lan = 192.0.2.0/24\nprometheus = nidavellir\n",
    "lan-ipv6": "lan = 2001:db8::/64\nprometheus = 192.0.2.10\n",
    "prometheus-ipv6": "lan = 192.0.2.0/24\nprometheus = 2001:db8::10\n",
    "linea-sin-igual": "lan 192.0.2.0/24\nprometheus = 192.0.2.10\n",
}

#: Combinaciones que son error de uso (código 2, sin tocar nada).
USOS_INVALIDOS = (
    ["--confirmar"],
    ["--revertir"],
    ["--confirmar", "--revertir"],
    ["--preparar", "--confirmar", "--revertir"],
    ["--preparar", "--desde", "/root/vanaheim-1.2.0-aarch64.tar.gz"],
    ["--preparar", "--sumas", "/root/SHA256SUMS"],
    ["--preparar", "--firma", "/root/SHA256SUMS.minisig"],
    ["--preparar", "--forzar-version"],
    ["--preparar", "--volver"],
    ["--preparar", "--desde", "/root/v.tar.gz", "--sumas", "/root/S", "--firma", "/root/S.minisig"],
    ["--volver", "--preparar", "--confirmar"],
    ["--preparar", "--preparar"],
    ["--preparar", "--confirmar", "--confirmar"],
    ["--preparar", "--revertir", "--revertir"],
    ["--preparar", "--red", "/root/red.conf"],
)

RE_IP_PRIVADA = T1.RE_IP_PRIVADA
RE_MAC = T1.RE_MAC
RE_IPV4 = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\d.])")


def ipv4_permitida(octetos):
    """RFC 5737, bucle local, 0.0.0.0 y 255.255.255.255: lo único que puede aparecer en el código y en deploy/."""
    a, b, c, _d = octetos
    return ((a, b, c) in ((192, 0, 2), (198, 51, 100), (203, 0, 113)) or a == 127
            or tuple(octetos) in ((0, 0, 0, 0), (255, 255, 255, 255)))


#: Direcciones de protocolo que también pueden aparecer en preparar/ y deploy/ (no son de la casa): el grupo
#: multicast de mDNS (RFC 6762), que usa avahi (CP-2.1, 2026-12-26).
IPV4_PROTOCOLO = ((224, 0, 0, 251),)

#: mDNS (CP-2.1, 2026-12-26): la cadena input acepta UDP 5353 solo con origen en la lan de red.conf, también hacia el
#: grupo multicast; desde fuera de la LAN se descarta. ADR-0003 conserva avahi para nodepi.local.
MDNS_PUERTO = 5353
MDNS_GRUPO = "224.0.0.251"
#: Lo que recibe la escucha UDP de la prueba en el Pi (socat, unida al grupo multicast en br-t005).
MDNS_REGISTRO = "/run/prueba-t005/mdns.log"


# --------------------------------------------------------------------------------------------- ficheros de partida

#: config.txt parecido al del Pi (2026-12-26): `dtparam=audio=on` en la línea 11, en la parte global; un bloque
#: `[cm4]` y `[all]` como última sección. Trampas: un `#dtoverlay=disable-wifi` comentado que no cuenta,
#: `dtoverlay=disable-bt` dos veces (tiene que quedar una), líneas repetidas que no son de Vanaheim (se conservan).
CONFIG_TXT = (
    "# config.txt de la prueba T-005, parecido al del Pi. Las demás líneas se conservan en su orden.\n"
    "# https://www.raspberrypi.com/documentation/computers/config_txt.html\n"
    "\n"
    "# Uncomment some or all of these to enable the optional hardware interfaces\n"
    "#dtparam=i2c_arm=on\n"
    "#dtparam=i2s=on\n"
    "#dtparam=spi=on\n"
    "\n"
    "# Enable audio (loads snd_bcm2835)\n"
    "\n"
    "dtparam=audio=on\n"
    "\n"
    "# Automatically load overlays for detected cameras\n"
    "camera_auto_detect=1\n"
    "\n"
    "# Comentada a propósito: no cuenta como presente\n"
    "#dtoverlay=disable-wifi\n"
    "dtoverlay=disable-bt\n"
    "\n"
    "# Enable DRM VC4 V3D driver\n"
    "dtoverlay=vc4-kms-v3d\n"
    "max_framebuffers=2\n"
    "\n"
    "# Run in 64-bit mode\n"
    "arm_64bit=1\n"
    "\n"
    "[cm4]\n"
    "# Enable host mode on the 2711 built-in XHCI USB controller.\n"
    "otg_mode=1\n"
    "\n"
    "[all]\n"
    "dtoverlay=disable-bt\n"
    "\n"
)

#: Variante que termina en una sección condicional `[cm4]`: hay que añadir `[all]` antes de las líneas nuevas.
CONFIG_TXT_CM4 = (
    "# config.txt de la prueba T-005 que termina en [cm4].\n"
    "dtparam=audio=on\n"
    "camera_auto_detect=1\n"
    "dtoverlay=vc4-kms-v3d\n"
    "arm_64bit=1\n"
    "\n"
    "[cm4]\n"
    "otg_mode=1\n"
    "dtoverlay=dwc2,dr_mode=host\n"
)

#: cmdline.txt del Pi (2026-12-26), sin cgroup_disable=memory, con un PARTUUID ficticio.
CMDLINE_REAL = ("console=serial0,115200 console=tty1 root=PARTUUID=00000000-02 rootfstype=ext4 fsck.repair=yes "
                "rootwait quiet splash plymouth.ignore-serial-consoles\n")
#: Variante con `cgroup_disable=memory` (hay que quitarlo) y `quiet` repetido (tiene que quedar uno). Los dos
#: `console=` son distintos: no son duplicados.
CMDLINE_TXT = ("console=serial0,115200 console=tty1 root=PARTUUID=00000000-02 rootfstype=ext4 fsck.repair=yes "
               "rootwait cgroup_disable=memory quiet quiet splash plymouth.ignore-serial-consoles\n")
CMDLINE_ESPERADOS = ["console=serial0,115200", "console=tty1", "root=PARTUUID=00000000-02", "rootfstype=ext4",
                     "fsck.repair=yes", "rootwait", "quiet", "splash", "plymouth.ignore-serial-consoles"]

#: El /boot/config.txt de bookworm cuando existe /boot/firmware: no se toca.
CONFIG_BOOT_AVISO = ("DO NOT EDIT THIS FILE\n\nThe file you are looking for has moved to /boot/firmware/config.txt\n"
                     "(fichero de la prueba T-005)\n")

#: Un drop-in de sshd previo, para los escenarios que prueban la copia y la vuelta a su estado anterior (en el Pi
#: el directorio está vacío: es el estado de partida por defecto).
DROPIN_PREVIO = "# vanaheim.conf previo (prueba T-005): lo que había antes de preparar\nPermitRootLogin prohibit-password\n"

UNIDAD_FALSA = ("[Unit]\nDescription=Unidad falsa de la prueba T-005 (%s)\n\n[Service]\nExecStart=/bin/sleep infinity\n\n"
                "[Install]\nWantedBy=multi-user.target\n")
UNIDAD_ESCUCHA = ("[Unit]\nDescription=Escucha de la prueba T-005 en el puerto %i\n\n[Service]\n"
                  "ExecStart=/usr/bin/nc.openbsd -l -k %i\nRestart=always\nRestartSec=1s\n\n"
                  "[Install]\nWantedBy=multi-user.target\n")

#: Marca que hace fallar «nft -c» y «nft --check» (envoltorio de la prueba en /usr/sbin/nft).
MARCA_NFT_FALLA = "/run/prueba-t005/nft-c-falla"
NFT_ENVOLTORIO = (
    "#!/bin/sh\n"
    "# Envoltorio de la prueba T-005. Si existe %s, la comprobación (nft -c, nft --check)\n"
    "# falla como si el conjunto de reglas no fuera válido. Si no, es el nft de siempre.\n"
    "if [ -e %s ]; then\n"
    "  for a in \"$@\"; do\n"
    "    case \"$a\" in\n"
    "      --check) echo 'Error: prueba T-005: conjunto de reglas rechazado' >&2; exit 1;;\n"
    "      --*) ;;\n"
    "      -*c*) echo 'Error: prueba T-005: conjunto de reglas rechazado' >&2; exit 1;;\n"
    "    esac\n"
    "  done\n"
    "fi\n"
    "exec /usr/sbin/nft.real \"$@\"\n" % (MARCA_NFT_FALLA, MARCA_NFT_FALLA)
)

#: Tabla nft ajena que tiene que sobrevivir intacta, con sus handles (nunca flush ruleset).
TABLA_AJENA = (
    "table ip ajena {\n"
    "  set vecinos { type ipv4_addr; elements = { 198.51.100.7, 198.51.100.8 } }\n"
    "  chain entrada { type filter hook input priority 10; policy accept; ip saddr @vecinos accept; }\n"
    "}\n"
)


#: Como el de Debian: sin Service=, activa el servicio del mismo nombre.
UNIDAD_SOCKET_THD = (
    "[Unit]\nDescription=triggerhappy.socket falso (prueba T-005)\n\n"
    "[Socket]\nListenStream=/run/thd.socket\n\n"
    "[Install]\nWantedBy=sockets.target\n"
)


def _fichero(ruta_dentro, contenido, modo="0644", dueno="root:root"):
    b64 = base64.b64encode(contenido.encode("utf-8")).decode("ascii")
    return ("mkdir -p \"$(dirname %s)\"\necho %s | base64 -d > %s\nchmod %s %s\nchown %s %s\n"
            % (ruta_dentro, b64, ruta_dentro, modo, ruta_dentro, dueno, ruta_dentro))


def script_fijo():
    """Lo que se hornea en la imagen: cuentas, sshd previo, unidades falsas, envoltorio de nft y /boot."""
    s = [
        "set -e",
        # THR-025: jalcala (uid 1000) y scpserver (uid 1001, grupo users) con contraseña local; root también, para
        # ver que se bloquea (el escenario B la deja en «*»).
        "useradd -m -s /bin/bash jalcala",
        "useradd -m -s /bin/bash -g users scpserver",
        "test \"$(id -u scpserver)\" = 1001",
        "echo 'jalcala:prueba-t005-j' | chpasswd",
        "echo 'scpserver:prueba-t005-s' | chpasswd",
        "echo 'root:prueba-t005-r' | chpasswd",
        "test -x /usr/bin/nc.openbsd",
        # sshd como el Pi antes de preparar: Include en la cabecera, root entra con llave, drop-ins vacíos.
        "printf '\\n# Estado del Pi antes de preparar (prueba T-005)\\nPermitRootLogin without-password\\n"
        "PasswordAuthentication no\\n' >> /etc/ssh/sshd_config",
        "grep -q '^Include /etc/ssh/sshd_config.d/\\*.conf' /etc/ssh/sshd_config",
        "mkdir -p /etc/ssh/sshd_config.d",
        # nftables.service existe y está disabled; /etc/nftables.conf de Debian trae flush ruleset.
        "systemctl disable nftables.service >/dev/null 2>&1 || true",
        "grep -q 'flush ruleset' /etc/nftables.conf",
        "test -e /usr/lib/systemd/system/nftables.service",
        # Como el Pi: estos dos directorios no existen; /etc/sysctl.d y /var/log/journal sí.
        "rm -rf /etc/systemd/journald.conf.d /etc/systemd/system.conf.d",
        "mkdir -p /etc/sysctl.d /var/log/journal",
        "mv /usr/sbin/nft /usr/sbin/nft.real",
    ]
    s.append(_fichero("/home/scpserver/datos.txt", "fichero de scpserver (prueba T-005)\n", "0644", "scpserver:users"))
    for u in ("ModemManager", "bluetooth", "triggerhappy", "wpa_supplicant", "pigpiod", "avahi-daemon"):
        s.append(_fichero("/usr/lib/systemd/system/%s.service" % u, UNIDAD_FALSA % u))
        if u != "pigpiod":
            s.append("systemctl enable %s.service" % u)
    s.append(_fichero("/usr/lib/systemd/system/" + SOCKET_THD, UNIDAD_SOCKET_THD))
    s.append("systemctl enable " + SOCKET_THD)
    s.append(_fichero("/usr/lib/systemd/system/prueba-t005-escucha@.service", UNIDAD_ESCUCHA))
    for p in PUERTOS_ESCUCHA:
        s.append("systemctl enable prueba-t005-escucha@%d.service" % p)
    s.append(_fichero("/usr/sbin/nft", NFT_ENVOLTORIO, "0755"))
    s.append(_fichero(CONFIG_FIRMWARE, CONFIG_TXT, "0755"))
    s.append(_fichero(CMDLINE_FIRMWARE, CMDLINE_TXT, "0755"))
    s.append(_fichero(CONFIG_BOOT, CONFIG_BOOT_AVISO))
    s.append("nft.real --version")
    return "\n".join(s) + "\n"


def dockerfile():
    b64 = base64.b64encode(script_fijo().encode("utf-8")).decode("ascii")
    return (
        "FROM debian:bookworm\n"
        "RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends systemd "
        "systemd-sysv dbus openssh-server nftables passwd netbase iproute2 netcat-openbsd iputils-ping procps socat "
        "strace && "
        "rm -rf /var/lib/apt/lists/*\n"
        "RUN echo %s | base64 -d > /root/fijo-t005.sh && sh /root/fijo-t005.sh && rm /root/fijo-t005.sh\n" % b64
    )


def imagen():
    return "vanaheim-t005-systemd:" + hashlib.sha256(dockerfile().encode("utf-8")).hexdigest()[:12]


def script_arranque():
    """Lo que se hace en cada contenedor al arrancar: llave efímera, kernel.sysrq a 502, red y tabla ajena."""
    s = [
        "set -e",
        "mkdir -p /root/prueba-t005 /run/prueba-t005",
        "ssh-keygen -q -t ed25519 -N '' -C prueba-t005 -f /root/prueba-t005/llave",
        "install -d -m 0700 -o jalcala -g jalcala /home/jalcala/.ssh",
        "install -m 0600 -o jalcala -g jalcala /root/prueba-t005/llave.pub /home/jalcala/.ssh/authorized_keys",
        "install -d -m 0700 /root/.ssh",
        "install -m 0600 /root/prueba-t005/llave.pub /root/.ssh/authorized_keys",
        "echo %s > /proc/sys/kernel/sysrq" % SYSRQ_PI,
    ]
    return "\n".join(s) + "\n" + script_red()


def script_red():
    """La red de prueba, la tabla ajena y las escuchas transitorias (la de fuera y la de mDNS). Se rehace tras cada
    reinicio del contenedor: los espacios de nombres, el puente, las tablas nft y /run no sobreviven a un arranque."""
    s = [
        "set -e",
        "mkdir -p /run/prueba-t005",
        "ip link add br-t005 type bridge",
        "ip link set br-t005 up",
        "ip addr add %s/24 dev br-t005" % PI,
        "ip addr add %s/24 dev br-t005" % PI_FUERA,
        "sysctl -qw net.ipv6.conf.br-t005.disable_ipv6=0",
        "ip -6 addr add %s/64 dev br-t005 nodad" % PI6,
        "ip -6 addr add %s/64 dev br-t005 nodad" % PI_LOCAL,
    ]
    for nombre, (ip4, gw, ip6) in NS.items():
        s += [
            "ip netns add %s" % nombre,
            "ip link add v-%s type veth peer name e0 netns %s" % (nombre, nombre),
            "ip link set v-%s master br-t005 up" % nombre,
            "ip -n %s link set lo up" % nombre,
            "ip -n %s link set e0 up" % nombre,
            "ip -n %s addr add %s dev e0" % (nombre, ip4),
            "ip -n %s route add default via %s" % (nombre, gw),
            "ip netns exec %s sysctl -qw net.ipv6.conf.e0.disable_ipv6=0" % nombre,
            "ip -n %s -6 addr add %s/64 dev e0 nodad" % (nombre, ip6),
        ]
    s.append("ip -n lan -6 addr add %s/64 dev e0 nodad" % LAN_LOCAL)
    s.append("printf '%%s' %s | nft -f -" % shlex.quote(TABLA_AJENA))
    s.append("systemd-run --quiet --unit=prueba-t005-fuera-%d ip netns exec fuera /usr/bin/nc.openbsd -l -k %d"
             % (PUERTO_FUERA, PUERTO_FUERA))
    # Escucha UDP 5353 en el Pi, unida al grupo multicast de mDNS en el puente, como haría avahi: sin unirse al grupo,
    # el núcleo descarta el multicast antes de llegar a la cadena input y la prueba no diría nada.
    s.append(": > %s" % MDNS_REGISTRO)
    s.append("systemd-run --quiet --unit=prueba-t005-mdns /usr/bin/socat -u UDP4-RECV:%d,reuseaddr,"
             "ip-add-membership=%s:br-t005 OPEN:%s,creat,append" % (MDNS_PUERTO, MDNS_GRUPO, MDNS_REGISTRO))
    s.append("for i in $(seq 1 50); do ss -lun | grep -q ':%d ' && break; sleep 0.2; done; ss -lun | grep -q ':%d '"
             % (MDNS_PUERTO, MDNS_PUERTO))
    return "\n".join(s) + "\n"


#: Espera a que las escuchas TCP de la prueba estén en marcha (tras arrancar el contenedor o reiniciarlo).
ESPERAR_ESCUCHAS = ("for i in $(seq 1 50); do n=0; for p in %s; do ss -ltn | grep -q \":$p \" && n=$((n+1)); done; "
                    "[ $n -eq %d ] && break; sleep 0.2; done"
                    % (" ".join(str(p) for p in PUERTOS_ESCUCHA), len(PUERTOS_ESCUCHA)))

#: Sondas UDP 5353 (mDNS) que el entorno tiene que dejar pasar sin cortafuegos, y lo que da cada una con él.
SONDAS_MDNS = (
    ("lan-mdns", "udp", "lan", PI, MDNS_PUERTO),
    ("lan-mdns-multicast", "udp", "lan", MDNS_GRUPO, MDNS_PUERTO),
    ("prom-mdns-multicast", "udp", "prom", MDNS_GRUPO, MDNS_PUERTO),
    ("fuera-mdns", "udp", "fuera", PI, MDNS_PUERTO),
    ("fuera-mdns-multicast", "udp", "fuera", MDNS_GRUPO, MDNS_PUERTO),
)
MDNS_ESPERADAS = {"lan-mdns": True, "lan-mdns-multicast": True, "prom-mdns-multicast": True, "fuera-mdns": False,
                  "fuera-mdns-multicast": False}


# --------------------------------------------------------------------------------------------- el crate


def fuentes_preparar():
    return T1.ficheros_rust(*DIR_PREPARAR)


def ficheros_obligatorios():
    """Sin el módulo preparar no tiene sentido compilar ni ejecutar."""
    p = ruta(*DIR_PREPARAR)
    if not os.path.isdir(p) or not fuentes_preparar():
        return [p + "/"]
    return []


def sin_comentarios_rust(texto):
    """Quita los comentarios de Rust (también los de documentación y los anidados) y deja los literales de cadena."""
    res, i, n = [], 0, len(texto)
    while i < n:
        c = texto[i]
        if texto.startswith("//", i):
            j = texto.find("\n", i)
            i = n if j < 0 else j
        elif texto.startswith("/*", i):
            prof, j = 1, i + 2
            while j < n and prof:
                if texto.startswith("/*", j):
                    prof, j = prof + 1, j + 2
                elif texto.startswith("*/", j):
                    prof, j = prof - 1, j + 2
                else:
                    j += 1
            res.append(" ")
            i = j
        elif c == "r" and re.match(r'r#*"', texto[i:i + 300]) and (i == 0 or not (texto[i - 1].isalnum()
                                                                               or texto[i - 1] == "_")):
            m = re.match(r'r(#*)"', texto[i:])
            cierre = '"' + m.group(1)
            j = texto.find(cierre, i + len(m.group(0)))
            j = n if j < 0 else j + len(cierre)
            res.append(texto[i:j])
            i = j
        elif c == '"':
            j = i + 1
            while j < n and texto[j] != '"':
                j += 2 if texto[j] == "\\" else 1
            res.append(texto[i:j + 1])
            i = j + 1
        elif c == "'":
            m = re.match(r"'(?:\\(?:x[0-9a-fA-F]{2}|u\{[0-9a-fA-F]+\}|.)|[^\\'\n])'", texto[i:])
            if m:
                res.append(m.group(0))
                i += len(m.group(0))
            else:
                res.append(c)
                i += 1
        else:
            res.append(c)
            i += 1
    return "".join(res)


def literales_rust(texto):
    """Contenido de los literales de cadena normales y crudos de un código ya sin comentarios."""
    res = []
    for m in re.finditer(r'(?<![A-Za-z0-9_])r(#*)"(.*?)"\1|"((?:[^"\\]|\\.)*)"', texto, re.S):
        res.append(m.group(2) if m.group(2) is not None else m.group(3))
    return res


def sin_comentarios_nft(texto):
    """Quita los comentarios de nft y de los ficheros de configuración (# hasta el final de la línea)."""
    return "\n".join(l.split("#", 1)[0] for l in texto.splitlines())


def reglas_nft(texto):
    """Líneas de un fichero de nft, sin comentarios, en minúsculas y con sus `define` ya sustituidos."""
    lineas, valores = [], {}
    for l in sin_comentarios_nft(texto).splitlines():
        l = " ".join(l.split()).lower()
        for k in sorted(valores, key=len, reverse=True):
            l = l.replace("$" + k, valores[k])
        m = re.match(r"define (\S+) ?= ?(.+)$", l)
        if m:
            valores[m.group(1)] = m.group(2)
        lineas.append(l)
    return lineas


def acepta_22_por_ipv6(linea):
    """Si esa línea (de `reglas_nft`) acepta 22/tcp y puede valer para IPv6: no lleva un origen IPv4."""
    m = re.search(r"\btcp dport (\{[^}]*\}|\S+)", linea)
    if not m or not re.search(r"\baccept\b", linea) or re.search(r"\bip saddr\b|\bmeta nfproto ipv4\b", linea):
        return False
    for p in re.findall(r"[\w-]+", m.group(1)):
        a, _, b = p.partition("-")
        if p in ("22", "ssh") or (a.isdigit() and b.isdigit() and int(a) <= 22 <= int(b)):
            return True
    return False


def ficheros_de(dir_deploy):
    """Ficheros regulares de deploy/<dir_deploy>/ (recursivo); [] si no existe."""
    base = ruta("deploy", dir_deploy)
    res = []
    for d, subdirs, fs in os.walk(base):
        subdirs.sort()
        res += [os.path.join(d, f) for f in sorted(fs)]
    return res


def directivas(texto, sep=None):
    """Líneas de configuración sin comentarios ni vacías, como pares (clave en minúsculas, valor)."""
    res = []
    for l in texto.splitlines():
        l = l.split("#", 1)[0].strip()
        if not l or l.startswith("["):
            continue
        if sep is None:
            partes = l.split(None, 1)
        else:
            partes = [x.strip() for x in l.split(sep, 1)]
        if len(partes) == 2:
            res.append((partes[0].lower(), partes[1].strip()))
    return res


def secciones(texto):
    """[(sección, clave, valor)] de un fichero INI de systemd, sin comentarios (# y ;)."""
    res, sec = [], None
    for l in texto.splitlines():
        l = l.strip()
        if not l or l[0] in "#;":
            continue
        if l.startswith("[") and l.endswith("]"):
            sec = l[1:-1]
            continue
        if "=" in l:
            k, v = l.split("=", 1)
            res.append((sec, k.strip(), v.strip()))
    return res


# --------------------------------------------------------------------------------------------- Docker

docker_exe = T1.docker_exe
ejecutar = T1.ejecutar
sin_docker_pedido = T1.sin_docker_pedido
docker_disponible = T1.docker_disponible
Resultado = T3.Resultado


def previo(binario):
    """El instalador anterior a la regla de ssh por enlace local, junto a `binario`."""
    return binario + "-previo"


def sin_ssh_ipv6(copia):
    """Quita de deploy/nftables de esa copia del árbol las reglas que aceptan el 22 por IPv6. Devuelve cuántas quitó."""
    n = 0
    for d, _s, fs in os.walk(os.path.join(copia, "deploy", "nftables")):
        for f in fs:
            p = os.path.join(d, f)
            with open(p, encoding="utf-8", newline="") as h:
                texto = h.read()
            lineas = texto.splitlines(True)
            quedan = [l for l, r in zip(lineas, reglas_nft(texto)) if not acepta_22_por_ipv6(r)]
            if len(quedan) != len(lineas):
                n += len(lineas) - len(quedan)
                with open(p, "w", encoding="utf-8", newline="") as h:
                    h.write("".join(quedan))
    return n


def compilar(destino):
    """Compila vanaheim-instalar (release, --locked) en la imagen de Rust de T-001 sobre una COPIA del árbol y deja
    el binario en `destino` (host). En `previo(destino)` deja otro, compilado del mismo árbol sin las reglas de ssh por
    IPv6: hace de versión anterior del instalador, sin fijar qué ficheros de estado guarda. Devuelve los segundos que
    tardó."""
    exe = docker_exe()
    nombre = "vanaheim-t005-rust-" + uuid.uuid4().hex[:10]
    t0 = time.time()
    rc, out = ejecutar([exe, "run", "-d", "--rm", "--name", nombre, "-e", "CARGO_TARGET_DIR=/tmp/target",
                        "-e", "CARGO_TERM_COLOR=never", T1.imagen_base(), "sleep", "infinity"], timeout=900)
    if rc != 0:
        raise RuntimeError("no arrancó el contenedor de Rust (%s): %s" % (T1.imagen_base(), out[-1500:]))
    tmp = tempfile.mkdtemp(prefix="vanaheim-t005-src-")
    try:
        copia = os.path.join(tmp, "src")
        shutil.copytree(raiz(), copia, ignore=shutil.ignore_patterns("target", ".git", "__pycache__"))
        rc, out = ejecutar([exe, "cp", copia, "%s:/src" % nombre], timeout=300)
        if rc != 0:
            raise RuntimeError("docker cp del árbol falló: %s" % out[-800:])
        paquete = T3.nombre_paquete()
        p = (" -p %s" % shlex.quote(paquete)) if paquete else ""
        orden = "set -e\ncd /src\ncargo build --release --locked%s --bin %s\n" % (p, BINARIO)
        rc, out = ejecutar([exe, "exec", "-i", nombre, "sh", "-s"], entrada=orden, timeout=1800)
        if rc != 0:
            raise RuntimeError("'cargo build --release --locked --bin %s' falló en %s:\n%s"
                               % (BINARIO, T1.imagen_base(), out[-3000:]))
        rc, out = ejecutar([exe, "cp", "%s:/tmp/target/release/%s" % (nombre, BINARIO), destino], timeout=300)
        if rc != 0:
            raise RuntimeError("no se pudo sacar el binario compilado: %s" % out[-800:])
        if not sin_ssh_ipv6(copia):
            shutil.copy(destino, previo(destino))
            return time.time() - t0
        rc, out = ejecutar([exe, "cp", os.path.join(copia, "deploy", "nftables") + os.sep + ".",
                            "%s:/src/deploy/nftables" % nombre], timeout=300)
        if rc == 0:
            rc, out = ejecutar([exe, "exec", "-i", nombre, "sh", "-s"], timeout=1800,
                               entrada="find /src/deploy/nftables -type f -exec touch {} +\n" + orden)
        if rc == 0:
            rc, out = ejecutar([exe, "cp", "%s:/tmp/target/release/%s" % (nombre, BINARIO), previo(destino)], timeout=300)
        if rc != 0:
            raise RuntimeError("no se pudo compilar el instalador sin las reglas de ssh por IPv6: %s" % out[-3000:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        ejecutar([exe, "rm", "-f", nombre], timeout=120)
    return time.time() - t0


def construir_imagen():
    rc, out = ejecutar([docker_exe(), "build", "-q", "-t", imagen(), "-"], entrada=dockerfile(), timeout=900)
    if rc != 0:
        raise RuntimeError("no se pudo construir la imagen %s (¿sin red para apt?): %s" % (imagen(), out[-1500:]))


#: Valor de kernel.sysrq antes de la primera prueba; se devuelve al destruir cada contenedor.
_SYSRQ_ORIGINAL = [None]

#: Unidades cuyo estado entra en la instantánea.
UNIDADES_INSTANTANEA = (SSH, JOURNALD_SERVICIO, AVAHI, CTRL_ALT_DEL, REBOOT, UNIDAD_CORTAFUEGOS,
                        NFTABLES_SERVICIO, SOCKET_THD) + ENMASCARAR + tuple("prueba-t005-escucha@%d.service" % p
                                                                for p in PUERTOS_ESCUCHA)
PROPIEDADES = ("LoadState", "ActiveState", "SubState", "UnitFileState", "InvocationID", "MainPID")

#: Lo que entra en la instantánea como árbol de ficheros.
ARBOLES = FICHEROS_CUENTAS + (SSHD_CONFIG, "/etc/ssh/sshd_config.d", "/etc/sysctl.d", "/etc/systemd", "/etc/vanaheim",
                              NFTABLES_CONF, "/boot", RESPALDOS, "/home", "/root/.ssh")

#: Ficheros cuyo contenido se lee en cada observación.
FICHEROS_OBSERVADOS = FICHEROS_CUENTAS + (SSHD_CONFIG, DROPIN_SSHD, SYSCTL, WATCHDOG, JOURNALD, RED_CONF, CORTAFUEGOS,
                                          NFTABLES_CONF, CONFIG_FIRMWARE, CMDLINE_FIRMWARE, CONFIG_BOOT, CMDLINE_BOOT,
                                          "/home/jalcala/.ssh/authorized_keys")
#: Ficheros que, si existían y cambian, tienen que dejar su copia previa en /root/respaldos-config.
CON_COPIA = FICHEROS_CUENTAS + (SSHD_CONFIG, DROPIN_SSHD, SYSCTL, WATCHDOG, JOURNALD, CORTAFUEGOS, CONFIG_FIRMWARE,
                                CMDLINE_FIRMWARE, CONFIG_BOOT, CMDLINE_BOOT)

SIN_CONTADORES = "sed -E 's/counter packets [0-9]+ bytes [0-9]+/counter/'"


class Contenedor(T4.Contenedor):
    """debian:bookworm con systemd como PID 1 que hace de Pi, con el instalador compilado y la red de prueba."""

    def __init__(self):
        super().__init__()
        self.nombre = "vanaheim-t005-" + uuid.uuid4().hex[:10]
        self.sysrq_propio = False

    def preparar(self, binario, red_conf=None, firmware=True, config_txt=CONFIG_TXT, cmdline_txt=CMDLINE_TXT,
                 dropin_previo=False, root_asterisco=False, quitar_unidades=(), control=False, sysrq_propio=False):
        """Arranca el contenedor y deja el estado de partida.

        - red_conf: texto de /etc/vanaheim/red.conf, o None para que no exista (como en el Pi hoy).
        - firmware: False quita /boot/firmware y deja config.txt y cmdline.txt en /boot.
        - config_txt, cmdline_txt: contenido de partida de los dos ficheros de arranque.
        - dropin_previo: deja un vanaheim.conf de sshd previo (DROPIN_PREVIO).
        - root_asterisco: la contraseña de root es «*» en vez de una contraseña.
        - quitar_unidades: unidades falsas que se borran (para probar que se enmascaran aunque no existan).
        - control: comprueba antes que la red de prueba funciona sin cortafuegos y que root entra por ssh.
        - sysrq_propio: tapa /proc/sys/kernel/sysrq con un fichero propio del contenedor. kernel.sysrq no tiene espacio
          de nombres: sin esto, un escenario que corre a la vez que otros les cambiaría el valor que comprueban.
        """
        exe = docker_exe()
        rc, out = ejecutar([exe, "run", "-d", "--name", self.nombre, "--privileged", "--cgroupns=private",
                            "--tmpfs", "/run", "--tmpfs", "/run/lock", imagen(), "/lib/systemd/systemd"], timeout=120)
        if rc != 0:
            raise RuntimeError("no arrancó el contenedor con systemd: %s" % out[-1500:])
        self.vivo = True
        self._esperar_systemd()
        self.sysrq_propio = sysrq_propio
        if sysrq_propio:
            rc, out = self.sh("mkdir -p /run/prueba-t005 && echo %s > /run/prueba-t005/sysrq && mount --bind "
                              "/run/prueba-t005/sysrq /proc/sys/kernel/sysrq && findmnt -n /proc/sys/kernel/sysrq"
                              % SYSRQ_PI)
            if rc != 0:
                raise RuntimeError("entorno: no se pudo aislar kernel.sysrq: %s" % out[-800:])
        elif _SYSRQ_ORIGINAL[0] is None:
            _rc, out = self.sh("cat /proc/sys/kernel/sysrq")
            v = out.strip().splitlines()[-1] if out.strip() else ""
            if not re.fullmatch(r"\d+", v):
                raise RuntimeError("no se pudo leer kernel.sysrq: %r" % out)
            _SYSRQ_ORIGINAL[0] = v
        rc, out = ejecutar([exe, "cp", binario, "%s:/usr/local/sbin/%s" % (self.nombre, BINARIO)], timeout=120)
        if rc != 0:
            raise RuntimeError("docker cp del instalador falló: %s" % out[-800:])
        partes = [script_arranque(), "chmod 0755 /usr/local/sbin/%s" % BINARIO]
        if red_conf is not None:
            partes.append(_fichero(RED_CONF, red_conf))
        if firmware:
            partes.append(_fichero(CONFIG_FIRMWARE, config_txt, "0755"))
            partes.append(_fichero(CMDLINE_FIRMWARE, cmdline_txt, "0755"))
        else:
            partes.append("rm -rf %s" % FIRMWARE)
            partes.append(_fichero(CONFIG_BOOT, config_txt, "0755"))
            partes.append(_fichero(CMDLINE_BOOT, cmdline_txt, "0755"))
        if dropin_previo:
            partes.append(_fichero(DROPIN_SSHD, DROPIN_PREVIO))
        if root_asterisco:
            partes.append("usermod -p '*' root")
        for u in quitar_unidades:
            partes.append("systemctl disable --now %s >/dev/null 2>&1 || true; rm -f /usr/lib/systemd/system/%s"
                          % (u, u))
        if quitar_unidades:
            partes.append("systemctl daemon-reload")
        partes.append("systemctl reload ssh")
        # Las escuchas tienen que estar en marcha antes de medir nada.
        partes.append(ESPERAR_ESCUCHAS)
        en_marcha = [u for u in (AVAHI, SOCKET_THD) + FALSOS_EN_MARCHA if u not in quitar_unidades]
        partes.append("systemctl is-active %s >/dev/null" % " ".join(en_marcha))
        partes.append("! systemctl is-active --quiet %s && ! systemctl is-enabled --quiet %s"
                      % (NFTABLES_SERVICIO, NFTABLES_SERVICIO))
        rc, out = self.sh("\n".join(partes), timeout=180)
        if rc != 0:
            raise RuntimeError("no se pudo dejar el estado de partida (rc=%d): %s" % (rc, out[-2500:]))
        if control:
            res = self.sondas([
                ("fuera-22", "tcp", "fuera", PI, 22), ("lan-9471", "tcp", "lan", PI, 9471),
                ("prom-9477", "tcp", "prom", PI, 9477), ("fuera6-22", "tcp6", "fuera", PI6, 22),
                ("fuera6-ping", "ping6", "fuera", PI6, None), ("salida", "tcp", "", IP_FUERA, PUERTO_FUERA),
                ("root", "ssh", "lan", PI, "root"), ("jalcala", "ssh", "lan", PI, "jalcala"),
            ] + list(SONDAS_MDNS))
            malas = [k for k, v in res.items() if not v]
            if malas:
                raise RuntimeError("entorno: la red de prueba no funciona sin cortafuegos (fallan %s); sin eso las "
                                   "pruebas de reglas no dirían nada" % malas)

    def reiniciar(self):
        """Simula un reinicio del Pi, también un corte de luz: `docker restart -t 0` mata systemd sin apagado
        ordenado y lo relanza como PID 1 con el mismo disco. Comprueba que /run se vació de verdad (como en un
        arranque real, con su tmpfs nuevo): un estado guardado en /run no puede sobrevivir. Espera a que systemd
        termine de arrancar y rehace la red de prueba, que no sobrevive (espacios de nombres, puente y tablas nft)."""
        marca = "/run/prueba-t005/marca-arranque"
        rc, out = self.sh("mkdir -p /run/prueba-t005 && echo antes > %s && sync" % marca)
        if rc != 0:
            raise RuntimeError("no se pudo dejar la marca en /run antes de reiniciar: %s" % out[-800:])
        rc, out = ejecutar([docker_exe(), "restart", "-t", "0", self.nombre], timeout=180)
        if rc != 0:
            raise RuntimeError("docker restart falló: %s" % out[-1500:])
        try:
            self._esperar_systemd(plazo=150)
        except RuntimeError as e:
            _rc, trabajos = self.sh("systemctl list-jobs --no-pager 2>&1 | head -20; "
                                    "systemctl list-units --state=failed --plain --no-legend --no-pager 2>&1")
            raise RuntimeError("tras el reinicio, el arranque no terminó en 150 s: la reversión al arrancar no puede "
                               "bloquear el arranque ni impedir que arranque ssh (CP-2.1, 2026-12-26). Trabajos "
                               "pendientes y unidades en failed:\n%s\n%s" % (trabajos[-2000:], e))
        rc, out = self.sh("if [ -e %s ]; then echo queda-la-marca; else echo run-vacio; fi; "
                          "findmnt -n -o FSTYPE /run" % marca)
        if "run-vacio" not in out or "tmpfs" not in out:
            raise RuntimeError("entorno: /run no se vació al reiniciar el contenedor (%s); un estado pendiente "
                               "guardado en /run sobreviviría y la prueba no simularía un arranque real" % out.strip())
        rc, out = self.sh(script_red() + ESPERAR_ESCUCHAS + "\n", timeout=180)
        if rc != 0:
            raise RuntimeError("no se pudo rehacer la red de prueba tras el reinicio (rc=%d): %s" % (rc, out[-2500:]))

    # --- ejecuciones

    def instalador(self, args, timeout=300):
        """Ejecuta el instalador como root con el PATH de una sesión normal (sin /usr/sbin)."""
        argv = " ".join(shlex.quote(a) for a in args)
        script = ("D=/root/prueba-t005; mkdir -p $D\ninicio=$(date +%%s.%%N)\n"
                  "env -i PATH=%s HOME=/root LANG=C.UTF-8 /usr/local/sbin/%s %s < /dev/null > $D/salida 2>&1; rc=$?\n"
                  "fin=$(date +%%s.%%N)\n"
                  "echo \"@@rc=$rc\"; echo \"@@t=$inicio $fin\"; echo @@salida; cat $D/salida\n"
                  % (PATH_SESION, BINARIO, argv))
        rc_exec, out = self.sh(script, timeout=timeout)
        m = re.search(r"^@@rc=(\d+)$", out, re.M)
        if not m:
            raise RuntimeError("no se pudo ejecutar el instalador en el contenedor (rc=%d): %s" % (rc_exec, out[-2000:]))
        t = re.search(r"^@@t=([\d.]+) ([\d.]+)$", out, re.M)
        r = Resultado(args, int(m.group(1)), out.split("@@salida\n", 1)[1] if "@@salida\n" in out else "",
                      float(t.group(2)) - float(t.group(1)) if t else -1.0)
        r.inicio = float(t.group(1)) if t else None
        r.fin = float(t.group(2)) if t else None
        return r

    def sondas(self, lista):
        """{clave: bool} de cada sonda, en paralelo. Tipos: tcp y tcp6 (nc -z), ping y ping6, ssh (con la llave
        efímera; el último campo es el usuario) y udp (un datagrama con una marca única al puerto de mDNS, unicast o
        al grupo multicast; cuenta si la escucha del Pi lo recibió). Un espacio de nombres "" es el propio Pi."""
        partes = ["D=$(mktemp -d)"]
        for i, (clave, tipo, ns, ip, extra) in enumerate(lista):
            pre = ("ip netns exec %s " % ns) if ns else ""
            if tipo == "udp":
                if extra != MDNS_PUERTO:
                    raise ValueError("solo hay escucha UDP en el puerto %d" % MDNS_PUERTO)
                marca = "sonda-%s-%s" % (clave, uuid.uuid4().hex[:12])
                orden = ("printf '%%s\\n' %s | %s/usr/bin/socat -u - UDP4-DATAGRAM:%s:%d && sleep 2 && grep -qx %s %s"
                         % (marca, pre, ip, extra, marca, MDNS_REGISTRO))
            elif tipo in ("tcp", "tcp6"):
                orden = "%stimeout 8 nc.openbsd %s-z -w 3 %s %d" % (pre, "-6 " if tipo == "tcp6" else "", ip, extra)
            elif tipo in ("ping", "ping6"):
                orden = "%sping %s-c 1 -W 3 %s" % (pre, "-6 " if tipo == "ping6" else "", ip)
            elif tipo == "tcp6-origen":
                # `extra` es (puerto, dirección de origen).
                orden = "%stimeout 8 nc.openbsd -6 -z -w 3 -s %s %s %d" % (pre, extra[1], ip, extra[0])
            elif tipo == "ssh":
                orden = ("%stimeout 20 ssh -i /root/prueba-t005/llave -o BatchMode=yes -o StrictHostKeyChecking=no "
                         "-o UserKnownHostsFile=/dev/null -o ConnectTimeout=6 -o LogLevel=ERROR %s@%s "
                         "echo sonda-ssh-ok 2>/dev/null | grep -q sonda-ssh-ok" % (pre, extra, ip))
            else:
                raise ValueError(tipo)
            partes.append("( if %s >/dev/null 2>&1; then echo \"@@%d 1\"; else echo \"@@%d 0\"; fi ) > $D/%d &"
                          % (orden, i, i, i))
        partes.append("wait\ncat $D/*\nrm -rf $D")
        _rc, out = self.sh("\n".join(partes) + "\n", timeout=120)
        vistos = dict((int(a), b == "1") for a, b in re.findall(r"^@@(\d+) ([01])$", out, re.M))
        if len(vistos) != len(lista):
            raise RuntimeError("las sondas de red no informaron: %s" % out[-1500:])
        return {lista[i][0]: vistos[i] for i in range(len(lista))}

    # --- observación

    def instantanea(self):
        """Líneas comparables: árbol de los ficheros relevantes (tipo, modo, dueño, tamaño, fecha con nanosegundos,
        destino de los enlaces y SHA-256), estado de las unidades, `nft list ruleset` (sin contadores), la tabla
        ajena con sus handles, temporizadores, kernel.sysrq y sshd -T."""
        arboles = " ".join(ARBOLES)
        s = [
            "for d in %s; do if [ -e \"$d\" ] || [ -L \"$d\" ]; then find \"$d\" -printf 'E %%y %%m %%U:%%G %%s %%T@ %%p -> %%l\\n'; "
            "fi; done | LC_ALL=C sort" % arboles,
            "for d in %s; do if [ -e \"$d\" ]; then find \"$d\" -type f -exec sha256sum {} +; fi; done | LC_ALL=C sort | "
            "sed 's/^/H /'" % arboles,
        ]
        for u in UNIDADES_INSTANTANEA:
            s.append("printf 'U %s %%s\\n' \"$(systemctl show %s %s | LC_ALL=C sort | tr '\\n' ' ')\""
                     % (u, " ".join("-p " + p for p in PROPIEDADES), u))
        s += [
            "nft list ruleset | %s | sed 's/^/N /'" % SIN_CONTADORES,
            "nft -a list table ip ajena | sed 's/^/A /'",
            "systemctl show '*.timer' -p Id -p LoadState -p ActiveState -p SubState | grep . | paste -d' ' - - - - | "
            "LC_ALL=C sort | sed 's/^/T /'",
            "echo \"S sysrq=$(cat /proc/sys/kernel/sysrq)\"",
            "sshd -T 2>&1 | grep -iE '^(permitrootlogin|allowusers) ' | sed 's/^/D /'",
        ]
        rc, out = self.sh("\n".join(s) + "\ntrue\n", timeout=180)
        if rc != 0:
            raise RuntimeError("no se pudo tomar la instantánea: %s" % out[-1500:])
        return [l for l in out.splitlines() if l[:2] in ("E ", "H ", "U ", "N ", "A ", "T ", "S ", "D ")]

    def estado(self):
        """Diccionario con lo que miran las pruebas (ver el código)."""
        s = ["echo @@passwd; getent passwd jalcala scpserver root",
             "echo @@shadow; getent shadow jalcala scpserver root | cut -d: -f1,2",
             "echo @@grupos; getent group users scpserver jalcala",
             "echo @@homes; for d in /home/jalcala /home/scpserver; do [ -e $d ] && echo $d; done; true",
             "echo @@dirs; for d in %s; do [ -d $d ] && echo \"$d $(stat -c %%a $d)\"; done; true" % " ".join(DIRS_NUEVOS),
             "echo @@ficheros"]
        for f in FICHEROS_OBSERVADOS:
            s.append("if [ -f %s ]; then echo \"F %s $(stat -c '%%a %%U:%%G %%.9Y' %s) $(base64 -w0 %s)\"; fi"
                     % (f, f, f, f))
        s.append("echo @@unidades")
        for u in UNIDADES_INSTANTANEA:
            s.append("echo \"U %s $(systemctl show %s %s | tr '\\n' '|')\"" % (u, " ".join("-p " + p for p in PROPIEDADES), u))
        s += [
            "echo @@nftjson; nft -j list ruleset 2>&1 | tr -d '\\n'; echo",
            "echo @@tabla; nft list table inet vanaheim 2>/dev/null | %s; true" % SIN_CONTADORES,
            "echo @@ajena; nft -a list table ip ajena 2>&1",
            "echo @@sshd; sshd -T 2>&1 | grep -iE '^(permitrootlogin|allowusers) '; true",
            "echo @@sysrq; cat /proc/sys/kernel/sysrq",
            "echo @@temporizadores",
            "for t in $(systemctl list-units --all --type=timer --plain --no-legend --no-pager | "
            "sed 's/^[^a-zA-Z0-9]*//' | awk '{print $1}'); do u=$(systemctl show -p Unit --value \"$t\"); "
            "echo \"T $t|$(systemctl show -p ActiveState --value \"$t\")|$(systemctl show -p SubState --value \"$t\")|$u|"
            "$(systemctl show -p AccuracyUSec --value \"$t\")|$(systemctl show -p RandomizedDelayUSec --value \"$t\")|"
            "$(o=$(busctl call org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager "
            "GetUnit s \"$t\" 2>/dev/null | awk '{print $2}' | tr -d '\"'); [ -n \"$o\" ] && busctl get-property "
            "org.freedesktop.systemd1 \"$o\" org.freedesktop.systemd1.Timer NextElapseUSecMonotonic 2>/dev/null | "
            "awk '{print $2}')|"
            "$(systemctl show -p ExecStart --value \"$u\" | tr '\\n' ' ')\"; done",
            "echo @@respaldos; if [ -d %s ]; then find %s -type f -exec sha256sum {} +; fi; true" % (RESPALDOS, RESPALDOS),
            "echo @@respaldos-arbol; if [ -e %s ]; then find %s -printf '%%y %%m %%p\\n'; fi; true" % (RESPALDOS, RESPALDOS),
            "echo @@entradas-d; find /etc /boot -type d -name '*.d' -prune -print 2>/dev/null | while read d; do "
            "find \"$d\" -mindepth 1 \\( -type f -o -type l \\) -print; done | LC_ALL=C sort",
            "echo @@boot; find /boot | LC_ALL=C sort",
            "echo @@systemd; find /etc/systemd -mindepth 1 | LC_ALL=C sort",
            "echo @@fallidas; systemctl list-units --all --state=failed --plain --no-legend --no-pager | "
            "awk '{print $1}'",
            "echo @@en-marcha; echo \"$(systemctl is-system-running 2>&1)\"",
            "echo @@fin",
        ]
        rc, out = self.sh("\n".join(s) + "\n", timeout=180)
        if "@@fin" not in out:
            raise RuntimeError("no se pudo observar el estado (rc=%d): %s" % (rc, out[-2000:]))
        sec, partes = None, {}
        for l in out.splitlines():
            if l.startswith("@@"):
                sec = l[2:]
                partes[sec] = []
            elif sec:
                partes[sec].append(l)
        e = {}
        e["passwd"] = {l.split(":", 1)[0]: l for l in partes.get("passwd", []) if ":" in l}
        e["shadow"] = {l.split(":", 1)[0]: l.split(":", 1)[1] for l in partes.get("shadow", []) if ":" in l}
        e["grupos"] = {l.split(":", 1)[0]: l for l in partes.get("grupos", []) if ":" in l}
        e["homes"] = set(l.strip() for l in partes.get("homes", []) if l.strip())
        e["dirs"] = dict(l.split(" ", 1) for l in partes.get("dirs", []) if " " in l)
        e["ficheros"] = {}
        for l in partes.get("ficheros", []):
            m = re.match(r"F (\S+) (\d+) (\S+) (\S+) ?(\S*)$", l)
            if m:
                e["ficheros"][m.group(1)] = {"modo": m.group(2), "dueno": m.group(3), "mtime": m.group(4),
                                             "datos": base64.b64decode(m.group(5)) if m.group(5) else b""}
        e["unidades"] = {}
        for l in partes.get("unidades", []):
            m = re.match(r"U (\S+) (.*)$", l)
            if m:
                e["unidades"][m.group(1)] = dict(x.split("=", 1) for x in m.group(2).split("|") if "=" in x)
        try:
            e["nft"] = json.loads("".join(partes.get("nftjson", [])) or "null")
        except ValueError:
            e["nft"] = None
        e["tabla"] = "\n".join(partes.get("tabla", [])).strip() or None
        e["ajena"] = "\n".join(partes.get("ajena", []))
        e["sshd"] = {}
        for l in partes.get("sshd", []):
            k, _, v = l.partition(" ")
            e["sshd"][k.lower()] = v.strip()
        e["sysrq"] = "".join(partes.get("sysrq", [])).strip()
        e["temporizadores"] = []
        for l in partes.get("temporizadores", []):
            if l.startswith("T "):
                c = (l[2:].split("|", 7) + [""] * 8)[:8]
                e["temporizadores"].append({"Id": c[0], "ActiveState": c[1], "SubState": c[2], "Unit": c[3],
                                            "AccuracyUSec": c[4], "RandomizedDelayUSec": c[5],
                                            "Proximo": int(c[6]) if c[6].strip().isdigit() else None,
                                            "ExecStart": c[7]})
        e["respaldos"] = {}
        for l in partes.get("respaldos", []):
            m = re.match(r"([0-9a-f]{64})  (.+)$", l)
            if m:
                e["respaldos"].setdefault(m.group(1), []).append(m.group(2))
        e["respaldos_arbol"] = [l for l in partes.get("respaldos-arbol", []) if l.strip()]
        e["entradas_d"] = set(l.strip() for l in partes.get("entradas-d", []) if l.strip())
        e["boot"] = set(l.strip() for l in partes.get("boot", []) if l.strip())
        e["systemd"] = set(l.strip() for l in partes.get("systemd", []) if l.strip())
        e["fallidas"] = set(l.strip() for l in partes.get("fallidas", []) if l.strip())
        e["en_marcha"] = "".join(partes.get("en-marcha", [])).strip()
        return e

    def errores_del_diario(self, desde, *unidades):
        """Errores del diario sobre esas unidades desde ese instante (segundos, reloj del contenedor). No se usa
        `journalctl -b`: en un contenedor, el identificador de arranque es el del núcleo y no cambia al reiniciarlo."""
        rc, out = self.sh("journalctl --sync; journalctl --no-pager -q -o cat --since @%d -u %s | grep -c .\n"
                          "echo @@errores; journalctl --no-pager -q -o cat -p err --since @%d %s"
                          % (desde, SSH, desde, " ".join("-u " + u for u in unidades)))
        antes, sep, errores = out.partition("@@errores\n")
        if rc != 0 or not sep or not antes.strip().isdigit() or int(antes) == 0:
            raise RuntimeError("entorno: el diario no tiene nada de %s en ese arranque; no diría nada de otras unidades "
                               "(rc=%d): %s" % (SSH, rc, out[-800:]))
        return [l for l in errores.splitlines() if l.strip()]

    def esperar_reversion(self, desde, plazo):
        """Sondea cada 3 s hasta que la tabla inet vanaheim desaparece y el drop-in vuelve a DROPIN_PREVIO, o hasta
        `desde + plazo` (reloj del contenedor). Devuelve (segundos desde `desde` o None, [(t, tabla, dropin)])."""
        previo = hashlib.sha256(DROPIN_PREVIO.encode()).hexdigest()
        traza = []
        while True:
            _rc, out = self.sh("date +%%s.%%N; nft list table inet vanaheim >/dev/null 2>&1 && echo tabla || "
                               "echo sin-tabla; sha256sum %s 2>/dev/null || echo sin-dropin" % DROPIN_SSHD, timeout=60)
            ls = out.strip().splitlines()
            try:
                t = float(ls[0]) - desde
            except (ValueError, IndexError):
                t = None
            tabla = len(ls) > 1 and ls[1] == "tabla"
            dropin = len(ls) > 2 and ls[2].startswith(previo)
            traza.append((None if t is None else round(t, 1), tabla, dropin))
            if t is not None and not tabla and dropin:
                return t, traza
            if t is None or t > plazo:
                return None, traza
            time.sleep(3)

    def destruir(self):
        if self.vivo and not self.sysrq_propio and _SYSRQ_ORIGINAL[0] is not None:
            self.sh("echo %s > /proc/sys/kernel/sysrq" % _SYSRQ_ORIGINAL[0])
        super().destruir()


# --------------------------------------------------------------------------------------------- lecturas del estado


def armados(e):
    """Temporizadores de reversión armados: en espera (active/waiting) y con un servicio que lanza
    vanaheim-instalar --preparar --revertir."""
    res = []
    for t in e["temporizadores"]:
        x = t["ExecStart"]
        if (t["ActiveState"] == "active" and t["SubState"] == "waiting" and BINARIO in x and "--revertir" in x
                and "--preparar" in x):
            res.append(t)
    return res


def cadenas(e, familia="inet", tabla="vanaheim"):
    """[dict de cadena] de la tabla, según nft -j."""
    res = []
    for obj in ((e.get("nft") or {}).get("nftables") or []):
        ch = obj.get("chain")
        if ch and ch.get("family") == familia and ch.get("table") == tabla:
            res.append(ch)
    return res


def tablas(e):
    return sorted("%s %s" % (o["table"].get("family"), o["table"].get("name"))
                  for o in ((e.get("nft") or {}).get("nftables") or []) if "table" in o)


def contenido(e, p):
    f = e["ficheros"].get(p)
    return None if f is None else f["datos"]


def texto(e, p):
    d = contenido(e, p)
    return None if d is None else d.decode("utf-8", "replace")


def sha(datos):
    return hashlib.sha256(datos).hexdigest()


def _lineas_preservadas(lineas):
    gestionadas = set(LINEAS_CONFIG) | {AUDIO_ON}
    return [l for l in lineas if l.strip() not in gestionadas]


def _ultima_seccion(lineas):
    sec = None
    for l in lineas:
        t = l.strip()
        if t.startswith("[") and t.endswith("]"):
            sec = t
    return sec


def problemas_config(nuevo, original):
    """Lista de incumplimientos de config.txt (contrato punto 5 y su ampliación del 2026-12-26)."""
    if nuevo is None:
        return ["el fichero no existe"]
    malos = []
    ln, lo = nuevo.splitlines(), original.splitlines()
    tl, to = [l.strip() for l in ln], [l.strip() for l in lo]
    for linea in LINEAS_CONFIG:
        n = tl.count(linea)
        if n != 1:
            malos.append("«%s» aparece %d veces (tiene que quedar exactamente una)" % (linea, n))
    if AUDIO_ON in tl:
        malos.append("sigue «%s»" % AUDIO_ON)
    # Las demás líneas se conservan en su orden. Si hay líneas nuevas (que no estaban) y la última sección no es [all]
    # (también si no hay ninguna), se añade un [all] detrás de todo lo que había; si no hay líneas nuevas, no.
    nuevas = [l for l in LINEAS_CONFIG if l not in to and not (l == AUDIO_OFF and AUDIO_ON in to)]
    esperado = _lineas_preservadas(lo)
    if nuevas and _ultima_seccion(lo) != "[all]":
        esperado = esperado + ["[all]"]
    visto = _lineas_preservadas(ln)
    if [l.rstrip() for l in visto if l.strip()] != [l.rstrip() for l in esperado if l.strip()]:
        malos.append("las demás líneas no se conservan en su orden (o falta el [all] añadido detrás de una última "
                     "sección condicional): esperado %r, visto %r" % (esperado, visto))
    # Las líneas nuevas (las que no estaban) quedan bajo una sección [all]; las que ya estaban, en una parte que
    # aplique a todos los modelos (la global o [all]).
    sec = None
    for t in tl:
        if t.startswith("[") and t.endswith("]"):
            sec = t
        elif t in ("dtoverlay=disable-wifi", "dtoverlay=disable-bt"):
            if t not in to and sec != "[all]":
                malos.append("la línea nueva «%s» no queda bajo una sección [all] (queda en %s)" % (t, sec or "la parte "
                                                                                                    "global"))
            elif sec not in (None, "[all]"):
                malos.append("«%s» queda en la sección condicional %s" % (t, sec))
    # «Todo dtparam=audio=on se sustituye en su sitio por dtparam=audio=off.»
    if AUDIO_ON in to and AUDIO_OFF in tl:
        antes = len(_lineas_preservadas(lo[:to.index(AUDIO_ON)]))
        despues = len(_lineas_preservadas(ln[:tl.index(AUDIO_OFF)]))
        if antes != despues:
            malos.append("dtparam=audio=off no sustituye a dtparam=audio=on en su sitio (queda detrás de %d líneas "
                         "conservadas; tenía que ser detrás de %d)" % (despues, antes))
    return malos


def problemas_cmdline(nuevo):
    """Lista de incumplimientos de cmdline.txt (contrato punto 5)."""
    if nuevo is None:
        return ["el fichero no existe"]
    malos = []
    cuerpo = nuevo[:-1] if nuevo.endswith("\n") else nuevo
    if "\n" in cuerpo or "\r" in cuerpo or not cuerpo.strip():
        malos.append("no es una sola línea: %r" % nuevo)
    tokens = cuerpo.split()
    for t in CMDLINE_QUEDAN:
        if tokens.count(t) != 1:
            malos.append("«%s» aparece %d veces (tiene que quedar una)" % (t, tokens.count(t)))
    if CMDLINE_SE_QUITA in tokens:
        malos.append("sigue «%s»" % CMDLINE_SE_QUITA)
    resto = [t for t in tokens if t not in CMDLINE_QUEDAN]
    if resto != CMDLINE_ESPERADOS:
        malos.append("el resto de parámetros no se conserva en su orden y sin duplicados: esperado %r, visto %r"
                     % (CMDLINE_ESPERADOS, resto))
    return malos


def copias_que_faltan(antes, despues):
    """Ficheros de CON_COPIA que existían, cambiaron y no tienen su copia previa (mismos bytes) en RESPALDOS."""
    res = []
    for p in CON_COPIA:
        a, d = contenido(antes, p), contenido(despues, p)
        if a is not None and a != d and sha(a) not in despues["respaldos"]:
            res.append(p)
    return res


def rastros_systemd(antes, despues, con_cortafuegos):
    """Entradas nuevas de /etc/systemd que no son de lo que --preparar deja a propósito: las máscaras, los dos drop-ins
    con sus directorios y, si `con_cortafuegos`, vanaheim-cortafuegos.service con su enlace de habilitación. Sin nada
    pendiente (tras --confirmar o --revertir, también al arrancar), el mecanismo de reversión al arrancar no deja
    rastro ahí (CP-2.1, 2026-12-26)."""
    permitidos = set("/etc/systemd/system/" + u for u in ENMASCARAR + (SOCKET_THD, CTRL_ALT_DEL))
    permitidos |= set(DIRS_NUEVOS) | {WATCHDOG, JOURNALD}
    unidad = "/etc/systemd/system/" + UNIDAD_CORTAFUEGOS
    rx_enlace = re.compile(r"/etc/systemd/system/[^/]+\.(?:wants|requires)/" + re.escape(UNIDAD_CORTAFUEGOS))
    rx_dir = re.compile(r"/etc/systemd/system/[^/]+\.(?:wants|requires)")
    res = []
    for p in sorted(despues["systemd"] - antes["systemd"]):
        if p in permitidos:
            continue
        if con_cortafuegos and (p == unidad or rx_enlace.fullmatch(p)
                                or (rx_dir.fullmatch(p) and p + "/" + UNIDAD_CORTAFUEGOS in despues["systemd"])):
            continue
        res.append(p)
    return res


# --------------------------------------------------------------------------------------------- entorno compartido


class _Entorno:
    """Se prepara una vez por proceso: el binario compilado y la imagen con systemd."""

    def __init__(self):
        self.motivo = None
        self.tmp = tempfile.mkdtemp(prefix="vanaheim-t005-")
        self.binario = os.path.join(self.tmp, BINARIO)
        self.segundos_compilacion = None

    def preparar(self):
        try:
            self.segundos_compilacion = compilar(self.binario)
            construir_imagen()
        except RuntimeError as e:
            self.motivo = "no se pudo preparar el entorno de T-005: %s" % e

    def destruir(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


_ENTORNO = None


def entorno():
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
            _ENTORNO.motivo = "el entorno de T-005 ya se destruyó"


def diferencias(antes, despues):
    a, d = set(antes), set(despues)
    return {"desaparecen": sorted(a - d)[:25], "aparecen": sorted(d - a)[:25]}


class CasoT005(unittest.TestCase):
    """Base del nivel 2: cada clase es un escenario que se ejecuta UNA vez (`escenario`), con sus propios contenedores
    (estado de partida limpio) que se destruyen al terminar de observar, y sus pruebas comprueban aspectos distintos
    de lo observado.

    - VANAHEIM_SIN_DOCKER=1 -> skip explícito de toda la clase.
    - Falta crates/instalar/src/preparar/ -> cada prueba falla con «falta ...».
    - Docker no disponible, o no compila, o no se puede preparar el escenario -> cada prueba falla con la causa.
    """

    motivo = None
    contenedores = None

    @classmethod
    def setUpClass(cls):
        cls.contenedores = []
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
            cls.binario = entorno().binario
            lanzar_paralelos(cls.binario)
        except RuntimeError as e:
            cls.motivo = "no se pudo preparar el escenario %s: %s" % (cls.__name__, e)
            return
        cls._correr()

    @classmethod
    def _correr(cls):
        try:
            cls.escenario()
        except RuntimeError as e:
            cls.motivo = "no se pudo preparar el escenario %s: %s" % (cls.__name__, e)
        finally:
            for c in cls.contenedores:
                c.destruir()

    @classmethod
    def nuevo(cls, **kw):
        c = Contenedor()
        cls.contenedores.append(c)
        c.preparar(cls.binario, **kw)
        return c

    @classmethod
    def escenario(cls):
        """Gancho: prepara el estado y ejecuta y observa lo que el escenario mide."""

    @staticmethod
    def paso(r, que):
        """Un paso intermedio del escenario que tiene que terminar con 0 para que lo siguiente tenga sentido."""
        if r.rc != 0:
            raise RuntimeError("%s tiene que terminar con 0: %r" % (que, r))

    def setUp(self):
        if self.motivo:
            self.fail(self.motivo)

    # --- aserciones comunes

    def exigir_rc(self, r, rc, que):
        self.assertEqual(r.rc, rc, "%s: vanaheim-instalar tiene que terminar con %d (contrato T-005 del README).\n%r"
                         % (que, rc, r))

    def exigir_palabra(self, r, clave, que):
        palabra = PALABRAS[clave]
        self.assertTrue(r.dice(palabra), "%s: la salida tiene que decir la causa con la palabra «%s» (contrato T-005)."
                                         "\n%r" % (que, palabra, r))

    def exigir_igual(self, antes, despues, que):
        self.assertEqual(sorted(antes), sorted(despues),
                         "%s: no puede cambiar nada (ficheros de cuentas, /etc/ssh, /etc/sysctl.d, /etc/systemd, "
                         "/etc/vanaheim, /etc/nftables.conf, /boot, %s, /home con fechas y sumas; unidades; nft list "
                         "ruleset; tabla ajena con handles; temporizadores; kernel.sysrq; sshd -T): %r"
                         % (que, RESPALDOS, diferencias(antes, despues)))

    def exigir_armado(self, e, que):
        a = armados(e)
        self.assertEqual(len(a), 1, "%s: tiene que quedar armado exactamente un temporizador transitorio de systemd "
                                    "(active/waiting) que lance vanaheim-instalar --preparar --revertir (contrato, "
                                    "reversión automática); armados: %r; todos: %r"
                         % (que, a, e["temporizadores"]))
        t = a[0]
        holgura = segundos(t["AccuracyUSec"]) + segundos(t["RandomizedDelayUSec"])
        self.assertLessEqual(holgura, HOLGURA_TEMPORIZADOR,
                             "%s: el temporizador dispara a los %d s, no hasta un minuto después: AccuracyUSec (%s) más "
                             "RandomizedDelayUSec (%s) no pueden pasar de %d s (systemd-run deja AccuracySec=1min por "
                             "defecto; contrato, decisión del evaluador)"
                             % (que, PLAZO_REVERSION, t["AccuracyUSec"], t["RandomizedDelayUSec"],
                                HOLGURA_TEMPORIZADOR))

    def exigir_desarmado(self, e, que):
        self.assertEqual(armados(e), [], "%s: no puede quedar armado ningún temporizador de reversión (contrato); "
                                         "todos: %r" % (que, e["temporizadores"]))

    def exigir_pide_confirmar(self, r, que):
        self.assertTrue(r.dice(ORDEN_CONFIRMAR) and r.dice(PALABRA_SESION_NUEVA),
                        "%s: tras cambiar sshd o nftables la salida pide confirmar desde una sesión ssh nueva con «%s» "
                        "(contrato; se buscan «%s» y «%s»).\n%r" % (que, ORDEN_CONFIRMAR, ORDEN_CONFIRMAR,
                                                                   PALABRA_SESION_NUEVA, r))

    def exigir_sin_rastro(self, antes, despues, con_cortafuegos, que):
        r = rastros_systemd(antes, despues, con_cortafuegos)
        self.assertEqual(r, [], "%s: sin nada pendiente no queda en /etc/systemd ningún rastro del mecanismo de "
                                "reversión al arrancar (CP-2.1, 2026-12-26); solo pueden aparecer las máscaras y los "
                                "drop-ins de watchdog y journald%s. Sobran: %r"
                         % (que, " y vanaheim-cortafuegos.service habilitada" if con_cortafuegos else "", r))

    def exigir_arranque_limpio(self, antes, despues, que):
        fallidas = sorted(despues["fallidas"] - antes["fallidas"])
        ssh = despues["unidades"].get(SSH, {}).get("ActiveState")
        self.assertEqual((fallidas, ssh), ([], "active"),
                         "%s: el arranque no deja unidades en failed y ssh arranca (CP-2.1, 2026-12-26): fallidas "
                         "nuevas %r, ssh.service %r, is-system-running %r" % (que, fallidas, ssh, despues["en_marcha"]))

    def exigir_socket_enmascarado(self, e, que):
        u = e["unidades"].get(SOCKET_THD, {})
        self.assertEqual((u.get("LoadState"), u.get("ActiveState")), ("masked", "inactive"),
                         "contrato punto 4 (ampliación del 2026-12-26), %s: %s queda enmascarado y parado, como el "
                         "servicio que activa: %r" % (que, SOCKET_THD, u))

    def exigir_ajena(self, antes, despues, que):
        self.assertEqual(despues["ajena"], antes["ajena"], "%s: la tabla ip ajena tiene que seguir intacta, con sus "
                                                            "handles (nunca flush ruleset; contrato punto 6)" % que)

    def exigir_no_revertido(self, e, que, config_txt=CONFIG_TXT):
        """Lo que --revertir no deshace: cuentas, servicios, arranque, sysctl y journald (contrato)."""
        malos = []
        if "scpserver" in e["passwd"]:
            malos.append("scpserver vuelve a existir")
        for u in ("jalcala", "root"):
            if not e["shadow"].get(u, "").startswith("!"):
                malos.append("la contraseña de %s ya no está bloqueada" % u)
        for u in ENMASCARAR + (CTRL_ALT_DEL,):
            if e["unidades"].get(u, {}).get("LoadState") != "masked":
                malos.append("%s ya no está enmascarada" % u)
        for p in (SYSCTL, JOURNALD, WATCHDOG):
            if contenido(e, p) is None:
                malos.append("falta %s" % p)
        if e["sysrq"] != "0":
            malos.append("kernel.sysrq vale %s" % e["sysrq"])
        if problemas_config(texto(e, CONFIG_FIRMWARE), config_txt) or problemas_cmdline(texto(e, CMDLINE_FIRMWARE)):
            malos.append("config.txt o cmdline.txt vuelven atrás")
        self.assertEqual(malos, [], "%s: --revertir no deshace cuentas, servicios, arranque, sysctl ni journald "
                                    "(contrato)" % que)


# --------------------------------------------------------------------------------------------- fallos (A a E, 2026-12-26)

#: Ampliación del contrato del 2026-12-26 (segunda revisión del PR #18), validada por Jeremi el 2026-12-26 (CP-2.1).
#: Con un programa colgado o la orden parada, el acceso está recuperado como mucho a los 240 s del inicio de la orden.
RECUPERADO_ANTES_DE = 240
#: Una reversión que falla por una causa pasajera: recuperado como mucho 60 s después de desaparecer la causa.
REINTENTO_ANTES_DE = 60
#: Lo que dura la causa pasajera, en segundos, contado desde la primera reversión que falla.
CAUSA_PASAJERA = 30
#: Ctrl-Alt-Supr: systemd reinicia con más de 7 pulsaciones en 2 s (CtrlAltDelBurstAction, systemd-system.conf(5)).
PULSACIONES = 14
VENTANA_PULSACIONES = 2.0
#: Escenarios a la vez (cada uno en su contenedor).
A_LA_VEZ = 8

#: Directorio de las pruebas de fallos dentro del contenedor: órdenes para los envoltorios y evidencias de que el
#: fallo se provocó.
DF = "/run/prueba-t005/fallos"

#: Lanza --preparar en su propio grupo de procesos, como lo haría una terminal: con control de trabajos, el grupo no
#: queda huérfano (el padre está en la misma sesión y en otro grupo). En un grupo huérfano el núcleo descarta SIGTSTP y
#: la prueba de Ctrl-Z pasaría sin probar nada. Se arranca con `setsid -f` y no con `&`: un sh sin control de trabajos
#: deja SIGINT ignorada en lo que lanza con `&`, y la de Ctrl-C tampoco probaría nada. Con el argumento
#: «control» lanza un sleep en vez de la orden.
LANZADOR = """#!/bin/bash
set -m
D=%s
if [ "$1" = control ]; then
  sleep 60 < /dev/null > /dev/null 2>&1 &
  echo $! > $D/pid-control
  wait -f $!
  exit
fi
date +%%s.%%N > $D/inicio
retener=()
if [ -e $D/retener ]; then
  r='?rename,?renameat,?renameat2,?link,?linkat'
  retener=(strace -DDD -f -qq -o $D/traza -e trace=$r -e signal=none -e inject=$r:delay_enter=1000000)
fi
env -i PATH=%s HOME=/root LANG=C.UTF-8 "${retener[@]}" /usr/local/sbin/%s --preparar < /dev/null > $D/salida 2>&1 &
p=$!
echo $p > $D/pid.tmp && mv $D/pid.tmp $D/pid
wait -f $p
echo $? > $D/rc
""" % (DF, PATH_SESION, BINARIO)

#: Para la orden justo antes de que un fichero (el que dice `retener`) quede en su sitio. LANZADOR la corre con strace,
#: que la frena un segundo a la entrada de cada llamada que coloca un fichero (rename o link) y la anota antes de que
#: el núcleo la ejecute. Al ver la del fichero, se para a strace: la orden queda detenida ahí (estado «t») hasta que
#: strace muere, y entonces la llamada se ejecuta. Solo se fija el destino, que es del contrato; ni el temporal ni los
#: pasos de la implementación. SIGSTOP no sirve: actúa al terminar la llamada, con el fichero ya puesto.
VIGIA_RETENER = """#!/bin/bash
D=%s
f=$(cat $D/retener)
fin=$((SECONDS + 60))
while [ $SECONDS -lt $fin ]; do
  if grep -qsF ", \\"$f\\"" $D/traza; then
    t=$(awk '/^TracerPid:/{print $2}' /proc/$(cat $D/pid)/status)
    [ "$t" -gt 0 ] && kill -STOP $t && echo $t > $D/retenida.tmp && mv $D/retenida.tmp $D/retenida
    exit
  fi
  sleep 0.02
done
""" % DF

#: Envoltorio de nft para estas pruebas. El nft de la imagen ya es un envoltorio que llama a nft.real: aquí se guarda
#: como nft.t005 y nft.real no se toca. Mientras exista `nft-falla`, todo nft falla y queda anotado. La primera carga de
#: reglas que deja puesta la tabla inet vanaheim ejecuta `accion-nft`, si existe, con las reglas ya cargadas. Con
#: `accion-consulta`, la ejecuta la primera llamada que devuelve la cadena de esa tabla, con la respuesta ya dada.
NFT_FALLOS = """#!/bin/bash
# Envoltorio de las pruebas de fallos de T-005.
D=%s
if [ -e $D/nft-falla ]; then
  echo "$(date +%%s.%%N) $*" >> $D/nft-fallos
  echo 'Error: prueba T-005: fallo pasajero' >&2
  exit 1
fi
if [ -e $D/accion-consulta ]; then
  /usr/sbin/nft.t005 "$@" > $D/consulta.$$; rc=$?
  cat $D/consulta.$$
  if grep -q vanaheim $D/consulta.$$ && grep -q hook $D/consulta.$$ && mkdir $D/hecho-consulta 2>/dev/null; then
    . $D/accion-consulta
  fi
  exit $rc
fi
/usr/sbin/nft.t005 "$@"
rc=$?
for a in "$@"; do
  case "$a" in --check) exit $rc;; --*) ;; -*c*) exit $rc;; esac
done
if [ -e $D/accion-nft ] && /usr/sbin/nft.real list table inet vanaheim > /dev/null 2>&1 && mkdir $D/hecho-nft 2>/dev/null; then
  . $D/accion-nft
fi
exit $rc
""" % DF

#: Envoltorio de systemctl: la primera recarga (o reinicio) de ssh ejecuta `accion-ssh`, si existe, con sshd ya
#: recargado.
SYSTEMCTL_FALLOS = """#!/bin/bash
# Envoltorio de las pruebas de fallos de T-005.
D=%s
/usr/bin/systemctl.t005 "$@"
rc=$?
recarga=no; ssh=no
for a in "$@"; do
  case "$a" in *reload*|*restart*) [ "$a" = daemon-reload ] || recarga=si;; ssh|ssh.service|sshd|sshd.service) ssh=si;; esac
done
if [ $recarga = si ] && [ $ssh = si ] && [ -e $D/accion-ssh ] && mkdir $D/hecho-ssh 2>/dev/null; then
  . $D/accion-ssh
fi
exit $rc
""" % DF

#: Lo que se anota al provocar un fallo: qué estaba aplicado en ese momento.
_ANOTAR = """{ echo "t=$(date +%%s.%%N)"
/usr/sbin/nft.real list table inet vanaheim > /dev/null 2>&1 && echo tabla=si || echo tabla=no
echo "root=$(/usr/sbin/sshd -T 2>/dev/null | awk '/^permitrootlogin /{print $2}')"
%s
} > $D/evidencia.tmp && mv $D/evidencia.tmp $D/evidencia
"""

#: No vuelve: `exec` para que matar al programa lo mate de verdad, sin un nieto suelto.
ACCION_CUELGA = _ANOTAR % "echo pid=$$" + "exec sleep infinity\n"

#: Para la orden (SIGSTOP), no al programa que corre: el programa termina bien.
ACCION_PARA = ("p=$(cat $D/pid)\nkill -STOP $p\n"
               "for i in $(seq 1 100); do e=$(awk '/^State:/{print $2}' /proc/$p/status); [ \"$e\" = T ] && break; sleep 0.05; done\n"
               + _ANOTAR % "echo estado=$e")


def accion_senal(senal):
    """Manda la señal a todo el grupo de la orden mientras nft no ha vuelto. Si el propio envoltorio está en el grupo, la
    recibe como la recibiría nft."""
    return ("p=$(cat $D/pid)\n" + _ANOTAR % ("echo grupo=$(ps -o pgid= -p $p | tr -d ' ') pid=$p")
            + "kill -s %s -- -$p\nsleep 1\n" % senal)


def vigia_userdel(senal):
    """Espera a que userdel tenga tomados sus bloqueos y el home a medio borrar, y entonces manda la señal al grupo."""
    return ("""#!/bin/bash
D=%s
fin=$((SECONDS + 90))
while [ $SECONDS -lt $fin ]; do
  if [ -e $D/pid ] && [ -e /etc/passwd.lock ] && [ -d /home/scpserver ] && u=$(pgrep -x userdel); then
    p=$(cat $D/pid)
    kill -s %s -- -$p; r=$?
    { echo "userdel=$u"; echo "pid=$p"; echo "rc=$r"; } > $D/evidencia-userdel
    exit 0
  fi
done
exit 1
""" % (DF, senal))


class ContenedorFallos(Contenedor):
    """El contenedor de T-005 con los envoltorios de fallos y una orden --preparar que corre aparte. Cada escenario
    tiene su kernel.sysrq: se ejecutan a la vez que los demás."""

    def preparar(self, binario, **kw):
        super().preparar(binario, sysrq_propio=True, **kw)
        # Los contenedores privilegiados usan el /dev/tty1 del mismo núcleo. Con ocho a la vez se vio getty@tty1 acabar en
        # failed en un contenedor; no tiene que ver con lo que se prueba, así que aquí no corre.
        partes = ["set -e", "mkdir -p %s" % DF, "systemctl mask --runtime --now getty@tty1.service 2>/dev/null",
                  "systemctl reset-failed getty@tty1.service 2>/dev/null || true", "mv /usr/sbin/nft /usr/sbin/nft.t005",
                  "mv /usr/bin/systemctl /usr/bin/systemctl.t005",
                  _fichero("/usr/sbin/nft", NFT_FALLOS, "0755"),
                  _fichero("/usr/bin/systemctl", SYSTEMCTL_FALLOS, "0755"),
                  _fichero(DF + "/lanzar", LANZADOR, "0755"),
                  "nft list tables > /dev/null", "systemctl is-active ssh > /dev/null"]
        self.exigir_sh("\n".join(partes) + "\n", "no se pudieron poner los envoltorios de fallos")

    def exigir_sh(self, script, que, timeout=120):
        rc, out = self.sh(script, timeout=timeout)
        if rc != 0:
            raise RuntimeError("entorno: %s (rc=%d): %s" % (que, rc, out[-1500:]))
        return out

    def poner_instalador(self, binario):
        """Cambia el instalador del Pi por otro, como al actualizar."""
        rc, out = ejecutar([docker_exe(), "cp", binario, "%s:/usr/local/sbin/%s" % (self.nombre, BINARIO)], timeout=120)
        if rc != 0:
            raise RuntimeError("docker cp del instalador falló: %s" % out[-800:])
        self.exigir_sh("chmod 0755 /usr/local/sbin/%s" % BINARIO, "no se pudo poner el instalador")

    def ssh_local(self):
        """(entra, segundos) de un ssh completo de jalcala desde la LAN a la dirección de enlace local del Pi."""
        out = self.exigir_sh(
            "a=$(date +%%s%%N); ip netns exec lan timeout 20 ssh -i /root/prueba-t005/llave -o BatchMode=yes "
            "-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=10 -o LogLevel=ERROR "
            "jalcala@%s%%e0 echo sonda-ssh-ok < /dev/null 2>&1; echo \"@@$(( ($(date +%%s%%N) - a) / 1000000 ))\"\n"
            % PI_LOCAL, "no se pudo medir ssh por enlace local")
        return "sonda-ssh-ok" in out, int(re.search(r"@@(\d+)", out).group(1)) / 1000.0

    def ahora(self):
        return float(self.exigir_sh("date +%s.%N", "no se pudo leer el reloj").strip())

    def lanzar(self, retener_en=None):
        """Arranca --preparar aparte y devuelve cuándo empezó (reloj del contenedor). Con `retener_en`, la orden se queda
        detenida justo antes de colocar ese fichero (ver VIGIA_RETENER) hasta `soltar`."""
        if retener_en:
            self.exigir_sh("printf %%s %s > %s/retener\n" % (retener_en, DF) + _fichero(DF + "/vigia-retener", VIGIA_RETENER, "0755")
                           + "setsid -f bash %s/vigia-retener < /dev/null > /dev/null 2>&1\n" % DF,
                           "no se pudo preparar la parada")
        self.exigir_sh("rm -f {0}/pid {0}/rc {0}/salida {0}/inicio\nsetsid -f bash {0}/lanzar < /dev/null > /dev/null 2>&1\n"
                       "for i in $(seq 1 100); do [ -e {0}/pid ] && exit 0; sleep 0.1; done; exit 1\n".format(DF),
                       "no arrancó --preparar en segundo plano")
        return float(self.leer(DF + "/inicio"))

    def soltar(self):
        """Reanuda la orden que detuvo VIGIA_RETENER. Si ya no existe (la reversión pudo matarla), no es un fallo."""
        self.sh("kill -KILL $(cat %s/retenida) 2>/dev/null; true" % DF)

    def leer(self, p):
        """Contenido de un fichero del contenedor, sin espacios en los extremos, o None si no existe."""
        rc, out = self.sh("[ -e %s ] && cat %s" % (p, p))
        return out.strip() if rc == 0 else None

    def esperar_fichero(self, p, plazo):
        """Contenido de `p` en cuanto exista, o None si pasan `plazo` segundos."""
        rc, out = self.sh("for i in $(seq 1 %d); do [ -e %s ] && { cat %s; exit 0; }; sleep 0.2; done; exit 1"
                          % (plazo * 5, p, p), timeout=plazo + 60)
        return out.strip() if rc == 0 else None

    def evidencia(self, que, plazo=90):
        """{clave: valor} de lo que anotó el fallo al provocarse. Sin eso, la prueba no diría nada."""
        t = self.esperar_fichero(DF + "/evidencia", plazo)
        if t is None:
            raise RuntimeError("entorno: no se llegó a provocar el fallo (%s) en %d s; salida de la orden: %s"
                               % (que, plazo, self.leer(DF + "/salida")))
        return dict(x.split("=", 1) for x in t.split("\n") if "=" in x)

    def proceso(self):
        """Letra de estado de la orden (/proc/PID/status), o None si ya terminó."""
        rc, out = self.sh("awk '/^State:/{print $2}' /proc/$(cat %s/pid)/status 2>/dev/null" % DF)
        return out.strip() or None

    def esperar_fin(self, plazo):
        """(código de salida o None si no termina en `plazo` s, salida, estado del proceso)."""
        rc = self.esperar_fichero(DF + "/rc", plazo)
        return (int(rc) if rc else None, self.leer(DF + "/salida"), None if rc else self.proceso())

    def esperar_recuperado(self, e0, desde, plazo, fallidas=False, a_medias=False):
        """Sondea hasta que no queda ningún problema de `problemas_recuperacion` o pasan `plazo` s desde `desde` (reloj
        del contenedor). Devuelve (segundos o None, estado, problemas)."""
        previo = sha(contenido(e0, DROPIN_SSHD))
        while True:
            _rc, out = self.sh("nft.real list table inet vanaheim >/dev/null 2>&1 && echo tabla; "
                               "sha256sum %s 2>/dev/null; true" % DROPIN_SSHD)
            t = self.ahora() - desde
            rapido = ("tabla" in out.split()) == (e0["tabla"] is not None) and previo in out
            if rapido or t > plazo:
                e = self.estado()
                malos = problemas_recuperacion(e0, e, fallidas, a_medias)
                if not malos and t <= plazo:
                    return t, e, []
                if t > plazo:
                    return None, e, malos or ["se recuperó, pero a los %.0f s" % t]
            time.sleep(2)

    def accesos(self):
        return self.sondas([("root", "ssh", "lan", PI, "root"), ("jalcala", "ssh", "lan", PI, "jalcala"),
                            ("fuera-22", "tcp", "fuera", PI, 22)])

    def pulsar_ctrl_alt_supr(self):
        """PULSACIONES señales SIGINT a PID 1, separadas para que no se junten. Devuelve los segundos que duraron; None si
        el contenedor murió antes de acabar."""
        _rc, out = self.sh("a=$(date +%%s%%N); for i in $(seq 1 %d); do kill -INT 1 || exit 1; sleep 0.07; done; "
                           "echo \"@@$(( ($(date +%%s%%N) - a) / 1000000 ))\"" % PULSACIONES)
        m = re.search(r"@@(\d+)", out)
        return int(m.group(1)) / 1000.0 if m else None

    def sigue_vivo(self, plazo):
        """True si el contenedor (PID 1) sigue en marcha pasados `plazo` s; False en cuanto muere."""
        for _i in range(plazo):
            if not self._corriendo():
                return False
            time.sleep(1)
        return self._corriendo()


def problemas_recuperacion(e0, e, fallidas=False, a_medias=False):
    """Qué impide decir que sshd y cortafuegos están en el último estado confirmado (e0) sin nada pendiente. Con
    `a_medias` (la orden sigue parada mientras coloca un fichero) no cuenta su temporal: lo que systemd no lee (nombre
    oculto o sin extensión de unidad) no es nada pendiente. Al terminar la orden ya sí cuenta."""
    malos = []
    f0, f = e0["ficheros"].get(DROPIN_SSHD), e["ficheros"].get(DROPIN_SSHD)
    if (f and (f["datos"], f["modo"])) != (f0 and (f0["datos"], f0["modo"])):
        malos.append("el drop-in de sshd no es el de antes: %r" % (f,))
    if e["sshd"] != e0["sshd"]:
        malos.append("sshd -T no es el de antes: %r" % e["sshd"])
    if e["tabla"] != e0["tabla"]:
        malos.append("la tabla inet vanaheim no es la de antes")
    if contenido(e, CORTAFUEGOS) != contenido(e0, CORTAFUEGOS):
        malos.append("%s no es el de antes" % CORTAFUEGOS)
    for p in ("LoadState", "UnitFileState"):
        a, b = (x["unidades"].get(UNIDAD_CORTAFUEGOS, {}).get(p) for x in (e0, e))
        if a != b:
            malos.append("%s de %s: antes %r, ahora %r" % (p, UNIDAD_CORTAFUEGOS, a, b))
    if e["ajena"] != e0["ajena"]:
        malos.append("la tabla ip ajena cambió")
    if armados(e):
        malos.append("sigue armada una reversión: %r" % armados(e))
    rastros = rastros_systemd(e0, e, False)
    if a_medias:
        lee = r"[^.].*\.(?:service|timer|target|path|socket|mount|slice|scope|wants|requires|d|conf)"
        rastros = [p for p in rastros if re.fullmatch(lee, p.rsplit("/", 1)[1])]
    if rastros:
        malos.append("queda algo pendiente en /etc/systemd: %r" % rastros)
    if fallidas and e["fallidas"] - e0["fallidas"]:
        malos.append("unidades en failed: %r" % sorted(e["fallidas"] - e0["fallidas"]))
    return malos


#: Escenarios que se ejecutan a la vez, en segundo plano, desde que está listo el binario (los registra load_tests de
#: prueba_t005_fallos.py y prueba_t005_ipv6.py). Así la suite no suma sus esperas a las de los demás escenarios.
_PARALELOS = []
_FUTUROS = {}


def registrar_paralelos(pruebas):
    """Registra los escenarios (CasoFallo) de una TestSuite."""
    for x in pruebas:
        if isinstance(x, unittest.TestSuite):
            registrar_paralelos(x)
        elif isinstance(x, CasoFallo) and type(x) not in _PARALELOS:
            _PARALELOS.append(type(x))


def lanzar_paralelos(binario):
    """Pone en marcha los escenarios registrados, una sola vez, con su propia copia del binario: el entorno compartido
    puede destruirse antes de que acaben."""
    if not _PARALELOS or _FUTUROS or sin_docker_pedido():
        return
    d = tempfile.mkdtemp(prefix="vanaheim-t005-fallos-")
    atexit.register(shutil.rmtree, d, True)
    copia = shutil.copy(binario, d)
    shutil.copy(previo(binario), previo(copia))
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=A_LA_VEZ)
    # Los más largos, primero.
    for c in sorted(_PARALELOS, key=lambda c: (-c.DURA, c.__name__)):
        c.binario, c.contenedores = copia, []
        _FUTUROS[c] = pool.submit(CasoT005._correr.__func__, c)
    pool.shutdown(wait=False)


class CasoFallo(CasoT005):
    """Base de los escenarios de fallos. Si están registrados, su escenario corre en segundo plano y aquí solo se
    espera; si se pide una clase suelta, se ejecuta en el momento."""

    #: Segundos que dura, más o menos.
    DURA = 0

    @classmethod
    def setUpClass(cls):
        if cls in _FUTUROS:
            _FUTUROS[cls].result()
        else:
            super().setUpClass()

    @classmethod
    def _correr(cls):
        if cls in _FUTUROS:
            _FUTUROS[cls].result()
        else:
            super()._correr()

    @classmethod
    def nuevo(cls, **kw):
        c = ContenedorFallos()
        cls.contenedores.append(c)
        c.preparar(cls.binario, **kw)
        return c

    def exigir_recuperado(self, t, plazo, desde, malos):
        self.assertIsNotNone(t, "ampliación del 2026-12-26: como mucho %d s después de %s, sshd y cortafuegos están en "
                                "el último estado confirmado, sin nada pendiente, sin reiniciar y sin intervención. "
                                "Pasado el plazo: %s" % (plazo, desde, "; ".join(malos)))

    def exigir_accesos(self, s):
        self.assertEqual(s, {"root": True, "jalcala": True, "fuera-22": True},
                         "ampliación del 2026-12-26: el acceso es el de antes, con conexiones reales (root y jalcala entran "
                         "por ssh, el 22 está abierto desde fuera): %r" % s)

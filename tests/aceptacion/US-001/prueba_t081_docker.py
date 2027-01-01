"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-081 (HIG-369): la salud de vanaheimd
incluye su socket, y los 5 s de estabilidad no cuentan lo que tarde systemd en responder.

El oráculo son las siete reglas de la X1 que confirmó Jeremi el 2027-01-01, tras el incidente del 2026-12-29: el instalador
dio por buena una versión cuyo vanaheimd no podía abrir /run/vanaheim/estado.sock. El contrato y las decisiones del
evaluador están en la sección T-081 del README. Nunca de una implementación: cuando se escribió no existía ninguna.

Reutiliza los contenedores, los cortes y el vanaheimd falso de apoyo_t007 (SERVIDOR_ESTADO explica sus modos). Los paquetes
son más cortos: vanaheimd, acciones, energía y, en N+1, urd. Cada clase es un escenario en su propio contenedor, y corren
todos a la vez: la espera de 30 s de cada uno no se suma a las demás.

- A_Primera: la primera instalación, con un vanaheimd que no abre el socket.
- B_NoAbre: N -> N+1, que no lo abre; en su sitio queda el fichero abandonado de N.
- C_NiLaAnterior: N+1 falla y N tampoco puede abrirlo, porque el socket lo sirve otro proceso del mismo usuario.
- D_Tarde: N+1 lo abre a los 16 s; después, una versión que no cambia vanaheimd, con el socket sin contestar.
- E_AbreYMuere: lo abre, muere a los 2 s y, al rearrancar, ya no lo abre.
- F_Recoger: se ordena N tras cortar N -> N+1, y N ya no lo abre.
- G_SystemdLento: systemctl tarda en responder, con una energía que muere y con una sana.
- V_Volver: --volver a una versión que ya no lo abre. W_VolverOtro: a una en la que falla energía, no vanaheimd.

Con `vanaheimd` de verdad lo prueba x05, en prueba_t007_permisos.py.
"""

import re
import shlex
import unittest

import apoyo_t007 as A

V0, N, N1, N2 = "1.0.0", A.N, A.N1, A.N2
VANAHEIMD, ACCIONES, ENERGIA, URD = "vanaheimd", "vanaheim-acciones", "vanaheim-energia", "urd"

#: La palabra que fija el contrato cuando el socket no contesta, y la que se añade si la versión recuperada tampoco queda
#: sana (evaluador).
PALABRA_SOCKET, PALABRA_TAMPOCO = "estado.sock", "tampoco"

#: Segundos que vive un vanaheimd que no abre el socket, desde que arranca hasta que lo para la vuelta atrás. Son los 30 del
#: plazo, sumando a ellos como mucho lo que tarda la orden en reaccionar. Si el plazo del socket empezara después de los 5 s
#: de estabilidad, pasaría de 35.
VIDA_MINIMA, VIDA_MAXIMA = 28, 34

CAMPOS = ("LoadState", "ActiveState", "SubState", "UnitFileState", "Definicion", "NeedDaemonReload", "CORRE", "DEF")

#: Muere a los 4 s de arrancar.
MUERE_A_LOS_4 = b"#!/bin/sh\n# Binario falso de la prueba T-081.\nsleep 4\nexit 1\n"
#: Sigue en marcha la primera vez que arranca; las siguientes, termina con error.
UNA_VEZ = b"""#!/bin/sh
# Binario falso de la prueba T-081.
f=/run/vanaheim/prueba-t081-energia
if [ -e $f ]; then exit 1; fi
: > $f
exec env "PRUEBA_T007_CORRE=vanaheim-energia una-vez" sleep infinity
"""
#: Rearranca una vez al segundo y, si vuelve a morir, queda en failed: la orden no espera a los 30 s.
DOS_ARRANQUES = "RestartSec=1s\nStartLimitInterval=60s\nStartLimitBurst=2\n"


def load_tests(_cargador, pruebas, _patron):
    A.registrar(pruebas)
    return pruebas


def contenido(version, vanaheimd=None, socket="abre", segundos=0, energia="estable", malos=(), directivas=None, urd=False):
    """Como A.contenido, con lo justo. `vanaheimd` y `energia` son etiquetas: la misma da el mismo binario."""
    binarios = {VANAHEIMD: vanaheimd or version, ACCIONES: "estable", ENERGIA: energia}
    if urd:
        binarios[URD] = version
    f = A.contenido(version, binarios, malos=malos, directivas=directivas)
    f["bin/vanaheimd"] = (0o755, A.binario_falso(VANAHEIMD, binarios[VANAHEIMD], socket=socket, segundos=segundos))
    return f


def paquetes():
    muere = contenido(N1, vanaheimd=N, directivas={ENERGIA: DOS_ARRANQUES})
    muere["bin/" + ENERGIA] = (0o755, MUERE_A_LOS_4)
    una_vez = contenido(N, directivas={ENERGIA: "Restart=no\n"})
    una_vez["bin/" + ENERGIA] = (0o755, UNA_VEZ)
    marca = {ENERGIA: "Environment=PRUEBA_T007_DEF=%s\n" % N1}
    res = {}
    for clave, version, f in (
            ("v0", V0, contenido(V0)),
            ("n", N, contenido(N)),
            ("n-una-vez", N, contenido(N, socket="una-vez")),
            ("n-energia-una-vez", N, una_vez),
            ("n1", N1, contenido(N1, directivas=marca, urd=True)),
            ("n1-nunca", N1, contenido(N1, socket="nunca", directivas=marca, urd=True)),
            ("n1-tarde", N1, contenido(N1, socket="tarde", segundos=16)),
            # La misma vanaheimd que n1-tarde; cambia energía.
            ("n2-energia", N2, contenido(N2, vanaheimd=N1, socket="tarde", segundos=16, energia=N2)),
            ("n1-y-muere", N1, contenido(N1, socket="y-muere")),
            # Cambian las dos, y energía falla enseguida: lo que se mide es la vuelta atrás.
            ("n1-energia-mala", N1, contenido(N1, energia=N1, malos=(ENERGIA,), directivas={ENERGIA: "Restart=no\n"})),
            # La misma vanaheimd que N.
            ("n1-energia-muere", N1, muere),
            ("n1-energia", N1, contenido(N1, vanaheimd=N, energia=N1))):
        f = dict(f)
        f["deploy/systemd/user-470.slice.d/"] = None
        res[clave] = A.T3.Paquete(clave, A.T3.nombre_paquete_de(version), A.T3.construir_tar(f), version=version)
    return res


CLIENTE, SERVIDOR = "/usr/local/lib/prueba-t081-cliente.pl", "/usr/local/lib/prueba-t081-servidor.pl"


class _Caso(A.CasoT007):
    DURA = 50

    @classmethod
    def paquetes(cls):
        return paquetes()

    @classmethod
    def partir(cls, c, *claves):
        """Instala los paquetes `claves`, uno detrás de otro. Devuelve el estado que queda."""
        c.escribir(CLIENTE, A.CLIENTE_ESTADO)
        for clave in claves:
            r = c.instalar(clave)
            if r.rc != A.RC_OK:
                raise A.NoCumple("instalar el paquete «%s», con un vanaheimd que abre su socket, tiene que terminar con 0: %r"
                                 % (clave, r))
        e = c.estado()
        if quien_sirve(c) != e[VANAHEIMD].get("MainPID"):
            raise RuntimeError("entorno: el vanaheimd falso de «%s» no sirve %s" % (claves[-1], A.SOCKET_ESTADO))
        return e

    @classmethod
    def mirar(cls, c):
        """Lo que queda tras la orden."""
        cls.e, cls.enl, cls.entradas, cls.sirve = c.estado(), c.enlaces(), c.entradas_base(), quien_sirve(c)

    def exigir_socket_y_salud(self, r, que):
        self.exigir_rc(r, A.RC_SALUD, que)
        self.exigir_palabra(r, "salud", que)
        self.exigir_palabra(r, PALABRA_SOCKET, que)

    def exigir_recuperada_sana(self, r, que):
        self.assertFalse(r.dice(PALABRA_TAMPOCO), "%s: la versión recuperada sí abre el socket; «%s» se reserva para cuando no "
                                                  "queda sana.\n%r" % (que, PALABRA_TAMPOCO, r))

    def exigir_que_sirva(self, version, que):
        self.exigir_en_marcha(self.e, (VANAHEIMD,), version, que)
        self.assertEqual(self.sirve, self.e[VANAHEIMD].get("MainPID"), "%s: en %s tiene que contestar el vanaheimd que está en "
                                                                       "marcha" % (que, A.SOCKET_ESTADO))

    def exigir_como(self, antes, unidades, que):
        for u in unidades:
            with self.subTest(unidad=u):
                self.assertEqual({k: self.e[u].get(k) for k in CAMPOS}, {k: antes[u].get(k) for k in CAMPOS},
                                 "%s: %s tiene que quedar como antes de la orden" % (que, u))


def quien_sirve(c):
    """El PID de quien escucha en estado.sock, o None si no contesta nadie."""
    _rc, out = c.sh("perl %s %s 2>&1" % (CLIENTE, A.SOCKET_ESTADO))
    m = re.search(r"(?m)^pid=(\d+)$", out)
    return m.group(1) if m else None


# --------------------------------------------------------------------------------------------- instalar


class A_Primera(_Caso):

    @classmethod
    def escenario(cls, c):
        c.escribir(CLIENTE, A.CLIENTE_ESTADO)
        cls.r = c.instalar("n1-nunca")
        cls.mirar(c)

    def test_a01_codigo_6_y_no_queda_nada(self):
        que = "reglas 1 y 3: la primera instalación, con un vanaheimd que no abre su socket"
        self.exigir_socket_y_salud(self.r, que)
        self.assertEqual((self.enl, self.entradas), ((None, None), []), que + ": no queda ninguna versión")
        self.assertEqual(self.e[VANAHEIMD].get("LoadState"), "not-found", que + ": ni su unidad")


class B_NoAbre(_Caso):
    """El incidente: N+1 está `active`, y en /run/vanaheim sigue el fichero del socket que dejó N."""

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir(c, "n")
        cls.r = c.instalar("n1-nunca")
        cls.mirar(c)
        cls.vidas = vidas(c)

    def test_b01_codigo_6_y_nombra_el_socket(self):
        que = "reglas 1 y 3: N+1 no abre el socket"
        self.exigir_socket_y_salud(self.r, que)
        self.exigir_recuperada_sana(self.r, que)

    def test_b02_vuelve_a_n(self):
        que = "regla 3: N+1 no abre el socket"
        self.exigir_rc(self.r, A.RC_SALUD, que)
        self.exigir_enlaces(self.enl, N, None, que)
        self.assertEqual(self.entradas, sorted([N, "actual"]), que + ": en %s no queda nada más" % A.BASE)
        self.exigir_como(self.e0, (VANAHEIMD, ACCIONES, ENERGIA, URD), que)
        self.exigir_que_sirva(N, que)

    def test_b03_dentro_de_los_mismos_30_s(self):
        self.exigir_rc(self.r, A.RC_SALUD, "regla 1: N+1 no abre el socket")
        self.assertEqual(len(self.vidas), 2, "entorno: se esperaba que pararan dos vanaheimd, N y N+1: %r" % self.vidas)
        self.assertTrue(VIDA_MINIMA <= self.vidas[1] <= VIDA_MAXIMA, "regla 1: el socket tiene los mismos 30 s que lo demás, "
                        "ni uno después de otro ni menos; el vanaheimd de N+1 vivió %.1f s" % self.vidas[1])


def vidas(c):
    """Segundos entre «arranca» y «para» de cada vanaheimd falso que ya paró, en orden, según el journal."""
    out = c.exigir_sh("journalctl --sync; journalctl -q --no-pager -o short-unix _SYSTEMD_UNIT=vanaheimd.service | "
                      "grep 'prueba-t081 '", "no se pudo leer el journal de vanaheimd")
    res, desde = [], None
    for l in out.splitlines():
        t = float(l.split()[0])
        if l.endswith(" arranca"):
            desde = t
        elif desde is not None:
            res.append(t - desde)
            desde = None
    return res


class C_NiLaAnterior(_Caso):
    """Otro proceso del usuario vanaheim sirve el socket: existe, contesta y no es vanaheimd."""

    @classmethod
    def escenario(cls, c):
        cls.partir(c, "v0", "n")
        c.escribir(SERVIDOR, A.SERVIDOR_ESTADO)
        c.exigir_sh("systemctl stop vanaheimd && systemd-run -q --unit=prueba-t081-ajeno --uid=vanaheim "
                    "/usr/bin/perl %s %s abre 0 && sleep 1 && systemctl start vanaheimd" % (SERVIDOR, A.SOCKET_ESTADO),
                    "no se pudo poner a otro proceso en el socket")
        ajeno = c.systemctl_show("prueba-t081-ajeno.service", "MainPID").get("MainPID")
        if quien_sirve(c) != ajeno:
            raise RuntimeError("entorno: el proceso ajeno no sirve %s" % A.SOCKET_ESTADO)
        cls.r = c.instalar("n1-energia-mala")
        cls.mirar(c)

    def test_c01_lo_dice(self):
        que = "reglas 1 y 4: N+1 falla y en el socket contesta otro proceso, no el vanaheimd de N"
        self.exigir_socket_y_salud(self.r, que)
        self.exigir_palabra(self.r, PALABRA_TAMPOCO, que)

    def test_c02_no_retrocede_mas(self):
        que = "regla 4: N tampoco abre el socket"
        self.exigir_rc(self.r, A.RC_SALUD, que)
        self.exigir_enlaces(self.enl, N, V0, que + "; no se retrocede más")
        self.assertEqual(self.entradas, sorted([V0, N, "actual", "anterior"]), que + ": en %s no queda nada más" % A.BASE)
        self.exigir_en_marcha(self.e, (VANAHEIMD,), N, que)
        self.exigir_en_marcha(self.e, (ENERGIA,), "estable", que)


class D_Tarde(_Caso):

    @classmethod
    def escenario(cls, c):
        cls.partir(c, "n")
        cls.r = c.instalar("n1-tarde")
        cls.mirar(c)
        # Un cliente que no puede conectar: el vanaheimd sigue en marcha y nadie lo reinicia.
        c.exigir_sh("rm -f " + A.SOCKET_ESTADO, "no se pudo quitar el socket")
        cls.r2 = c.instalar("n2-energia")
        cls.e2, cls.enl2 = c.estado(), c.enlaces()

    def test_d01_abrirlo_tarde_vale(self):
        que = "regla 1: N+1 abre el socket a los 16 s, tras un reintento de 15"
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_enlaces(self.enl, N1, N, que)
        self.exigir_que_sirva(N1, que)

    def test_d02_solo_se_mira_el_de_vanaheimd_y_si_se_reinicia(self):
        que = "regla 7: la orden solo reinicia energía, que no abre ningún socket, y el de vanaheimd no contesta"
        self.exigir_rc(self.r, A.RC_OK, "N+1 abre el socket a los 16 s")
        self.exigir_rc(self.r2, A.RC_OK, que)
        self.exigir_enlaces(self.enl2, N2, N1, que)
        self.exigir_en_marcha(self.e2, (ENERGIA,), N2, que)
        self.exigir_intacta(self.e, self.e2, (VANAHEIMD, ACCIONES), que)


class E_AbreYMuere(_Caso):

    @classmethod
    def escenario(cls, c):
        cls.partir(c, "n")
        cls.r = c.instalar("n1-y-muere")
        cls.mirar(c)

    def test_e01_cuenta_el_proceso_en_marcha(self):
        que = "regla 1: el vanaheimd que abrió el socket murió, y el que está en marcha no lo abre"
        self.exigir_socket_y_salud(self.r, que)
        self.exigir_enlaces(self.enl, N, None, que)
        self.exigir_que_sirva(N, que)


# --------------------------------------------------------------------------------------------- recoger una orden y volver


class F_Recoger(_Caso):

    @classmethod
    def escenario(cls, c):
        cls.partir(c, "n-una-vez")
        p = c.paquetes["n1"]
        c.cortar(p.args(), "salud", p.version)
        cls.r = c.instalar("n-una-vez")

    def test_f01_codigo_6(self):
        self.exigir_socket_y_salud(self.r, "reglas 1 y 3: N -> N+1 cortada, se ordena N y N ya no abre el socket")


class V_Volver(_Caso):

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir(c, "n-una-vez", "n1")
        cls.r = c.volver()
        cls.mirar(c)
        cls.i0 = c.instantanea()
        cls.r2 = c.instalar("n1")
        cls.i1 = c.instantanea()

    def test_v01_codigo_6_y_nombra_el_socket(self):
        que = "regla 5: --volver a una versión que no abre el socket"
        self.exigir_socket_y_salud(self.r, que)
        self.exigir_recuperada_sana(self.r, que)

    def test_v02_se_queda_la_que_habia(self):
        que = "regla 5: --volver a una versión que no abre el socket"
        self.exigir_rc(self.r, A.RC_SALUD, que)
        self.exigir_enlaces(self.enl, N1, N, que)
        self.assertEqual(self.entradas, sorted([N, N1, "actual", "anterior"]), que + ": en %s no queda nada más" % A.BASE)
        self.exigir_como(self.e0, (VANAHEIMD, ACCIONES, ENERGIA, URD), que)
        self.exigir_que_sirva(N1, que)
        self.exigir_rc(self.r2, A.RC_OK, que + "; después, la misma versión otra vez")
        self.exigir_igual(self.i0, self.i1, que + "; después, la misma versión otra vez")


class W_VolverOtro(_Caso):
    DURA = 20

    @classmethod
    def escenario(cls, c):
        cls.partir(c, "n-energia-una-vez", "n1")
        cls.r = c.volver()
        cls.mirar(c)

    def test_w01_la_vuelta_no_se_deshace(self):
        que = "regla 7 y T-003: --volver a una versión en la que falla energía, con vanaheimd sano"
        self.exigir_rc(self.r, A.RC_SALUD, que)
        self.exigir_palabra(self.r, "salud", que)
        self.exigir_enlaces(self.enl, N, N1, que)
        self.exigir_que_sirva(N, que)


# --------------------------------------------------------------------------------------------- systemd tarda en responder

DIR_LENTO, SYSTEMCTL_REAL = "/root/prueba-t081", "/usr/local/lib/prueba-t081-systemctl"
#: Hace de systemctl. Con `actual` en la versión nueva y energía ya arrancada, retrasa las lecturas de estado; lo demás pasa
#: tal cual. Apunta cada retraso con el estado de energía en ese momento.
#:
#: - retenida: la lectura que se pide entre 1,5 y 3 s después del arranque se toma en el acto y se entrega 5,5 s después.
#:   Energía muere a los 4 s, así que llega cuando ya ha muerto.
#: - primera: la primera lectura no se toma hasta que energía ha muerto y ha vuelto a arrancar.
#: - siempre: cada lectura se toma en el acto y se entrega a los 2 s.
SYSTEMCTL_LENTO = """#!/bin/sh
D=%(d)s; R=%(real)s
ahora() { date +%%s%%3N; }
energia() { "$R" show -p "$1" --value %(energia)s; }
entregar() { "$R" "$@" > $D/lectura.$$ 2>&1; rc=$?; echo "$(energia SubState)" >> $D/retrasos; sleep $pausa; cat $D/lectura.$$; exit $rc; }
arranca=; lee=
for a in "$@"; do case "$a" in
  start|restart|try-restart|reload-or-restart|try-reload-or-restart|--now) arranca=1;;
  show|status|is-active|is-failed|list-units) lee=1;;
esac; done
if [ "$(basename "$(readlink %(actual)s)")" = "$(cat $D/version)" ]; then
  if [ -n "$arranca" ]; then "$R" "$@"; rc=$?; ahora > $D/arranque; exit $rc; fi
  if [ -n "$lee" ] && [ -e $D/arranque ]; then
    hace=$(( $(ahora) - $(cat $D/arranque) ))
    case "$(cat $D/modo)" in
      retenida) if [ $hace -ge 1500 ] && [ $hace -lt 3000 ]; then pausa=5.5; entregar "$@"; fi;;
      siempre) pausa=2; entregar "$@";;
      primera) if [ ! -e $D/retrasos ]; then
        while [ "$(energia NRestarts)/$(energia SubState)" != 1/running ] && [ $(( $(ahora) - $(cat $D/arranque) )) -lt 15000 ]
        do sleep 0.1; done
        energia SubState >> $D/retrasos
      fi;;
    esac
  fi
fi
exec "$R" "$@"
""" % {"d": DIR_LENTO, "real": SYSTEMCTL_REAL, "actual": A.ACTUAL, "energia": ENERGIA}


def instalar_con_systemd_lento(c, clave, modo):
    """(Resultado, [estado de energía en cada lectura retrasada])."""
    c.exigir_sh("rm -rf %(d)s; mkdir -p %(d)s; echo %(m)s > %(d)s/modo; echo %(v)s > %(d)s/version\n"
                "mv /usr/bin/systemctl %(r)s && printf '%%s' %(s)s > /usr/bin/systemctl && chmod 0755 /usr/bin/systemctl"
                % {"d": DIR_LENTO, "m": modo, "v": c.paquetes[clave].version, "r": SYSTEMCTL_REAL,
                   "s": shlex.quote(SYSTEMCTL_LENTO)}, "no se pudo interponer systemctl")
    try:
        r = c.instalar(clave)
    finally:
        c.exigir_sh("mv -f %s /usr/bin/systemctl" % SYSTEMCTL_REAL, "no se pudo reponer systemctl")
    return r, c.sh("cat %s/retrasos 2>/dev/null" % DIR_LENTO)[1].split()


class G_SystemdLento(_Caso):
    """Solo cambia energía."""

    DURA = 60

    @classmethod
    def escenario(cls, c):
        cls.partir(c, "n")
        cls.casos = {}
        for modo, clave in (("retenida", "n1-energia-muere"), ("primera", "n1-energia-muere"), ("siempre", "n1-energia")):
            cls.casos[modo] = instalar_con_systemd_lento(c, clave, modo) + (c.enlaces(), c.estado())
            if modo != "siempre" and not A.destino_es(cls.casos[modo][2][0], N):
                # La dio por buena: se vuelve a N para juzgar el siguiente caso por sí mismo.
                c.volver()
                c.exigir_sh("rm -f %s && rm -rf %s/%s" % (A.ANTERIOR, A.BASE, N1), "no se pudo volver a N")

    def caso(self, modo):
        r, retrasos, enlaces, e = self.casos[modo]
        self.assertTrue(retrasos and set(retrasos) == {"running"}, "entorno: no se pudo retrasar ninguna lectura con energía en "
                        "marcha (%r); se supone que el estado se lee con /usr/bin/systemctl: %r" % (retrasos, r))
        return r, enlaces, e

    def exigir_n(self, modo, que):
        r, enlaces, e = self.caso(modo)
        self.exigir_rc(r, A.RC_SALUD, que)
        self.exigir_enlaces(enlaces, N, None, que)
        self.exigir_en_marcha(e, (ENERGIA,), "estable", que)

    def test_g01_una_lectura_que_llega_tarde(self):
        self.exigir_n("retenida", "regla 6: energía muere a los 4 s, y una lectura de antes llega pasados los 5")

    def test_g02_la_primera_lectura_tarda(self):
        self.exigir_n("primera", "regla 6: la primera lectura se toma pasados unos 5 s, con energía recién rearrancada, y "
                                 "vuelve a morir a los 4 s")

    def test_g03_una_version_sana_sigue_valiendo(self):
        que = "regla 6: energía está sana y cada lectura tarda 2 s en llegar"
        r, enlaces, e = self.caso("siempre")
        self.exigir_rc(r, A.RC_OK, que)
        self.exigir_enlaces(enlaces, N1, N, que)
        self.exigir_en_marcha(e, (ENERGIA,), N1, que)


if __name__ == "__main__":
    unittest.main()

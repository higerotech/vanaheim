"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-007 (HIG-321): lo que no puso el
instalador.

Unidades instaladas a mano que se llaman como una del paquete, y ficheros que ocupan la ruta de uno del paquete. Dónde
deja sus ficheros el instalador es libre: rutas_del_instalador (apoyo_t007) lo averigua en otro contenedor.

- O1 y O2: una urd.service a mano en /etc/systemd/system, al instalar por primera vez y al pasar de N a N+1 (y --volver).
- O3: a mano, dos unidades que el paquete trae pero que no se instalan (sin su binario, o de fuera de /opt/vanaheim).
- O4: un drop-in a mano hace que una unidad que no cambia dependa de otra que N+1 retira, y N+1 no queda sana.
- Q1 y Q2: la ruta está ocupada, o la unidad del paquete taparía a otra, en la primera instalación y al actualizar.
"""

import re
import unittest

import apoyo_t007 as A

N, N1 = A.N, A.N1
VANAHEIMD, ACCIONES, ENERGIA, GNA, URD = ("vanaheimd", "vanaheim-acciones", "vanaheim-energia", "vanaheim-gna", "urd")
A_MANO = "/etc/systemd/system"
DEL_SISTEMA = "/usr/lib/systemd/system"

UNIDAD = "[Unit]\nDescription=A mano (prueba T-007)\n\n[Service]\n%s\n\n[Install]\nWantedBy=multi-user.target\n"
#: active (running), como un servicio cualquiera.
SIMPLE = UNIDAD % "ExecStart=/bin/sleep infinity"
#: active (exited): nunca llega a running, y eso no puede contar como que no quedó sana.
ONESHOT = UNIDAD % "Type=oneshot\nRemainAfterExit=yes\nExecStart=/bin/true"
DROPIN = "[Slice]\nTasksMax=99\n"


def load_tests(_cargador, pruebas, _patron):
    A.registrar(pruebas)
    return pruebas


class _Ajenas(A.CasoT007):

    @classmethod
    def antes(cls):
        cls.rutas = A.rutas_del_instalador()

    @staticmethod
    def a_mano(c, u, texto, habilitar=True):
        c.escribir("%s/%s.service" % (A_MANO, u), texto)
        c.exigir_sh("systemctl daemon-reload && systemctl %s %s 2>&1"
                    % ("enable --now" if habilitar else "start", u), "no se pudo poner en marcha %s a mano" % u)

    @classmethod
    def ocupa(cls):
        """True si el instalador dejaría urd.service justo donde está la de Jeremi."""
        return cls.rutas["unidad"] == "%s/%s.service" % (A_MANO, URD)

    def exigir_de_jeremi(self, antes, despues, unidades, que):
        """La misma unidad a mano, sin reiniciar y habilitada o no como estaba."""
        self.exigir_intacta(antes, despues, unidades, que)
        for u in unidades:
            with self.subTest(unidad=u):
                for k in ("FragmentPath", "Definicion", "SubState"):
                    self.assertEqual(despues[u].get(k), antes[u].get(k), "%s: %s sigue siendo la de Jeremi" % (que, u))

    def exigir_ocupada(self, r, ruta, i0, i1, que):
        self.exigir_rc(r, A.RC_ERROR, que)
        # /lib y /usr/lib son el mismo directorio en Debian: vale cualquiera de los dos.
        for x in [ruta] if isinstance(ruta, str) else ruta:
            rx = r"(?<![\w/])%s(?![\w.-])" % re.escape(x)
            if x.startswith("/usr/lib/"):
                rx = r"(?<![\w/])(/usr)?%s(?![\w.-])" % re.escape(x[len("/usr"):])
            self.assertTrue(re.search(rx, r.salida), "%s: la salida tiene que nombrar %s.\n%r" % (que, x, r))
        self.exigir_igual(i0, i1, que + " (ni ficheros, ni cuentas, ni servicios)")


class O1_AManoYPrimera(_Ajenas):
    DURA = 35

    @classmethod
    def escenario(cls, c):
        cls.a_mano(c, URD, SIMPLE)
        cls.e0, cls.i0 = c.estado(), c.instantanea()
        cls.r = c.instalar("completa")
        cls.e, cls.i1 = c.estado(), c.instantanea()

    def test_o11_no_la_toca(self):
        que = "contrato T-007: urd.service a mano, al instalar por primera vez"
        self.assertNotEqual(self.r.rc, A.RC_SALUD, "%s: no cuenta para la salud.\n%r" % (que, self.r))
        self.exigir_de_jeremi(self.e0, self.e, (URD,), que)

    def test_o12_codigo(self):
        que = "contrato T-007: urd.service a mano, al instalar por primera vez"
        if self.ocupa():
            self.exigir_ocupada(self.r, self.rutas["unidad"], self.i0, self.i1, que)
        else:
            self.exigir_rc(self.r, A.RC_OK, que)
            self.exigir_en_marcha(self.e, [u for u in A.REALES if u != URD], N, que + ": las demás")


class O2_AManoYActualizar(_Ajenas):
    """N no instala urd; N+1 sí, y --volver la quitaría."""

    DURA = 55

    @classmethod
    def escenario(cls, c):
        cls.partir_de_n(c)
        cls.a_mano(c, URD, ONESHOT)
        cls.e0, cls.i0 = c.estado(), c.instantanea()
        cls.r = c.instalar("n1")
        cls.e, cls.i1 = c.estado(), c.instantanea()
        cls.rv = c.volver() if cls.r.rc == A.RC_OK else None
        cls.ev = c.estado()

    def test_o21_no_la_toca(self):
        que = "contrato T-007: urd.service (oneshot) a mano, N -> N+1"
        self.assertNotEqual(self.r.rc, A.RC_SALUD, "%s: no cuenta para la salud.\n%r" % (que, self.r))
        self.exigir_de_jeremi(self.e0, self.e, (URD,), que)

    def test_o22_codigo(self):
        que = "contrato T-007: urd.service (oneshot) a mano, N -> N+1"
        if self.ocupa():
            self.exigir_ocupada(self.r, self.rutas["unidad"], self.i0, self.i1, que)
        else:
            self.exigir_rc(self.r, A.RC_OK, que)
            self.exigir_en_marcha(self.e, (VANAHEIMD,), N1, que + ": las demás")

    def test_o23_volver_tampoco(self):
        que = "contrato T-007: urd.service (oneshot) a mano, --volver"
        if self.rv is not None:
            self.exigir_rc(self.rv, A.RC_OK, que)
            self.exigir_en_marcha(self.ev, (VANAHEIMD, GNA), N, que + ": las demás")
        self.exigir_de_jeremi(self.e0, self.ev, (URD,), que)


class O3_AManoYNoInstalable(_Ajenas):
    """El paquete trae las dos unidades, pero no se instalan: no ocupan ninguna ruta del instalador."""

    DURA = 30

    @classmethod
    def escenario(cls, c):
        cls.a_mano(c, A.SIN_BINARIO, SIMPLE, habilitar=False)
        cls.a_mano(c, A.DE_FUERA, ONESHOT)
        cls.e0 = c.estado()
        cls.r = c.instalar("completa")
        cls.e = c.estado()

    def test_o31_se_instala_sin_tocarlas(self):
        que = "contrato T-007: unidades a mano que el paquete no instala"
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_en_marcha(self.e, A.REALES, N, que)
        self.exigir_de_jeremi(self.e0, self.e, (A.SIN_BINARIO, A.DE_FUERA), que)


class O4_DropinConDependencia(A.CasoT007):
    """acciones no cambia de N a N+1, pero un drop-in de Jeremi le pone Requires= hacia gná, que N+1 retira: al pararla,
    systemd para también acciones. Sin ningún corte."""

    DURA = 50
    DROPIN = "%s/%s.service.d/80-requiere.conf" % (A_MANO, ACCIONES)

    @classmethod
    def escenario(cls, c):
        cls.partir_de_n(c)
        c.escribir(cls.DROPIN, "[Unit]\nRequires=%s.service\n" % GNA)
        c.exigir_sh("systemctl daemon-reload && systemctl show -p Requires --value %s | grep -qw %s.service"
                    % (ACCIONES, GNA), "el drop-in con Requires= no está en vigor")
        ver = "stat -c '%%a %%U:%%G %%y' %s; sha256sum %s" % (cls.DROPIN, cls.DROPIN)
        cls.d0 = c.exigir_sh(ver, "no se pudo leer el drop-in")
        cls.e0, cls.enl0, cls.entradas0 = c.estado(), c.enlaces(), c.entradas_base()
        cls.fich0 = c.ficheros_de_unidades()
        cls.r = c.instalar("n1-nueva")
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.fich, cls.d1 = c.ficheros_de_unidades(), c.sh(ver)[1]

    def test_o41_todo_como_en_n(self):
        que = "contrato T-007: N+1 no queda sana y retira una unidad de la que otra depende"
        self.exigir_rc(self.r, A.RC_SALUD, que)
        self.exigir_palabra(self.r, "salud", que)
        self.assertEqual((self.enl, self.entradas), (self.enl0, self.entradas0), que + ": enlaces y versiones")
        self.exigir_en_marcha(self.e, (ACCIONES,), "estable", que + "; la paró systemd, no Jeremi")
        campos = ("LoadState", "ActiveState", "SubState", "UnitFileState", "Definicion", "NeedDaemonReload", "CORRE",
                  "DEF", "LOCAL")
        for u in A.OBSERVADAS:
            with self.subTest(unidad=u):
                self.assertEqual({k: self.e[u].get(k) for k in campos}, {k: self.e0[u].get(k) for k in campos},
                                 "%s: %s vuelve a como estaba" % (que, u))
        self.exigir_no_arrancada(self.e0, self.e, (A.PARADA, A.APAGADA, A.RETIRADA), que)

    def test_o42_el_dropin_sigue_intacto(self):
        self.exigir_rc(self.r, A.RC_SALUD, "N+1 no queda sana")
        self.assertEqual(self.d1, self.d0, "X1 punto 6: el drop-in de Jeremi no se toca")
        self.assertEqual(self.fich, self.fich0, "los ficheros de unidades y sus enlaces, los de antes")


class _Ocupada(_Ajenas):

    @classmethod
    def intentar(cls, c, clave, *ajenos):
        """Con `ajenos` (pares de ruta y texto) puestos, instala `clave`; después los quita. Devuelve (rutas, resultado e
        instantáneas de antes y después)."""
        rutas = [ruta for ruta, _t in ajenos]
        for ruta, texto in ajenos:
            if c.sh("[ -e %s ]" % ruta)[0] == 0:
                raise A.NoCumple("%s ya existe: el intento anterior, con otro fichero ajeno, no tenía que instalar nada"
                                 % ruta)
            c.escribir(ruta, texto)
        c.exigir_sh("systemctl daemon-reload", "daemon-reload")
        i0 = c.instantanea()
        r = c.instalar(clave)
        i1 = c.instantanea()
        c.exigir_sh("rm -f %s && systemctl daemon-reload" % " ".join(rutas), "no se pudieron quitar los ficheros ajenos")
        return rutas, r, i0, i1


class Q1_OcupadaEnLaPrimera(_Ocupada):
    DURA = 40

    @classmethod
    def escenario(cls, c):
        unidad, dropin = (cls.rutas["unidad"], SIMPLE), (cls.rutas["slice"], DROPIN)
        cls.unidad = cls.intentar(c, "completa", unidad)
        cls.dropin = cls.intentar(c, "completa", dropin)
        cls.tapada = cls.intentar(c, "completa", ("%s/%s.service" % (DEL_SISTEMA, URD), SIMPLE))
        cls.varios = cls.intentar(c, "completa", unidad, dropin)
        cls.r = c.instalar("completa")
        cls.e = c.estado()

    def comprobar(self, intento, que):
        ruta, r, i0, i1 = intento
        self.exigir_ocupada(r, ruta, i0, i1, "contrato T-007: " + que)

    def test_q11_la_ruta_de_una_unidad(self):
        self.comprobar(self.unidad, "un fichero ajeno ocupa la ruta de urd.service")

    def test_q12_la_ruta_del_dropin(self):
        self.comprobar(self.dropin, "un fichero ajeno ocupa la ruta del drop-in de %s" % A.SLICE)

    def test_q13_una_que_quedaria_tapada(self):
        self.comprobar(self.tapada, "una urd.service ajena en %s quedaría tapada" % DEL_SISTEMA)

    def test_q15_nombra_todos(self):
        self.comprobar(self.varios, "dos ficheros ajenos a la vez, en la ruta de urd.service y en la del drop-in")

    def test_q14_sin_ellos_se_instala(self):
        self.exigir_rc(self.r, A.RC_OK, "quitados los ficheros ajenos")
        self.exigir_en_marcha(self.e, A.REALES, N, "quitados los ficheros ajenos")


class Q2_OcupadaAlActualizar(_Ocupada):
    """N+1 trae urd, que N no instala."""

    DURA = 50

    @classmethod
    def escenario(cls, c):
        cls.partir_de_n(c)
        cls.unidad = cls.intentar(c, "n1", (cls.rutas["unidad"], SIMPLE))
        cls.tapada = cls.intentar(c, "n1", ("%s/%s.service" % (DEL_SISTEMA, URD), SIMPLE))
        cls.r = c.instalar("n1")
        cls.e = c.estado()

    def test_q21_n_sigue_como_estaba(self):
        for ruta, r, i0, i1 in (self.unidad, self.tapada):
            with self.subTest(ruta=ruta):
                self.exigir_ocupada(r, ruta, i0, i1, "contrato T-007: N -> N+1 con un fichero ajeno")

    def test_q22_sin_ellos_se_instala(self):
        self.exigir_rc(self.r, A.RC_OK, "quitados los ficheros ajenos")
        self.exigir_en_marcha(self.e, (VANAHEIMD, URD), N1, "quitados los ficheros ajenos")


if __name__ == "__main__":
    unittest.main()

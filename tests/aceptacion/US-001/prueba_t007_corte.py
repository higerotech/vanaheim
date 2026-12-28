"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-007 (HIG-321): la orden muere a mitad.

Jeremi decidió en CP-2.1 (2026-12-26) que SIGKILL y el corte de corriente entran en el contrato: repetir la misma orden
completa lo que falte. Los puntos de corte los explica Contenedor.cortar (apoyo_t007): temporal, directorio,
enlaces, arranque, salud, vuelta, rearranque y rearrancado. Con «corriente», después del SIGKILL cae todo el sistema y
arranca con el mismo disco y /run vacío.

- H1 a H5: la primera instalación.
- J1 a J6: N -> N+1, con las decisiones de Jeremi sobre sus unidades; J7: Jeremi para una entre el corte y la repetición.
- K1 a K3: tras el corte se ordena otra cosa: una versión superior, --volver, o --volver sin versión anterior.
- L1 a L6: N+1 no queda sana al repetir la orden: vuelta atrás al último estado completo.
- V1 y V2: el corte es durante --volver.
- R1 a R5: tras cortar N -> N+1, se ordena otra vez N, la última versión completa.
"""

import unittest

import apoyo_t007 as A

N, N1, N2 = A.N, A.N1, A.N2
VANAHEIMD, ACCIONES, ENERGIA, GNA, URD = ("vanaheimd", "vanaheim-acciones", "vanaheim-energia", "vanaheim-gna", "urd")

#: Lo que define cómo está una unidad, sin lo que cambia en cada arranque.
CAMPOS = ("LoadState", "ActiveState", "SubState", "UnitFileState", "Definicion", "NeedDaemonReload", "CORRE", "DEF",
          "LOCAL")


def load_tests(_cargador, pruebas, _patron):
    A.registrar(pruebas)
    return pruebas


class _Corte(A.CasoT007):
    PUNTO = None
    CORRIENTE = False

    @classmethod
    def cortar(cls, c, clave, punto=None):
        """Corta la instalación del paquete `clave`."""
        p = c.paquetes[clave]
        c.cortar(p.args(), punto or cls.PUNTO, p.version, corriente=cls.CORRIENTE)

    def que(self):
        return "contrato T-007, orden repetida tras un corte (%s%s)" % (
            self.PUNTO, ", con corte de corriente" if self.CORRIENTE else "")

    def exigir_como(self, antes, despues, unidades, que):
        for u in unidades:
            with self.subTest(unidad=u):
                self.assertEqual({k: despues[u].get(k) for k in CAMPOS}, {k: antes[u].get(k) for k in CAMPOS},
                                 "%s: %s tiene que quedar como en el último estado completo" % (que, u))


# --------------------------------------------------------------------------------------------- primera instalación


class _Primera(_Corte):
    DURA = 30

    @classmethod
    def escenario(cls, c):
        cls.datos0 = c.datos()
        cls.cortar(c, "completa")
        cls.r = c.instalar("completa")
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.ficheros, cls.vor, cls.datos1 = c.ficheros_de_unidades(), c.slice_vor(), c.datos()
        cls.i0 = c.instantanea()
        cls.r2 = c.instalar("completa")
        cls.i1 = c.instantanea()

    def comprobar_completa(self):
        que = self.que()
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_enlaces(self.enl, N, None, que)
        self.assertEqual(self.entradas, sorted([N, "actual"]), que + ": en %s no queda nada más" % A.BASE)
        self.exigir_en_marcha(self.e, A.REALES, N, que)
        self.exigir_habilitada(self.e, A.REALES, "enabled", que)
        self.exigir_definicion(self.e, A.REALES, "completa", que)
        self.exigir_quitada(self.e, self.ficheros, (A.SIN_BINARIO, A.DE_FUERA), que)
        self.exigir_slice(self.vor, 35, que)
        self.exigir_igual(self.datos0, self.datos1, que + ": lo de Jeremi")

    def comprobar_repetida(self):
        self.exigir_rc(self.r, A.RC_OK, self.que())
        self.exigir_en_marcha(self.e, A.REALES, N, self.que())
        self.exigir_rc(self.r2, A.RC_OK, "ya completa, la misma versión otra vez")
        self.exigir_igual(self.i0, self.i1, "ya completa, la misma versión otra vez")


class H1_MedioExtraida(_Primera):
    PUNTO = "temporal"

    def test_h11_completa(self):
        self.comprobar_completa()

    def test_h12_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class H2_TrasLosEnlaces(_Primera):
    PUNTO = "enlaces"

    def test_h21_completa(self):
        self.comprobar_completa()

    def test_h22_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class H3_SinArrancar(_Primera):
    PUNTO = "arranque"

    def test_h31_completa(self):
        self.comprobar_completa()

    def test_h32_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class H4_CorrienteTrasLosEnlaces(_Primera):
    PUNTO, CORRIENTE = "enlaces", True

    def test_h41_completa(self):
        self.comprobar_completa()

    def test_h42_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class H5_CorrienteDuranteLaSalud(_Primera):
    PUNTO, CORRIENTE = "salud", True

    def test_h51_completa(self):
        self.comprobar_completa()

    def test_h52_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


# --------------------------------------------------------------------------------------------- actualizar


class _Actualizar(_Corte):
    DURA = 45

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.datos0 = c.datos()
        cls.cortar(c, "n1")
        cls.r = c.instalar("n1")
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.ficheros, cls.vor, cls.datos1 = c.ficheros_de_unidades(), c.slice_vor(), c.datos()
        cls.cuentas = c.cuentas()
        cls.dir_nuevo = c.sh("stat -c '%%U %%a' %s" % A.DIR_NUEVO)[1].strip()
        cls.i0 = c.instantanea()
        cls.r2 = c.instalar("n1")
        cls.i1 = c.instantanea()

    def comprobar_completa(self):
        que = self.que()
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_enlaces(self.enl, N1, N, que + "; N es la última versión completa")
        self.assertEqual(self.entradas, sorted([N, N1, "actual", "anterior"]), que + ": en %s no queda nada más" % A.BASE)
        self.exigir_en_marcha(self.e, (VANAHEIMD, URD), N1, que)
        self.exigir_en_marcha(self.e, (ACCIONES, ENERGIA), "estable", que)
        self.assertEqual(self.e[ENERGIA].get("DEF"), N1, que + ": energía corre con la definición nueva")
        self.exigir_habilitada(self.e, (VANAHEIMD, URD, ACCIONES, ENERGIA), "enabled", que)
        self.exigir_definicion(self.e, (VANAHEIMD, URD, ACCIONES, ENERGIA, A.PARADA, A.APAGADA, A.SUELTA), "n1", que)
        self.exigir_quitada(self.e, self.ficheros, (GNA, A.RETIRADA, A.FUERA), que)
        self.exigir_slice(self.vor, 40, que)
        self.assertIn(A.USUARIO_NUEVO, self.cuentas[0], que + ": usuario que añade el sysusers.d de N+1")
        self.assertEqual(self.dir_nuevo, A.USUARIO_NUEVO + " 750", que + ": directorio del tmpfiles.d de N+1")
        self.exigir_igual(self.datos0, self.datos1, que + ": datos, /etc/vanaheim y drop-ins locales")

    def comprobar_decisiones(self):
        """Lo que Jeremi paró o deshabilitó. Tras un corte de corriente, qué está en marcha lo decide el arranque del
        Pi: PARADA está habilitada y arranca sola, y SUELTA está deshabilitada y no; de esas no se exige nada."""
        que = self.que()
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_habilitada(self.e, (A.PARADA,), "enabled", que)
        self.exigir_habilitada(self.e, (A.APAGADA, A.SUELTA), "disabled", que)
        if self.CORRIENTE:
            self.assertEqual(self.e[A.APAGADA].get("ActiveState"), "inactive", que + ": Jeremi la paró y la deshabilitó")
        else:
            self.exigir_no_arrancada(self.e0, self.e, (A.PARADA, A.APAGADA), que)
            self.exigir_en_marcha(self.e, (A.SUELTA,), N1, que)

    def comprobar_repetida(self):
        self.exigir_rc(self.r, A.RC_OK, self.que())
        self.exigir_en_marcha(self.e, (VANAHEIMD, URD), N1, self.que())
        self.exigir_rc(self.r2, A.RC_OK, "ya completa, la misma versión otra vez")
        self.exigir_igual(self.i0, self.i1, "ya completa, la misma versión otra vez")


class J1_AntesDeLosEnlaces(_Actualizar):
    PUNTO = "directorio"

    def test_j11_completa(self):
        self.comprobar_completa()

    def test_j12_respeta_lo_que_decidio_jeremi(self):
        self.comprobar_decisiones()

    def test_j13_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class J2_TrasLosEnlaces(_Actualizar):
    PUNTO = "enlaces"

    def test_j21_completa(self):
        self.comprobar_completa()

    def test_j22_respeta_lo_que_decidio_jeremi(self):
        self.comprobar_decisiones()

    def test_j23_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class J3_SinArrancar(_Actualizar):
    PUNTO = "arranque"

    def test_j31_completa(self):
        self.comprobar_completa()

    def test_j32_respeta_lo_que_decidio_jeremi(self):
        self.comprobar_decisiones()

    def test_j33_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class J4_DuranteLaSalud(_Actualizar):
    PUNTO = "salud"

    def test_j41_completa(self):
        self.comprobar_completa()

    def test_j42_respeta_lo_que_decidio_jeremi(self):
        self.comprobar_decisiones()

    def test_j43_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class J5_CorrienteTrasLosEnlaces(_Actualizar):
    PUNTO, CORRIENTE = "enlaces", True

    def test_j51_completa(self):
        self.comprobar_completa()

    def test_j52_respeta_lo_que_decidio_jeremi(self):
        self.comprobar_decisiones()

    def test_j53_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class J6_CorrienteSinArrancar(_Actualizar):
    PUNTO, CORRIENTE = "arranque", True

    def test_j61_completa(self):
        self.comprobar_completa()

    def test_j62_respeta_lo_que_decidio_jeremi(self):
        self.comprobar_decisiones()

    def test_j63_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class J7_JeremiParaUnaDespues(_Corte):
    """Entre el corte y la repetición, Jeremi para acciones, que no cambia de N a N+1: el instalador no tenía por qué
    haberla parado, así que está parada porque él quiso."""

    DURA, PUNTO = 40, "arranque"

    @classmethod
    def escenario(cls, c):
        cls.partir_de_n(c)
        cls.cortar(c, "n1")
        c.exigir_sh("systemctl stop %s" % ACCIONES, "no se pudo parar " + ACCIONES)
        cls.e0 = c.estado()
        cls.r = c.instalar("n1")
        cls.e, cls.enl = c.estado(), c.enlaces()

    def test_j71_no_la_vuelve_a_arrancar(self):
        que = "contrato T-007: Jeremi la paró tras el corte"
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_enlaces(self.enl, N1, N, que)
        self.exigir_en_marcha(self.e, (VANAHEIMD, URD), N1, que + "; las demás se completan")
        self.exigir_no_arrancada(self.e0, self.e, (ACCIONES,), que)
        self.exigir_habilitada(self.e, (ACCIONES,), "enabled", que)


# --------------------------------------------------------------------------------------------- después, otra orden


class K1_OtraVersion(_Corte):
    """N -> N+1 cortada y, en vez de repetirla, una versión superior."""

    DURA, PUNTO = 50, "enlaces"

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.cortar(c, "n1")
        cls.r = c.instalar("n2")
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.ficheros = c.ficheros_de_unidades()
        cls.rv = c.volver() if cls.r.rc == A.RC_OK else None
        cls.ev, cls.enlv = c.estado(), c.enlaces()

    def anterior(self):
        return N if A.destino_es(self.enl[1], N) else N1

    def test_k11_queda_completa(self):
        que = "contrato T-007: N+2 tras cortar N -> N+1"
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_enlaces(self.enl, N2, self.anterior(), que)
        self.assertEqual(self.entradas, sorted([self.anterior(), N2, "actual", "anterior"]), que + ": retención")
        self.exigir_en_marcha(self.e, (VANAHEIMD, URD, A.SUELTA), N2, que)
        self.exigir_en_marcha(self.e, (ENERGIA,), "estable", que)
        self.assertEqual(self.e[ENERGIA].get("DEF"), N1, que + ": energía corre con la definición nueva")
        self.exigir_habilitada(self.e, (VANAHEIMD, URD, ENERGIA), "enabled", que)
        self.exigir_definicion(self.e, (VANAHEIMD, URD, ENERGIA, A.PARADA, A.APAGADA), "n2", que)
        self.exigir_quitada(self.e, self.ficheros, (GNA, A.RETIRADA, A.FUERA), que)
        self.exigir_no_arrancada(self.e0, self.e, (A.PARADA, A.APAGADA), que)

    def test_k12_volver_despues(self):
        que = "--volver desde N+2, instalada tras un corte"
        self.exigir_rc(self.r, A.RC_OK, "N+2 tras cortar N -> N+1")
        self.exigir_rc(self.rv, A.RC_OK, que)
        v = self.anterior()
        self.exigir_enlaces(self.enlv, v, N2, que)
        self.exigir_en_marcha(self.ev, (VANAHEIMD, GNA if v == N else URD), v, que)
        self.exigir_definicion(self.ev, (VANAHEIMD, ENERGIA), "n" if v == N else "n1", que)


class K2_Volver(_Corte):
    """N -> N+1 cortada, con los enlaces ya cambiados, y --volver."""

    DURA, PUNTO = 45, "arranque"

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.vor0, cls.datos0 = c.slice_vor(), c.datos()
        cls.cortar(c, "n1")
        cls.enl0 = c.enlaces()
        cls.r = c.volver()
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.ficheros, cls.vor, cls.datos1 = c.ficheros_de_unidades(), c.slice_vor(), c.datos()

    def test_k21_vuelve_al_ultimo_estado_completo(self):
        if not A.destino_es(self.enl0[0], N1):
            self.skipTest("esta implementación cambia los enlaces después de arrancar: aquí --volver no está fijado")
        que = "contrato T-007: --volver tras cortar N -> N+1"
        self.exigir_rc(self.r, A.RC_OK, que)
        self.assertTrue(A.destino_es(self.enl[0], N), "%s: actual -> %s; está en %r" % (que, N, self.enl))
        sobra = [x for x in self.entradas if x not in (N, N1, "actual", "anterior")]
        self.assertEqual(sobra, [], que + ": en %s no queda nada más" % A.BASE)
        # RETIRADA y FUERA se fueron con N+1: pueden volver como estaban o como nuevas, igual que en un --volver normal.
        self.exigir_como(self.e0, self.e, (VANAHEIMD, ACCIONES, ENERGIA, GNA, A.PARADA, A.APAGADA, A.SUELTA), que)
        self.exigir_no_arrancada(self.e0, self.e, (A.PARADA, A.APAGADA), que)
        self.exigir_definicion(self.e, (A.RETIRADA, A.FUERA), "n", que)
        self.exigir_quitada(self.e, self.ficheros, (URD,), que)
        self.assertEqual(self.vor, self.vor0, que + ": el drop-in de %s también vuelve" % A.SLICE)
        self.exigir_igual(self.datos0, self.datos1, que + ": datos y configuración")


class K3_VolverSinAnterior(_Corte):
    """La primera instalación cortada y --volver: no hay versión anterior."""

    DURA, PUNTO = 35, "enlaces"

    @classmethod
    def escenario(cls, c):
        cls.cortar(c, "completa")
        cls.rv = c.volver()
        cls.r = c.instalar("completa")
        cls.e, cls.enl = c.estado(), c.enlaces()

    def test_k31_codigo_7_y_despues_se_completa(self):
        self.exigir_rc(self.rv, A.RC_SIN_ANTERIOR, "contrato T-007: --volver tras cortar la primera instalación")
        que = "contrato T-007: la primera instalación, tras un corte y un --volver"
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_enlaces(self.enl, N, None, que)
        self.exigir_en_marcha(self.e, A.REALES, N, que)
        self.exigir_habilitada(self.e, A.REALES, "enabled", que)


# --------------------------------------------------------------------------------------------- vuelta atrás tras un corte


class _Fallida(_Corte):
    """N+1 trae una unidad nueva (urd) que muere al segundo. Se corta en cada uno de PUNTOS, repitiendo la orden, y la
    última repetición llega al final: código 6 y vuelta atrás al último estado completo, N."""

    DURA, PUNTOS = 60, ()

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.vor0, cls.datos0, cls.fich0 = c.slice_vor(), c.datos(), c.ficheros_de_unidades()
        for punto in cls.PUNTOS:
            cls.cortar(c, "n1-nueva", punto)
        cls.r = c.instalar("n1-nueva")
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.vor, cls.datos1, cls.fich = c.slice_vor(), c.datos(), c.ficheros_de_unidades()
        cls.i0 = c.instantanea()
        cls.r2 = c.instalar("n")
        cls.i1 = c.instantanea()

    def comprobar_vuelta(self):
        que = "contrato T-007: N+1 cortada (%s) y, al repetirla, no queda sana" % ", ".join(self.PUNTOS)
        self.exigir_rc(self.r, A.RC_SALUD, que)
        self.exigir_palabra(self.r, "salud", que)
        self.exigir_enlaces(self.enl, N, None, que)
        self.assertEqual(self.entradas, sorted([N, "actual"]), que + ": en %s no queda nada más" % A.BASE)
        self.exigir_como(self.e0, self.e, A.OBSERVADAS, que)
        self.exigir_no_arrancada(self.e0, self.e, (A.PARADA, A.APAGADA, A.RETIRADA), que)
        self.assertEqual((self.fich, self.vor), (self.fich0, self.vor0), que + ": ficheros de unidades y %s" % A.SLICE)
        self.exigir_igual(self.datos0, self.datos1, que + ": datos y configuración")

    def comprobar_repetida(self):
        self.exigir_rc(self.r, A.RC_SALUD, "N+1 cortada y, al repetirla, no queda sana")
        self.exigir_rc(self.r2, A.RC_OK, "tras la vuelta atrás completa, N otra vez")
        self.exigir_igual(self.i0, self.i1, "tras la vuelta atrás completa, N otra vez")


class L1_CortadaSinArrancar(_Fallida):
    PUNTOS = ("arranque",)

    def test_l11_vuelve_a_n(self):
        self.comprobar_vuelta()

    def test_l12_despues_n_no_cambia_nada(self):
        self.comprobar_repetida()


class L2_CortadaDosVeces(_Fallida):
    PUNTOS = ("arranque", "arranque")

    def test_l21_vuelve_a_n(self):
        self.comprobar_vuelta()

    def test_l22_despues_n_no_cambia_nada(self):
        self.comprobar_repetida()


class L3_CortadaDuranteLaVuelta(_Fallida):
    """El corte llega cuando ya estaba volviendo sola a N."""

    PUNTOS = ("vuelta",)

    def test_l31_vuelve_a_n(self):
        self.comprobar_vuelta()

    def test_l32_despues_n_no_cambia_nada(self):
        self.comprobar_repetida()


class L4_PrimeraFallida(_Corte):
    """La primera instalación, cortada; al repetirla no queda sana."""

    DURA, PUNTO = 40, "arranque"

    @classmethod
    def escenario(cls, c):
        cls.datos0 = c.datos()
        cls.cortar(c, "completa-mala")
        cls.r = c.instalar("completa-mala")
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.ficheros, cls.datos1 = c.ficheros_de_unidades(), c.datos()

    def test_l41_no_queda_nada(self):
        que = "contrato T-007: la primera instalación, cortada, no queda sana al repetirla"
        self.exigir_rc(self.r, A.RC_SALUD, que)
        self.exigir_enlaces(self.enl, None, None, que)
        self.assertEqual((self.entradas, self.ficheros), ([], []), que + ": ni versión ni unidades")
        self.exigir_quitada(self.e, self.ficheros, A.REALES, que)
        self.exigir_igual(self.datos0, self.datos1, que + ": lo de Jeremi")


class L5_CortadaDuranteLaSalud(_Fallida):
    """Todo está arrancado, pero sin comprobar: repetir la orden no puede darla por buena."""

    PUNTOS = ("salud",)

    def test_l51_vuelve_a_n(self):
        self.comprobar_vuelta()

    def test_l52_despues_n_no_cambia_nada(self):
        self.comprobar_repetida()


class L6_CortadaAlRearrancar(_Fallida):
    """Volvía sola a N, con los enlaces ya cambiados, y no llegó a rearrancar las unidades."""

    PUNTOS = ("rearranque",)

    def test_l61_vuelve_a_n(self):
        self.comprobar_vuelta()

    def test_l62_despues_n_no_cambia_nada(self):
        self.comprobar_repetida()


# --------------------------------------------------------------------------------------------- después, N otra vez


class _OrdenarN(_Corte):
    """N -> N+1 cortada y se ordena N, que es la última versión completa."""

    DURA, PAQUETE = 55, "n1-nueva"

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.vor0, cls.datos0, cls.fich0 = c.slice_vor(), c.datos(), c.ficheros_de_unidades()
        cls.cortar(c, cls.PAQUETE)
        cls.cortada = c.estado()
        cls.r = c.instalar("n")
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.vor, cls.datos1, cls.fich = c.slice_vor(), c.datos(), c.ficheros_de_unidades()
        cls.i0 = c.instantanea()
        cls.r2 = c.instalar("n")
        cls.i1 = c.instantanea()

    def comprobar_n(self, unidades=A.OBSERVADAS, paradas=(A.PARADA, A.APAGADA, A.RETIRADA)):
        que = "contrato T-007: N -> N+1 cortada (%s) y se ordena N" % self.PUNTO
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_enlaces(self.enl, N, None, que)
        self.assertEqual(self.entradas, sorted([N, "actual"]), que + ": en %s no queda nada más" % A.BASE)
        self.exigir_como(self.e0, self.e, unidades, que)
        self.exigir_no_arrancada(self.e0, self.e, paradas, que)
        self.exigir_quitada(self.e, self.fich, (URD,), que)
        self.assertEqual(self.vor, self.vor0, que + ": el drop-in de %s también vuelve" % A.SLICE)
        self.exigir_igual(self.datos0, self.datos1, que + ": datos y configuración")

    def comprobar_repetida(self):
        self.exigir_rc(self.r, A.RC_OK, "N -> N+1 cortada y se ordena N")
        self.exigir_en_marcha(self.e, (VANAHEIMD, GNA), N, "N -> N+1 cortada y se ordena N")
        self.exigir_rc(self.r2, A.RC_OK, "ya completa, N otra vez")
        self.exigir_igual(self.i0, self.i1, "ya completa, N otra vez")


class R1_AlRearrancar(_OrdenarN):
    """Volvía sola a N: `actual` ya es N, pero los servicios siguen parados o corriendo N+1."""

    PUNTO = "rearranque"

    def test_r11_queda_como_n(self):
        self.comprobar_n()

    def test_r12_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class R2_TrasRearrancar(_OrdenarN):
    PUNTO = "rearrancado"

    def test_r21_queda_como_n(self):
        self.comprobar_n()

    def test_r22_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class R3_DuranteLaSalud(_OrdenarN):
    """N+1 estaba en marcha y sin comprobar; `actual` es N+1."""

    PUNTO, PAQUETE = "salud", "n1"

    def test_r31_queda_como_n(self):
        # RETIRADA y FUERA se fueron con N+1: pueden volver como estaban o como nuevas (como en k21).
        self.comprobar_n([u for u in A.OBSERVADAS if u not in (A.RETIRADA, A.FUERA)], (A.PARADA, A.APAGADA))

    def test_r32_completa_y_repetida_no_cambia_nada(self):
        self.comprobar_repetida()


class R4_NoQuedaSana(_Corte):
    """Lo mismo que R3, pero vanaheimd ya no queda sano tampoco con N: un drop-in de Jeremi lo hace morir al segundo."""

    DURA, PUNTO = 60, "salud"

    @classmethod
    def escenario(cls, c):
        cls.partir_de_n(c)
        cls.cortar(c, "n1")
        c.exigir_sh("printf '[Service]\\nEnvironment=PRUEBA_T007_MUERE=si\\n' > "
                    "/etc/systemd/system/vanaheimd.service.d/95-muere.conf && systemctl daemon-reload",
                    "no se pudo dejar el drop-in que hace morir a vanaheimd")
        cls.r = c.instalar("n")

    def test_r41_codigo_6(self):
        que = "contrato T-007: N -> N+1 cortada, se ordena N y N no queda sana"
        self.exigir_rc(self.r, A.RC_SALUD, que)
        self.exigir_palabra(self.r, "salud", que)


class R5_ConTemporales(_Corte):
    """El corte llega al extraer N+1: hay restos en /opt/vanaheim y ningún servicio ha cambiado."""

    DURA, PUNTO = 35, "temporal"

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.fich0, cls.datos0 = c.ficheros_de_unidades(), c.datos()
        cls.cortar(c, "n1")
        cls.r = c.instalar("n")
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.fich, cls.datos1 = c.ficheros_de_unidades(), c.datos()

    def test_r51_limpia_y_no_toca_los_servicios(self):
        que = "contrato T-007: N -> N+1 cortada al extraer y se ordena N"
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_enlaces(self.enl, N, None, que)
        self.assertEqual(self.entradas, sorted([N, "actual"]), que + ": en %s no quedan temporales" % A.BASE)
        self.exigir_intacta(self.e0, self.e, A.OBSERVADAS, que)
        self.exigir_como(self.e0, self.e, A.OBSERVADAS, que)
        self.assertEqual(self.fich, self.fich0, que + ": los ficheros de unidades")
        self.exigir_igual(self.datos0, self.datos1, que + ": datos y configuración")


# --------------------------------------------------------------------------------------------- corte durante --volver


class _Volver(_Corte):
    DURA = 55

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.vor0 = c.slice_vor()
        r = c.instalar("n1")
        if r.rc != A.RC_OK:
            raise A.NoCumple("N -> N+1, antes de --volver, tiene que terminar con 0: %r" % r)
        cls.datos0 = c.datos()
        c.cortar(["--volver"], cls.PUNTO, N, corriente=cls.CORRIENTE)
        cls.r = c.volver()
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.ficheros, cls.vor, cls.datos1 = c.ficheros_de_unidades(), c.slice_vor(), c.datos()
        cls.r2 = c.volver() if cls.r.rc == A.RC_OK else None
        cls.e2, cls.enl2 = c.estado(), c.enlaces()

    def comprobar_completa(self):
        que = "contrato T-007: --volver repetido tras un corte (%s%s)" % (
            self.PUNTO, ", con corte de corriente" if self.CORRIENTE else "")
        self.exigir_rc(self.r, A.RC_OK, que)
        self.exigir_enlaces(self.enl, N, N1, que + ": termina de volver a N, no salta otra vez a N+1")
        self.assertEqual(self.entradas, sorted([N, N1, "actual", "anterior"]), que + ": en %s no queda nada más" % A.BASE)
        iguales = (VANAHEIMD, ACCIONES, ENERGIA, GNA, A.APAGADA)
        self.exigir_como(self.e0, self.e, iguales if self.CORRIENTE else iguales + (A.PARADA, A.SUELTA), que)
        self.exigir_definicion(self.e, (A.PARADA, A.SUELTA, A.RETIRADA, A.FUERA), "n", que)
        self.exigir_quitada(self.e, self.ficheros, (URD,), que)
        self.assertEqual(self.vor, self.vor0, que + ": el drop-in de %s también vuelve" % A.SLICE)
        self.exigir_igual(self.datos0, self.datos1, que + ": datos y configuración")

    def comprobar_siguiente(self):
        que = "tras un --volver completo, el siguiente es otra orden y va a N+1"
        self.exigir_rc(self.r, A.RC_OK, "--volver repetido tras un corte")
        self.exigir_enlaces(self.enl, N, N1, "--volver repetido tras un corte")
        self.exigir_rc(self.r2, A.RC_OK, que)
        self.exigir_enlaces(self.enl2, N1, N, que)
        self.exigir_en_marcha(self.e2, (VANAHEIMD, URD), N1, que)


class V1_TrasLosEnlaces(_Volver):
    PUNTO = "enlaces"

    def test_v11_completa(self):
        self.comprobar_completa()

    def test_v12_el_siguiente_volver(self):
        self.comprobar_siguiente()


class V2_CorrienteSinArrancar(_Volver):
    PUNTO, CORRIENTE = "arranque", True

    def test_v21_completa(self):
        self.comprobar_completa()

    def test_v22_el_siguiente_volver(self):
        self.comprobar_siguiente()


if __name__ == "__main__":
    unittest.main()

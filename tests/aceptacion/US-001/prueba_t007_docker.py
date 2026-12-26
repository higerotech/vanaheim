"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-007 (HIG-321).

Compila `vanaheim-instalar` y lo ejecuta como root en contenedores con systemd como PID 1. Los paquetes llevan el
`deploy/` real del repositorio y binarios falsos, y se firman con una clave minisign efímera (apoyo_t003). Cada clase
es un escenario en su propio contenedor; corren en paralelo.

- A_Primera (AC-006): la primera instalación, la misma versión otra vez y un reinicio del Pi.
- B_Actualizar: N -> N+1 con todas las clases de cambio y con unidades que Jeremi paró o deshabilitó; la misma versión
  y una inferior; y --volver.
- C_SoloDefinicion: una versión con los mismos binarios que N y una sola definición distinta; y --volver.
- S1, S2, S3: N+1 no queda sano (un binario que cambia, una unidad nueva, una definición) y vuelve todo solo a N.
- P_PrimeraFallida: la primera instalación no queda sana; después, una sana.
- Z_SinUnidades: un paquete sin ninguna unidad instalable, como los de hoy; el primero que las trae; --volver.
- M_Enmascaradas: unidades que Jeremi enmascaró.
- G_Senales: SIGHUP, SIGTERM y SIGINT a mitad de la orden.
- F_SysusersTmpfiles: systemd-sysusers o systemd-tmpfiles fallan a mitad.
- E1 a E5 (código 8): sin `memory`, sin jalcala, vor con otro UID, el 470 de otra cuenta, y vor que no queda en 470.
"""

import unittest

import apoyo_t004 as T4
import apoyo_t007 as A

N, N1, VACIA = A.N, A.N1, A.VACIA
VANAHEIMD, ACCIONES, ENERGIA, GNA, URD = ("vanaheimd", "vanaheim-acciones", "vanaheim-energia", "vanaheim-gna", "urd")


def load_tests(_cargador, pruebas, _patron):
    A.registrar(pruebas)
    return pruebas


# --------------------------------------------------------------------------------------------- primera instalación


class A_Primera(A.CasoT007):
    DURA = 60

    @classmethod
    def escenario(cls, c):
        cls.datos0 = c.datos()
        cls.r = c.instalar("completa")
        cls.e = c.estado()
        cls.enl, cls.entradas = c.enlaces(), c.entradas_base()
        cls.ficheros = c.ficheros_de_unidades()
        cls.datos1 = c.datos()
        cls.cuentas, cls.vor = c.cuentas(), c.slice_vor()
        cls.gid_gpio = c.sh("getent group vanaheim-gpio | cut -d: -f3")[1].strip()
        cls.dirs = {}
        for d in ("/run/vanaheim", T4.DIR_LLAVES, T4.DIR_SSH, "/var/lib/vanaheim-energia", "/var/lib/urd",
                  "/var/lib/vanaheim-gna"):
            rc, out = c.sh("stat -c '%%U %%a' %s" % d)
            cls.dirs[d] = out.strip() if rc == 0 else None
        if cls.r.rc != A.RC_OK:
            raise A.NoCumple("la primera instalación tiene que terminar con 0: %r" % cls.r)
        c.sembrar_datos()
        cls.lee = {}
        for u in T4.USUARIOS + ["jalcala", "nobody"]:
            rc, _out = c.sh("g=$(id -g %s) && setpriv --reuid=%s --regid=$g --init-groups cat "
                            "%s/llave-de-prueba" % (u, u, T4.DIR_SSH))
            cls.lee[u] = rc == 0
        cls.i0 = c.instantanea()
        cls.r2 = c.instalar("completa")
        cls.i1 = c.instantanea()
        cls.datos2 = c.datos()
        c.reiniciar()
        fin = 0
        while True:
            cls.e3 = c.estado()
            fin += 1
            if fin >= 10 or all(A.en_marcha(cls.e3[u]) for u in A.REALES):
                break
            c.sh("sleep 2")
        cls.vor3, cls.datos3 = c.slice_vor(), c.datos()

    def test_a01_instala_habilita_y_arranca(self):
        self.exigir_rc(self.r, A.RC_OK, "primera instalación")
        self.exigir_enlaces(self.enl, N, None, "primera instalación")
        self.assertEqual(self.entradas, sorted([N, "actual"]), "en %s no queda nada más" % A.BASE)
        self.exigir_en_marcha(self.e, A.REALES, N, "X1 punto 3")
        self.exigir_habilitada(self.e, A.REALES, "enabled", "X1 punto 3")
        self.exigir_definicion(self.e, A.REALES, "completa", "X1 punto 2")

    def test_a02_solo_las_unidades_con_binario(self):
        self.exigir_quitada(self.e, self.ficheros, (A.SIN_BINARIO, A.DE_FUERA),
                            "X1 punto 2: su binario no viene en bin/ del paquete")

    def test_a03_ac006_cada_servicio_con_su_usuario(self):
        usuarios = self.cuentas[0]
        for u, d in A.SERVICIOS.items():
            with self.subTest(unidad=u):
                uid = usuarios.get(d["usuario"], (None,))[0]
                self.assertNotIn(uid, (None, "0"), "AC-006: falta el usuario %s" % d["usuario"])
                self.assertEqual(self.e[u].get("Uid", "").split(), [uid] * 4, "AC-006: %s corre con el usuario %s"
                                 % (u, d["usuario"]))
                for k in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"):
                    self.assertEqual(int(self.e[u].get(k, "f"), 16), 0, "AC-006: %s sin capacidades (%s)" % (u, k))
                self.assertEqual(self.e[u].get("NoNewPrivs"), "1", "ADR-0002: %s con NoNewPrivs" % u)

    def test_a04_ac006_solo_energia_en_el_grupo_de_los_pines(self):
        grupos = self.cuentas[1]
        self.assertEqual(grupos.get("vanaheim-gpio"), {ENERGIA}, "AC-006: miembros de vanaheim-gpio")
        self.exigir_en_marcha(self.e, A.REALES, N, "AC-006")
        con_gpio = [u for u in A.REALES
                    if self.gid_gpio in self.e[u].get("Groups", "").split() + self.e[u].get("Gid", "").split()]
        self.assertEqual(con_gpio, [ENERGIA], "AC-006: servicios en marcha con el grupo vanaheim-gpio")

    def test_a05_ac006_solo_acciones_lee_las_llaves(self):
        self.exigir_en_marcha(self.e, A.REALES, N, "AC-006")
        self.assertEqual({u: self.e[u].get("SSH") for u in A.REALES},
                         {u: "si" if u == ACCIONES else "no" for u in A.REALES},
                         "AC-006: qué servicio puede listar %s desde dentro de su unidad" % T4.DIR_SSH)
        self.assertEqual({u for u, si in self.lee.items() if si}, {ACCIONES},
                         "AC-006: qué cuentas pueden leer una llave de %s" % T4.DIR_SSH)

    def test_a06_cuentas_de_sysusers(self):
        usuarios, grupos = self.cuentas
        self.assertEqual(usuarios.get("vor"), (A.UID_VOR, T4.SHELL_VOR), "vor con UID 470 y la shell de Vör")
        for u in T4.USUARIOS:
            with self.subTest(usuario=u):
                self.assertIn(u, usuarios, "X1 punto 2: systemd-sysusers crea %s" % u)
        for g, miembros in T4.GRUPOS_MIEMBROS_EXACTOS.items():
            with self.subTest(grupo=g):
                self.assertEqual(grupos.get(g), miembros, "miembros de %s" % g)

    def test_a07_directorios_de_tmpfiles(self):
        dirs = dict(self.dirs)
        # Con la ACL del tmpfiles.d, stat enseña la máscara en los bits del grupo (1775): importan el dueño, el bit
        # sticky y que no lo escriba cualquiera.
        dueno, modo = (dirs.pop("/run/vanaheim") or "nadie 0").split()
        self.assertEqual((dueno, int(modo, 8) & 0o1002), ("root", 0o1000), "/run/vanaheim: %s %s" % (dueno, modo))
        self.assertEqual(dirs, {
            T4.DIR_LLAVES: "vanaheim-acciones 700", T4.DIR_SSH: "vanaheim-acciones 700",
            "/var/lib/vanaheim-energia": "vanaheim-energia 750", "/var/lib/urd": "urd 750",
            "/var/lib/vanaheim-gna": "vanaheim-gna 750"}, "X1 punto 2: directorios del tmpfiles.d del paquete")
        self.assertEqual({u: self.e[u].get("RUN") for u in A.REALES},
                         {u: "si" if A.SERVICIOS[u]["socket"] else "no" for u in A.REALES},
                         "ADR-0002 punto 2: solo los tres servidores crean ficheros en /run/vanaheim")

    def test_a08_limites_de_memoria(self):
        self.exigir_slice(self.vor, 35, "X1 punto 2")
        for u, d in A.SERVICIOS.items():
            with self.subTest(unidad=u):
                esperado = str(int(d["memoria"].rstrip("M")) * A.MIB)
                self.assertEqual((self.e[u].get("MemoryMax"), self.e[u].get("memory.max")), (esperado, esperado),
                                 "%s: MemoryMax de la unidad y límite que aplica el núcleo a su cgroup" % u)

    def test_a09_no_toca_lo_de_jeremi(self):
        self.exigir_igual(self.datos0, self.datos1, "X1 punto 6: /etc/vanaheim, los drop-ins locales y el cortafuegos")
        self.assertEqual(self.e[VANAHEIMD].get("LOCAL"), "si", "el drop-in local de vanaheimd está en vigor")
        self.assertEqual(self.e[A.CORTAFUEGOS].get("ActiveState"), "active", "el cortafuegos sigue en marcha")

    def test_a10_la_misma_version_no_cambia_nada(self):
        self.exigir_rc(self.r2, A.RC_OK, "la misma versión otra vez")
        self.exigir_igual(self.i0, self.i1, "la misma versión otra vez")

    def test_a11_tras_reiniciar_el_pi(self):
        que = "tras un reinicio del Pi, con /run vacío"
        self.exigir_en_marcha(self.e3, A.REALES, N, que)
        self.assertEqual({u: self.e3[u].get("RUN") for u in A.REALES},
                         {u: "si" if A.SERVICIOS[u]["socket"] else "no" for u in A.REALES},
                         que + ": /run/vanaheim se vuelve a crear con sus permisos (su tmpfiles.d queda instalado)")
        self.exigir_slice(self.vor3, 35, que)
        self.exigir_igual(self.datos2, self.datos3, que)


# --------------------------------------------------------------------------------------------- actualizar y volver


class B_Actualizar(A.CasoT007):
    DURA = 60

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.datos0, cls.vor0 = c.datos(), c.slice_vor()
        cls.r1 = c.instalar("n1")
        cls.e1, cls.enl1, cls.entradas1 = c.estado(), c.enlaces(), c.entradas_base()
        cls.fich1, cls.datos1, cls.vor1 = c.ficheros_de_unidades(), c.datos(), c.slice_vor()
        cls.cuentas1 = c.cuentas()
        cls.dir_nuevo = c.sh("stat -c '%%U %%a' %s" % A.DIR_NUEVO)[1].strip()
        cls.i1 = c.instantanea()
        cls.r_misma = c.instalar("n1")
        cls.i2 = c.instantanea()
        cls.r_inferior = c.instalar("n")
        cls.i3 = c.instantanea()
        if cls.r1.rc != A.RC_OK:
            return
        cls.rv = c.volver()
        cls.e2, cls.enl2, cls.fich2 = c.estado(), c.enlaces(), c.ficheros_de_unidades()
        cls.datos2, cls.vor2, cls.cuentas2 = c.datos(), c.slice_vor(), c.cuentas()

    def test_b01_termina_bien(self):
        self.exigir_rc(self.r1, A.RC_OK, "N -> N+1")
        self.exigir_enlaces(self.enl1, N1, N, "N -> N+1")
        self.assertEqual(self.entradas1, sorted([N, N1, "actual", "anterior"]), "en %s no queda nada más" % A.BASE)

    def test_b02_reinicia_la_que_cambia_de_binario(self):
        self.exigir_en_marcha(self.e1, (VANAHEIMD, A.SUELTA), N1, "X1 punto 4")
        self.assertEqual(self.e1[VANAHEIMD].get("LOCAL"), "si", "el drop-in local de vanaheimd sigue en vigor")

    def test_b03_reinicia_la_que_solo_cambia_de_definicion(self):
        self.exigir_en_marcha(self.e1, (ENERGIA,), "estable", "X1 punto 4")
        self.exigir_definicion(self.e1, (ENERGIA,), "n1", "X1 punto 4")
        self.assertEqual(self.e1[ENERGIA].get("DEF"), N1, "X1 punto 4: energía tiene el mismo binario y otra definición; "
                                                          "se reinicia para que esté en vigor")

    def test_b04_no_toca_la_que_no_cambia(self):
        self.exigir_rc(self.r1, A.RC_OK, "N -> N+1")
        self.exigir_intacta(self.e0, self.e1, (ACCIONES, A.CORTAFUEGOS), "X1 punto 4")

    def test_b05_habilita_y_arranca_la_nueva(self):
        self.exigir_en_marcha(self.e1, (URD,), N1, "X1 punto 3")
        self.exigir_habilitada(self.e1, (URD,), "enabled", "X1 punto 3")
        self.exigir_definicion(self.e1, (URD,), "n1", "X1 punto 2")

    def test_b06_no_arranca_la_que_jeremi_paro(self):
        self.exigir_rc(self.r1, A.RC_OK, "N -> N+1")
        self.exigir_no_arrancada(self.e0, self.e1, (A.PARADA, A.APAGADA), "X1 punto 3")
        self.exigir_habilitada(self.e1, (A.PARADA,), "enabled", "X1 punto 3: habilitada como estaba")
        self.exigir_habilitada(self.e1, (A.APAGADA, A.SUELTA), "disabled", "X1 punto 3: Jeremi la deshabilitó")
        self.exigir_definicion(self.e1, (A.PARADA, A.APAGADA), "n1", "contrato T-007: parada, pero con la definición "
                                                                     "nueva para cuando Jeremi la arranque")

    def test_b07_quita_la_que_ya_no_viene(self):
        self.exigir_rc(self.r1, A.RC_OK, "N -> N+1")
        self.exigir_quitada(self.e1, self.fich1, (GNA, A.RETIRADA), "X1 punto 4: no viene en N+1")
        self.exigir_quitada(self.e1, self.fich1, (A.FUERA,), "X1 puntos 2 y 4: N+1 trae la unidad sin su binario")

    def test_b08_slice_de_vor(self):
        self.exigir_slice(self.vor0, 35, "N")
        self.exigir_slice(self.vor1, 40, "N+1 cambia el drop-in de %s" % A.SLICE)

    def test_b09_usuario_y_directorio_nuevos(self):
        self.assertIn(A.USUARIO_NUEVO, self.cuentas1[0], "X1 punto 2: usuario que añade el sysusers.d de N+1")
        self.assertEqual(self.dir_nuevo, A.USUARIO_NUEVO + " 750", "X1 punto 2: directorio del tmpfiles.d de N+1")

    def test_b10_no_toca_datos_ni_configuracion(self):
        self.exigir_rc(self.r1, A.RC_OK, "N -> N+1")
        self.exigir_igual(self.datos0, self.datos1, "X1 punto 6: datos, /etc/vanaheim y drop-ins locales, también los "
                                                    "de la unidad que se quita")

    def test_b11_la_misma_version_no_cambia_nada(self):
        self.exigir_rc(self.r1, A.RC_OK, "N -> N+1")
        self.exigir_rc(self.r_misma, A.RC_OK, "N+1 otra vez, con unidades paradas y deshabilitadas por Jeremi")
        self.exigir_igual(self.i1, self.i2, "N+1 otra vez")

    def test_b12_la_inferior_no_toca_nada(self):
        self.exigir_rc(self.r1, A.RC_OK, "N -> N+1")
        self.exigir_rc(self.r_inferior, A.RC_VERSION, "N sobre N+1")
        self.exigir_igual(self.i2, self.i3, "N sobre N+1 (código 5)")

    # --- --volver

    def volvio(self):
        self.exigir_rc(self.r1, A.RC_OK, "N -> N+1, antes de --volver")
        self.exigir_rc(self.rv, A.RC_OK, "--volver")

    def test_b13_volver_en_60_s(self):
        self.volvio()
        self.assertLessEqual(self.rv.segundos, A.PLAZO_VOLVER, "AC-003: --volver tardó %.1f s" % self.rv.segundos)
        self.exigir_enlaces(self.enl2, N, N1, "--volver")
        self.exigir_en_marcha(self.e2, (VANAHEIMD, A.SUELTA), N, "--volver")

    def test_b14_volver_repone_las_definiciones(self):
        self.volvio()
        que = "X1 punto 5, --volver"
        self.exigir_en_marcha(self.e2, (ENERGIA,), "estable", que)
        self.assertIsNone(self.e2[ENERGIA].get("DEF"), que + ": energía corre con la definición de N")
        self.exigir_definicion(self.e2, (VANAHEIMD, ACCIONES, ENERGIA, GNA, A.PARADA, A.APAGADA, A.SUELTA), "n", que)
        self.exigir_slice(self.vor2, 35, que)

    def test_b15_volver_quita_y_repone_unidades(self):
        self.volvio()
        self.exigir_quitada(self.e2, self.fich2, (URD,), "--volver: N no trae urd")
        self.exigir_en_marcha(self.e2, (GNA,), N, "--volver: gná vuelve con N")
        self.exigir_habilitada(self.e2, (GNA,), "enabled", "--volver: gná vuelve con N")

    def test_b16_volver_respeta_lo_que_paro_jeremi(self):
        self.volvio()
        self.exigir_no_arrancada(self.e0, self.e2, (A.PARADA, A.APAGADA), "--volver")
        self.exigir_habilitada(self.e2, (A.PARADA,), "enabled", "--volver")
        self.exigir_habilitada(self.e2, (A.APAGADA, A.SUELTA), "disabled", "--volver")
        self.exigir_intacta(self.e0, self.e2, (ACCIONES, A.CORTAFUEGOS), "--volver")

    def test_b17_volver_no_borra_usuarios_ni_datos(self):
        self.volvio()
        self.assertEqual(self.cuentas2, self.cuentas1, "X1 punto 6: --volver no borra ni cambia cuentas")
        self.exigir_igual(self.datos0, self.datos2, "X1 punto 6: --volver")


class C_SoloDefinicion(A.CasoT007):
    """Lo único que cambia es la definición de energía: ninguna unidad nueva, ninguna que se quite."""

    DURA = 35

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.r = c.instalar("solo-definicion")
        cls.e1 = c.estado()
        cls.rv = c.volver() if cls.r.rc == A.RC_OK else None
        cls.e2 = c.estado()

    #: En marcha en N, menos energía.
    DEMAS = (VANAHEIMD, ACCIONES, GNA, A.SUELTA, A.FUERA, A.TAPADA, A.CORTAFUEGOS)

    def test_c01_reinicia_solo_esa(self):
        self.exigir_rc(self.r, A.RC_OK, "mismos binarios, una definición distinta")
        self.exigir_definicion(self.e1, (ENERGIA,), "solo-definicion", "X1 punto 4")
        self.assertEqual(self.e1[ENERGIA].get("DEF"), N1, "X1 punto 4: energía corre con la definición nueva")
        self.exigir_intacta(self.e0, self.e1, self.DEMAS, "X1 punto 4: nada más cambia")
        self.exigir_no_arrancada(self.e0, self.e1, (A.PARADA, A.APAGADA, A.RETIRADA), "X1 punto 3")

    def test_c02_volver_la_repone(self):
        self.exigir_rc(self.r, A.RC_OK, "mismos binarios, una definición distinta")
        self.exigir_rc(self.rv, A.RC_OK, "--volver")
        self.exigir_definicion(self.e2, (ENERGIA,), "n", "X1 punto 5, --volver")
        self.exigir_en_marcha(self.e2, (ENERGIA,), "estable", "X1 punto 5, --volver")
        self.assertIsNone(self.e2[ENERGIA].get("DEF"), "X1 punto 5: energía corre con la definición de N")
        self.exigir_intacta(self.e0, self.e2, self.DEMAS, "--volver: nada más cambia")


# --------------------------------------------------------------------------------------------- vuelta atrás sola


class _VueltaSola(A.CasoT007):
    """N+1 no queda sano: vuelve todo a N, también las definiciones y qué estaba habilitado o en marcha."""

    DURA = 50
    PAQUETE = None

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.datos0, cls.vor0 = c.datos(), c.slice_vor()
        cls.enl0, cls.entradas0, cls.fich0 = c.enlaces(), c.entradas_base(), c.ficheros_de_unidades()
        cls.r = c.instalar(cls.PAQUETE)
        cls.e1, cls.vor1, cls.datos1 = c.estado(), c.slice_vor(), c.datos()
        cls.enl1, cls.entradas1, cls.fich1 = c.enlaces(), c.entradas_base(), c.ficheros_de_unidades()
        cls.cuentas1 = c.cuentas()

    def comprobar_codigo(self):
        self.exigir_rc(self.r, A.RC_SALUD, "X1 punto 5: N+1 no queda sano")
        self.exigir_palabra(self.r, "salud", "X1 punto 5: N+1 no queda sano")
        self.assertLessEqual(self.r.segundos, A.PLAZO_VUELTA_SOLA, "la vuelta atrás tardó %.1f s" % self.r.segundos)

    def comprobar_version(self):
        self.comprobar_codigo()
        self.assertEqual((self.enl1, self.entradas1), (self.enl0, self.entradas0), "enlaces y versiones, como antes")

    def comprobar_unidades(self):
        self.comprobar_codigo()
        campos = ("LoadState", "ActiveState", "SubState", "UnitFileState", "Definicion", "NeedDaemonReload", "CORRE",
                  "DEF", "LOCAL")
        for u in A.OBSERVADAS:
            with self.subTest(unidad=u):
                self.assertEqual({k: self.e1[u].get(k) for k in campos}, {k: self.e0[u].get(k) for k in campos},
                                 "X1 punto 5: %s vuelve a su definición de N, habilitada y en marcha como estaba" % u)
        self.assertEqual(self.fich1, self.fich0, "X1 punto 5: los ficheros de unidades y sus enlaces, los de antes")
        self.assertEqual(self.vor1, self.vor0, "X1 punto 5: el drop-in de %s también vuelve" % A.SLICE)

    def comprobar_paradas(self):
        self.comprobar_codigo()
        self.exigir_intacta(self.e0, self.e1, (ACCIONES, A.CORTAFUEGOS), "vuelta atrás sola")
        # RETIRADA se quita y se repone: también tiene que volver parada.
        self.exigir_no_arrancada(self.e0, self.e1, (A.PARADA, A.APAGADA, A.RETIRADA), "vuelta atrás sola")

    def comprobar_datos(self):
        self.comprobar_codigo()
        self.exigir_igual(self.datos0, self.datos1, "X1 punto 6: la vuelta atrás no toca datos ni configuración")
        self.assertIn(A.USUARIO_NUEVO, self.cuentas1[0], "X1 punto 6: la vuelta atrás no borra usuarios")


class S1_BinarioMalo(_VueltaSola):
    """El binario nuevo de vanaheimd muere al segundo."""

    PAQUETE = "n1-binario"

    def test_s11_codigo_6(self):
        self.comprobar_codigo()

    def test_s12_version_anterior(self):
        self.comprobar_version()

    def test_s13_unidades_como_estaban(self):
        self.comprobar_unidades()

    def test_s14_no_arranca_ni_reinicia_de_mas(self):
        self.comprobar_paradas()

    def test_s15_ni_usuarios_ni_datos(self):
        self.comprobar_datos()


class S2_NuevaMala(_VueltaSola):
    """La unidad que llega con N+1 (urd) muere al segundo."""

    PAQUETE = "n1-nueva"

    def test_s21_codigo_6(self):
        self.comprobar_codigo()

    def test_s22_version_anterior(self):
        self.comprobar_version()

    def test_s23_unidades_como_estaban(self):
        self.comprobar_unidades()

    def test_s24_no_arranca_ni_reinicia_de_mas(self):
        self.comprobar_paradas()


class S3_DefinicionMala(_VueltaSola):
    """Energía tiene el mismo binario; con su definición nueva muere al segundo."""

    PAQUETE = "n1-definicion"

    def test_s31_codigo_6(self):
        self.comprobar_codigo()

    def test_s32_version_anterior(self):
        self.comprobar_version()

    def test_s33_unidades_como_estaban(self):
        self.comprobar_unidades()

    def test_s34_no_arranca_ni_reinicia_de_mas(self):
        self.comprobar_paradas()


class P_PrimeraFallida(A.CasoT007):
    DURA = 45

    @classmethod
    def escenario(cls, c):
        cls.datos0 = c.datos()
        cls.r = c.instalar("completa-mala")
        cls.e, cls.enl, cls.entradas = c.estado(), c.enlaces(), c.entradas_base()
        cls.ficheros, cls.datos1, cls.cuentas = c.ficheros_de_unidades(), c.datos(), c.cuentas()
        cls.vor = c.slice_vor()
        cls.dirs = c.sh("ls -d /var/lib/vanaheim-acciones/.ssh /var/lib/urd 2>/dev/null")[1].split()
        cls.r2 = c.instalar("completa")
        cls.e2 = c.estado()

    def comprobar_codigo(self):
        self.exigir_rc(self.r, A.RC_SALUD, "X1 punto 5: la primera instalación no queda sana (urd muere al segundo)")
        self.exigir_palabra(self.r, "salud", "X1 punto 5")

    def test_p01_codigo_6(self):
        self.comprobar_codigo()
        self.exigir_enlaces(self.enl, None, None, "primera instalación fallida")
        self.assertEqual(self.entradas, [], "la versión fallida se borra")

    def test_p02_no_queda_ninguna_unidad(self):
        self.comprobar_codigo()
        self.exigir_quitada(self.e, self.ficheros, A.REALES, "X1 punto 5: primera instalación fallida")
        self.assertEqual(self.ficheros, [], "X1 punto 5: no queda ningún fichero de unidad, enlace ni drop-in")
        self.assertEqual((self.vor.get("MemoryMax"), self.vor.get("TasksMax")), ("infinity", "123"),
                         "tampoco el drop-in de %s; el de Jeremi sí" % A.SLICE)

    def test_p03_no_borra_usuarios_ni_datos(self):
        self.comprobar_codigo()
        self.assertEqual([u for u in T4.USUARIOS if u not in self.cuentas[0]], [], "X1 punto 6: no borra usuarios")
        self.assertEqual(len(self.dirs), 2, "X1 punto 6: no borra directorios de /var/lib: %r" % self.dirs)
        self.exigir_igual(self.datos0, self.datos1, "X1 punto 6: primera instalación fallida")
        self.assertEqual(self.e[A.CORTAFUEGOS].get("ActiveState"), "active", "el cortafuegos sigue")

    def test_p04_despues_se_puede_instalar(self):
        self.comprobar_codigo()
        self.exigir_rc(self.r2, A.RC_OK, "instalar sana la misma versión que falló")
        self.exigir_en_marcha(self.e2, A.REALES, N, "tras una primera instalación fallida")
        self.exigir_habilitada(self.e2, A.REALES, "enabled", "tras una primera instalación fallida")


class Z_SinUnidades(A.CasoT007):
    DURA = 45
    JALCALA = False

    @classmethod
    def escenario(cls, c):
        cls.cuentas0 = c.cuentas()
        c.quitar_memoria()
        cls.r0 = c.instalar("vacia")
        cls.e0, cls.fich0, cls.cuentas0b = c.estado(), c.ficheros_de_unidades(), c.cuentas()
        c.devolver_memoria()
        c.exigir_sh("id jalcala >/dev/null 2>&1 || useradd -m -u 1000 -s /bin/bash jalcala", "no se pudo crear jalcala")
        cls.r1 = c.instalar("completa")
        cls.e1 = c.estado()
        c.sembrar_datos()
        cls.datos1, cls.cuentas1 = c.datos(), c.cuentas()
        if cls.r1.rc != A.RC_OK:
            return
        cls.rv = c.volver()
        cls.ev, cls.fichv, cls.enlv = c.estado(), c.ficheros_de_unidades(), c.enlaces()
        cls.datosv, cls.cuentasv = c.datos(), c.cuentas()
        cls.rv2 = c.volver()
        cls.ev2 = c.estado()

    def test_z01_sin_unidades_ni_comprobaciones_ni_cuentas(self):
        self.exigir_rc(self.r0, A.RC_OK, "contrato T-007: ninguna unidad del paquete tiene su binario; se instala como en "
                                         "T-003, aunque falten memory y jalcala")
        self.assertEqual(self.cuentas0b, self.cuentas0, "contrato T-007: sin unidades que instalar no se crean cuentas; "
                                                        "sin jalcala, systemd-sysusers la crearía como cuenta de sistema")
        self.exigir_quitada(self.e0, self.fich0, A.REALES, "X1 punto 2: sin su binario no se instala")

    def test_z02_el_primero_que_las_trae(self):
        self.exigir_rc(self.r1, A.RC_OK, "la primera versión con unidades, sobre una sin ellas")
        self.exigir_en_marcha(self.e1, A.REALES, N, "X1 punto 3: son nuevas")
        self.exigir_habilitada(self.e1, A.REALES, "enabled", "X1 punto 3: son nuevas")

    def volvio(self):
        self.exigir_rc(self.r1, A.RC_OK, "la primera versión con unidades")
        self.exigir_en_marcha(self.e1, A.REALES, N, "antes de --volver")
        self.exigir_rc(self.rv, A.RC_OK, "--volver a una versión sin unidades")

    def test_z03_volver_a_la_que_no_las_trae(self):
        self.volvio()
        self.exigir_enlaces(self.enlv, VACIA, N, "--volver")
        self.exigir_quitada(self.ev, self.fichv, A.REALES, "--volver a una versión sin unidades")
        self.assertEqual(self.fichv, [], "--volver a una versión sin unidades no deja ficheros ni drop-ins")
        self.exigir_igual(self.datos1, self.datosv, "X1 punto 6: --volver")
        self.assertEqual(self.cuentasv, self.cuentas1, "X1 punto 6: --volver no borra cuentas")

    def test_z04_volver_otra_vez_las_repone(self):
        self.volvio()
        self.exigir_rc(self.rv2, A.RC_OK, "segundo --volver")
        self.exigir_en_marcha(self.ev2, A.REALES, N, "X1 punto 5: segundo --volver")
        self.exigir_habilitada(self.ev2, A.REALES, "enabled", "X1 punto 5: segundo --volver")


class M_Enmascaradas(A.CasoT007):
    DURA = 35

    @classmethod
    def escenario(cls, c):
        # Enmascarada a mano: `systemctl mask` si puede; si la unidad está en /etc/systemd/system, el enlace a
        # /dev/null en su sitio.
        tapar = ("f=/etc/systemd/system/%(u)s.service; systemctl stop %(u)s 2>/dev/null; "
                 "systemctl mask %(u)s >/dev/null 2>&1 || { rm -f $f; ln -s /dev/null $f; }; systemctl daemon-reload; "
                 "[ \"$(systemctl show -p LoadState --value %(u)s)\" = masked ]")
        cls.partir_de(c, "n", (VANAHEIMD, A.TAPADA))
        c.exigir_sh(tapar % {"u": A.TAPADA}, "no se pudo enmascarar " + A.TAPADA)
        c.exigir_sh(tapar % {"u": URD}, "no se pudo enmascarar " + URD)
        cls.e0 = c.estado()
        cls.r = c.instalar("n1")
        cls.e1 = c.estado()
        cls.rv = c.volver() if cls.r.rc == A.RC_OK else None
        cls.e2 = c.estado()

    def test_m01_actualizar_respeta_la_mascara(self):
        self.exigir_rc(self.r, A.RC_OK, "contrato T-007: una unidad enmascarada no hace fallar la orden")
        self.assertEqual(self.e1[A.TAPADA].get("LoadState"), "masked", "la que ya estaba instalada sigue enmascarada")
        self.assertEqual(self.e1[URD].get("LoadState"), "masked", "la nueva que Jeremi enmascaró antes, también")
        self.exigir_no_arrancada(self.e0, self.e1, (A.TAPADA, URD), "contrato T-007: enmascarada")
        self.exigir_en_marcha(self.e1, (VANAHEIMD,), N1, "las demás se actualizan")

    def test_m02_volver_respeta_la_mascara(self):
        self.exigir_rc(self.r, A.RC_OK, "N -> N+1 con unidades enmascaradas")
        self.exigir_rc(self.rv, A.RC_OK, "--volver con unidades enmascaradas")
        self.assertEqual(self.e2[A.TAPADA].get("LoadState"), "masked", "--volver no la desenmascara")
        self.exigir_no_arrancada(self.e0, self.e2, (A.TAPADA, URD), "--volver: enmascarada")
        self.exigir_en_marcha(self.e2, (VANAHEIMD,), N, "--volver: las demás")


class G_Senales(A.CasoT007):
    DURA = 35

    @classmethod
    def escenario(cls, c):
        cls.e0 = cls.partir_de_n(c)
        cls.r, cls.senales = c.instalar_con_senales("n1")
        cls.e1, cls.enl, cls.ficheros = c.estado(), c.enlaces(), c.ficheros_de_unidades()

    def test_g01_termina_el_trabajo(self):
        self.assertGreater(self.senales, 3, "entorno: las señales no llegaron a mitad de la orden: %r" % self.r)
        self.exigir_rc(self.r, A.RC_OK, "contrato T-007: con SIGHUP, SIGTERM y SIGINT a mitad, la orden sigue")
        self.exigir_enlaces(self.enl, N1, N, "con señales a mitad")
        self.exigir_en_marcha(self.e1, (VANAHEIMD, URD, A.SUELTA), N1, "con señales a mitad")
        self.exigir_habilitada(self.e1, (URD,), "enabled", "con señales a mitad")
        self.exigir_definicion(self.e1, (ENERGIA, URD, A.PARADA), "n1", "con señales a mitad")
        self.exigir_quitada(self.e1, self.ficheros, (GNA, A.FUERA), "con señales a mitad")
        self.exigir_no_arrancada(self.e0, self.e1, (A.PARADA, A.APAGADA), "con señales a mitad")


class F_SysusersTmpfiles(A.CasoT007):
    DURA = 40

    @classmethod
    def escenario(cls, c):
        cls.partir_de_n(c)
        cls.casos = {}
        for clave in ("n1-sysusers", "n1-tmpfiles"):
            antes = cls.foto(c)
            r = c.instalar(clave)
            restos = c.sh("grep -rls linea-mala-t007 %s /etc/systemd 2>/dev/null" % " ".join(A.DIRS_CONF))[1].split()
            cls.casos[clave] = (antes, r, cls.foto(c), restos)
        cls.r = c.instalar("n1")
        cls.e = c.estado()

    @staticmethod
    def foto(c):
        e = c.estado()
        return {"unidades": e, "enlaces": c.enlaces(), "versiones": c.entradas_base(),
                "ficheros": c.ficheros_de_unidades(), "datos": c.datos(), "vor": c.slice_vor()}

    def comprobar(self, clave, programa):
        antes, r, despues, restos = self.casos[clave]
        que = "contrato T-007: %s falla" % programa
        self.exigir_rc(r, A.RC_ERROR, que)
        self.exigir_palabra(r, programa, que)
        for k in antes:
            with self.subTest(que=k):
                self.assertEqual(despues[k], antes[k], "%s: nada de N cambia (%s), ni se reinicia ningún servicio"
                                 % (que, k))
        self.assertEqual(restos, [], que + ": su fichero no queda instalado; haría fallar cada arranque")

    def test_f01_sysusers_falla(self):
        self.comprobar("n1-sysusers", "sysusers")

    def test_f02_tmpfiles_falla(self):
        self.comprobar("n1-tmpfiles", "tmpfiles")

    def test_f03_despues_se_puede_instalar(self):
        self.exigir_rc(self.r, A.RC_OK, "N+1 bueno, después de los dos fallos")
        self.exigir_en_marcha(self.e, (VANAHEIMD, URD), N1, "después de los dos fallos")


# --------------------------------------------------------------------------------------------- código 8


class _Precondicion(A.CasoT007):
    DURA = 12

    @staticmethod
    def intento(c, clave):
        antes = c.instantanea()
        r = c.instalar(clave)
        return antes, r, c.instantanea()

    def comprobar(self, intento, palabra, que):
        antes, r, despues = intento
        self.exigir_rc(r, A.RC_PRECONDICION, "X1 punto 1: " + que)
        self.exigir_palabra(r, palabra, "X1 punto 1: " + que)
        self.exigir_igual(antes, despues, "X1 punto 1: " + que)


class E1_SinMemory(_Precondicion):
    DURA = 30

    @classmethod
    def escenario(cls, c):
        c.quitar_memoria()
        cls.primera = cls.intento(c, "completa")
        c.devolver_memoria()
        r = c.instalar("n")
        e = c.estado()
        cls.con_n = r.rc == A.RC_OK and A.en_marcha(e[VANAHEIMD])
        c.quitar_memoria()
        cls.segunda = cls.intento(c, "n1")

    def test_e01_primera_instalacion(self):
        self.comprobar(self.primera, A.PALABRA_MEMORIA, "sin `memory` en cgroup.controllers")

    def test_e02_actualizacion(self):
        self.assertTrue(self.con_n, "no cumple: N no quedó instalada con vanaheimd en marcha")
        self.comprobar(self.segunda, A.PALABRA_MEMORIA, "sin `memory` y con N en marcha")


class E2_SinJalcala(_Precondicion):
    JALCALA = False

    @classmethod
    def escenario(cls, c):
        cls.firma = cls.intento(c, "otra-clave")
        cls.i = cls.intento(c, "completa")

    def test_e03_sin_jalcala(self):
        self.comprobar(self.i, A.PALABRA_JALCALA, "no existe jalcala")

    def test_e04_primero_la_firma(self):
        antes, r, despues = self.firma
        self.exigir_rc(r, A.RC_VERIFICACION, "contrato T-007: con la firma mal y sin jalcala, primero la firma")
        self.exigir_igual(antes, despues, "firma de otra clave")


class E3_VorConOtroUid(_Precondicion):

    @classmethod
    def escenario(cls, c):
        c.exigir_sh("useradd -r -u 471 -s /usr/sbin/nologin vor", "no se pudo crear vor con otro UID")
        cls.i = cls.intento(c, "completa")

    def test_e05_vor_con_otro_uid(self):
        self.comprobar(self.i, A.PALABRA_UID, "vor existe con el UID 471")


class E4_UidDeOtra(_Precondicion):

    @classmethod
    def escenario(cls, c):
        c.exigir_sh("useradd -r -u 470 -s /usr/sbin/nologin ajena-t007", "no se pudo crear la cuenta del 470")
        cls.i = cls.intento(c, "completa")

    def test_e06_el_470_es_de_otra_cuenta(self):
        self.comprobar(self.i, A.PALABRA_UID, "el UID 470 es de otra cuenta")


class E5_VorNoQuedaEn470(_Precondicion):
    """El GID 470 está ocupado por un grupo ajeno: systemd-sysusers termina con 0, pero le da a vor otro UID."""

    @classmethod
    def escenario(cls, c):
        c.exigir_sh("groupadd -g 470 ajeno-t007", "no se pudo crear el grupo 470")
        cls.r = c.instalar("completa")
        cls.e, cls.ficheros = c.estado(), c.ficheros_de_unidades()
        cls.enl, cls.entradas = c.enlaces(), c.entradas_base()

    def test_e07_comprueba_vor_despues_de_sysusers(self):
        que = "X1 punto 1: systemd-sysusers no deja a vor en el 470"
        self.exigir_rc(self.r, A.RC_PRECONDICION, que)
        self.exigir_palabra(self.r, A.PALABRA_UID, que)
        self.exigir_quitada(self.e, self.ficheros, A.REALES, que)
        self.assertEqual(self.ficheros, [], que + ": no se instala nada")
        self.assertEqual((self.enl, self.entradas), ((None, None), []), que + ": no queda ninguna versión")


if __name__ == "__main__":
    unittest.main()

"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-003 (HIG-275).

Compila `vanaheim-instalar` en la imagen de Rust de T-001 y lo ejecuta de verdad, como root, en un contenedor con
systemd como PID 1. La prueba instala unidades y binarios falsos (scripts que dejan un sello con su versión y su PID)
y genera los paquetes N-1, N, N+1, uno que no arranca, manipulados e inseguros. Los firma con una clave minisign
EFÍMERA que nace dentro del contenedor y muere con él; su clave pública va a /etc/vanaheim/minisign.pub. Nunca se usa
la clave real ni se escribe ninguna clave en el host.

Unidades falsas (apoyo_t003.UNIDADES): `uno` y `unob` (la misma bin/uno, la segunda con argumentos), `dos` (su
binario no cambia entre versiones), `tres` (inactiva) y `ajena` (fuera de /opt/vanaheim).

Cada clase es un escenario que se ejecuta una vez; sus pruebas miran aspectos distintos del resultado:

- I_Actualizar (AC-002, X1 puntos 4 y 5): N -> N+1, con strace y un lector concurrente de `actual`.
- J_Idempotencia (AC-005): N+1 dos veces; la segunda no cambia nada ni reinicia nada. Con la misma versión, una
  firma mala sigue fallando.
- V_Volver (AC-003, X1 punto 7): --volver sin anterior; --volver tras N -> N+1, midiendo los 60 s; dos --volver
  alternan.
- S_Salud (X1 punto 6): N+1 con un binario que muere al segundo: vuelta atrás sola, código 6.
- W_ReinstalarAnterior (CP-2.1): tras --volver, N+1 otra vez sobre el directorio de `anterior`: si no queda
  sano, ese directorio no se borra; si queda sano, actual = N+1 y anterior = N.
- D_Versiones (THR-023, X1 punto 8): rechazo de N-1, --forzar-version, comparación semver (1.10.0 > 1.9.0).
- R_Retencion (X1 punto 4): se quedan las dos últimas versiones.
- F_Rechazos (AC-004, THR-008, X1 punto 3 y 4): firma de otra clave, SHA256SUMS alterado, comentario de confianza
  alterado, firma basura, tar alterado, nombre que no figura o no sigue el patrón, sin clave pública, opciones para
  cambiar la clave, rutas con `..` y absolutas, enlaces simbólicos y duros hacia fuera, FIFO, dispositivo y basura.
  Cada caso compara una instantánea completa (árbol, fechas, enlaces, sumas e InvocationID de las unidades).

VANAHEIM_SIN_DOCKER=1 las omite con un skip explícito. Sin Docker, y sin esa variable, FALLAN. La primera vez
necesita red (apt para la imagen con systemd, minisign y strace; crates.io para compilar).
"""

import time

import apoyo_t003 as A

N, N1, N_1, N2 = A.N, A.N_MAS_1, A.N_MENOS_1, A.N_MAS_2
UNO, UNOB, DOS, TRES, AJENA = ("prueba-t003-uno", "prueba-t003-unob", "prueba-t003-dos", "prueba-t003-tres",
                               "prueba-t003-ajena")


def tearDownModule():
    A.destruir_entorno()


def P(clave):
    return A.entorno().c.paquetes[clave]


# --------------------------------------------------------------------------------------------- AC-002


class I_Actualizar(A.CasoT003):
    """De N a N+1: enlaces, contenido, reinicios selectivos y `actual` siempre presente."""

    @classmethod
    def escenario(cls):
        cls.c.restablecer([N])
        cls.antes = cls.c.unidades()
        cls.r = cls.c.instalador(P("r-" + N1).args(), traza=True, lector=True)
        cls.despues = cls.c.unidades()

    def test_i01_ac002_actual_apunta_a_n1(self):
        self.exigir_rc(self.r, A.RC_OK, "AC-002, instalar N+1 sobre N")
        destino = self.c.leer_enlace(A.ACTUAL)
        self.assertTrue(A.destino_es(destino, N1), "AC-002: %s tiene que ser un enlace a %s/%s; es %r"
                        % (A.ACTUAL, A.BASE, N1, destino))
        self.exigir_contenido(N1, "AC-002")

    def test_i02_ac002_conserva_la_anterior(self):
        self.exigir_rc(self.r, A.RC_OK, "AC-002")
        destino = self.c.leer_enlace(A.ANTERIOR)
        self.assertTrue(A.destino_es(destino, N), "AC-002: la instalación anterior se conserva para volver atrás en "
                                                   "%s, enlace a %s/%s (contrato T-003); es %r" % (A.ANTERIOR, A.BASE, N,
                                                                                                    destino))
        self.exigir_contenido(N, "AC-002, versión anterior intacta")

    def test_i03_sin_temporales(self):
        self.exigir_rc(self.r, A.RC_OK, "AC-002")
        self.exigir_solo_versiones([N, N1], "AC-002")

    def test_i04_reinicia_las_unidades_de_bin_uno(self):
        self.exigir_rc(self.r, A.RC_OK, "AC-002")
        for u in (UNO, UNOB):
            self.assertNotEqual(self.despues[u].get("InvocationID"), self.antes[u].get("InvocationID"),
                                "X1 punto 5: %s está activa, su ExecStart apunta a %suno y bin/uno cambió entre %s y %s: "
                                "se reinicia" % (u, A.PREFIJO_BINARIOS, N, N1))
            self.assertEqual(self.c.corre(u, self.despues), "uno " + N1,
                             "AC-002: al terminar el instalador, %s tiene que correr la versión %s y estar active: %r"
                             % (u, N1, self.despues[u]))

    def test_i05_solo_reinicia_lo_que_cambio(self):
        self.exigir_rc(self.r, A.RC_OK, "AC-002")
        for u, motivo in ((DOS, "bin/dos es idéntico en las dos versiones"),
                          (AJENA, "su ExecStart no apunta a %s" % A.PREFIJO_BINARIOS)):
            self.assertEqual(self.despues[u].get("InvocationID"), self.antes[u].get("InvocationID"),
                             "X1 punto 5: %s no se reinicia: %s" % (u, motivo))
            self.assertEqual(self.despues[u].get("ActiveState"), "active", "%s tiene que seguir active" % u)
        self.exigir_inactiva(self.antes, self.despues, "X1 punto 5: aunque bin/tres cambió entre %s y %s" % (N, N1))

    def test_i06_actual_nunca_falta(self):
        self.exigir_rc(self.r, A.RC_OK, "AC-002")
        self.assertIsNotNone(self.r.lector, "el lector concurrente no informó: %r" % self.r)
        vueltas, fallos = self.r.lector
        self.assertGreater(vueltas, 0, "el lector concurrente no llegó a leer")
        self.assertEqual(fallos, 0, "X1 punto 4: durante la instalación, %s/bin/uno dejó de existir %d veces de %d "
                                    "lecturas: el enlace tiene que cambiar con un rename atómico" % (A.ACTUAL, fallos,
                                                                                                    vueltas))
        ll = A.llamadas(self.r.traza)
        renombra = [x for x in ll if x[0].startswith("rename") and x[2] == 0 and x[1] and A.base_de(x[1][-1]) == "actual"]
        borra = [x for x in ll if x[0] in ("unlink", "unlinkat") and x[2] == 0 and x[1] and A.base_de(x[1][0]) == "actual"]
        crea = [x for x in ll if x[0] in ("symlink", "symlinkat") and x[2] == 0 and x[1]
                and A.base_de(x[1][-1]) == "actual"]
        self.assertEqual(borra, [], "X1 punto 4: el instalador borra %s (unlink), así que hay un momento sin enlace; "
                                    "se sustituye con rename(2) de un enlace nuevo: %r" % (A.ACTUAL, borra))
        self.assertEqual(crea, [], "X1 punto 4: el instalador crea %s directamente con symlink, así que antes no "
                                   "existía: %r" % (A.ACTUAL, crea))
        self.assertTrue(renombra, "X1 punto 4: %s se cambia con un rename atómico sobre el enlace (rename, renameat o "
                                  "renameat2 con destino 'actual'); strace no vio ninguno. Llamadas vistas: %r"
                        % (A.ACTUAL, ll[:40]))


# --------------------------------------------------------------------------------------------- AC-005


class J_Idempotencia(A.CasoT003):
    """La misma versión dos veces: la segunda deja el sistema idéntico y no reinicia nada."""

    @classmethod
    def escenario(cls):
        cls.c.restablecer([N])
        cls.r1 = cls.c.instalador(P("r-" + N1).args())
        if cls.r1.rc != 0:
            raise RuntimeError("la primera instalación de %s tiene que terminar con 0: %r" % (N1, cls.r1))
        ok, visto = cls.c.esperar_corriendo(UNO, "uno " + N1, 20)
        if not ok:
            raise RuntimeError("tras instalar %s, %s no corre 'uno %s': %r" % (N1, UNO, N1, visto))
        cls.antes = cls.c.instantanea()
        cls.r2 = cls.c.instalador(P("r-" + N1).args())
        cls.despues = cls.c.instantanea()
        # Misma versión, firma de otra clave: la verificación va antes de decidir que no hay nada que hacer.
        args = P("r-" + N1).args()
        args[-1] = P("v-otra-clave").dir + "/SHA256SUMS.minisig"
        cls.r3 = cls.c.instalador(args)
        cls.despues3 = cls.c.instantanea()

    def test_j01_ac005_segunda_vez_termina_bien(self):
        self.exigir_rc(self.r2, A.RC_OK, "AC-005, segunda instalación de la misma versión")

    def test_j02_ac005_sistema_identico(self):
        self.exigir_igual(self.antes, self.despues, "AC-005, segunda instalación de la misma versión")

    def test_j03_ac005_no_reinicia_nada(self):
        a = [l for l in self.antes if l.startswith("U ")]
        d = [l for l in self.despues if l.startswith("U ")]
        self.assertEqual(a, d, "AC-005: la segunda vez no se reinicia ningún servicio (InvocationID, MainPID y "
                               "NRestarts iguales): %r" % A.diferencias(a, d))

    def test_j04_misma_version_con_firma_mala(self):
        self.exigir_rc(self.r3, A.RC_VERIFICACION, "X1 punto 3: misma versión ya instalada pero firma de otra clave")
        self.exigir_palabra(self.r3, "firma", "misma versión con firma de otra clave")
        self.exigir_igual(self.despues, self.despues3, "misma versión con firma de otra clave")


# --------------------------------------------------------------------------------------------- AC-003


class V_Volver(A.CasoT003):
    """--volver sin anterior, después de N -> N+1 (60 s) y dos veces seguidas."""

    @classmethod
    def escenario(cls):
        c = cls.c
        c.restablecer([N])
        cls.s0 = c.instantanea()
        cls.r0 = c.instalador(["--volver"])
        cls.s1 = c.instantanea()
        r = c.instalador(P("r-" + N1).args())
        if r.rc != 0:
            raise RuntimeError("la instalación de %s para preparar --volver falló: %r" % (N1, r))
        ok, visto = c.esperar_corriendo(UNO, "uno " + N1, 20)
        if not ok:
            raise RuntimeError("tras instalar %s, %s no corre 'uno %s': %r" % (N1, UNO, N1, visto))
        cls.antes = c.unidades()
        t0 = time.time()
        cls.rv = c.instalador(["--volver"], timeout=A.PLAZO_VOLVER + 120)
        resto = max(0.0, A.PLAZO_VOLVER - (time.time() - t0))
        cls.vuelve = {u: c.esperar_corriendo(u, "uno " + N, resto + 0.5) for u in (UNO, UNOB)}
        cls.segundos = time.time() - t0
        cls.despues = c.unidades()
        cls.enlaces = (c.leer_enlace(A.ACTUAL), c.leer_enlace(A.ANTERIOR))
        cls.entradas = c.entradas_base()
        cls.contenido = {v: c.contenido_version(v) for v in (N, N1)}
        cls.rv2 = c.instalador(["--volver"], timeout=A.PLAZO_VOLVER + 120)
        cls.vuelve2 = c.esperar_corriendo(UNO, "uno " + N1, A.PLAZO_VOLVER)
        cls.enlaces2 = (c.leer_enlace(A.ACTUAL), c.leer_enlace(A.ANTERIOR))

    def test_v01_sin_anterior_falla_sin_tocar(self):
        self.exigir_rc(self.r0, A.RC_SIN_ANTERIOR, "X1 punto 7: --volver sin versión anterior")
        self.exigir_palabra(self.r0, "anterior", "--volver sin versión anterior")
        self.exigir_igual(self.s0, self.s1, "X1 punto 7: --volver sin versión anterior")

    def test_v02_ac003_vuelve_a_n_en_60_s(self):
        self.exigir_rc(self.rv, A.RC_OK, "AC-003, --volver con N+1 instalada")
        for u in (UNO, UNOB):
            ok, visto = self.vuelve[u]
            self.assertTrue(ok, "AC-003: %s tiene que volver a correr 'uno %s' en %d s o menos desde que se lanza "
                                "--volver; a los %.1f s corre %r" % (u, N, A.PLAZO_VOLVER, self.segundos, visto))
            self.assertNotEqual(self.despues[u].get("InvocationID"), self.antes[u].get("InvocationID"),
                                "AC-003: %s tiene que reiniciarse" % u)
        self.assertLessEqual(self.rv.segundos, A.PLAZO_VOLVER, "AC-003: --volver tardó %.1f s en terminar"
                             % self.rv.segundos)

    def test_v03_enlaces_tras_volver(self):
        self.exigir_rc(self.rv, A.RC_OK, "AC-003")
        actual, anterior = self.enlaces
        self.assertTrue(A.destino_es(actual, N), "AC-003: tras --volver, %s apunta a %s; apunta a %r"
                        % (A.ACTUAL, N, actual))
        self.assertTrue(A.destino_es(anterior, N1), "contrato T-003: --volver intercambia los enlaces; %s pasa a %s, "
                                                    "apunta a %r" % (A.ANTERIOR, N1, anterior))
        self.assertEqual(self.entradas, sorted([N, N1, "actual", "anterior"]),
                         "--volver no borra versiones ni deja temporales en %s" % A.BASE)
        for v in (N, N1):
            esperado = {k: A.sha256(d) for k, (_m, d) in A.ficheros_version(v).items()}
            visto = {k: e[3] for k, e in self.contenido[v].items() if k in esperado}
            self.assertEqual(visto, esperado, "--volver no toca el contenido de %s/%s" % (A.BASE, v))

    def test_v04_volver_no_toca_lo_ajeno_ni_arranca_inactivas(self):
        self.exigir_rc(self.rv, A.RC_OK, "AC-003")
        self.assertEqual(self.despues[AJENA].get("InvocationID"), self.antes[AJENA].get("InvocationID"),
                         "--volver no reinicia %s, cuyo ExecStart no apunta a %s" % (AJENA, A.PREFIJO_BINARIOS))
        self.exigir_inactiva(self.antes, self.despues, "--volver")

    def test_v05_volver_dos_veces_alterna(self):
        self.exigir_rc(self.rv2, A.RC_OK, "contrato T-003, segundo --volver seguido")
        actual, anterior = self.enlaces2
        self.assertTrue(A.destino_es(actual, N1) and A.destino_es(anterior, N),
                        "contrato T-003: un segundo --volver vuelve a intercambiar los enlaces (actual -> %s, "
                        "anterior -> %s); están en %r" % (N1, N, self.enlaces2))
        ok, visto = self.vuelve2
        self.assertTrue(ok, "tras el segundo --volver, %s tiene que correr 'uno %s'; corre %r" % (UNO, N1, visto))


# --------------------------------------------------------------------------------------------- salud


class S_Salud(A.CasoT003):
    """N+1 con un bin/uno que arranca y muere al segundo: el instalador vuelve solo a N y termina con 6."""

    @classmethod
    def escenario(cls):
        c = cls.c
        c.restablecer([N_1, N])
        cls.antes = c.unidades()
        cls.entradas_antes = c.entradas_base()
        cls.r = c.instalador(P("r-1.3.0-malo").args(), timeout=A.PLAZO_VUELTA_SOLA + 120)
        cls.vuelve = {u: c.esperar_corriendo(u, "uno " + N, 20) for u in (UNO, UNOB)}
        cls.despues = c.unidades()
        cls.enlaces = (c.leer_enlace(A.ACTUAL), c.leer_enlace(A.ANTERIOR))
        cls.entradas = c.entradas_base()

    def test_s01_falla_con_6_y_lo_dice(self):
        self.exigir_rc(self.r, A.RC_SALUD, "X1 punto 6: la versión nueva no queda active")
        self.exigir_palabra(self.r, "salud", "X1 punto 6: la versión nueva no queda active")
        self.assertLessEqual(self.r.segundos, A.PLAZO_VUELTA_SOLA,
                             "X1 punto 6: con %d s de plazo de salud, el instalador tiene que haber vuelto atrás y "
                             "terminado en %d s; tardó %.1f s" % (A.PLAZO_SALUD, A.PLAZO_VUELTA_SOLA, self.r.segundos))

    def test_s02_vuelve_al_estado_anterior(self):
        actual, anterior = self.enlaces
        self.assertTrue(A.destino_es(actual, N) and A.destino_es(anterior, N_1),
                        "X1 punto 6: tras la vuelta atrás sola, actual -> %s y anterior -> %s, como antes de instalar; "
                        "están en %r" % (N, N_1, self.enlaces))
        self.assertEqual(self.entradas, self.entradas_antes,
                         "contrato T-003: tras la vuelta atrás sola, %s queda con las mismas entradas que antes (la "
                         "versión fallida se borra)" % A.BASE)
        self.exigir_contenido(N, "vuelta atrás sola")
        self.exigir_contenido(N_1, "vuelta atrás sola")

    def test_s03_los_servicios_vuelven_a_n(self):
        for u in (UNO, UNOB):
            ok, visto = self.vuelve[u]
            self.assertTrue(ok, "X1 punto 6: tras la vuelta atrás sola, %s tiene que correr 'uno %s' y estar active; "
                                "corre %r (%r)" % (u, N, visto, self.despues.get(u)))

    def test_s04_no_toca_lo_demas(self):
        for u in (DOS, AJENA):
            self.assertEqual(self.despues[u].get("InvocationID"), self.antes[u].get("InvocationID"),
                             "X1 punto 5: %s no se reinicia (su binario no cambió o no es de Vanaheim)" % u)
        self.exigir_inactiva(self.antes, self.despues, "vuelta atrás sola")


class W_ReinstalarAnterior(A.CasoT003):
    """N, N+1 y --volver (actual = N, anterior = N+1); después, N+1 otra vez: primero con un bin/uno que no queda
    sano y luego el sano. CP-2.1 de T-003 (Jeremi, 2026-12-26): el directorio de la versión fallida NO se borra si
    es el de `anterior`."""

    @classmethod
    def escenario(cls):
        c = cls.c
        c.restablecer([N, N1])
        r = c.instalador(["--volver"])
        if r.rc != 0:
            raise RuntimeError("--volver tras %s -> %s tiene que terminar con 0: %r" % (N, N1, r))
        ok, visto = c.esperar_corriendo(UNO, "uno " + N, 20)
        if not ok:
            raise RuntimeError("tras --volver, %s no corre 'uno %s': %r" % (UNO, N, visto))
        cls.entradas_antes = c.entradas_base()
        cls.contenido_antes = c.contenido_version(N1)
        cls.antes = c.unidades()
        # El paquete N+1 que no queda sano: misma versión que el directorio de `anterior`, otro contenido.
        cls.r = c.instalador(P("r-1.3.0-malo").args(), timeout=A.PLAZO_VUELTA_SOLA + 120)
        cls.vuelve = {u: c.esperar_corriendo(u, "uno " + N, 20) for u in (UNO, UNOB)}
        cls.despues = c.unidades()
        cls.enlaces = (c.leer_enlace(A.ACTUAL), c.leer_enlace(A.ANTERIOR))
        cls.entradas = c.entradas_base()
        cls.contenido = c.contenido_version(N1)
        # Camino feliz: el N+1 sano sobre actual = N y anterior = N+1.
        cls.antes_sano = c.unidades()
        cls.r_sano = c.instalador(P("r-" + N1).args())
        cls.sano_corre = {u: c.esperar_corriendo(u, "uno " + N1, 20) for u in (UNO, UNOB)}
        cls.despues_sano = c.unidades()
        cls.enlaces_sano = (c.leer_enlace(A.ACTUAL), c.leer_enlace(A.ANTERIOR))

    def test_w01_falla_con_6_y_lo_dice(self):
        self.exigir_rc(self.r, A.RC_SALUD, "CP-2.1: reinstalar sobre 'anterior' una versión que no queda sana")
        self.exigir_palabra(self.r, "salud", "CP-2.1: reinstalar sobre 'anterior' una versión que no queda sana")

    def test_w02_enlaces_como_antes(self):
        actual, anterior = self.enlaces
        self.assertTrue(A.destino_es(actual, N) and A.destino_es(anterior, N1),
                        "CP-2.1: tras la vuelta atrás sola, actual -> %s y anterior -> %s, como antes de la orden; "
                        "están en %r" % (N, N1, self.enlaces))
        self.assertEqual(self.entradas, self.entradas_antes,
                         "CP-2.1: en %s quedan las mismas entradas que antes de la orden, sin temporales" % A.BASE)

    def test_w03_no_borra_el_directorio_de_anterior(self):
        self.assertEqual(self.contenido, self.contenido_antes,
                         "CP-2.1: el directorio de %s es el de 'anterior': no se borra y sigue completo e intacto, con "
                         "el mismo contenido y los mismos bits que antes de la orden (excepción a «la versión fallida "
                         "se borra»): %r" % (N1, A.diferencias(
                             ["%s %r" % kv for kv in self.contenido_antes.items()],
                             ["%s %r" % kv for kv in self.contenido.items()])))
        self.exigir_contenido(N1, "CP-2.1, directorio de 'anterior' tras la vuelta atrás sola")

    def test_w04_las_unidades_vuelven_a_n(self):
        for u in (UNO, UNOB):
            ok, visto = self.vuelve[u]
            self.assertTrue(ok, "CP-2.1: tras la vuelta atrás sola, %s tiene que correr 'uno %s' y estar active; corre "
                                "%r" % (u, N, visto))
        for u in (DOS, AJENA):
            self.assertEqual(self.despues[u].get("InvocationID"), self.antes[u].get("InvocationID"),
                             "X1 punto 5: %s no se reinicia" % u)
        self.exigir_inactiva(self.antes, self.despues, "reinstalar sobre 'anterior'")

    def test_w05_reinstalar_sano_la_version_de_anterior(self):
        self.exigir_rc(self.r_sano, A.RC_OK, "reinstalar sana la versión de 'anterior' (%s sobre %s)" % (N1, N))
        actual, anterior = self.enlaces_sano
        self.assertTrue(A.destino_es(actual, N1) and A.destino_es(anterior, N),
                        "reinstalar sana la versión de 'anterior': actual -> %s y anterior -> %s; están en %r"
                        % (N1, N, self.enlaces_sano))
        self.exigir_solo_versiones([N, N1], "reinstalar sana la versión de 'anterior'")
        self.exigir_contenido(N1, "reinstalar sana la versión de 'anterior'")
        self.exigir_contenido(N, "reinstalar sana la versión de 'anterior'")
        for u in (UNO, UNOB):
            ok, visto = self.sano_corre[u]
            self.assertTrue(ok, "reinstalar sana la versión de 'anterior': %s tiene que correr 'uno %s'; corre %r"
                            % (u, N1, visto))
            self.assertNotEqual(self.despues_sano[u].get("InvocationID"), self.antes_sano[u].get("InvocationID"),
                                "X1 punto 5: bin/uno difiere entre %s y %s: %s se reinicia" % (N, N1, u))


# --------------------------------------------------------------------------------------------- THR-023


class D_Versiones(A.CasoT003):
    """Rechazo de versiones inferiores, --forzar-version y comparación semver."""

    @classmethod
    def escenario(cls):
        c = cls.c
        c.restablecer([N, N1])
        cls.s0 = c.instantanea()
        cls.r_inferior = c.instalador(P("r-" + N_1).args())
        cls.s1 = c.instantanea()
        args = P("r-" + N_1).args() + ["--forzar-version"]
        args[5] = P("v-otra-clave").dir + "/SHA256SUMS.minisig"
        cls.r_forzada_mala = c.instalador(args)
        cls.s2 = c.instantanea()
        cls.r_forzada = c.instalador(P("r-" + N_1).args() + ["--forzar-version"])
        cls.forzada_corre = c.esperar_corriendo(UNO, "uno " + N_1, 20)
        cls.forzada_enlaces = (c.leer_enlace(A.ACTUAL), c.leer_enlace(A.ANTERIOR))
        cls.forzada_entradas = c.entradas_base()
        cls.r_19 = c.instalador(P("r-1.9.0").args())
        cls.r_110 = c.instalador(P("r-1.10.0").args())
        cls.corre_110 = c.esperar_corriendo(UNO, "uno 1.10.0", 20)
        cls.s3 = c.instantanea()
        cls.r_19b = c.instalador(P("r-1.9.0").args())
        cls.s4 = c.instantanea()

    def test_d01_rechaza_version_inferior_sin_tocar(self):
        self.exigir_rc(self.r_inferior, A.RC_VERSION, "THR-023: instalar %s con %s instalada" % (N_1, N1))
        self.exigir_palabra(self.r_inferior, "inferior", "THR-023")
        self.exigir_igual(self.s0, self.s1, "THR-023: versión inferior rechazada")

    def test_d02_forzar_no_salta_la_firma(self):
        self.exigir_rc(self.r_forzada_mala, A.RC_VERIFICACION, "--forzar-version con la firma de otra clave")
        self.exigir_palabra(self.r_forzada_mala, "firma", "--forzar-version con la firma de otra clave")
        self.exigir_igual(self.s1, self.s2, "--forzar-version con la firma de otra clave")

    def test_d03_forzar_instala_la_inferior(self):
        self.exigir_rc(self.r_forzada, A.RC_OK, "THR-023: --forzar-version permite instalar %s sobre %s" % (N_1, N1))
        actual, anterior = self.forzada_enlaces
        self.assertTrue(A.destino_es(actual, N_1) and A.destino_es(anterior, N1),
                        "con --forzar-version: actual -> %s y anterior -> %s; están en %r" % (N_1, N1,
                                                                                            self.forzada_enlaces))
        self.assertEqual(self.forzada_entradas, sorted([N_1, N1, "actual", "anterior"]),
                         "X1 punto 4: se quedan las dos últimas versiones instaladas (%s se borra)" % N)
        ok, visto = self.forzada_corre
        self.assertTrue(ok, "con --forzar-version, %s tiene que correr 'uno %s'; corre %r" % (UNO, N_1, visto))

    def test_d04_semver_1_10_es_mayor_que_1_9(self):
        self.exigir_rc(self.r_19, A.RC_OK, "instalar 1.9.0 sobre %s" % N_1)
        self.exigir_rc(self.r_110, A.RC_OK, "X1 punto 8: la comparación es semver; 1.10.0 es superior a 1.9.0")
        ok, visto = self.corre_110
        self.assertTrue(ok, "tras instalar 1.10.0, %s tiene que correr 'uno 1.10.0'; corre %r" % (UNO, visto))

    def test_d05_semver_1_9_es_menor_que_1_10(self):
        self.exigir_rc(self.r_19b, A.RC_VERSION, "THR-023 y semver: 1.9.0 es inferior a 1.10.0 (aunque sea la anterior)")
        self.exigir_igual(self.s3, self.s4, "THR-023: 1.9.0 sobre 1.10.0")


# --------------------------------------------------------------------------------------------- retención


class R_Retencion(A.CasoT003):
    """Tres versiones seguidas: se quedan las dos últimas."""

    @classmethod
    def escenario(cls):
        c = cls.c
        c.restablecer([N, N1])
        cls.r = c.instalador(P("r-" + N2).args())
        cls.enlaces = (c.leer_enlace(A.ACTUAL), c.leer_enlace(A.ANTERIOR))

    def test_r01_dos_ultimas_versiones(self):
        self.exigir_rc(self.r, A.RC_OK, "instalar %s sobre %s" % (N2, N1))
        self.exigir_solo_versiones([N1, N2], "X1 punto 4: se quedan las dos últimas versiones y %s se borra" % N)
        actual, anterior = self.enlaces
        self.assertTrue(A.destino_es(actual, N2) and A.destino_es(anterior, N1),
                        "actual -> %s y anterior -> %s; están en %r" % (N2, N1, self.enlaces))
        self.exigir_contenido(N1, "retención")
        self.exigir_contenido(N2, "retención")


# --------------------------------------------------------------------------------------------- AC-004


class F_Rechazos(A.CasoT003):
    """Desde actual = N+1 y anterior = N: cada paquete malo se rechaza sin tocar nada."""

    @classmethod
    def escenario(cls):
        cls.c.restablecer([N, N1])

    def setUp(self):
        super().setUp()
        # Si una prueba anterior dejó pasar un paquete, el estado de partida cambió: se repone para que cada caso
        # se juzgue por sí mismo.
        c = self.c
        if (c.entradas_base() != sorted([N, N1, "actual", "anterior"]) or not A.destino_es(c.leer_enlace(A.ACTUAL), N1)
                or not A.destino_es(c.leer_enlace(A.ANTERIOR), N) or c.fugas()):
            try:
                c.restablecer([N, N1])
            except RuntimeError as e:
                self.fail("no se pudo reponer el estado de partida (actual -> %s, anterior -> %s): %s" % (N1, N, e))

    def rechazo(self, args, rc, palabra, que, relajada=False):
        fugas_antes = self.c.fugas()
        antes = self.c.instantanea()
        r = self.c.instalador(args)
        despues = self.c.instantanea()
        fugas = sorted(set(self.c.fugas()) - set(fugas_antes))
        self.assertEqual(fugas, [], "%s: el paquete dejó ficheros fuera de su sitio: %r" % (que, fugas))
        self.exigir_rc(r, rc, que)
        if palabra:
            self.exigir_palabra(r, palabra, que)
        self.exigir_igual(antes, despues, que, relajada=relajada)
        return r

    # --- verificación (X1 punto 3)

    def test_f01_firma_de_otra_clave(self):
        self.rechazo(P("v-otra-clave").args(), A.RC_VERIFICACION, "firma", "AC-004: SHA256SUMS firmado con otra clave")

    def test_f02_sumas_alteradas(self):
        self.rechazo(P("v-sumas-alteradas").args(), A.RC_VERIFICACION, "firma",
                     "AC-004: tar y SHA256SUMS sustituidos después de firmar")

    def test_f03_comentario_de_confianza_alterado(self):
        self.rechazo(P("v-comentario").args(), A.RC_VERIFICACION, "firma",
                     "AC-004: comentario de confianza alterado (minisign -V lo rechaza: firma global)")

    def test_f04_firma_basura(self):
        self.rechazo(P("v-firma-basura").args(), A.RC_VERIFICACION, "firma", "AC-004: SHA256SUMS.minisig no es una firma")

    def test_f05_tar_alterado(self):
        self.rechazo(P("v-tar-alterado").args(), A.RC_VERIFICACION, "suma",
                     "AC-004: tar alterado después de firmar SHA256SUMS")

    def test_f06_primero_la_firma(self):
        self.rechazo(P("v-firma-y-suma").args(), A.RC_VERIFICACION, "firma",
                     "X1 punto 3: con la firma y la suma mal, primero se verifica la firma")

    def test_f07_nombre_que_no_figura(self):
        self.rechazo(P("v-nombre-ajeno").args(), A.RC_VERIFICACION, "nombre",
                     "X1 punto 3: el nombre local (vanaheim-1.9.9-aarch64.tar.gz) no figura en SHA256SUMS")

    def test_f08_nombre_que_no_sigue_el_patron(self):
        self.rechazo(P("v-nombre-invalido").args(), A.RC_VERIFICACION, "nombre",
                     "X1 punto 3: el nombre firmado no es vanaheim-X.Y.Z-aarch64.tar.gz")

    def test_f09_sin_clave_publica(self):
        rc, out = self.c.sh("mv %s /root/prueba-t003-clave.pub" % A.CLAVE_PUBLICA)
        self.assertEqual(rc, 0, out)
        self.addCleanup(self.c.sh, "mv /root/prueba-t003-clave.pub %s" % A.CLAVE_PUBLICA)
        self.rechazo(P("r-" + N2).args(), A.RC_VERIFICACION, "clave",
                     "X1 punto 3: sin %s no se instala nada" % A.CLAVE_PUBLICA)

    def test_f10_no_hay_opcion_para_cambiar_la_clave(self):
        for opcion in ("--clave", "--clave-publica", "--pub", "--pubkey", "-p"):
            with self.subTest(opcion=opcion):
                self.rechazo([opcion, "/root/claves/otra.pub"] + P("v-otra-clave").args(), A.RC_USO, None,
                             "X1 punto 3: la clave pública es fija; %s es una opción desconocida" % opcion)

    def test_f11_uso_incorrecto(self):
        for args in ([], ["--desde", P("r-" + N2).dir + "/" + P("r-" + N2).nombre_local],
                     ["--volver"] + P("r-" + N2).args()):
            with self.subTest(args=args):
                self.rechazo(args, A.RC_USO, None, "contrato T-003: argumentos incompletos o incompatibles")

    def test_f12_paquete_que_no_existe(self):
        args = P("r-" + N2).args()
        args[1] = "/root/paquetes/no-existe/" + A.nombre_paquete_de(N2)
        antes = self.c.instantanea()
        r = self.c.instalador(args)
        self.assertNotEqual(r.rc, A.RC_OK, "con --desde apuntando a un fichero que no existe no puede terminar bien: %r"
                            % r)
        self.exigir_igual(antes, self.c.instantanea(), "--desde que no existe")

    # --- paquete inseguro o no válido (X1 punto 4)

    def inseguro(self, clave, que):
        self.rechazo(P(clave).args(), A.RC_PAQUETE, "paquete", "X1 punto 4: " + que, relajada=True)

    def test_f13_ruta_con_puntos(self):
        self.inseguro("t-puntos", "tar con una ruta con '..'")

    def test_f14_ruta_absoluta(self):
        self.inseguro("t-absoluta", "tar con una ruta absoluta")

    def test_f15_enlace_absoluto(self):
        self.inseguro("t-enlace-absoluto", "tar con un enlace simbólico a /etc/passwd")

    def test_f16_enlace_relativo_que_sale(self):
        self.inseguro("t-enlace-relativo", "tar con un enlace simbólico relativo que sale del directorio")

    def test_f17_enlace_y_fichero_a_traves(self):
        self.inseguro("t-enlace-y-fichero", "tar con un enlace a /tmp y un fichero escrito a través de él")

    def test_f18_enlace_duro_hacia_fuera(self):
        self.inseguro("t-duro", "tar con un enlace duro a /etc/passwd")

    def test_f19_fifo(self):
        self.inseguro("t-fifo", "tar con una FIFO")

    def test_f20_dispositivo(self):
        self.inseguro("t-dispositivo", "tar con un dispositivo de caracteres")

    def test_f21_no_es_un_tar(self):
        self.inseguro("t-basura", "el fichero firmado no es un tar.gz")


if __name__ == "__main__":
    import unittest

    unittest.main()

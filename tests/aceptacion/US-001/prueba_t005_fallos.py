"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-005 (HIG-280): fallos a mitad.

Ampliación del contrato del 2026-12-26 (segunda revisión del PR #18), validada por Jeremi el 2026-12-26 (CP-2.1). El
oráculo sale de ese encargo, de ADR-0003 (los cambios de sshd y nftables se deshacen solos si nadie los confirma) y de
THR-011, no del código. Usa el mismo contenedor que prueba_t005_docker.py, con envoltorios de nft y systemctl que
provocan el fallo una vez y dejan anotado qué estaba aplicado en ese momento: si el fallo no llegó a provocarse, el
escenario es un error de entorno, nunca un acierto.

- FA1_NftColgado y FA2_RecargaColgada (A): nft carga las reglas y no vuelve; systemctl recarga ssh y no vuelve.
- FB1_ParadaTrasNft y FB2_ParadaTrasSshd (B): la orden se queda parada (SIGSTOP) con los cambios a medias, y después
  se reanuda (SIGCONT).
- FB3_ParadaAlColocarSshd, FB4_ParadaAlColocarReglas y FB5_ParadaAlColocarUnidad (B): la orden se queda parada justo
  antes de que un fichero quede en su sitio, donde no corre ningún programa externo, y sigue cuando la reversión ya actuó.
- FB6_ParadaAlMirar (B): una segunda ejecución, con la primera sin confirmar, se queda parada mientras mira qué falta por
  cambiar, y sigue cuando la reversión ya deshizo la primera.
- FC1_CtrlC, FC2_CorteDeSesion y FC3_CtrlZ (C): SIGINT, SIGHUP y SIGTSTP a todo el grupo de procesos, mientras corre
  userdel y mientras se cargan las reglas.
- FD_CtrlAltSupr (D): más de 7 SIGINT a PID 1 en 2 s, tras preparar y confirmar.
- FE_ReversionQueFalla (E): la reversión automática falla por una causa pasajera.

Los escenarios esperan de verdad los plazos (hasta 4 minutos). load_tests los registra para que corran a la vez, cada uno
en su contenedor, y a la vez que los de prueba_t005_docker.py. No tocan el kernel.sysrq del núcleo: tienen uno propio.

VANAHEIM_SIN_DOCKER=1 las omite con un skip explícito.
"""

import unittest

import apoyo_t005 as A

PREPARAR = ["--preparar"]
CONFIRMAR = ["--preparar", "--confirmar"]
AMPLIACION = "ampliación del 2026-12-26"


def load_tests(_loader, pruebas, _patron):
    A.registrar_paralelos(pruebas)
    return pruebas


def tearDownModule():
    A.destruir_entorno()


# --------------------------------------------------------------------------------------------- A


class _Colgado(A.CasoFallo):
    """Un programa hace su trabajo y no vuelve. Nadie interviene: ni se mata, ni se reinicia, ni se revierte a mano."""

    DURA = 70
    ACCION = None
    QUE = None

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA, dropin_previo=True, control=True)
        cls.e0 = c.estado()
        c.exigir_sh(A._fichero("%s/%s" % (A.DF, cls.ACCION), A.ACCION_CUELGA), "no se pudo preparar el fallo")
        inicio = c.lanzar()
        cls.ev = c.evidencia(cls.QUE)
        colgado = c.sh("awk '/^Name:/{print $2}' /proc/%s/status" % cls.ev["pid"])[1].strip()
        if colgado != "sleep":
            raise RuntimeError("entorno: el programa no se quedó colgado: %r" % colgado)
        cls.t, cls.e1, cls.malos = c.esperar_recuperado(cls.e0, inicio, A.RECUPERADO_ANTES_DE)
        cls.ssh = c.accesos()
        cls.s1 = c.instantanea()
        cls.rc_ = c.instalador(CONFIRMAR)
        cls.s2 = c.instantanea()

    def recuperado(self):
        self.exigir_recuperado(self.t, A.RECUPERADO_ANTES_DE, "empezar la orden", self.malos)
        self.exigir_accesos(self.ssh)

    def nada_pendiente(self):
        self.exigir_rc(self.rc_, A.RC_OK, "--preparar --confirmar después de recuperarse")
        self.exigir_igual(self.s1, self.s2, "%s: no queda nada pendiente, --confirmar no tiene nada que hacer" % AMPLIACION)


class FA1_NftColgado(_Colgado):
    """nft carga las reglas y no termina."""

    ACCION = "accion-nft"
    QUE = "nft carga las reglas y no vuelve"

    def test_fa1_se_provoco(self):
        self.assertEqual(self.ev["tabla"], "si", "el fallo se provoca con la tabla ya cargada: %r" % self.ev)

    def test_fa2_se_recupera_solo(self):
        self.recuperado()

    def test_fa3_nada_pendiente(self):
        self.nada_pendiente()


class FA2_RecargaColgada(_Colgado):
    """systemctl recarga ssh y no termina."""

    DURA = 100
    ACCION = "accion-ssh"
    QUE = "systemctl recarga ssh y no vuelve"

    def test_fa4_se_provoco(self):
        self.assertEqual(self.ev["root"], "no", "el fallo se provoca con el drop-in de sshd ya puesto: %r" % self.ev)

    def test_fa5_se_recupera_solo(self):
        self.recuperado()

    def test_fa6_nada_pendiente(self):
        self.nada_pendiente()


# --------------------------------------------------------------------------------------------- B


class _Parada(A.CasoFallo):
    """La orden se queda parada con los cambios a medias; la reversión automática no puede esperarla. Después se
    reanuda."""

    DURA = 240
    ACCION = None
    QUE = None

    @classmethod
    def antes(cls, c):
        """Gancho: lo que se ejecuta antes de la orden que se para. Devuelve cuándo empezó, o None si no hay nada."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA, dropin_previo=True, control=True)
        cls.e0 = c.estado()
        c.exigir_sh(A._fichero("%s/%s" % (A.DF, cls.ACCION), A.ACCION_PARA), "no se pudo preparar el fallo")
        antes = cls.antes(c)
        inicio = c.lanzar()
        # Con una ejecución anterior sin confirmar, el plazo cuenta desde ella: es la que armó la reversión.
        inicio = inicio if antes is None else antes
        cls.ev = c.evidencia(cls.QUE)
        if cls.ev.get("estado") != "T":
            raise RuntimeError("entorno: la orden no quedó parada: %r" % cls.ev)
        cls.t, cls.e1, cls.malos = c.esperar_recuperado(cls.e0, inicio, A.RECUPERADO_ANTES_DE)
        cls.ssh = c.accesos()
        cls.proceso = c.proceso()
        # Reanudar: un proceso que ya no existe (la reversión pudo matarlo) no es un fallo.
        c.sh("kill -CONT $(cat %s/pid) 2>/dev/null; true" % A.DF)
        cls.fin = c.esperar_fin(120)
        cls.e2 = c.estado()
        cls.ssh2 = c.accesos()

    def recuperado(self):
        self.assertIn(self.proceso, ("T", None), "la orden tenía que seguir parada al medir: %r" % self.proceso)
        self.exigir_recuperado(self.t, A.RECUPERADO_ANTES_DE, "empezar la orden (parada con SIGSTOP)", self.malos)
        self.exigir_accesos(self.ssh)

    def codigo(self):
        """Un 0 dice que los cambios están aplicados: tienen que estarlo, con la reversión armada."""
        self.assertIsNotNone(self.fin[0], "la orden reanudada tiene que terminar; estado %r" % self.fin[2])
        if self.fin[0] != 0:
            return
        e = self.e2
        self.assertEqual(({k: e["sshd"].get(k) for k in A.SSHD_T}, bool(e["tabla"]), len(A.armados(e))),
                         (A.SSHD_T, True, 1), "la orden reanudada terminó con 0, pero sus cambios (sshd, tabla, reversión "
                                              "armada) no están aplicados. Salida: %s" % self.fin[1])

    def reanudada(self):
        self.assertIsNotNone(self.t, "la reversión no llegó con la orden parada: no hay nada que decir de reanudarla: %s"
                             % self.malos)
        self.assertIsNotNone(self.fin[0], "la orden reanudada tiene que terminar; estado %r, salida: %s"
                             % (self.fin[2], self.fin[1]))
        if A.armados(self.e2):
            self.exigir_armado(self.e2, "la orden reanudada volvió a aplicar cambios")
            return
        malos = A.problemas_recuperacion(self.e0, self.e2)
        self.assertEqual(malos, [], "%s: tras SIGCONT, la orden no deja aplicados cambios de sshd ni de cortafuegos sin "
                                    "una reversión pendiente que los deshaga. Código %r, salida: %s"
                         % (AMPLIACION, self.fin[0], self.fin[1]))
        self.exigir_accesos(self.ssh2)


class FB1_ParadaTrasNft(_Parada):
    """Parada justo después de cargar las reglas."""

    ACCION = "accion-nft"
    QUE = "SIGSTOP con las reglas recién cargadas"

    def test_fb1_se_provoco(self):
        self.assertEqual(self.ev["tabla"], "si", "el fallo se provoca con la tabla ya cargada: %r" % self.ev)

    def test_fb2_se_recupera_con_la_orden_parada(self):
        self.recuperado()

    def test_fb3_reanudada_no_deja_cambios_sin_reversion(self):
        self.reanudada()


class FB2_ParadaTrasSshd(_Parada):
    """Parada justo después de recargar sshd: a la orden le puede quedar el cortafuegos por aplicar."""

    ACCION = "accion-ssh"
    QUE = "SIGSTOP con sshd recién recargado"

    def test_fb4_se_provoco(self):
        self.assertEqual(self.ev["root"], "no", "el fallo se provoca con el drop-in de sshd ya puesto: %r" % self.ev)

    def test_fb5_se_recupera_con_la_orden_parada(self):
        self.recuperado()

    def test_fb6_reanudada_no_deja_cambios_sin_reversion(self):
        self.reanudada()


class _ParadaAlColocar(_Parada):
    """Parada justo antes de que un fichero gestionado quede en su sitio, donde no corre ningún programa externo, y
    reanudada cuando la reversión ya actuó. La orden ya decidió ponerlo: al seguir, lo pone."""

    DURA = 241
    FICHERO = None
    INTENTOS = 3

    @classmethod
    def escenario(cls):
        fallos = []
        for _i in range(cls.INTENTOS):
            c = cls.nuevo(red_conf=A.RED_VALIDA, dropin_previo=True, control=True)
            cls.e0 = c.estado()
            inicio = c.lanzar(retener_en=cls.FICHERO)
            if c.esperar_fichero(A.DF + "/retenida", 60):
                e = c.estado()
                igual = A.contenido(e, cls.FICHERO) == A.contenido(cls.e0, cls.FICHERO) if cls.FICHERO in e["ficheros"] \
                    or cls.FICHERO in cls.e0["ficheros"] else cls.FICHERO not in e["systemd"]
                if c.proceso() == "t" and igual and len(A.armados(e)) == 1:
                    break
                fallos.append("estado %r, sin colocar %r, armados %d" % (c.proceso(), igual, len(A.armados(e))))
            else:
                fallos.append("no se vio colocar el fichero; salida: %s" % c.leer(A.DF + "/salida"))
            c.destruir()
        else:
            raise RuntimeError("entorno: en %d intentos la orden no quedó parada justo antes de colocar %s, con la "
                               "reversión armada: %r" % (cls.INTENTOS, cls.FICHERO, fallos))
        cls.t, cls.e1, cls.malos = c.esperar_recuperado(cls.e0, inicio, A.RECUPERADO_ANTES_DE, a_medias=True)
        cls.ssh = c.accesos()
        cls.proceso = c.proceso()
        c.soltar()
        cls.fin = c.esperar_fin(120)
        cls.e2 = c.estado()
        cls.ssh2 = c.accesos()

    def recuperado(self):
        self.assertIn(self.proceso, ("t", None), "la orden tenía que seguir parada al medir: %r" % self.proceso)
        self.exigir_recuperado(self.t, A.RECUPERADO_ANTES_DE, "empezar la orden (parada)", self.malos)
        self.exigir_accesos(self.ssh)


class FB3_ParadaAlColocarSshd(_ParadaAlColocar):
    """Justo antes de que el drop-in de sshd quede en su sitio."""

    FICHERO = A.DROPIN_SSHD

    def test_fb7_se_recupera_con_la_orden_parada(self):
        self.recuperado()

    def test_fb8_reanudada_no_deja_cambios_sin_reversion(self):
        self.reanudada()

    def test_fb9_codigo_de_salida(self):
        self.codigo()


class FB4_ParadaAlColocarReglas(_ParadaAlColocar):
    """Justo antes de que cortafuegos.nft quede en su sitio."""

    FICHERO = A.CORTAFUEGOS

    def test_fb10_se_recupera_con_la_orden_parada(self):
        self.recuperado()

    def test_fb11_reanudada_no_deja_cambios_sin_reversion(self):
        self.reanudada()

    def test_fb12_codigo_de_salida(self):
        self.codigo()


class FB5_ParadaAlColocarUnidad(_ParadaAlColocar):
    """Justo antes de que vanaheim-cortafuegos.service quede en su sitio."""

    FICHERO = "/etc/systemd/system/" + A.UNIDAD_CORTAFUEGOS

    def test_fb13_se_recupera_con_la_orden_parada(self):
        self.recuperado()

    def test_fb14_reanudada_no_deja_cambios_sin_reversion(self):
        self.reanudada()

    def test_fb15_codigo_de_salida(self):
        self.codigo()


class FB6_ParadaAlMirar(_Parada):
    """La primera ejecución está aplicada y sin confirmar. La segunda se para cuando nft le acaba de dar las reglas
    vigentes: ya miró, pero lo que vio deja de ser verdad cuando la reversión deshace la primera."""

    ACCION = "accion-consulta"
    QUE = "SIGSTOP a la segunda ejecución al consultar las reglas vigentes"

    @classmethod
    def antes(cls, c):
        # La primera consulta también las reglas: la parada solo se arma para la segunda.
        c.exigir_sh("mv {0}/{1} {0}/guardada".format(A.DF, cls.ACCION), "no se pudo preparar el fallo")
        r = c.instalador(PREPARAR)
        cls.paso(r, "el primer --preparar")
        e = c.estado()
        if not e["tabla"] or len(A.armados(e)) != 1:
            raise RuntimeError("el primer --preparar tenía que dejar la tabla puesta y la reversión armada")
        c.exigir_sh("mv {0}/guardada {0}/{1}".format(A.DF, cls.ACCION), "no se pudo preparar el fallo")
        return r.inicio

    def test_fb16_se_provoco(self):
        self.assertEqual((self.ev["tabla"], self.ev["root"]), ("si", "no"),
                         "la segunda ejecución se para con la primera todavía aplicada: %r" % self.ev)

    def test_fb17_se_recupera_con_la_orden_parada(self):
        self.recuperado()

    def test_fb18_reanudada_no_deja_cambios_sin_reversion(self):
        self.reanudada()

    def test_fb19_codigo_de_salida(self):
        self.codigo()


# --------------------------------------------------------------------------------------------- C


class _Senal(A.CasoFallo):
    """La señal llega a todo el grupo de procesos de la orden dos veces: con userdel a medias (bloqueos tomados y home a
    medio borrar) y con las reglas del cortafuegos cargándose."""

    DURA = 40
    SENAL = None
    #: Lo que le pasa a un proceso normal del mismo tipo de grupo al recibir la señal: control de que se entrega.
    EFECTO = None

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA)
        cls.control(c)
        cls.e0 = c.estado()
        # Un home con muchos ficheros: userdel tarda un par de segundos en borrarlo, con sus bloqueos tomados.
        c.exigir_sh("mkdir /home/scpserver/muchos && cd /home/scpserver/muchos && seq 1 100000 | xargs touch && "
                    "chown -R scpserver:users /home/scpserver", "no se pudo llenar el home de scpserver")
        c.exigir_sh(A._fichero(A.DF + "/accion-nft", A.accion_senal(cls.SENAL))
                    + A._fichero(A.DF + "/vigia", A.vigia_userdel(cls.SENAL), "0755")
                    + "setsid -f bash %s/vigia < /dev/null > /dev/null 2>&1\n" % A.DF, "no se pudo preparar la señal")
        c.lanzar()
        cls.ev_userdel = c.esperar_fichero(A.DF + "/evidencia-userdel", 90)
        if not cls.ev_userdel or "rc=0" not in cls.ev_userdel:
            raise RuntimeError("entorno: la señal no llegó con userdel a medias: %r; salida: %s"
                               % (cls.ev_userdel, c.leer(A.DF + "/salida")))
        cls.fin = c.esperar_fin(120)
        cls.ev_nft = c.leer(A.DF + "/evidencia")
        cls.e1 = c.estado()
        cls.bloqueos = c.sh("ls -d /etc/*.lock 2>/dev/null; true")[1].split()

    @classmethod
    def control(cls, c):
        """Un sleep lanzado como la orden (mismo tipo de grupo) tiene que notar la señal; si no, no se entregaría."""
        c.exigir_sh("setsid -f bash {0}/lanzar control < /dev/null > /dev/null 2>&1\n"
                    "for i in $(seq 1 50); do [ -s {0}/pid-control ] && break; sleep 0.1; done\n"
                    "p=$(cat {0}/pid-control); sleep 0.3; kill -s {1} -- -$p || exit 1; sleep 0.5\n"
                    "e=$(awk '/^State:/{{print $2}}' /proc/$p/status 2>/dev/null); [ \"${{e:-muerto}}\" = {2} ] || "
                    "{{ echo \"estado: $e\"; exit 1; }}\n"
                    "kill -KILL -- -$p 2>/dev/null; true\n".format(A.DF, cls.SENAL, cls.EFECTO),
                    "SIG%s no tiene efecto en un proceso normal del mismo grupo" % cls.SENAL)

    def termina_bien(self):
        self.assertEqual(self.fin[0], 0, "%s: SIG%s a todo el grupo no interrumpe la orden, que termina con 0 (código %r; "
                                         "si es None no terminó y su estado es %r). Salida: %s"
                         % (AMPLIACION, self.SENAL, self.fin[0], self.fin[2], self.fin[1]))
        self.assertTrue(self.ev_nft and "tabla=si" in self.ev_nft, "la segunda señal se manda con las reglas cargándose: "
                                                                   "%r" % self.ev_nft)

    def nada_a_medias(self):
        malos = []
        if "scpserver" in self.e1["passwd"] or "scpserver" in self.e1["shadow"]:
            malos.append("scpserver sigue existiendo")
        if "/home/scpserver" in self.e1["homes"]:
            malos.append("queda /home/scpserver")
        if self.bloqueos:
            malos.append("quedan bloqueos de cuentas: %r" % self.bloqueos)
        self.assertEqual(malos, [], "%s: SIG%s con userdel en marcha no deja las cuentas a medias"
                         % (AMPLIACION, self.SENAL))

    def aplicado(self):
        e = self.e1
        self.assertEqual({k: e["sshd"].get(k) for k in A.SSHD_T}, A.SSHD_T, "sshd aplicado: %r" % e["sshd"])
        self.assertTrue(e["tabla"] and A.contenido(e, A.CORTAFUEGOS), "cortafuegos aplicado")
        self.assertEqual(e["unidades"].get(A.UNIDAD_CORTAFUEGOS, {}).get("UnitFileState"), "enabled",
                         "%s habilitada" % A.UNIDAD_CORTAFUEGOS)
        self.exigir_no_revertido(e, "tras SIG%s, todo lo demás aplicado" % self.SENAL)
        self.exigir_armado(e, "tras SIG%s" % self.SENAL)


class FC1_CtrlC(_Senal):
    """SIGINT: Ctrl-C."""

    SENAL, EFECTO = "INT", "muerto"

    def test_fc1_termina_con_0(self):
        self.termina_bien()

    def test_fc2_cuentas_sin_nada_a_medias(self):
        self.nada_a_medias()

    def test_fc3_cambios_aplicados(self):
        self.aplicado()


class FC2_CorteDeSesion(_Senal):
    """SIGHUP: se corta la sesión ssh."""

    SENAL, EFECTO = "HUP", "muerto"

    def test_fc4_termina_con_0(self):
        self.termina_bien()

    def test_fc5_cuentas_sin_nada_a_medias(self):
        self.nada_a_medias()

    def test_fc6_cambios_aplicados(self):
        self.aplicado()


class FC3_CtrlZ(_Senal):
    """SIGTSTP: Ctrl-Z."""

    SENAL, EFECTO = "TSTP", "T"

    def test_fc7_termina_con_0(self):
        self.termina_bien()

    def test_fc8_cuentas_sin_nada_a_medias(self):
        self.nada_a_medias()

    def test_fc9_cambios_aplicados(self):
        self.aplicado()


# --------------------------------------------------------------------------------------------- D


class FD_CtrlAltSupr(A.CasoFallo):
    """El kernel manda SIGINT a PID 1 por cada Ctrl-Alt-Supr. Con más de 7 en 2 s, systemd reinicia por defecto aunque
    ctrl-alt-del.target esté enmascarado."""

    DURA = 50

    @classmethod
    def escenario(cls):
        # Control: en un Pi sin preparar, con el target enmascarado a mano, la misma ráfaga sí lo reinicia.
        c = cls.nuevo()
        c.exigir_sh("systemctl mask %s" % A.CTRL_ALT_DEL, "no se pudo enmascarar el target en el control")
        c.pulsar_ctrl_alt_supr()
        if c.sigue_vivo(20):
            raise RuntimeError("entorno: %d pulsaciones no reinician un Pi sin preparar; la prueba no diría nada"
                               % A.PULSACIONES)
        c.destruir()
        c = cls.nuevo(red_conf=A.RED_VALIDA)
        cls.paso(c.instalador(PREPARAR), "--preparar")
        cls.paso(c.instalador(CONFIRMAR), "--preparar --confirmar")
        if not c._corriendo():
            raise RuntimeError("el contenedor murió antes de pulsar nada")
        # Cada intento, con su ventana de 2 s limpia. Una ráfaga más lenta que la ventana no prueba nada: se repite.
        for _i in range(5):
            cls.duracion = c.pulsar_ctrl_alt_supr()
            cls.vivo = c.sigue_vivo(10)
            if not cls.vivo or (cls.duracion is not None and cls.duracion < A.VENTANA_PULSACIONES):
                break
        else:
            raise RuntimeError("entorno: la ráfaga tardó %r s, más de los %s de la ventana" % (cls.duracion,
                                                                                         A.VENTANA_PULSACIONES))
        cls.diagnostico_ = "" if cls.vivo else c.diagnostico()
        cls.marcha = c.sh("systemctl is-system-running; systemctl list-jobs --no-legend --plain --no-pager; "
                          "systemctl is-active ssh")[1] if cls.vivo else ""

    def test_fd1_no_reinicia(self):
        self.assertTrue(self.vivo, "THR-011 y %s: %d Ctrl-Alt-Supr en menos de 2 s reiniciaron el Pi (el contenedor "
                                   "terminó), y tras preparar y confirmar no tienen que hacer nada.%s"
                        % (AMPLIACION, A.PULSACIONES, self.diagnostico_))
        self.assertNotRegex(self.marcha, r"stopping|reboot|shutdown", "no queda ningún reinicio en marcha")
        self.assertEqual(self.marcha.split()[-1:], ["active"], "ssh sigue activo: %r" % self.marcha)


# --------------------------------------------------------------------------------------------- E


class FE_ReversionQueFalla(A.CasoFallo):
    """Nadie confirma y, cuando salta la reversión automática, nft falla durante un rato. Después, la causa desaparece y
    nadie toca nada."""

    DURA = 190

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA, dropin_previo=True, control=True)
        cls.e0 = c.estado()
        r = c.instalador(PREPARAR)
        cls.paso(r, "--preparar")
        cls.e1 = c.estado()
        c.exigir_sh("touch %s/nft-falla" % A.DF, "no se pudo preparar el fallo")
        cls.fallos = c.esperar_fichero(A.DF + "/nft-fallos", A.REVERSION_NO_DESPUES + 25)
        if not cls.fallos:
            raise RuntimeError("entorno: la reversión automática no llegó a usar nft; no se pudo hacer fallar")
        cls.primero = float(cls.fallos.split()[0]) - r.inicio
        A.time.sleep(A.CAUSA_PASAJERA)
        # Las observaciones usan nft.real: el envoltorio sigue fallando.
        cls.tabla = c.sh("nft.real list table inet vanaheim >/dev/null 2>&1 && echo sigue")[1].strip()
        c.exigir_sh("rm %s/nft-falla" % A.DF, "no se pudo quitar la causa")
        fin = c.ahora()
        cls.t, cls.e2, cls.malos = c.esperar_recuperado(cls.e0, fin, A.REINTENTO_ANTES_DE, fallidas=True)
        cls.ssh = c.accesos()
        cls.s1 = c.instantanea()
        cls.rc_ = c.instalador(CONFIRMAR)
        cls.s2 = c.instantanea()

    def test_fe1_la_reversion_fallo(self):
        self.assertTrue(self.e1["tabla"] and A.armados(self.e1), "--preparar deja la tabla puesta y la reversión armada")
        self.assertGreaterEqual(self.primero, A.REVERSION_NO_ANTES, "quien falló fue la reversión automática, a los %d s"
                                % A.PLAZO_REVERSION)
        self.assertEqual(self.tabla, "sigue", "con nft fallando la tabla sigue puesta: la reversión falló de verdad")

    def test_fe2_se_reintenta_sola(self):
        self.exigir_recuperado(self.t, A.REINTENTO_ANTES_DE, "desaparecer la causa del fallo de la reversión", self.malos)
        self.exigir_accesos(self.ssh)

    def test_fe3_nada_pendiente(self):
        self.exigir_rc(self.rc_, A.RC_OK, "--preparar --confirmar después de recuperarse")
        self.exigir_igual(self.s1, self.s2, "%s: no queda nada pendiente, --confirmar no tiene nada que hacer" % AMPLIACION)


if __name__ == "__main__":
    unittest.main()

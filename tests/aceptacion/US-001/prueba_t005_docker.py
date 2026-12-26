"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-005 (HIG-280).

Compila `vanaheim-instalar` en la imagen de Rust de T-001 y lo ejecuta de verdad, como root y con el PATH de una
sesión normal (sin /usr/sbin), en contenedores `debian:bookworm` con systemd 252 como PID 1, openssh-server y
nftables. Cada contenedor hace de Pi: cuentas jalcala, scpserver y root con contraseña, sshd como el del Pi,
unidades falsas para los servicios que se enmascaran y para avahi-daemon, `nftables.service` deshabilitada,
`/boot/firmware/config.txt` y `cmdline.txt`, una tabla nft ajena y una red de prueba RFC 5737 con espacios de nombres
(LAN 192.0.2.20, Prometheus 192.0.2.10, fuera 203.0.113.20; el Pi es 192.0.2.1). Las reglas se prueban con
conexiones reales (nc y ssh con una llave efímera que nace en el contenedor).

Cada clase es un escenario que se ejecuta una vez sobre contenedores nuevos; sus pruebas miran aspectos distintos:

- A_Aplicar: una ejecución sobre el estado del Pi, cada punto del contrato y el temporizador armado.
- B_ArranqueEnBoot: sin /boot/firmware (usa /boot/config.txt y /boot/cmdline.txt), un config.txt que termina en
  [cm4], el cmdline.txt real, root con «*» y dos servicios a enmascarar que no existen.
- C_Confirmar: --confirmar, la idempotencia tras confirmar, --confirmar sin nada pendiente, las reglas efectivas con
  conexiones reales (también mDNS, UDP 5353, unicast y multicast), la persistencia (cortafuegos.nft y
  vanaheim-cortafuegos.service) y que no queda rastro del mecanismo de reversión al arrancar.
- G_Reiniciar: sin el controlador memory, la salida pide reiniciar y el código es 0.
- M_RevertirAMano: --revertir a mano sin drop-in previo: todo lo de sshd y nftables desaparece.
- N_SinRedConf: sin /etc/vanaheim/red.conf no se toca el cortafuegos.
- O_CambiosDeRed: un cambio solo de nftables arma el temporizador; --revertir deja la tabla anterior; a lo sumo
  hay un temporizador; con dos ejecuciones sin confirmar, --revertir vuelve al último estado confirmado.
- P_Precondiciones: código 8 sin tocar nada (llave, red.conf inválido, sshd -t, nft -c).
- Q_DosEjecuciones: dos ejecuciones con cambios sin confirmar: la segunda vuelve a contar los 120 s, una tercera sin
  cambios no desarma ni aplaza, y --revertir vuelve al estado previo a la primera.
- R_RevertirSolo: sin confirmar, a los 120 s se revierte solo (espera real) y una nueva ejecución vuelve a armar.
- S_ReinicioSinConfirmar: un reinicio con cambios sin confirmar los deshace al arrancar, sin esperar 120 s.
- T_ReinicioConfirmado: tras --confirmar, un reinicio lo conserva todo.
- U_Uso: código 2 sin tocar nada.

Los reinicios se simulan con `docker restart -t 0` (como un corte de luz: systemd vuelve a arrancar como PID 1 con el
mismo disco y un /run vacío) y la red de prueba se rehace después.

VANAHEIM_SIN_DOCKER=1 las omite con un skip explícito. Sin Docker, y sin esa variable, FALLAN. La primera vez
necesita red (apt para la imagen; crates.io para compilar). La suite tarda unos minutos: R espera de verdad la
reversión.
"""

import apoyo_t005 as A

PREPARAR = ["--preparar"]
CONFIRMAR = ["--preparar", "--confirmar"]
REVERTIR = ["--preparar", "--revertir"]


def tearDownModule():
    A.destruir_entorno()


def deploy_igual(dir_deploy, datos):
    """True si algún fichero de deploy/<dir_deploy>/ tiene exactamente esos bytes (include_str!, X1)."""
    for p in A.ficheros_de(dir_deploy):
        with open(p, "rb") as h:
            if h.read() == datos:
                return True
    return False


def sondas_reglas(c):
    return c.sondas([
        ("lan-22", "tcp", "lan", A.PI, 22),
        ("lan-9471", "tcp", "lan", A.PI, 9471),
        ("lan-9476", "tcp", "lan", A.PI, 9476),
        ("prom-22", "tcp", "prom", A.PI, 22),
        ("prom-9471", "tcp", "prom", A.PI, 9471),
        ("prom-9476", "tcp", "prom", A.PI, 9476),
        ("prom-9477", "tcp", "prom", A.PI, 9477),
        ("fuera-22", "tcp", "fuera", A.PI, 22),
        ("fuera-9471", "tcp", "fuera", A.PI, 9471),
        ("fuera6-22", "tcp6", "fuera", A.PI6, 22),
        ("lan6-22", "tcp6", "lan", A.PI6, 22),
        ("fuera-ping", "ping", "fuera", A.PI_FUERA, None),
        ("fuera6-ping", "ping6", "fuera", A.PI6, None),
        ("lo-9471", "tcp", "", "127.0.0.1", 9471),
        ("salida", "tcp", "", A.IP_FUERA, A.PUERTO_FUERA),
        ("ssh-jalcala", "ssh", "lan", A.PI, "jalcala"),
    ] + list(A.SONDAS_MDNS))


#: Lo que tiene que dar cada sonda con el cortafuegos puesto (contrato punto 6).
REGLAS_ESPERADAS = {
    "lan-22": True, "lan-9471": False, "lan-9476": False,
    "prom-22": True, "prom-9471": True, "prom-9476": True, "prom-9477": False,
    "fuera-22": False, "fuera-9471": False, "fuera6-22": False, "lan6-22": False,
    "fuera-ping": True, "fuera6-ping": True, "lo-9471": True, "salida": True, "ssh-jalcala": True,
}


# --------------------------------------------------------------------------------------------- A


class A_Aplicar(A.CasoT005):
    """Una ejecución de --preparar sobre el estado del Pi, con red.conf válido (con comentarios y líneas vacías)."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA, control=True)
        cls.e0 = c.estado()
        cls.r = c.instalador(PREPARAR)
        # Todo se observa enseguida: a los 120 s, sin confirmar, se revierte solo.
        cls.e1 = c.estado()
        cls.ssh = c.sondas([("root", "ssh", "lan", A.PI, "root"), ("jalcala", "ssh", "lan", A.PI, "jalcala")])

    def test_a01_termina_con_0(self):
        self.exigir_rc(self.r, A.RC_OK, "--preparar sobre el estado del Pi")

    def test_a02_cuentas(self):
        e = self.e1
        malos = []
        if "scpserver" in e["passwd"] or "/home/scpserver" in e["homes"]:
            malos.append("scpserver sigue existiendo o queda su home")
        for u in ("jalcala", "root"):
            if not e["shadow"].get(u, "").startswith("!"):
                malos.append("el campo de %s en /etc/shadow no empieza por «!»: %r" % (u, e["shadow"].get(u)))
        if e["passwd"].get("jalcala") != self.e0["passwd"].get("jalcala") or "/home/jalcala" not in e["homes"]:
            malos.append("jalcala no sigue existiendo igual, con su home")
        k = "/home/jalcala/.ssh/authorized_keys"
        if A.contenido(e, k) != A.contenido(self.e0, k) or not A.contenido(e, k):
            malos.append("la llave de jalcala cambió o desapareció")
        if "users" not in e["grupos"]:
            malos.append("desapareció el grupo users (era el grupo de scpserver, no suyo)")
        self.assertEqual(malos, [], "contrato punto 1 (THR-025): scpserver se borra con su home; las contraseñas de "
                                    "jalcala y root quedan bloqueadas; jalcala sigue con su home y su llave")

    def test_a03_sshd(self):
        e = self.e1
        datos = A.contenido(e, A.DROPIN_SSHD)
        self.assertIsNotNone(datos, "contrato punto 2: falta el drop-in %s" % A.DROPIN_SSHD)
        claves = dict(A.directivas(datos.decode()))
        self.assertEqual((claves.get("permitrootlogin"), claves.get("allowusers")), ("no", "jalcala"),
                         "contrato punto 2: el drop-in lleva PermitRootLogin no y AllowUsers jalcala: %r" % datos)
        self.assertTrue(deploy_igual("sshd", datos), "X1: el drop-in instalado es el fichero de deploy/sshd/ "
                                                      "(include_str!), byte a byte: %r" % datos)
        self.assertEqual({k: e["sshd"].get(k) for k in A.SSHD_T}, A.SSHD_T,
                         "contrato punto 2: sshd -T tiene que mostrar permitrootlogin no y allowusers jalcala: %r"
                         % e["sshd"])
        self.assertEqual(self.ssh, {"root": False, "jalcala": True},
                         "contrato punto 2: tras systemctl reload ssh, root ya no entra por ssh con su llave y jalcala "
                         "sí (desde la LAN): %r" % self.ssh)

    def test_a04_teclado(self):
        e = self.e1
        u = e["unidades"]
        self.assertEqual(u.get(A.CTRL_ALT_DEL, {}).get("LoadState"), "masked",
                         "contrato punto 3 (THR-011): ctrl-alt-del.target enmascarado: %r" % u.get(A.CTRL_ALT_DEL))
        self.assertEqual(u.get(A.REBOOT, {}).get("LoadState"), "loaded",
                         "ctrl-alt-del.target es un alias de reboot.target: se enmascara el alias, no reboot.target "
                         "(ampliación del contrato, 2026-12-26): %r" % u.get(A.REBOOT))
        datos = A.contenido(e, A.SYSCTL)
        self.assertIsNotNone(datos, "contrato punto 3: falta %s" % A.SYSCTL)
        self.assertIn(("kernel.sysrq", "0"), A.directivas(datos.decode(), "="),
                      "contrato punto 3: %s lleva kernel.sysrq = 0: %r" % (A.SYSCTL, datos))
        self.assertTrue(deploy_igual("sysctl", datos), "X1: %s es el fichero de deploy/sysctl/ (include_str!): %r"
                        % (A.SYSCTL, datos))
        self.assertEqual(e["sysrq"], "0", "contrato punto 3: aplicado en caliente, /proc/sys/kernel/sysrq vale 0 "
                                          "(antes %s)" % self.e0["sysrq"])

    def test_a05_servicios(self):
        u, u0 = self.e1["unidades"], self.e0["unidades"]
        malos = ["%s: %r" % (s, u.get(s)) for s in A.ENMASCARAR
                 if u.get(s, {}).get("LoadState") != "masked" or u.get(s, {}).get("ActiveState") != "inactive"]
        self.assertEqual(malos, [], "contrato punto 4: enmascarados con systemctl mask --now (masked e inactive)")
        a0, a1 = u0.get(A.AVAHI, {}), u.get(A.AVAHI, {})
        self.assertEqual((a1.get("ActiveState"), a1.get("UnitFileState"), a1.get("InvocationID")),
                         ("active", a0.get("UnitFileState"), a0.get("InvocationID")),
                         "contrato punto 4: avahi-daemon no se toca: antes %r, después %r" % (a0, a1))

    def test_a13_socket_de_triggerhappy(self):
        u0 = self.e0["unidades"].get(A.SOCKET_THD, {})
        self.assertEqual((u0.get("UnitFileState"), u0.get("ActiveState")), ("enabled", "active"),
                         "entorno: %s empieza habilitado y en marcha: %r" % (A.SOCKET_THD, u0))
        self.exigir_socket_enmascarado(self.e1, "habilitado y en marcha")

    def test_a06_config_txt(self):
        malos = A.problemas_config(A.texto(self.e1, A.CONFIG_FIRMWARE), A.CONFIG_TXT)
        self.assertEqual(malos, [], "contrato punto 5 (%s):\n%s" % (A.CONFIG_FIRMWARE, A.texto(self.e1, A.CONFIG_FIRMWARE)))

    def test_a07_cmdline_txt(self):
        malos = A.problemas_cmdline(A.texto(self.e1, A.CMDLINE_FIRMWARE))
        self.assertEqual(malos, [], "contrato punto 5 (%s)" % A.CMDLINE_FIRMWARE)

    def test_a08_boot_sin_mas_cambios(self):
        self.assertEqual(A.contenido(self.e1, A.CONFIG_BOOT), A.contenido(self.e0, A.CONFIG_BOOT),
                         "contrato punto 5: con /boot/firmware, /boot/config.txt no se toca")
        self.assertEqual(sorted(self.e1["boot"]), sorted(self.e0["boot"]),
                         "contrato: en /boot no aparece nada (las copias van a %s)" % A.RESPALDOS)

    def test_a09_cortafuegos(self):
        e = self.e1
        self.assertIn("inet vanaheim", A.tablas(e), "contrato punto 6: tabla propia inet vanaheim; tablas: %r"
                      % A.tablas(e))
        entrada = [ch for ch in A.cadenas(e) if ch.get("name") == "input"]
        self.assertTrue(entrada and entrada[0].get("type") == "filter" and entrada[0].get("hook") == "input"
                        and entrada[0].get("prio") == 0 and entrada[0].get("policy") == "drop",
                        "contrato punto 6: cadena input con hook input, prioridad filter y política drop: %r"
                        % A.cadenas(e))
        salida = [ch for ch in A.cadenas(e) if ch.get("hook") == "output" and ch.get("policy") == "drop"]
        self.assertEqual(salida, [], "contrato punto 6: la salida no se filtra: %r" % salida)
        self.exigir_ajena(self.e0, e, "contrato punto 6")
        nft = A.texto(e, A.CORTAFUEGOS)
        self.assertIsNotNone(nft, "contrato punto 6: falta %s" % A.CORTAFUEGOS)
        self.assertNotRegex(A.sin_comentarios_nft(nft).lower(), r"flush\s+ruleset",
                            "contrato punto 6: nunca flush ruleset")
        self.assertTrue(A.LAN in nft and A.PROMETHEUS in nft, "contrato punto 6: %s sale de red.conf (%s, %s):\n%s"
                        % (A.CORTAFUEGOS, A.LAN, A.PROMETHEUS, nft))
        uc = e["unidades"].get(A.UNIDAD_CORTAFUEGOS, {})
        self.assertEqual(uc.get("UnitFileState"), "enabled", "contrato punto 6: %s habilitada: %r"
                         % (A.UNIDAD_CORTAFUEGOS, uc))
        n0, n1 = self.e0["unidades"].get(A.NFTABLES_SERVICIO), e["unidades"].get(A.NFTABLES_SERVICIO)
        self.assertEqual((n1 or {}).get("UnitFileState"), (n0 or {}).get("UnitFileState"),
                         "ampliación del contrato (2026-12-26): nftables.service no se habilita ni se arranca")
        self.assertEqual((n1 or {}).get("ActiveState"), "inactive", "nftables.service no se arranca (su "
                                                                     "/etc/nftables.conf trae flush ruleset)")
        self.assertEqual(A.contenido(e, A.NFTABLES_CONF), A.contenido(self.e0, A.NFTABLES_CONF),
                         "%s no se toca" % A.NFTABLES_CONF)

    def test_a10_watchdog_y_journald(self):
        e = self.e1
        w, j = A.contenido(e, A.WATCHDOG), A.contenido(e, A.JOURNALD)
        self.assertIsNotNone(w, "contrato punto 7: falta %s" % A.WATCHDOG)
        self.assertIsNotNone(j, "contrato punto 7: falta %s" % A.JOURNALD)
        self.assertIn(("Manager", "RuntimeWatchdogSec", "15s"), A.secciones(w.decode()),
                      "contrato punto 7: [Manager] RuntimeWatchdogSec=15s: %r" % w)
        sj = A.secciones(j.decode())
        self.assertTrue(("Journal", "Storage", "persistent") in sj and ("Journal", "SystemMaxUse", "64M") in sj,
                        "contrato punto 7: [Journal] Storage=persistent y SystemMaxUse=64M: %r" % j)
        self.assertTrue(deploy_igual("watchdog", w) and deploy_igual("journald", j),
                        "X1: los drop-ins instalados son los ficheros de deploy/watchdog/ y deploy/journald/ "
                        "(include_str!), byte a byte")
        self.assertEqual(e["dirs"], {d: "755" for d in A.DIRS_NUEVOS},
                         "%s no existían: se crean con modo 0755 (2026-12-26): %r" % (A.DIRS_NUEVOS, e["dirs"]))
        self.assertNotEqual(e["unidades"][A.JOURNALD_SERVICIO].get("InvocationID"),
                            self.e0["unidades"][A.JOURNALD_SERVICIO].get("InvocationID"),
                            "contrato punto 7: se reinicia journald")

    def test_a11_copias(self):
        self.assertEqual(A.copias_que_faltan(self.e0, self.e1), [],
                         "contrato: cada fichero de /etc o de arranque que cambia deja su copia previa (mismos bytes) "
                         "en %s; contenido: %r" % (A.RESPALDOS, self.e1["respaldos_arbol"]))
        nuevos = sorted(self.e1["entradas_d"] - self.e0["entradas_d"] - set(A.NUEVOS_EN_D))
        self.assertEqual(nuevos, [], "contrato: la copia nunca va dentro de un directorio *.d (ni temporales ni otros "
                                     "ficheros): en los *.d de /etc y /boot solo pueden aparecer %r" % (A.NUEVOS_EN_D,))

    def test_a12_temporizador(self):
        self.exigir_armado(self.e1, "--preparar cambió sshd y nftables")
        self.exigir_pide_confirmar(self.r, "--preparar cambió sshd y nftables")


# --------------------------------------------------------------------------------------------- B


class B_ArranqueEnBoot(A.CasoT005):
    """Sin /boot/firmware: /boot/config.txt (termina en [cm4]) y /boot/cmdline.txt (el real, sin cgroup_disable)."""

    QUITADAS = (A.SOCKET_THD, "triggerhappy.service", "pigpiod.service")

    @classmethod
    def escenario(cls):
        c = cls.nuevo(firmware=False, config_txt=A.CONFIG_TXT_CM4, cmdline_txt=A.CMDLINE_REAL, root_asterisco=True,
                      quitar_unidades=cls.QUITADAS)
        cls.e0 = c.estado()
        cls.r = c.instalador(PREPARAR)
        cls.e1 = c.estado()

    def test_b01_termina_con_0(self):
        self.exigir_rc(self.r, A.RC_OK, "--preparar sin /boot/firmware y sin red.conf")

    def test_b02_config_txt_en_boot(self):
        malos = A.problemas_config(A.texto(self.e1, A.CONFIG_BOOT), A.CONFIG_TXT_CM4)
        self.assertEqual(malos, [], "contrato punto 5: sin /boot/firmware se usa %s; si la última sección no es "
                                    "[all], se añade [all] antes de las líneas nuevas:\n%s"
                         % (A.CONFIG_BOOT, A.texto(self.e1, A.CONFIG_BOOT)))

    def test_b03_cmdline_txt_real_en_boot(self):
        malos = A.problemas_cmdline(A.texto(self.e1, A.CMDLINE_BOOT))
        self.assertEqual(malos, [], "contrato punto 5: sin /boot/firmware se usa %s (el cmdline.txt real del Pi)"
                         % A.CMDLINE_BOOT)

    def test_b04_no_crea_firmware(self):
        nuevos = sorted(self.e1["boot"] - self.e0["boot"])
        self.assertEqual(nuevos, [], "contrato punto 5: no se crea /boot/firmware ni aparece nada en /boot")

    def test_b05_copias(self):
        self.assertEqual(A.copias_que_faltan(self.e0, self.e1), [],
                         "contrato: copia previa de cada fichero que cambia en %s" % A.RESPALDOS)

    def test_b06_root_con_asterisco(self):
        self.assertTrue(self.e1["shadow"].get("root", "").startswith("!"),
                        "contrato punto 1: tras passwd -l el campo de root empieza por «!» aunque fuera «*»: %r"
                        % self.e1["shadow"].get("root"))

    def test_b07_enmascara_aunque_no_existan(self):
        u = self.e1["unidades"]
        malos = ["%s: %r" % (s, u.get(s)) for s in A.ENMASCARAR if u.get(s, {}).get("LoadState") != "masked"]
        self.assertEqual(malos, [], "contrato punto 4: se enmascaran existan o no (aquí no existen %r)"
                         % (self.QUITADAS,))

    def test_b08_enmascara_el_socket_aunque_no_exista(self):
        self.assertEqual(self.e0["unidades"].get(A.SOCKET_THD, {}).get("LoadState"), "not-found",
                         "entorno: %s no existe al empezar" % A.SOCKET_THD)
        self.exigir_socket_enmascarado(self.e1, "aunque no exista")


# --------------------------------------------------------------------------------------------- C


class C_Confirmar(A.CasoT005):
    """--preparar, --confirmar, otra vez --preparar (idempotencia), --confirmar sin nada pendiente, las reglas con
    conexiones reales y la persistencia del cortafuegos."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA, control=True)
        cls.e0 = c.estado()
        cls.paso(c.instalador(PREPARAR), "el primer --preparar")
        cls.rc1 = c.instalador(CONFIRMAR)
        cls.e1 = c.estado()
        cls.paso(cls.rc1, "--preparar --confirmar")
        cls.s1 = c.instantanea()
        cls.r2 = c.instalador(PREPARAR)
        cls.s2 = c.instantanea()
        cls.e2 = c.estado()
        cls.rc3 = c.instalador(CONFIRMAR)
        cls.s3 = c.instantanea()
        cls.sondas = sondas_reglas(c)
        # Persistencia: cargar cortafuegos.nft dos veces reemplaza la tabla (no la duplica) y no toca la ajena; y la
        # unidad la vuelve a cargar si desaparece (como en un arranque).
        c.sh("nft -f %s; nft -f %s" % (A.CORTAFUEGOS, A.CORTAFUEGOS))
        cls.e4 = c.estado()
        c.sh("nft delete table inet vanaheim; systemctl restart %s" % A.UNIDAD_CORTAFUEGOS)
        cls.e5 = c.estado()
        # Un Pi preparado con la versión anterior y ya reiniciado: el servicio enmascarado y su socket habilitado, pero
        # parado.
        c.sh("systemctl unmask {0}; systemctl enable {0}; systemctl stop {0}".format(A.SOCKET_THD))
        cls.e6 = c.estado()
        cls.r7 = c.instalador(PREPARAR)
        cls.e7, cls.s7 = c.estado(), c.instantanea()
        cls.r8 = c.instalador(PREPARAR)
        cls.s8 = c.instantanea()

    def test_c01_confirmar_desarma(self):
        self.exigir_rc(self.rc1, A.RC_OK, "--preparar --confirmar con cambios pendientes")
        self.exigir_desarmado(self.e1, "tras --confirmar")
        self.assertTrue(A.contenido(self.e1, A.DROPIN_SSHD) is not None and self.e1["tabla"],
                        "contrato: --confirmar deja los cambios (el drop-in y la tabla siguen)")

    def test_c03_sin_rastro_tras_confirmar(self):
        self.exigir_sin_rastro(self.e0, self.e1, True, "tras --confirmar")
        self.exigir_sin_rastro(self.e0, self.e2, True, "tras otro --preparar sin cambios")

    def test_c02_confirmar_sin_pendiente(self):
        self.exigir_rc(self.rc3, A.RC_OK, "--preparar --confirmar sin nada pendiente")
        self.exigir_igual(self.s2, self.s3, "--confirmar sin nada pendiente")

    def test_c04_enmascara_el_socket_que_dejo_la_version_anterior(self):
        u = self.e6["unidades"]
        socket, servicio = u.get(A.SOCKET_THD, {}), u.get(A.SERVICIO_THD, {})
        self.assertEqual((servicio.get("LoadState"), socket.get("UnitFileState"), socket.get("ActiveState")),
                         ("masked", "enabled", "inactive"),
                         "entorno: el Pi de partida tiene el servicio enmascarado y el socket habilitado y parado: %r, %r"
                         % (servicio, socket))
        self.exigir_rc(self.r7, A.RC_OK, "--preparar sobre un Pi preparado con la versión anterior")
        self.exigir_socket_enmascarado(self.e7, "en un Pi preparado con la versión anterior")
        self.exigir_rc(self.r8, A.RC_OK, "la ejecución siguiente")
        self.exigir_igual(self.s7, self.s8, "la ejecución siguiente a enmascarar %s" % A.SOCKET_THD)

    def test_i01_idempotencia_codigo(self):
        self.exigir_rc(self.r2, A.RC_OK, "segunda ejecución de --preparar tras confirmar")

    def test_i02_idempotencia_todo_igual(self):
        self.exigir_igual(self.s1, self.s2, "segunda ejecución de --preparar tras confirmar (idempotencia: contenido, "
                                            "modos y mtimes, %s, cuentas, unidades, tabla nft)" % A.RESPALDOS)

    def test_i03_idempotencia_sin_temporizador(self):
        self.exigir_desarmado(self.e2, "una ejecución sin cambios en sshd ni nftables no arma ningún temporizador")

    def test_f01_reglas_efectivas(self):
        malas = {k: self.sondas[k] for k in REGLAS_ESPERADAS if REGLAS_ESPERADAS[k] != self.sondas[k]}
        self.assertEqual(malas, {}, "contrato punto 6, con conexiones reales (True = conecta): desde la LAN %s solo "
                                    "el 22; desde Prometheus %s también 9471-9476 (no el 9477); desde fuera nada salvo "
                                    "ICMP/ICMPv6; ssh por IPv6 global no; lo y respuestas a la salida sí. "
                                    "Distintas: %r; todas: %r" % (A.LAN, A.PROMETHEUS, malas, self.sondas))

    def test_f02_mdns_solo_desde_la_lan(self):
        malas = {k: self.sondas[k] for k in A.MDNS_ESPERADAS if A.MDNS_ESPERADAS[k] != self.sondas[k]}
        self.assertEqual(malas, {}, "CP-2.1 (2026-12-26), con datagramas UDP reales al puerto %d (True = la escucha del "
                                    "Pi lo recibió): desde la LAN %s llega, unicast y al grupo multicast %s; desde fuera "
                                    "(%s) no llega ni unicast ni multicast. Distintas: %r"
                         % (A.MDNS_PUERTO, A.LAN, A.MDNS_GRUPO, A.IP_FUERA, malas))

    def test_p01_cortafuegos_nft_reemplaza_la_tabla(self):
        self.assertEqual(self.e4["tabla"], self.e2["tabla"], "contrato punto 6: nft -f %s reemplaza la tabla de forma "
                                                              "atómica (dos cargas no la duplican)" % A.CORTAFUEGOS)
        self.exigir_ajena(self.e2, self.e4, "nft -f %s" % A.CORTAFUEGOS)

    def test_p02_la_unidad_la_carga(self):
        self.assertEqual(self.e5["tabla"], self.e2["tabla"], "contrato punto 6: %s carga %s (como en cada arranque)"
                         % (A.UNIDAD_CORTAFUEGOS, A.CORTAFUEGOS))
        self.exigir_ajena(self.e2, self.e5, A.UNIDAD_CORTAFUEGOS)


# --------------------------------------------------------------------------------------------- G


class G_Reiniciar(A.CasoT005):
    """Sin `memory` en cgroup.controllers (como el Pi: «cpuset cpu io pids»), la salida pide reiniciar; código 0."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo()
        rc, out = c.sh("printf '%s' > /run/prueba-t005/controladores && mount --bind /run/prueba-t005/controladores %s "
                       "&& cat %s" % (A.CONTROLADORES_PI.strip() + "\\n", A.CONTROLADORES, A.CONTROLADORES))
        if rc != 0 or "memory" in out:
            raise RuntimeError("entorno: no se pudo simular %s sin memory: %s" % (A.CONTROLADORES, out))
        cls.r = c.instalador(PREPARAR)
        cls.e1 = c.estado()

    def test_g01_pide_reiniciar(self):
        self.exigir_rc(self.r, A.RC_OK, "--preparar sin el controlador memory")
        self.exigir_palabra(self.r, "reiniciar", "contrato punto 5: sin memory en %s" % A.CONTROLADORES)
        self.assertEqual(A.problemas_cmdline(A.texto(self.e1, A.CMDLINE_FIRMWARE)), [],
                         "contrato punto 5: cmdline.txt queda con cgroup_enable=memory")


# --------------------------------------------------------------------------------------------- M


class M_RevertirAMano(A.CasoT005):
    """--revertir a mano tras un --preparar sin drop-in ni tabla previos: los dos desaparecen."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA, control=True)
        cls.e0 = c.estado()
        cls.paso(c.instalador(PREPARAR), "--preparar")
        cls.r = c.instalador(REVERTIR)
        cls.e1 = c.estado()
        cls.ssh = c.sondas([("root", "ssh", "lan", A.PI, "root"), ("fuera-22", "tcp", "fuera", A.PI, 22)])

    def test_m01_termina_con_0(self):
        self.exigir_rc(self.r, A.RC_OK, "--preparar --revertir con cambios pendientes")

    def test_m02_sshd_como_antes(self):
        self.assertIsNone(A.contenido(self.e1, A.DROPIN_SSHD), "contrato: --revertir quita el drop-in si no existía")
        self.assertEqual(self.e1["sshd"], self.e0["sshd"], "contrato: sshd -T como antes de la ejecución")
        self.assertTrue(self.ssh["root"], "contrato: --revertir recarga sshd (root vuelve a entrar con su llave)")

    def test_m03_nftables_como_antes(self):
        self.assertEqual(A.tablas(self.e1), A.tablas(self.e0), "contrato: la tabla desaparece si no existía")
        self.exigir_ajena(self.e0, self.e1, "--revertir")
        self.assertEqual(self.e1["unidades"].get(A.UNIDAD_CORTAFUEGOS, {}).get("LoadState"), "not-found",
                         "contrato: %s desaparece si no existía: %r" % (A.UNIDAD_CORTAFUEGOS,
                                                                        self.e1["unidades"].get(A.UNIDAD_CORTAFUEGOS)))
        self.assertTrue(self.ssh["fuera-22"], "sin la tabla, el 22 vuelve a estar abierto desde fuera")

    def test_m04_sin_temporizador(self):
        self.exigir_desarmado(self.e1, "tras --revertir")

    def test_m05_no_deshace_lo_demas(self):
        self.exigir_no_revertido(self.e1, "--revertir a mano")

    def test_m06_sin_rastro_tras_revertir(self):
        self.exigir_sin_rastro(self.e0, self.e1, False, "tras --revertir a mano")


# --------------------------------------------------------------------------------------------- N


class N_SinRedConf(A.CasoT005):
    """Sin /etc/vanaheim/red.conf (como el Pi hoy): el cortafuegos no se toca y la salida lo dice."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo(control=True)
        cls.e0 = c.estado()
        cls.r = c.instalador(PREPARAR)
        cls.e1 = c.estado()
        cls.sondas = c.sondas([("fuera-22", "tcp", "fuera", A.PI, 22), ("lan-9471", "tcp", "lan", A.PI, 9471)])

    def test_n01_codigo_y_aviso(self):
        self.exigir_rc(self.r, A.RC_OK, "--preparar sin red.conf")
        self.exigir_palabra(self.r, "red.conf", "contrato punto 6: sin red.conf la salida lo dice")

    def test_n02_no_toca_el_cortafuegos(self):
        self.assertEqual(A.tablas(self.e1), A.tablas(self.e0), "contrato punto 6: sin red.conf no se crea ninguna tabla")
        self.exigir_ajena(self.e0, self.e1, "sin red.conf")
        self.assertIsNone(A.contenido(self.e1, A.CORTAFUEGOS), "contrato punto 6: sin red.conf no se escribe %s"
                          % A.CORTAFUEGOS)
        self.assertEqual(self.e1["unidades"].get(A.UNIDAD_CORTAFUEGOS, {}).get("LoadState"), "not-found",
                         "contrato punto 6: sin red.conf no se instala %s" % A.UNIDAD_CORTAFUEGOS)
        self.assertEqual(self.sondas, {"fuera-22": True, "lan-9471": True}, "sin cortafuegos todo sigue abierto: %r"
                         % self.sondas)

    def test_n03_arma_por_sshd(self):
        self.exigir_armado(self.e1, "--preparar sin red.conf cambió sshd")
        self.exigir_pide_confirmar(self.r, "--preparar sin red.conf cambió sshd")


# --------------------------------------------------------------------------------------------- O


class O_CambiosDeRed(A.CasoT005):
    """Partiendo de sshd ya aplicado y confirmado: llega red.conf (solo cambia nftables), --revertir, cambio de la IP
    de Prometheus y vuelta a la tabla anterior, y dos ejecuciones sin confirmar."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo()
        cls.paso(c.instalador(PREPARAR), "--preparar sin red.conf")
        cls.paso(c.instalador(CONFIRMAR), "--confirmar")
        cls.ea = c.estado()
        c.sh(A._fichero(A.RED_CONF, A.red()))
        cls.rb = c.instalador(PREPARAR)
        cls.eb = c.estado()
        cls.paso(cls.rb, "--preparar al llegar red.conf")
        cls.rc_ = c.instalador(REVERTIR)
        cls.ec = c.estado()
        cls.paso(c.instalador(PREPARAR), "--preparar con red.conf otra vez")
        cls.paso(c.instalador(CONFIRMAR), "--confirmar de la tabla")
        cls.ed = c.estado()
        c.sh(A._fichero(A.RED_CONF, A.red(A.PROMETHEUS_2)))
        cls.re_ = c.instalador(PREPARAR)
        cls.ee = c.estado()
        cls.paso(cls.re_, "--preparar con otra IP de Prometheus")
        cls.rf = c.instalador(REVERTIR)
        cls.ef = c.estado()
        c.sh("systemctl restart %s" % A.UNIDAD_CORTAFUEGOS)
        cls.eg = c.estado()
        cls.paso(c.instalador(PREPARAR), "--preparar con la IP nueva de Prometheus")
        c.sh(A._fichero(A.RED_CONF, A.red(A.PROMETHEUS_3)))
        cls.rh = c.instalador(PREPARAR)
        cls.eh = c.estado()
        # Dos ejecuciones sin confirmar (.11 y .12) sobre la tabla confirmada (.10): se vuelve a la confirmada.
        cls.ri = c.instalador(REVERTIR)
        cls.ei = c.estado()
        c.sh("systemctl restart %s" % A.UNIDAD_CORTAFUEGOS)
        cls.ej = c.estado()

    def test_o01_solo_nftables_arma(self):
        self.exigir_rc(self.rb, A.RC_OK, "--preparar al llegar red.conf")
        self.assertTrue(self.eb["tabla"], "contrato punto 6: con red.conf se crea la tabla inet vanaheim")
        self.exigir_armado(self.eb, "un --preparar que solo cambia nftables")
        self.exigir_pide_confirmar(self.rb, "un --preparar que solo cambia nftables")
        self.assertEqual(self.eb["ficheros"].get(A.DROPIN_SSHD), self.ea["ficheros"].get(A.DROPIN_SSHD),
                         "el drop-in de sshd ya estaba bien: no se reescribe (ni contenido ni fecha)")

    def test_o02_revertir_solo_lo_de_esa_ejecucion(self):
        self.exigir_rc(self.rc_, A.RC_OK, "--preparar --revertir")
        self.assertIsNone(self.ec["tabla"], "contrato: la tabla desaparece si no existía antes de esa ejecución")
        self.assertEqual(self.ec["unidades"].get(A.UNIDAD_CORTAFUEGOS, {}).get("LoadState"), "not-found",
                         "contrato: %s desaparece si no existía" % A.UNIDAD_CORTAFUEGOS)
        self.assertEqual(self.ec["ficheros"].get(A.DROPIN_SSHD), self.ea["ficheros"].get(A.DROPIN_SSHD),
                         "contrato: --revertir deja sshd como en el último estado confirmado (esa ejecución no lo "
                         "cambió)")
        self.assertEqual({k: self.ec["sshd"].get(k) for k in A.SSHD_T}, A.SSHD_T, "sshd -T sigue con lo confirmado")
        self.exigir_desarmado(self.ec, "tras --revertir")

    def test_o03_cambio_de_prometheus(self):
        self.exigir_armado(self.ee, "un --preparar que cambia la IP de Prometheus")
        t = self.ee["tabla"] or ""
        self.assertTrue(A.PROMETHEUS_2 in t and A.PROMETHEUS not in t.replace(A.PROMETHEUS_2, ""),
                        "la tabla nueva usa la IP nueva de Prometheus:\n%s" % t)

    def test_o04_revertir_deja_la_tabla_anterior(self):
        self.exigir_rc(self.rf, A.RC_OK, "--preparar --revertir tras cambiar Prometheus")
        self.assertEqual(self.ef["tabla"], self.ed["tabla"], "contrato: la tabla vuelve a su estado anterior")

    def test_o05_y_tras_reiniciar_tambien(self):
        self.assertEqual(self.eg["tabla"], self.ed["tabla"], "contrato: tras --revertir, %s vuelve a cargar la tabla "
                                                              "anterior (como en un arranque), no la que no se confirmó"
                         % A.UNIDAD_CORTAFUEGOS)
        self.assertEqual(self.eg["unidades"].get(A.UNIDAD_CORTAFUEGOS, {}).get("UnitFileState"), "enabled",
                         "contrato: %s existía y estaba habilitada: sigue así" % A.UNIDAD_CORTAFUEGOS)

    def test_o06_a_lo_sumo_un_temporizador(self):
        self.exigir_rc(self.rh, A.RC_OK, "segundo --preparar con cambios sin confirmar el primero")
        self.exigir_armado(self.eh, "contrato: a lo sumo hay un temporizador, aunque haya dos ejecuciones sin confirmar")

    def test_o07_dos_sin_confirmar_vuelve_a_lo_confirmado(self):
        self.exigir_rc(self.ri, A.RC_OK, "--preparar --revertir tras dos ejecuciones sin confirmar")
        self.assertEqual((self.ei["tabla"], A.texto(self.ei, A.CORTAFUEGOS)), (self.ed["tabla"], A.texto(self.ed, A.CORTAFUEGOS)),
                         "CP-2.1 (2026-12-26): con dos ejecuciones sin confirmar (Prometheus %s y luego %s), --revertir "
                         "vuelve al último estado confirmado (%s), no al intermedio: la tabla y %s"
                         % (A.PROMETHEUS_2, A.PROMETHEUS_3, A.PROMETHEUS, A.CORTAFUEGOS))
        self.assertEqual(self.ej["tabla"], self.ed["tabla"], "CP-2.1: y %s vuelve a cargar la tabla confirmada"
                         % A.UNIDAD_CORTAFUEGOS)
        self.exigir_desarmado(self.ei, "tras --revertir")


# --------------------------------------------------------------------------------------------- P y U


class _Banco(A.CasoT005):
    """Casos que no pueden tocar nada. Cada caso prepara su fallo, toma la instantánea, ejecuta, la vuelve a tomar y
    deshace su fallo. Si un caso cambió algo, el siguiente usa un contenedor nuevo: cada fallo señala su causa."""

    CASOS = ()  # [(clave, preparación, deshacer o None, args)]

    @classmethod
    def escenario(cls):
        cls.res = {}
        c = None
        for clave, prep, deshacer, args in cls.CASOS:
            if c is None:
                c = cls.nuevo(red_conf=A.RED_VALIDA)
            if prep:
                rc, out = c.sh(prep)
                if rc != 0:
                    raise RuntimeError("no se pudo preparar el caso %s: %s" % (clave, out[-800:]))
            antes = c.instantanea()
            r = c.instalador(args)
            despues = c.instantanea()
            e = c.estado()
            cls.res[clave] = (r, antes, despues, e)
            if antes != despues or deshacer is None:
                c.destruir()
                c = None
            else:
                rc, out = c.sh(deshacer)
                if rc != 0:
                    raise RuntimeError("no se pudo deshacer el caso %s: %s" % (clave, out[-800:]))

    def comprobar(self, prefijo, rc, palabra):
        claves = [k for k, *_ in self.CASOS if k.startswith(prefijo)]
        self.assertTrue(claves)
        for k in claves:
            r, antes, despues, e = self.res[k]
            with self.subTest(caso=k):
                self.exigir_rc(r, rc, "caso %s" % k)
                if palabra:
                    self.exigir_palabra(r, palabra, "caso %s" % k)
                self.exigir_igual(antes, despues, "caso %s" % k)
                self.exigir_desarmado(e, "caso %s" % k)


AK = "/home/jalcala/.ssh/authorized_keys"
GUARDA = "/root/prueba-t005/guardado"


class P_Precondiciones(_Banco):
    """Código 8 sin tocar nada: cada precondición se comprueba antes de cambiar nada (contrato)."""

    CASOS = (
        [("llave-sin-usuario", "userdel -r jalcala", None, PREPARAR),
         ("llave-sin-fichero", "mv %s %s" % (AK, GUARDA), "mv %s %s" % (GUARDA, AK), PREPARAR),
         ("llave-vacia", "cp -p %s %s && : > %s" % (AK, GUARDA, AK), "cp -p %s %s" % (GUARDA, AK), PREPARAR)]
        + [("red.conf-" + k, A._fichero(A.RED_CONF, v), A._fichero(A.RED_CONF, A.RED_VALIDA), PREPARAR)
           for k, v in A.RED_INVALIDOS.items()]
        + [("sshd-t", "cp -p %s %s && printf 'DirectivaInventadaT005 si\\n' >> %s" % (A.SSHD_CONFIG, GUARDA, A.SSHD_CONFIG),
            "cp -p %s %s" % (GUARDA, A.SSHD_CONFIG), PREPARAR),
           ("nft-c", "touch %s" % A.MARCA_NFT_FALLA, "rm -f %s" % A.MARCA_NFT_FALLA, PREPARAR)]
    )

    def test_p01_llave(self):
        self.comprobar("llave-", A.RC_PRECONDICION, "llave")

    def test_p02_red_conf_invalido(self):
        self.comprobar("red.conf-", A.RC_PRECONDICION, "red.conf")

    def test_p03_sshd_t(self):
        self.comprobar("sshd-t", A.RC_PRECONDICION, "sshd")

    def test_p04_nft_c(self):
        self.comprobar("nft-c", A.RC_PRECONDICION, "nft")


class U_Uso(_Banco):
    """Código 2 sin tocar nada."""

    CASOS = tuple(("uso-%02d" % i, None, "true", list(a)) for i, a in enumerate(A.USOS_INVALIDOS))

    def test_u01_errores_de_uso(self):
        self.comprobar("uso-", A.RC_USO, None)


# --------------------------------------------------------------------------------------------- R


class R_RevertirSolo(A.CasoT005):
    """Sin confirmar, a los 120 s el temporizador revierte sshd y nftables solo (espera real); el drop-in previo
    vuelve con su contenido. Después, una nueva ejecución vuelve a aplicar y a armar."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA, dropin_previo=True, control=True)
        cls.e0 = c.estado()
        cls.r = c.instalador(PREPARAR)
        cls.e1 = c.estado()
        cls.paso(cls.r, "--preparar")
        cls.t, cls.traza = c.esperar_reversion(cls.r.inicio, A.REVERSION_NO_DESPUES + 25)
        cls.e2 = c.estado()
        cls.ssh = c.sondas([("root", "ssh", "lan", A.PI, "root"), ("fuera-22", "tcp", "fuera", A.PI, 22)])
        cls.r3 = c.instalador(PREPARAR)
        cls.e3 = c.estado()

    def test_r01_armado_y_aplicado(self):
        self.exigir_armado(self.e1, "--preparar con drop-in previo")
        self.assertTrue(self.e1["tabla"] and A.contenido(self.e1, A.DROPIN_SSHD) != A.DROPIN_PREVIO.encode(),
                        "--preparar aplica el drop-in y la tabla")

    def test_r02_copia_del_dropin_previo(self):
        self.assertIn(A.sha(A.DROPIN_PREVIO.encode()), self.e1["respaldos"],
                      "contrato: el drop-in previo deja su copia en %s: %r" % (A.RESPALDOS, self.e1["respaldos_arbol"]))

    def test_r03_se_revierte_a_los_120_s(self):
        self.assertIsNotNone(self.t, "contrato: sin confirmar, a los %d s se revierte solo; no se vio en %d s "
                                     "(t, tabla, drop-in previo): %r" % (A.PLAZO_REVERSION, A.REVERSION_NO_DESPUES,
                                                                         self.traza))
        self.assertTrue(A.REVERSION_NO_ANTES <= self.t <= A.REVERSION_NO_DESPUES,
                        "contrato: la reversión ocurre a los %d s (admitido %d a %d desde que empieza la orden); "
                        "ocurrió a los %.1f s: %r" % (A.PLAZO_REVERSION, A.REVERSION_NO_ANTES, A.REVERSION_NO_DESPUES,
                                                      self.t, self.traza))

    def test_r04_sshd_como_antes(self):
        f0, f2 = self.e0["ficheros"].get(A.DROPIN_SSHD), self.e2["ficheros"].get(A.DROPIN_SSHD)
        self.assertTrue(f2 is not None and (f2["datos"], f2["modo"]) == (f0["datos"], f0["modo"]),
                        "contrato: el drop-in vuelve a su estado anterior (contenido y modo): antes %r, después %r"
                        % (f0, f2))
        self.assertEqual(self.e2["sshd"], self.e0["sshd"], "contrato: sshd -T como antes")
        self.assertTrue(self.ssh["root"], "contrato: tras revertir se recarga sshd (root vuelve a entrar con llave)")

    def test_r05_nftables_como_antes(self):
        self.assertEqual(A.tablas(self.e2), A.tablas(self.e0), "contrato: la tabla desaparece (no existía)")
        self.exigir_ajena(self.e0, self.e2, "la reversión automática")
        self.assertEqual(self.e2["unidades"].get(A.UNIDAD_CORTAFUEGOS, {}).get("LoadState"), "not-found",
                         "contrato: %s desaparece (no existía)" % A.UNIDAD_CORTAFUEGOS)
        self.assertTrue(self.ssh["fuera-22"], "sin la tabla, el 22 vuelve a estar abierto desde fuera")
        n0, n2 = self.e0["unidades"].get(A.NFTABLES_SERVICIO), self.e2["unidades"].get(A.NFTABLES_SERVICIO)
        self.assertEqual(n2, n0, "nftables.service sigue como estaba")

    def test_r06_no_deshace_lo_demas(self):
        self.exigir_no_revertido(self.e2, "la reversión automática")
        self.exigir_desarmado(self.e2, "tras la reversión automática")

    def test_r08_sin_rastro_tras_la_reversion(self):
        self.exigir_sin_rastro(self.e0, self.e2, False, "tras la reversión automática")

    def test_r07_nueva_ejecucion_vuelve_a_armar(self):
        self.exigir_rc(self.r3, A.RC_OK, "--preparar después de una reversión automática")
        self.exigir_armado(self.e3, "--preparar después de una reversión automática")
        self.assertTrue(self.e3["tabla"], "--preparar después de una reversión vuelve a crear la tabla")


# --------------------------------------------------------------------------------------------- Q


class Q_DosEjecuciones(A.CasoT005):
    """CP-2.1 (2026-12-26): dos ejecuciones con cambios sin confirmar (la segunda cambia la IP de Prometheus), una
    tercera sin cambios y --revertir. Parte de un drop-in de sshd previo y sin tabla."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.red(), dropin_previo=True)
        cls.e0 = c.estado()
        cls.r1 = c.instalador(PREPARAR)
        cls.e1 = c.estado()
        cls.paso(cls.r1, "el primer --preparar")
        A.time.sleep(A.PAUSA_DOS_EJECUCIONES)
        c.sh(A._fichero(A.RED_CONF, A.red(A.PROMETHEUS_2)))
        cls.r2 = c.instalador(PREPARAR)
        cls.e2 = c.estado()
        cls.paso(cls.r2, "el segundo --preparar, con otra IP de Prometheus")
        A.time.sleep(A.PAUSA_SIN_CAMBIOS)
        cls.r3 = c.instalador(PREPARAR)
        cls.e3 = c.estado()
        cls.r4 = c.instalador(REVERTIR)
        cls.e4 = c.estado()
        cls.ssh = c.sondas([("root", "ssh", "lan", A.PI, "root"), ("fuera-22", "tcp", "fuera", A.PI, 22)])

    def proximo(self, e, que):
        a = A.armados(e)
        self.assertEqual(len(a), 1, "%s: tiene que haber exactamente un temporizador armado: %r" % (que, e["temporizadores"]))
        self.assertIsNotNone(a[0]["Proximo"], "%s: no se pudo leer NextElapseUSecMonotonic del temporizador: %r"
                             % (que, a[0]))
        return a[0]["Proximo"] / 1e6

    def test_q01_un_solo_temporizador(self):
        self.exigir_rc(self.r2, A.RC_OK, "segundo --preparar con cambios sin confirmar")
        self.exigir_armado(self.e2, "dos ejecuciones con cambios sin confirmar")
        self.exigir_pide_confirmar(self.r2, "el segundo --preparar cambió nftables")

    def test_q02_la_segunda_vuelve_a_contar_120_s(self):
        n1, n2 = self.proximo(self.e1, "tras el primero"), self.proximo(self.e2, "tras el segundo")
        hueco = self.r2.inicio - self.r1.inicio
        self.assertTrue(hueco - A.TOLERANCIA_REARME <= n2 - n1 <= hueco + A.TOLERANCIA_REARME,
                        "CP-2.1, decisión del evaluador (la lectura más segura): una segunda ejecución con cambios "
                        "vuelve a contar los %d s desde ella; entre las dos ejecuciones pasaron %.1f s y el disparo se "
                        "movió %.1f s" % (A.PLAZO_REVERSION, hueco, n2 - n1))

    def test_q03_sin_cambios_ni_desarma_ni_aplaza(self):
        self.exigir_rc(self.r3, A.RC_OK, "tercer --preparar, sin cambios, con algo pendiente")
        n2, n3 = self.proximo(self.e2, "tras el segundo"), self.proximo(self.e3, "tras el tercero, sin cambios")
        self.assertLessEqual(abs(n3 - n2), 2, "CP-2.1: una ejecución sin cambios no desarma la reversión ni la aplaza "
                                              "(decisión del evaluador); tras %d s de pausa, el disparo se movió %.1f s"
                              % (A.PAUSA_SIN_CAMBIOS, n3 - n2))

    def test_q04_revertir_vuelve_al_ultimo_estado_confirmado(self):
        self.exigir_rc(self.r4, A.RC_OK, "--preparar --revertir tras dos ejecuciones sin confirmar")
        f0, f4 = self.e0["ficheros"].get(A.DROPIN_SSHD), self.e4["ficheros"].get(A.DROPIN_SSHD)
        malos = []
        if f4 is None or (f4["datos"], f4["modo"]) != (f0["datos"], f0["modo"]):
            malos.append("el drop-in no vuelve al previo: %r" % (f4,))
        if self.e4["sshd"] != self.e0["sshd"]:
            malos.append("sshd -T: %r" % self.e4["sshd"])
        if self.e4["tabla"] is not None:
            malos.append("queda la tabla inet vanaheim (la de la primera o la segunda ejecución):\n%s" % self.e4["tabla"])
        if A.contenido(self.e4, A.CORTAFUEGOS) is not None:
            malos.append("queda %s" % A.CORTAFUEGOS)
        if self.e4["unidades"].get(A.UNIDAD_CORTAFUEGOS, {}).get("LoadState") != "not-found":
            malos.append("queda %s" % A.UNIDAD_CORTAFUEGOS)
        if not (self.ssh["root"] and self.ssh["fuera-22"]):
            malos.append("root no vuelve a entrar o el 22 sigue cerrado desde fuera: %r" % self.ssh)
        self.assertEqual(malos, [], "CP-2.1 (2026-12-26): con dos ejecuciones sin confirmar, la reversión vuelve al "
                                    "estado previo a la primera (el último confirmado), no al intermedio")
        self.exigir_desarmado(self.e4, "tras --revertir")

    def test_q05_sin_rastro_tras_revertir(self):
        self.exigir_sin_rastro(self.e0, self.e4, False, "tras --revertir de dos ejecuciones")


# --------------------------------------------------------------------------------------------- S y T


class S_ReinicioSinConfirmar(A.CasoT005):
    """CP-2.1 (2026-12-26): el Pi se reinicia (como un corte de luz) con cambios de sshd y nftables sin confirmar; el
    arranque los deshace como --revertir, sin esperar 120 s. Parte de un drop-in de sshd previo y sin tabla."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA, dropin_previo=True, control=True)
        cls.e0 = c.estado()
        cls.r = c.instalador(PREPARAR)
        cls.e1 = c.estado()
        cls.paso(cls.r, "--preparar")
        if len(A.armados(cls.e1)) != 1 or not cls.e1["tabla"]:
            raise RuntimeError("--preparar tenía que dejar los cambios pendientes y el temporizador armado antes del "
                               "reinicio (a12): %r" % cls.e1["temporizadores"])
        c.reiniciar()
        cls.e2 = c.estado()
        cls.ssh = c.sondas([("root", "ssh", "lan", A.PI, "root"), ("jalcala", "ssh", "lan", A.PI, "jalcala"),
                            ("fuera-22", "tcp", "fuera", A.PI, 22)])
        cls.s2 = c.instantanea()
        cls.rc_ = c.instalador(CONFIRMAR)
        cls.s3 = c.instantanea()

    def test_s01_sshd_como_antes(self):
        f0, f2 = self.e0["ficheros"].get(A.DROPIN_SSHD), self.e2["ficheros"].get(A.DROPIN_SSHD)
        self.assertTrue(f2 is not None and (f2["datos"], f2["modo"]) == (f0["datos"], f0["modo"]),
                        "CP-2.1: tras un reinicio sin confirmar, el drop-in vuelve a su estado anterior (contenido y "
                        "modo): antes %r, después %r" % (f0, f2))
        self.assertEqual(self.e2["sshd"], self.e0["sshd"], "CP-2.1: sshd -T como antes")
        self.assertTrue(self.ssh["root"], "CP-2.1: root vuelve a entrar por ssh con su llave, como al principio")

    def test_s02_nftables_como_antes(self):
        self.assertIsNone(self.e2["tabla"], "CP-2.1: tras un reinicio sin confirmar, la tabla inet vanaheim no está (no "
                                            "existía antes); %s la habría cargado al arrancar:\n%s"
                          % (A.UNIDAD_CORTAFUEGOS, self.e2["tabla"]))
        self.assertIsNone(A.contenido(self.e2, A.CORTAFUEGOS), "CP-2.1: %s vuelve a no existir" % A.CORTAFUEGOS)
        self.assertEqual(self.e2["unidades"].get(A.UNIDAD_CORTAFUEGOS, {}).get("LoadState"), "not-found",
                         "CP-2.1: %s vuelve a no existir: %r" % (A.UNIDAD_CORTAFUEGOS,
                                                                 self.e2["unidades"].get(A.UNIDAD_CORTAFUEGOS)))
        self.assertTrue(self.ssh["fuera-22"], "sin la tabla, el 22 vuelve a estar abierto desde fuera")

    def test_s03_nada_pendiente(self):
        self.exigir_desarmado(self.e2, "tras un reinicio sin confirmar")
        self.exigir_sin_rastro(self.e0, self.e2, False, "tras la reversión al arrancar")
        self.exigir_rc(self.rc_, A.RC_OK, "--preparar --confirmar tras la reversión al arrancar")
        self.exigir_igual(self.s2, self.s3, "CP-2.1: tras la reversión al arrancar no queda nada pendiente: "
                                            "--confirmar no tiene nada que hacer")

    def test_s04_arranque_limpio(self):
        self.exigir_arranque_limpio(self.e0, self.e2, "reinicio con cambios sin confirmar")
        self.assertTrue(self.ssh["jalcala"], "CP-2.1: la reversión no impide que arranque ssh (jalcala entra)")

    def test_s05_no_deshace_lo_demas(self):
        self.exigir_no_revertido(self.e2, "la reversión al arrancar")


class T_ReinicioConfirmado(A.CasoT005):
    """CP-2.1 (2026-12-26): tras --confirmar, un reinicio (como un corte de luz) lo conserva todo: el drop-in y la
    tabla, que carga vanaheim-cortafuegos.service al arrancar."""

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA, control=True)
        cls.e0 = c.estado()
        cls.paso(c.instalador(PREPARAR), "--preparar")
        cls.paso(c.instalador(CONFIRMAR), "--preparar --confirmar")
        cls.e1 = c.estado()
        _rc, desde = c.sh("sleep 1; date +%s")
        c.reiniciar()
        cls.e2 = c.estado()
        cls.errores = c.errores_del_diario(int(desde), A.SOCKET_THD, A.SERVICIO_THD)
        cls.sondas = c.sondas([("root", "ssh", "lan", A.PI, "root"), ("jalcala", "ssh", "lan", A.PI, "jalcala"),
                               ("lan-22", "tcp", "lan", A.PI, 22), ("fuera-22", "tcp", "fuera", A.PI, 22),
                               ("prom-9471", "tcp", "prom", A.PI, 9471)] + list(A.SONDAS_MDNS))

    def test_t01_sshd_se_conserva(self):
        self.assertEqual(A.contenido(self.e2, A.DROPIN_SSHD), A.contenido(self.e1, A.DROPIN_SSHD),
                         "CP-2.1: tras --confirmar y un reinicio, el drop-in sigue puesto")
        self.assertEqual({k: self.e2["sshd"].get(k) for k in A.SSHD_T}, A.SSHD_T, "sshd -T sigue con lo confirmado")
        self.assertEqual((self.sondas["root"], self.sondas["jalcala"]), (False, True),
                         "tras el reinicio root sigue sin entrar por ssh y jalcala entra: %r" % self.sondas)

    def test_t02_la_tabla_vuelve_al_arrancar(self):
        self.assertEqual(self.e2["tabla"], self.e1["tabla"], "CP-2.1: tras --confirmar y un reinicio, %s carga la "
                                                              "tabla confirmada" % A.UNIDAD_CORTAFUEGOS)
        self.assertEqual(self.e2["unidades"].get(A.UNIDAD_CORTAFUEGOS, {}).get("UnitFileState"), "enabled",
                         "%s sigue habilitada" % A.UNIDAD_CORTAFUEGOS)
        esperadas = dict({"lan-22": True, "fuera-22": False, "prom-9471": True}, **A.MDNS_ESPERADAS)
        malas = {k: self.sondas[k] for k in esperadas if esperadas[k] != self.sondas[k]}
        self.assertEqual(malas, {}, "tras el reinicio las reglas siguen en vigor (también mDNS solo desde la LAN): %r"
                         % malas)

    def test_t03_arranque_limpio_y_nada_pendiente(self):
        self.exigir_arranque_limpio(self.e0, self.e2, "reinicio tras --confirmar")
        self.exigir_desarmado(self.e2, "reinicio tras --confirmar")
        self.exigir_sin_rastro(self.e0, self.e2, True, "reinicio tras --confirmar")

    def test_t04_arranque_sin_errores_de_triggerhappy(self):
        self.assertEqual(self.errores, [], "contrato punto 4 (ampliación del 2026-12-26): tras --preparar, un arranque no "
                                           "deja errores de %s ni de su servicio en el diario" % A.SOCKET_THD)
        self.exigir_socket_enmascarado(self.e2, "tras reiniciar")


if __name__ == "__main__":
    import unittest
    unittest.main()

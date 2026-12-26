"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-005 (HIG-280): ssh por IPv6 de enlace
local.

Pedido por Jeremi el 2026-12-26; pruebas validadas por él ese mismo día (CP-2.1). El oráculo sale de ADR-0003 1.0.3, punto 4:
22/tcp también desde fe80::/10, porque nodepi.local se resuelve a una de esas direcciones y, con el 22 descartado en
silencio, ssh tardaba unos 20 s en pasar a IPv4. Lo demás por IPv6 sigue cerrado.

- I1_SshPorEnlaceLocal: las reglas con conexiones reales. Antes, sin cortafuegos, todas las sondas conectan.
- I2_Actualizar: un Pi preparado y confirmado con las reglas anteriores pasa a las nuevas. El instalador anterior es el
  del mismo árbol, compilado sin las reglas que aceptan el 22 por IPv6: el estado previo lo deja él, y la prueba no fija
  qué guarda.

Corren a la vez que los demás escenarios, como los de prueba_t005_fallos.py. VANAHEIM_SIN_DOCKER=1 las omite con un skip
explícito.
"""

import unittest

import apoyo_t005 as A

PREPARAR = ["--preparar"]
CONFIRMAR = ["--preparar", "--confirmar"]
ADR = "ADR-0003 1.0.3"
#: Puertos cerrados por IPv6: uno que Prometheus sí tiene abierto por IPv4 y otro sin ninguna regla.
CERRADOS = (9471, 9477)


def load_tests(_loader, pruebas, _patron):
    A.registrar_paralelos(pruebas)
    return pruebas


def tearDownModule():
    A.destruir_entorno()


class I1_SshPorEnlaceLocal(A.CasoFallo):
    """Un --preparar normal y las conexiones por IPv6 desde la LAN."""

    DURA = 30

    @classmethod
    def sondas_(cls, c):
        local = A.PI_LOCAL + "%e0"
        # La de origen global a la dirección de enlace local distingue una regla por origen de una por destino.
        lista = [("local-22", "tcp6", "lan", local, 22),
                 ("global-22", "tcp6", "lan", A.PI6, 22),
                 ("origen-global-22", "tcp6-origen", "lan", local, (22, A.NS["lan"][2]))]
        lista += [("local-%d" % p, "tcp6", "lan", local, p) for p in CERRADOS]
        lista += [("global-%d" % p, "tcp6", "lan", A.PI6, p) for p in CERRADOS]
        return c.sondas(lista)

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA)
        # Las escuchas de siempre son IPv4: sin otras por IPv6, «no conecta» no diría nada del cortafuegos.
        c.exigir_sh("".join("systemd-run --quiet --unit=prueba-t005-seis-%d /usr/bin/socat "
                            "TCP6-LISTEN:%d,ipv6only=1,reuseaddr,fork /dev/null\n" % (p, p) for p in CERRADOS)
                    + "for i in $(seq 1 50); do [ $(ss -6 -ltn | grep -cE ':(%s) ') -ge %d ] && exit 0; sleep 0.2; done; "
                      "exit 1\n" % ("|".join(str(p) for p in CERRADOS), len(CERRADOS)), "no escuchan los puertos IPv6")
        antes, (entra, t) = cls.sondas_(c), c.ssh_local()
        if not all(antes.values()) or not entra or t > A.SSH_SIN_ESPERA:
            raise RuntimeError("entorno: sin cortafuegos tiene que conectar todo, y ssh en menos de %d s: %r; ssh %r en "
                               "%.1f s" % (A.SSH_SIN_ESPERA, antes, entra, t))
        cls.r = c.instalador(PREPARAR)
        cls.paso(cls.r, "--preparar")
        cls.sondas = cls.sondas_(c)
        cls.entra, cls.t = c.ssh_local()

    def test_l01_ssh_por_enlace_local(self):
        self.assertTrue(self.entra and self.sondas["local-22"],
                        "%s: un equipo de la LAN entra por ssh a la dirección IPv6 de enlace local del Pi (ssh real: %r; "
                        "22/tcp: %r)" % (ADR, self.entra, self.sondas["local-22"]))
        self.assertLessEqual(self.t, A.SSH_SIN_ESPERA, "%s: y sin espera apreciable" % ADR)

    def test_l02_lo_demas_por_ipv6_sigue_cerrado(self):
        abiertos = sorted(k for k, v in self.sondas.items() if v and k != "local-22")
        self.assertEqual(abiertos, [], "%s: por IPv6 solo se abre el 22, y solo desde una dirección de enlace local "
                                       "(fe80::/10): ni desde una global ni otro puerto" % ADR)


class I2_Actualizar(A.CasoFallo):
    """Un Pi ya preparado y confirmado con las reglas anteriores: --preparar pone las nuevas, sin confirmar vuelven las
    anteriores y al confirmar quedan."""

    DURA = 175

    @classmethod
    def escenario(cls):
        c = cls.nuevo(red_conf=A.RED_VALIDA)
        c.poner_instalador(A.previo(cls.binario))
        cls.paso(c.instalador(PREPARAR), "--preparar con las reglas anteriores")
        cls.paso(c.instalador(CONFIRMAR), "--confirmar con las reglas anteriores")
        cls.e0, cls.s0 = c.estado(), c.ssh_local()[0]
        if not cls.e0["tabla"] or A.armados(cls.e0) or cls.s0:
            raise RuntimeError("entorno: el Pi de partida tiene que tener las reglas anteriores confirmadas, sin ssh por "
                               "enlace local: %r, ssh %r" % (cls.e0["tabla"], cls.s0))
        c.poner_instalador(cls.binario)
        cls.r1 = c.instalador(PREPARAR)
        cls.e1, cls.s1 = c.estado(), c.ssh_local()[0]
        cls.t = None
        if cls.r1.rc != 0 or cls.e1["tabla"] == cls.e0["tabla"]:
            return  # No hay cambio que revertir ni que confirmar: las pruebas lo dicen.
        cls.t, cls.e2, cls.malos = c.esperar_recuperado(cls.e0, cls.r1.inicio, A.REVERSION_NO_DESPUES)
        cls.s2 = c.ssh_local()[0]
        cls.r3 = c.instalador(PREPARAR)
        cls.r4 = c.instalador(CONFIRMAR)
        # Como en un arranque: la unidad carga lo que quedó en disco.
        c.exigir_sh("nft.real delete table inet vanaheim; systemctl restart %s" % A.UNIDAD_CORTAFUEGOS,
                    "no se pudo reiniciar la unidad del cortafuegos")
        cls.e4, cls.s4 = c.estado(), c.ssh_local()[0]

    def cambiaron(self):
        self.exigir_rc(self.r1, A.RC_OK, "--preparar sobre las reglas anteriores")
        self.assertNotEqual(self.e1["tabla"], self.e0["tabla"], "%s: --preparar cambia las reglas anteriores por las "
                                                                "nuevas, con el 22 desde fe80::/10" % ADR)

    def test_l03_cambia_las_reglas_y_arma(self):
        self.cambiaron()
        self.assertTrue(self.s1, "%s: con las reglas nuevas se entra por ssh por enlace local" % ADR)
        self.exigir_armado(self.e1, "actualizar las reglas")
        self.exigir_pide_confirmar(self.r1, "actualizar las reglas")

    def test_l04_sin_confirmar_vuelven_las_anteriores(self):
        self.cambiaron()
        self.assertIsNotNone(self.t, "sin confirmar, como mucho a los %d s vuelven las reglas anteriores, en la tabla y en "
                                     "el disco, sin nada pendiente: %s" % (A.REVERSION_NO_DESPUES, "; ".join(self.malos)))
        self.assertFalse(self.s2, "con las reglas anteriores no se entra por enlace local")

    def test_l05_al_confirmar_quedan_las_nuevas(self):
        self.cambiaron()
        self.exigir_rc(self.r3, A.RC_OK, "--preparar otra vez")
        self.exigir_rc(self.r4, A.RC_OK, "--preparar --confirmar")
        self.assertEqual(self.e4["tabla"], self.e1["tabla"], "confirmadas, quedan las reglas nuevas, también al volver a "
                                                             "cargarlas %s" % A.UNIDAD_CORTAFUEGOS)
        self.exigir_desarmado(self.e4, "tras confirmar las reglas nuevas")
        self.assertTrue(self.s4, "y se entra por ssh por enlace local")


if __name__ == "__main__":
    unittest.main()

"""T-011 (HIG-284) · el binario bajo `deploy/systemd/vanaheimd.service`, sin tocarla, con systemd 252 como PID 1.

Oráculo: definición de hecho de T-011 («el sondeo funciona con la unidad vanaheimd.service tal como está, sin capacidades
nuevas»), AC-006 y AC-014. Aquí los pings los contesta el kernel, no el banco: midgard, internet_1 e internet_2 están;
nidavellir, no.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t011 as A  # noqa: E402

CONTESTAN = tuple(d for d in A.DESTINOS if d != "nidavellir")


class U10_Unidad(A.CasoBinario):

    def setUp(self):
        super().setUp()
        self.u = self.unidad()
        self.contexto = "%s\narranque: %s\n%s" % (self.u["show"], self.u["arranque"], "\n".join(self.u["registro"][-20:]))

    def test_u11_la_unidad_es_la_publicada_y_sigue_en_marcha(self):
        self.assertTrue(self.u["igual"], "entorno: la unidad que corre no es deploy/systemd/vanaheimd.service")
        self.assertEqual((self.u["show"]["ActiveState"], self.u["show"]["NRestarts"], self.u["show"]["DropInPaths"]),
                         ("active", "0", ""), "se esperaba activa, sin reinicios y sin añadidos.\n" + self.contexto)

    def test_u12_sin_root_y_sin_capacidades(self):
        i = self.u["identidad"]
        self.assertIn("Uid", i, "el servicio no está en marcha.\n" + self.contexto)
        self.assertNotEqual(self.u["uid"], "0")
        self.assertEqual(i["Uid"], [self.u["uid"]] * 4, "corre como vanaheim")
        self.assertEqual({k: v for k, v in i.items() if k.startswith("Cap") and int(v[0], 16)}, {}, "capacidades")

    def test_u13_ping_dns_y_nornas_de_verdad(self):
        for cuando, m in zip(("a los 5 s", "a los 27 s"), self.u["muestras"]):
            self.assertIsNotNone(m, self.contexto)
            self.assertEqual((m.error, m.estado), (None, 200), "/metrics %s.\n%s" % (cuando, self.contexto))
            self.metricas_bien_formadas(m, "unidad")
            for d in CONTESTAN:
                self.assertEqual(m.arriba(d), 1, "%s %s: contesta y no sale arriba.\n%s" % (d, cuando, self.contexto))
                self.assertTrue(0 <= m.rtt(d) < 1, "latencia de %s: %r" % (d, m.rtt(d)))
        primera, segunda = self.u["muestras"]
        self.assertEqual((primera.arriba("nidavellir"), segunda.arriba("nidavellir")), (None, 0),
                         "nidavellir no contesta: desconocido al principio y caído tras el tercer sondeo.\n" + self.contexto)
        self.assertIsNotNone(segunda.edad, "el resumen no llega con la unidad real.\n" + self.contexto)
        self.assertLess(segunda.valor("process_resident_memory_bytes"), A.MEMORIA_MAXIMA)

    def test_u14_registro_en_el_journal(self):
        self.assertFalse(self.u["fuga"], "el token sale en el journal")
        visto = {d: [] for d in A.DESTINOS}
        for linea in self.u["registro"]:
            m = A.RE_SONDEO.match(linea)
            if m and m.group(2) != "desconocido":
                visto[m.group(1)].append(m.group(2))
            otra = A.RE_METRICAS.match(linea) or A.RE_SOCKET.match(linea) or A.T10.RE_LINEA.match(linea)
            self.assertTrue(m or otra, "línea que no se espera: %r" % linea)
        self.assertEqual(visto, dict({d: ["arriba"] for d in CONTESTAN}, nidavellir=["caido"]), self.contexto)
        self.assertIn("metricas: estado=escuchando", "\n".join(self.u["registro"]), self.contexto)


if __name__ == "__main__":
    unittest.main()

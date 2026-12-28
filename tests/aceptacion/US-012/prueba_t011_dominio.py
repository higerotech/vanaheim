"""T-011 (HIG-284) · AC-124: la histéresis en `dominio::sondeo`, sin esperar al reloj.

Oráculo: AC-124 (caído tras 3 fallos seguidos, recuperado tras 1 bueno), su obligación de prueba (fronteras de 2, 3 y 4
fallos) y ADR-0006, «Caído o recuperado» y «Último contacto». `A.modelo` es la transcripción de esas reglas.
"""

import itertools
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t011 as A  # noqa: E402

S = 1_000_000_000  # nanosegundos


def anotar(patron, desde=0, cada=10 * S):
    return ["A %d %d" % (desde + i * cada, x == "B") for i, x in enumerate(patron)]


class H10_Dominio(A.CasoDominio):

    def estados(self, patron):
        return [e for e, _u in self.sonda(["N"] + anotar(patron))[1:]]

    def exigir(self, casos):
        for patron, esperado in casos:
            with self.subTest(sondeos=patron):
                self.assertEqual(self.estados(patron), esperado, "estados tras cada sondeo de %s" % patron)

    def test_h01_arranca_desconocido_y_sin_contacto(self):
        self.assertEqual(self.sonda(["N"]), [("desconocido", None)])

    def test_h02_fronteras_de_2_3_y_4_fallos_estando_arriba(self):
        self.exigir([("BFF", ["arriba"] * 3), ("BFFF", ["arriba"] * 3 + ["caido"]),
                     ("BFFFF", ["arriba"] * 3 + ["caido"] * 2)])

    def test_h03_fronteras_de_2_3_y_4_fallos_al_arrancar(self):
        self.exigir([("F", ["desconocido"]), ("FF", ["desconocido"] * 2), ("FFF", ["desconocido"] * 2 + ["caido"]),
                     ("FFFF", ["desconocido"] * 2 + ["caido"] * 2)])

    def test_h04_un_bueno_basta_para_estar_arriba(self):
        self.exigir([("B", ["arriba"]), ("FFB", ["desconocido"] * 2 + ["arriba"]),
                     ("FFFB", ["desconocido"] * 2 + ["caido", "arriba"]), ("F" * 9 + "B", ["desconocido"] * 2 + ["caido"] * 7 + ["arriba"])])

    def test_h05_los_fallos_tienen_que_ser_seguidos(self):
        self.exigir([("BFFBFFBFF", ["arriba"] * 9), ("BFBFBFBF", ["arriba"] * 8),
                     # Recién recuperado hacen falta otra vez 3.
                     ("FFFBFFF", ["desconocido"] * 2 + ["caido", "arriba", "arriba", "arriba", "caido"])])

    def test_h06_ultimo_contacto_es_el_del_ultimo_bueno(self):
        t = [7 * S + 1, 17 * S + 2, 27 * S + 3, 37 * S + 4, 47 * S + 5, 57 * S + 6]
        visto = self.sonda(["N"] + ["A %d %d" % (x, b) for x, b in zip(t, (0, 1, 0, 0, 0, 1))])
        self.assertEqual([u for _e, u in visto], [None, None, t[1], t[1], t[1], t[1], t[5]],
                         "último contacto tras: nada, F, B, F, F, F (caído) y B")

    def test_h07_un_contacto_en_el_instante_cero_no_es_nunca(self):
        self.assertEqual(self.sonda(["N", "A 0 1", "A %d 0" % S]), [("desconocido", None), ("arriba", 0), ("arriba", 0)])

    def test_h08_caido_mucho_tiempo_sigue_caido(self):
        # 70 000 fallos son 8 días: un contador de 8 o de 16 bits se desborda antes.
        visto = self.sonda(["N", "A 0 1", "M %d 300" % S, "M %d 70000" % (2 * S), "A %d 1" % (3 * S)])
        self.assertEqual(visto[2:], [("caido", 0), ("caido", 0), ("arriba", 3 * S)])

    def test_h09_todas_las_secuencias_de_hasta_8_sondeos(self):
        patrones = ["".join(p) for p in itertools.product("BF", repeat=8)]
        visto = self.sonda([x for p in patrones for x in ["N"] + anotar(p)])
        for i, p in enumerate(patrones):
            self.assertEqual([e for e, _u in visto[9 * i + 1:9 * i + 9]], A.modelo(p), "estados tras cada sondeo de " + p)

    def test_h10_secuencias_al_azar_contra_las_reglas(self):
        """200 secuencias de 60 (semilla fija), con el estado y el último contacto."""
        azar = random.Random(284)
        ordenes, esperado, patrones = [], [], []
        for _ in range(200):
            malos = azar.choice((0.3, 0.6, 0.8))
            p = "".join("F" if azar.random() < malos else "B" for _ in range(60))
            t, ultimo = azar.randrange(10**6) * S, None
            ordenes.append("N")
            esperado.append(("desconocido", None))
            patrones.append("")
            for i, (x, e) in enumerate(zip(p, A.modelo(p))):
                t += azar.choice((1, 10 * S, 10 * S + 1, 12 * S))
                ultimo = t if x == "B" else ultimo
                ordenes.append("A %d %d" % (t, x == "B"))
                esperado.append((e, ultimo))
                patrones.append(p[:i + 1])
        for v, e, p in zip(self.sonda(ordenes), esperado, patrones, strict=True):
            self.assertEqual(v, e, "tras los sondeos " + p)


if __name__ == "__main__":
    unittest.main()

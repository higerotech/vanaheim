"""T-021 (HIG-295) · nivel 1 (estático): los ejemplos cumplen los contratos, no hay datos reales, y la lectura de la pantalla lee bien.

Oráculo: hlidskjalf-resumen-v2.schema.json (copia en ../US-011/ejemplos), ipc-v1.schema.json y AGENTS.md.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t021 as B  # noqa: E402
import prueba_t021_nodos  # noqa: E402,F401  (registran sus resúmenes, que mira e22)
import prueba_t021_red  # noqa: E402,F401
import prueba_t021_sitio  # noqa: E402,F401

A = B.A
DE_DOCUMENTACION = ("192.0.2.", "198.51.100.", "203.0.113.", "127.", "0.0.0.0")


def pintada(*trozos, ancho=60):
    """Una pantalla de cuatro bloques con esas líneas en NODOS Y SERVICIOS."""
    t = A.Terminal(ancho, 14)
    lineas = ["NORMAL", " RED", " ● wan1  sí  0,4 %  200 ms  12", " NODOS Y SERVICIOS"] + list(trozos)
    for f, x in enumerate(lineas + [" ALERTAS", " SENSORES", "pie"]):
        t.escribir(("\x1b[%d;1H%s\x1b[0m" % (f + 1, x)).encode())
    return A.Vista(t, 0)


class E_Oraculo(unittest.TestCase):

    def test_e21_sin_direcciones_reales(self):
        for f in os.listdir(B.AQUI):
            if "t021" in f and f.endswith(".py"):
                texto = A.leer(os.path.join(B.AQUI, f))
                self.assertEqual([x for x in A.T11.RE_IPV4.findall(texto) if not x.startswith(DE_DOCUMENTACION)], [], f)
                self.assertEqual(A.T1.RE_MAC.findall(texto), [], f)

    def test_e22_los_resumenes_cumplen_el_esquema(self):
        """Los que Vör va a recibir de verdad. Los de `libre` lo incumplen a propósito."""
        self.assertGreater(len(B.CONFORMES), 80)
        for r in B.CONFORMES:
            self.assertEqual(B.errores_del_resumen(r), [])
            d = A.objeto("NORMAL", res=r)
            self.assertEqual(A.T12.errores_de_contrato(d), [])
            self.assertLessEqual(len(A.linea(d)), A.T12.MENSAJE_MAXIMO)
        self.assertNotEqual(B.errores_del_resumen(B.sin_los_nuevos(B.casa())), [], "el validador no ve que faltan los campos nuevos")

    def test_e23_los_colores(self):
        for color, esperado in ((31, B.ROJO), (91, B.ROJO), (33, B.AMBAR), (93, B.AMBAR), (32, B.VERDE), (92, B.VERDE), ((5, 9), B.ROJO), ((5, 11), B.AMBAR),
                                ((5, 214), B.AMBAR), ((5, 196), B.ROJO), ((2, 255, 176, 0), B.AMBAR), ((2, 230, 60, 50), B.ROJO), ((2, 70, 180, 90), B.VERDE),
                                (90, None), (37, None), (36, None), (34, None), ((5, 240), None), (None, None)):
            self.assertEqual(B.tono((frozenset(), color, None)), esperado, color)
        self.assertEqual(B.tono((frozenset(), 30, 41)), B.ROJO)

    def test_e24_la_lectura_de_un_nodo(self):
        v = pintada("  NODO        CPU  RAM", " ▲ midgard   46 %  37,2 %  \x1b[33m84 °C\x1b[0m", "     22 de 23 · hace 9 h", "     motor", "   nidavellir —")
        self.assertEqual(B.nodos_a_la_vista(v), ["midgard", "nidavellir"])
        t = B.tramo(v, "midgard")
        self.assertIn("motor", t.texto)
        self.assertNotIn("nidavellir", t.texto)
        self.assertEqual([t.renglon(t.texto.index(x)) for x in ("midgard", "22 de", "motor")], [0, 1, 2])
        self.assertEqual((B.cifra(t, 46) is None, B.cifra(t, 37.24) is None, B.cifra(t, 38.2), B.cifra(t, 4)), (False, False, None, None))
        self.assertEqual(t.tonos(*B.cifra(t, 84)), {B.AMBAR})
        self.assertEqual((t.tonos(*B.cifra(t, 46)), B.cabeza(t, "midgard")), (set(), set()))
        self.assertIsNotNone(B.edad(t, 9 * B.HORA + 3599))
        self.assertIsNone(B.edad(t, 10 * B.HORA))
        self.assertIsNone(B.tramo(v, "vanaheim"))
        w = B.fila_wan(v, "wan1")
        self.assertEqual([B.cifra(w, x) is not None for x in (0.4, 200, 12, 201)], [True, True, True, False])
        self.assertIsNone(B.fila_wan(v, "wan"))


if __name__ == "__main__":
    unittest.main()

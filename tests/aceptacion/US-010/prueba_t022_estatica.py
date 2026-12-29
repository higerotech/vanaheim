"""T-022 (HIG-296) · nivel 1 (estático): los ejemplos cumplen los contratos, no hay datos reales, y la lectura de ALERTAS lee bien.

Oráculo: hlidskjalf-resumen-v2.schema.json (copia en ../US-011/ejemplos), ipc-v1.schema.json y AGENTS.md.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t022 as C  # noqa: E402
import prueba_t022_alertas  # noqa: E402,F401  (registran sus resúmenes, que mira e32)
import prueba_t022_sitio  # noqa: E402,F401
import prueba_t022_tiempo  # noqa: E402,F401
from apoyo_t022 import ALERTAS, AMBAR, HORA, ROJO, aviso, critico, incidente, silenciada  # noqa: E402

A, B = C.A, C.B
DE_DOCUMENTACION = ("192.0.2.", "198.51.100.", "203.0.113.", "127.", "0.0.0.0")

LISTA = [critico("motor", "Contenedor caído del todo", hace=2 * HORA, host="nidavellir", mas=2), incidente("hive", "Objetivo agotado", hace=3 * HORA),
         aviso("pago", "Vence pronto", hace=HORA), silenciada("correo", "Cola atascada", queda=5 * HORA)]
PANTALLA = (" ■ motor  nidavellir Contenedor   hace 2 h", "          caído del todo (+2)", " ▲ hive   Objetivo agotado    hace 3 h", "   pago   Vence pronto        hace 1 h",
            " Silenciadas y en observación", "   correo Cola atascada     quedan 5 h", "\x1b[33m+4 más")


def pintada(lineas, titulo=" ALERTAS", ancho=60):
    t = A.Terminal(ancho, 9 + len(lineas))
    todas = ["NORMAL", " RED", " wan1", " NODOS Y SERVICIOS", " midgard", titulo] + list(lineas) + [" SENSORES", " sin sensores dados de alta", "pie"]
    for i, x in enumerate(todas):
        color = {"■": "\x1b[31m", "▲": "\x1b[33m"}.get(x.strip()[:1], "")
        t.escribir(("\x1b[%d;1H%s%s\x1b[0m" % (i + 1, color, x)).encode())
    return A.Vista(t, 0)


class E_Oraculo(unittest.TestCase):

    def test_e31_sin_direcciones_reales(self):
        for f in os.listdir(C.AQUI):
            if "t022" in f and f.endswith(".py"):
                texto = A.leer(os.path.join(C.AQUI, f))
                self.assertEqual([x for x in A.T11.RE_IPV4.findall(texto) if not x.startswith(DE_DOCUMENTACION)], [], f)
                self.assertEqual(A.T1.RE_MAC.findall(texto), [], f)

    def test_e32_los_resumenes_cumplen_el_esquema(self):
        """Los que Vör va a recibir de verdad. Los de `libre` lo incumplen a propósito."""
        self.assertGreater(len(B.CONFORMES), 150)
        for r in B.CONFORMES:
            self.assertEqual(B.errores_del_resumen(r), [])
            d = A.objeto("NORMAL", res=r)
            self.assertEqual(A.T12.errores_de_contrato(d), [])
            self.assertLessEqual(len(A.linea(d)), A.T12.MENSAJE_MAXIMO)

    def lee(self, lineas, cosas=LISTA, que="entrada", **mas):
        """Pasa las comprobaciones de verdad por una pantalla pintada a mano."""
        prueba = C.ConVor()
        lee = prueba.leer(pintada(lineas), cosas, todas=False)
        if que == "orden":
            prueba.ordenadas(lee)
        else:
            for c in lee.vistas:
                prueba.entrada(lee, c, **mas)
        return lee

    def test_e33_la_lectura_de_las_entradas(self):
        lee = self.lee(PANTALLA)
        self.lee(PANTALLA, que="orden")
        self.assertEqual([c.id for c in lee.vistas], ["motor", "hive", "pago", "correo"])
        self.assertEqual([lee.lineas[c] for c in LISTA], [2, 1, 1, 1])
        self.assertEqual((lee.resto, lee.color_resto, lee.rotulo), (4, AMBAR, 4))
        self.assertEqual((lee.textos[LISTA[0]].tonos(), lee.textos[LISTA[1]].tonos()), ({ROJO}, {AMBAR}))
        self.lee((" ■ nidavellir/motor Contenedor caído del todo · +2 · 2 h",) + PANTALLA[2:])  # el host delante, y todo en una línea

    def test_e34_lo_que_tiene_que_rechazar(self):
        """Cada una con un solo defecto: si alguna pasara, la comprobación no miraría nada."""
        malas = {
            "sin host": (0, " ■ motor  Contenedor   hace 2 h"), "otra antigüedad": (0, " ■ motor  nidavellir Contenedor   hace 4 h"),
            "sin color": (2, "   hive   Objetivo agotado    hace 3 h"), "un aviso en ámbar": (3, " ▲ pago   Vence pronto        hace 1 h"),
            "otra cuenta": (1, "          caído del todo (+3)"), "sin cuenta": (1, "          caído del todo"), "una palabra partida": (2, " ▲ hive   Objetivo agota do   hace 3 h"),
            "falta una palabra": (2, " ▲ hive   Objetivo            hace 3 h"), "lo que queda, como si hubiera pasado": (5, "   correo Cola atascada     hace 5 h"),
            "otro plazo": (5, "   correo Cola atascada     quedan 7 h")}
        for que, (i, linea) in malas.items():
            with self.subTest(que), self.assertRaises(AssertionError):
                self.lee(PANTALLA[:i] + (linea,) + PANTALLA[i + 1:])
        for que, lineas in (("al revés", (PANTALLA[2],) + PANTALLA[:2] + PANTALLA[3:]), ("sin rótulo", PANTALLA[:4] + PANTALLA[5:]),
                            ("el aviso, aparte", PANTALLA[:3] + (PANTALLA[4], PANTALLA[3]) + PANTALLA[5:])):
            with self.subTest(que), self.assertRaises(AssertionError):
                self.lee(lineas, que="orden")
        # Cortado: por una palabra entera y con «…».
        self.assertFalse(C.ConVor().entrada(self.lee((" ▲ hive   Objetivo…    hace 3 h",), LISTA[1:2], entero=False), LISTA[1], entero=False))
        for linea in (" ▲ hive   Objetivo agot…    hace 3 h", " ▲ hive   Objetivo    hace 3 h", " ▲ hive   Obj…     hace 3 h"):
            with self.subTest(linea), self.assertRaises(AssertionError):
                self.lee((linea,), LISTA[1:2], entero=False)

    def test_e35_los_titulos_de_los_bloques(self):
        f = pintada(PANTALLA, " ALERTAS · hace 2 min ")
        self.assertEqual(C.RE_HACE.search(C.cabecera_de(f, ALERTAS)).group(), "hace 2 min")
        self.assertIsNone(C.RE_HACE.search(C.cabecera_de(f, "RED")))
        self.assertEqual((C.entre("hace 2 min", 100, 119), C.entre("hace 2 min", 180, 200), C.entre("7 d", 6.5 * B.DIA, 6.6 * B.DIA)), ((5, 10), None, (0, 3)))
        self.assertEqual((C.frase(f, "SENSORES", "Sin sensores dados de alta"), C.en_blanco(f, "SENSORES"), C.en_blanco(pintada(["", "x", ""]), ALERTAS)), (set(), 0, 2))

    def test_e36_las_horas_de_los_ejemplos(self):
        """`iso` escribe la misma hora de todas las maneras."""
        self.assertEqual([C.iso(0), C.iso(540, zona=-240, fraccion=""), C.iso(0, zona=330, fraccion=".5")],
                         ["2026-12-06T19:25:00.000Z", "2026-12-06T15:16:00-04:00", "2026-12-07T00:55:00.5+05:30"])


if __name__ == "__main__":
    unittest.main()

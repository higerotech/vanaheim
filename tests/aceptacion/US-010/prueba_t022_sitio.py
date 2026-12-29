"""T-022 (HIG-296) · que quepa: qué se queda en ALERTAS cuando no cabe todo, los títulos largos, SENSORES y los cuatro bloques a la vez.

Oráculo: X1 de T-022, reglas 9 y 10; AC-104 y AC-105; regla 11 y decisiones 16, 23 y 24 de T-021; decisión 18 de T-020.
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t022 as C  # noqa: E402
from apoyo_t022 import (ALERTAS, AMBAR, DIA, GRANDE, HORA, NODOS, NORMAL, PEQUENO, RED, ROJO, aviso, contador, critico, incidente,  # noqa: E402
                        resumen, silenciada)

A, B = C.A, C.B
serie, marca, wan = B.serie, B.marca, B.wan
MIN = 60

LETRAS = [a + b for a in "abcdefg" for b in "abcdefghij"]
#: Ninguna palabra empieza como otra cosa que pueda ir en una entrada, y ninguna llega a quince letras.
LARGO = ("Quebranto prolongado porque ninguna réplica secundaria confirma escrituras pendientes, conque cualquier reinicio perdería "
         "transacciones recientes; conviene revisar primero alimentación, cableado, controladora, firmware, temperatura, ventilación, "
         "particiones, montajes, permisos, cuotas, certificados")
assert 280 < len(LARGO) <= 300


def largo_de(n):
    """Las primeras palabras de LARGO, hasta `n` caracteres."""
    return LARGO[:n + 1].rsplit(" ", 1)[0]


def varios(n, hacer, prefijo, titulo="Fallo sin más", hace=2 * HORA):
    """`n` entradas de más nueva a más vieja: el orden de llegada es el contrario del debido."""
    return [hacer("%s-%s" % (prefijo, LETRAS[i]), titulo, hace=hace + i * 7 * MIN) for i in range(n)]


def callar(ident, titulo, hace):
    return silenciada(ident, titulo, queda=hace)


#: Lo más grave llega el último. (nombre, entradas)
LISTAS = [
    ("once", varios(10, incidente, "srv") + [critico("grave", "Lo que más importa", hace=MIN)]),
    ("cuarenta", varios(20, aviso, "nota") + varios(17, incidente, "srv") + varios(3, critico, "rojo")),
    ("cuarenta avisos", varios(40, aviso, "nota") + [incidente("grave", "Lo que más importa", hace=MIN)]),
    ("cuarenta silenciadas", varios(40, callar, "mudo") + [aviso("nota", "Un recordatorio"), incidente("grave", "Lo que más importa", hace=MIN)]),
    ("cuarenta críticos", varios(40, critico, "rojo") + [incidente("leve", "Uno en ámbar", hace=9 * DIA), aviso("nota", "Un recordatorio")]),
    ("dos críticos", varios(38, incidente, "srv") + varios(2, critico, "rojo")),
    ("uno en rojo y larguísimo", [critico("primero", LARGO, hace=9 * HORA), critico("segundo", "Otro en rojo", hace=HORA), incidente("tercero", "Uno en ámbar"),
                                  aviso("cuarto", "Un recordatorio"), silenciada("quinto", "Callada")]),
    ("solo larguísimos", [hacer("srv-" + x, LARGO, hace=9 * HORA) for x, hacer in zip("abcdefgh", (critico, critico) + (incidente,) * 6)]),
    ("uno larguísimo y muchos cortos", [critico("primero", LARGO, hace=9 * HORA, mas=7)] + varios(24, incidente, "srv")),
    ("uno larguísimo y silenciadas", [incidente("primero", LARGO, hace=9 * HORA, mas=2)] + varios(12, callar, "mudo") + [contador("disco")]),
    ("tres y un aviso", varios(3, incidente, "srv") + [aviso("nota", "Un recordatorio")]),
    ("avisos larguísimos", [critico("primero", "Uno en rojo")] + varios(6, aviso, "nota", LARGO)),
]
TAMANOS = [PEQUENO, (80, 30), (100, 26), (119, 45), NORMAL, (120, 40), GRANDE]
REPARTOS = [serie("c-reparto-%dx%d" % t, [resumen(x) for _n, x in LISTAS], t, env=A.CONSOLA if t == PEQUENO else None) for t in TAMANOS]

# --- c13: los cuatro bloques a la vez, en 80x24
CAIDAS = dict(wans=(wan("wan1", up=0), wan("wan2", up=0)), pia=dict(B.PIA, tunel_up=0),
              **{n: {"cpu_temperatura_c": 95, "servicios": B.servicios(30, *["caido-%s" % x for x in LETRAS[:12]])} for n in B.CASA})
TODO_MAL = [[critico("wan1", "Línea primera caída", tipo="wan", hace=HORA), critico("wan2", "Línea segunda caída", tipo="wan", hace=2 * HORA)] + varios(n, critico, "rojo", hace=5 * HORA)
            for n in (0, 9, 38)] + [[critico("primero", LARGO, hace=9 * HORA)] + varios(9, critico, "rojo")]
ARDE = serie("c-arde", [resumen(x, **CAIDAS) for x in TODO_MAL], PEQUENO, env=A.CONSOLA)
#: ALERTAS a tope y los demás bien; y los demás a tope y una sola en ALERTAS.
MUCHOS = [("equipo-%s" % x, {}) for x in LETRAS[:12]]
UNA = [critico("grave", "Lo que más importa")]
DESIGUAL = serie("c-desigual", [resumen(varios(40, critico, "rojo")), resumen(UNA, mas=MUCHOS, wans=[wan("wan%d" % i, perdida_pct=4) for i in range(1, 30)])], PEQUENO)

# --- c15: títulos que caben, cada uno solo en su bloque
RUTA = "/srv/" + "directorio-interminable/" * 4 + "fin"
TITULOS = [largo_de(n) for n in (20, 30, 45, 60, 75, 90, 105, 120)] + ["Sin montar " + RUTA + " todavía", "Palabra" * 12]
ENTEROS = [serie("c-titulos-%dx%d" % t, [resumen([critico("motor", x, hace=2 * DIA + HORA, mas=1)]) for x in TITULOS], t) for t in TAMANOS]

# --- c16: nombres largos, y cambios de tamaño
NOMBRE = "colector-de-metricas-con-un-nombre-que-no-acaba-nunca-y-que-llega-a-los-cien-caracteres-del-contrato"
assert len(NOMBRE) == 100
LARGOS = [serie("c-nombres-%dx%d" % t, [resumen([critico(NOMBRE, "Quebranto detrás", hace=25 * MIN, mas=1), critico("motor", "Quebranto detrás", hace=25 * MIN, host=NOMBRE)])], t)
          for t in (PEQUENO, NORMAL)]
FINAL = (100, 26)
DE_PASO = [(79, 23), (40, 12), (20, 8), (10, 4), (3, 3), (1, 1), (300, 10), (30, 100), (120, 30), (80, 24), (121, 31), (500, 200)]
_M = A.linea(A.objeto("NORMAL", res=resumen(LISTAS[8][1]), version=marca(0)))
VUELTAS = A.caso("c-vueltas", [A.ARRANCA, A.lanzar(NORMAL), A.ver(marca(0))] + [p for t in DE_PASO for p in (A.tam(*t), A.esperar(0.12))] + [A.tam(*FINAL), A.foto("f", calma=0.8)],
                 A.servidor([["leer"], ["mandar", _M]]))
NACIDA = A.caso("c-nacida", [A.ARRANCA, A.lanzar(FINAL), A.ver(marca(0)), A.foto("f", calma=0.8)], A.servidor([["leer"], ["mandar", _M]]))
MENORES = [serie("c-menor-%dx%d" % t, [resumen(LISTAS[i][1]) for i in (0, 6)], t) for t in ((80, 20), (60, 24), (50, 18))]


class C_Sitio(C.ConVor):

    def test_c11_sensores(self):
        """AC-105 y regla 9: lo dice en todos los tamaños, y en 80x24 con dos líneas, vaya como vaya lo demás."""
        for ident in REPARTOS + [ARDE, DESIGUAL]:
            for i, f in enumerate(self.fotos(ident)):
                with self.subTest(ident, i=i):
                    self.sensores(f)
                    for b in A.BLOQUES:
                        self.assertNotIn(A.SIN_CONTENIDO, f.bloque(b).lower(), "%s" % f)

    def test_c12_lo_mas_grave_se_queda(self):
        """Regla 9, con doce listas y en siete tamaños. Lo que se exige está en `repartido`."""
        completas = 0
        for ident in REPARTOS:
            for i, (f, (que, cosas)) in enumerate(zip(self.fotos(ident), LISTAS)):
                with self.subTest(ident, lista=que):
                    _lee, fuera = self.repartido(f, cosas, C.pasado(self.caso(ident), i, f))
                    completas += not fuera
        self.assertGreater(completas, 12, "en los tamaños grandes caben")

    def test_c17_el_color_de_lo_que_no_cabe(self):
        """Regla 9, en 80x24, donde ninguna de estas cabe: rojo, ámbar o ninguno."""
        fotos = dict(zip((n for n, _x in LISTAS), self.fotos(REPARTOS[0])))
        listas = dict(LISTAS)
        for que, color in (("cuarenta críticos", ROJO), ("once", AMBAR), ("cuarenta", AMBAR), ("dos críticos", AMBAR), ("cuarenta avisos", None), ("cuarenta silenciadas", None),
                           ("uno larguísimo y silenciadas", None)):
            with self.subTest(que):
                lee = self.leer(fotos[que], listas[que], todas=False)
                self.assertIsNotNone(lee.resto, "no cabe todo y no lo dice.\n%s" % fotos[que])
                self.assertEqual(lee.color_resto, color, "%s" % fotos[que])

    def test_c13_todo_mal_a_la_vez(self):
        """Decisión: en 80x24 ningún bloque deja a otro sin lo suyo. Las dos WAN, el túnel, los tres nodos y el incidente más grave."""
        for f, cosas in zip(self.fotos(ARDE), TODO_MAL):
            with self.subTest(len(cosas)):
                self.assertEqual(B.nodos_a_la_vista(f), list(B.CASA), "%s" % f)
                for n in B.CASA:
                    self.assertIsNotNone(B.cifra(self.nodo(f, n), 95), "no se ve qué le pasa a %s.\n%s" % (n, f))
                for n, nivel in (("wan1", ROJO), ("wan2", ROJO), ("PIA", AMBAR)):
                    self.nivel(self.wan(f, n), n, nivel, f)
                self.repartido(f, cosas)
                self.lo_que_falta(f, NODOS, ROJO)

    def test_c14_un_bloque_a_tope_y_los_demas_no(self):
        """Regla 9: ALERTAS enseña lo más grave aunque los otros dos no quepan; y, si es ella la que no cabe, los otros siguen ahí."""
        muchos, una = self.fotos(DESIGUAL)
        self.repartido(muchos, varios(40, critico, "rojo"))
        self.assertEqual(B.nodos_a_la_vista(muchos), list(B.CASA), "%s" % muchos)
        for n in ("wan1", "wan2", "PIA"):
            self.wan(muchos, n)
        self.repartido(una, UNA)
        for b in (RED, NODOS):
            self.assertRegex(una.bloque(b), A.RE_MAS, "%s" % una)

    def test_c15_un_titulo_que_cabe_se_ve_entero(self):
        """Regla 10: en varias líneas y sin partir palabras. Una más larga que la línea se parte, pero no se pierde nada de ella."""
        for ident in ENTEROS:
            for i, (f, titulo) in enumerate(zip(self.fotos(ident), TITULOS)):
                with self.subTest(ident, titulo=titulo[:30], caracteres=len(titulo)):
                    c = critico("motor", titulo, hace=2 * DIA + HORA, mas=1)
                    lee = self.leer(f, [c])
                    if i < len(TITULOS) - 2:
                        self.assertTrue(self.entrada(lee, c), "%s" % f)
                        continue
                    t = lee.textos[c].texto
                    self.assertNotRegex(t, C.RE_CORTE, "%s" % f)
                    self.assertRegex(t, C.RE_GRUPO, "%s" % f)
                    # La antigüedad puede ir en medio, al final de la primera línea.
                    juntas = "".join(re.sub(r"(?:hace )?(?<![\w/])(?:2 d|49 h|2 días)(?!\w)", " ", t).split())
                    self.assertIn("".join(titulo.split()), juntas, "se pierde un trozo.\n%s" % f)

    def test_c16_un_nombre_larguisimo_no_tapa_lo_demas(self):
        """Regla 1: el título, `+N` y la antigüedad siguen a la vista, también con el host."""
        for ident in LARGOS:
            with self.subTest(ident):
                f, = self.fotos(ident)
                t = B.Texto(B.renglones(f, ALERTAS))
                self.assertIn(NOMBRE[:8], t.texto, "%s" % f)
                self.assertEqual(len(re.findall(r"Quebranto", t.texto)), 2, "%s" % f)
                self.assertEqual(len(re.findall(r"(?<!\w)25 min(?!\w)", t.texto)), 2, "%s" % f)
                self.assertRegex(t.texto, r"\+1(?!\d)", "%s" % f)
                self.sensores(f)

    def test_c18_tras_pasar_por_cualquier_tamano(self):
        """Regla 8 de T-020: al volver a un tamaño normal, la pantalla es la de uno nacido así."""
        f, nacida = self.foto(self.caso(VUELTAS), "f"), self.foto(self.caso(NACIDA), "f")
        self.assertEqual(f.lineas, nacida.lineas, "%s\n%s" % (f, nacida))
        self.repartido(f, LISTAS[8][1], (0, 8))

    def test_c19_por_debajo_de_80x24(self):
        """Qué se recorta es de T-025. Aquí, que lo más grave siga a la vista."""
        for ident in MENORES:
            for f, i in zip(self.fotos(ident), (0, 6)):
                with self.subTest(ident, lista=LISTAS[i][0]):
                    lee = self.leer(f, LISTAS[i][1], todas=False)
                    self.assertTrue(lee.vistas, "no enseña ni lo más grave.\n%s" % f)
                    self.assertEqual([lee.vistas[0].id, lee.textos[lee.vistas[0]].tonos()], [C.en_orden(LISTAS[i][1])[0].id, {ROJO}], "%s" % f)


if __name__ == "__main__":
    unittest.main()

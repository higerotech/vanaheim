"""T-023 (HIG-297) · el último contacto: de quién es, qué hora se escribe, cuánto hace y qué pasa si el reloj del Pi salta.

Oráculo: X1 de T-023, regla 4; AC-121; decisiones 2, 4 y 5.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t023 as D  # noqa: E402
from apoyo_t023 import DIA, HORA, MIN, NORMAL, local, mensaje, serie  # noqa: E402

A, C = D.A, D.C


def hora(*x):
    return A.paso("hora", epoca=local(*x))


def nornas(s):
    return mensaje("fallando", dict(nornas=("caido", s)))


def los_tres(ping, dns, suyo):
    return mensaje("fallando", dict(midgard=("caido", ping), dns_midgard=("caido", dns), nornas=("caido", suyo)))


# --- o11: el reloj del Pi, a una hora que se sabe. (cuándo, el mensaje, lo que se lee)
HORAS = [((2027, 3, 10, 21, 17, 30), nornas(12 * MIN + 5), "21:05"),  # el ejemplo de la regla 4
         ((2027, 3, 10, 9, 7, 30), nornas(MIN + 5), "09:06"),
         ((2027, 3, 10, 0, 15, 30), nornas(12 * MIN + 5), "00:03"),  # hoy por poco; en UTC es el día 9
         ((2027, 3, 10, 0, 5, 30), nornas(12 * MIN + 5), "09/03 23:53"),  # ayer, aunque en UTC sea el mismo día
         ((2027, 3, 10, 0, 30, 30), nornas(59 * MIN + 5), "09/03 23:31"),  # lo más largo que tiene que caber en 80 columnas
         ((2027, 3, 10, 5, 35, 30), nornas(12 * MIN + 5), "05:23"),  # aquí cambia el día en UTC
         ((2027, 1, 1, 0, 5, 30), los_tres(12 * MIN + 5, None, HORA + 5), "31/12 23:53"),
         ((2027, 3, 1, 12, 0, 30), los_tres(None, 47 * HORA + 5, None), "27/02 13:00"),
         ((2027, 3, 10, 21, 17, 30), los_tres(9 * DIA + 5, 8 * DIA + 5, 7 * DIA + 5), "03/03 21:17"),
         ((2027, 3, 10, 21, 17, 30), nornas(HORA + 5), "20:17")]
ESCRITAS = serie("o-horas", [m for _h, m, _t in HORAS], antes=[hora(*HORAS[0][0])], entre={i: [hora(*h)] for i, (h, _m, _t) in enumerate(HORAS)}, calma=0.2)

# --- o12: de quién es
DE_QUIEN = serie("o-de-quien", [los_tres(*x) for x in ((70, 7205, 95005), (7205, 70, 95005), (95005, 7205, 70), (None, 7205, 95005), (None, None, 70), (None, None, None))] +
                 [nornas(7205), nornas(None), nornas(0), mensaje("fallando", dict(midgard=("arriba", 0), dns_midgard=("caido", 70), nornas=("caido", 7205))),
                  mensaje("fallando", dict(midgard=("caido", 70), dns_midgard=("arriba", 0), nornas=("caido", 7205)))], NORMAL)


# --- o13: crece sin que llegue nada. El resumen tenía 30 s y no llega a viejo; lo otro es de antes de los 10 s sin mensajes.
def callado(ident, m, pasos, antes=()):
    d = dict(m, version=D.marca(0))
    D.SERIES[ident] = [d]
    D.CUMPLEN.append(d)
    return A.caso(ident, list(antes) + [A.ARRANCA, A.lanzar(NORMAL, reloj=True), A.ver(D.marca(0))] + pasos, A.servidor([["leer"], ["mandar", A.linea(d)]], [["leer"]]), pulso=True)


CRECEN = [(callado("o-crece-%d" % s, m, [A.esperar(8.4), A.foto("fin")], [hora(2027, 3, 10, 21, 17, 30)]), s) for s, m in ((5, nornas(5)), (55, los_tres(55, None, 300)))]
# --- o14: el reloj salta dos horas, tres días atrás y tres meses, sin mensajes y con ellos.
SALTOS = [7200, -3 * DIA, 90 * DIA, 0]
SALTA = callado("o-salta", nornas(5), [x for i, s in enumerate(SALTOS) for x in (A.paso("reloj", s=s), A.foto("s%d" % i, calma=1.6))])
CON_MENSAJES = serie("o-salta-con-mensajes", [nornas(12 * MIN + 5)] * 5, antes=[A.paso("reloj", s=0)], entre={i + 1: [A.paso("reloj", s=s)] for i, s in enumerate(SALTOS)}, calma=0.2)
# --- o15: un Pi sin reloj de hardware que arranca en 1970. El contacto sale de antes de la época.
EN_1970 = serie("o-1970", [nornas(12 * MIN + 5), los_tres(3 * DIA, 2 * DIA, None), mensaje("fallando"), nornas(5)], antes=[A.paso("hora", epoca=5)])


class O_Contacto(D.ConVor):

    def test_o11_la_hora(self):
        """Regla 4, con la hora escrita a mano: local, sin segundos, y con el día delante si no es hoy."""
        self.serie(ESCRITAS)
        vistas = D.por_mensaje(self.caso(ESCRITAS))
        for i, (cuando, _m, texto) in enumerate(HORAS):
            with self.subTest(cuando=cuando):
                f = vistas[i][0]
                visto = self.dicho(f)
                self.assertEqual(visto.group(1), texto, "%s" % f)
                if i == 0:  # el ejemplo de la regla; en los demás, la unidad es libre y la mira `serie`
                    self.assertEqual(visto.group(), "último contacto 21:05, hace 12 min", "%s" % f)

    def test_o12_de_quien_es(self):
        """Decisión 2: con midgard caído, lo último que contestó cualquiera de los tres; con midgard vivo, lo de Nornas."""
        self.serie(DE_QUIEN)

    def test_o13_crece_sin_mensajes_nuevos(self):
        """Regla 4: la hora no se mueve y «hace» sigue contando, ni atrasado ni adelantado."""
        for ident, s in CRECEN:
            res = self.caso(ident)
            self.serie(ident)
            vistas = D.por_mensaje(res)[0]
            for instante in (0.5, 3.5, 7.6):
                f = C.pantalla(res, C.mandado(res, 0)[1] + instante)
                a, b = C.lapso_en(res, 0, f.t)
                with self.subTest(ident, instante=instante):
                    visto = self.dicho(f)
                    self.assertIsNotNone(C.entre(visto.group(2), s + a, s + b), "entre %.1f y %.1f s.\n%s" % (s + a, s + b, f))
            self.assertEqual(len({self.dicho(v).group(1) for v in vistas}), 1, "la hora del contacto cambia sola.\n" + res.ver())

    def test_o14_el_reloj_salta(self):
        """Decisión 5: «hace» no depende del reloj del Pi, ni un segundo. La hora, con el siguiente mensaje, es la del reloj nuevo."""
        self.serie(CON_MENSAJES)
        res = self.caso(SALTA)
        for i, d, v, contado in self.todos(SALTA):
            with self.subTest(t=v.t):
                visto = self.dicho(v)
                self.assertIsNotNone(C.entre(visto.group(2), 5, 5 + contado), "el reloj ha cambiado lo que hace.\n%s" % v)
        for i in range(len(SALTOS)):
            f = self.foto(res, "s%d" % i)
            a, b = C.lapso_en(res, 0, f.t)
            self.assertIsNotNone(C.entre(self.dicho(f).group(2), 5 + a, 5 + b), "el reloj ha parado la cuenta.\n%s" % f)

    def test_o15_un_reloj_sin_poner_en_hora(self):
        """Ni se cae ni deja de decir cuánto hace."""
        self.serie(EN_1970)


if __name__ == "__main__":
    unittest.main()

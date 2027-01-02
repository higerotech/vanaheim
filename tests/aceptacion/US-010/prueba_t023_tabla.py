"""T-023 (HIG-297) · qué manda en la cabecera, de qué otros caídos avisa la segunda línea y que los bloques no cambian.

Oráculo: X1 de T-023, reglas 1, 2, 3, 5, 6, 8, 9 y 10; AC-112, AC-121 y AC-122; decisiones 1 a 3 y 6 a 9.
"""

import itertools
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t023 as D  # noqa: E402
from apoyo_t023 import CAIDA, CAIDO, ESTADOS, HORA, MIN, PEQUENO, SOLO_NORNAS, VIVO, mensaje, serie  # noqa: E402

#: Edades del último contacto que no se confunden: 12 min, 2 h y 26 h.
CONTACTOS = (12 * MIN + 5, 2 * HORA + 5, 26 * HORA + 5)
TABLA = list(itertools.product(ESTADOS, repeat=3))  # ping, DNS y Nornas


def fila(i, destinos, vuelta):
    """Los seis destinos de una fila. Los contactos rotan, para que el más reciente sea cada vez el de otro, y alguno no lo ha tenido nunca. Los demás
    destinos pasan también por sus 64 combinaciones, en otro orden."""
    res = {}
    for k, (x, estado) in enumerate(zip(("midgard", "dns_midgard", "nornas"), destinos)):
        contacto = {"arriba": k, "sin_configurar": None}.get(estado, CONTACTOS[(i + k) % 3] if (i // 3 + k) % 4 else None)
        res[x] = (estado, contacto)
    otros = TABLA[(i * 37 + vuelta * 11) % 64]
    res.update({x: (e, {"arriba": 0, "caido": 90}.get(e)) for x, e in zip(("nidavellir", "internet_1", "internet_2"), otros)})
    return res


# --- q11: la tabla entera, con cada resumen
COMPLETAS = [serie("q-" + s, [mensaje(s, fila(i, x, n)) for i, x in enumerate(TABLA)]) for n, s in enumerate(("bueno", "fallando", "viejo", "ausente", "401"))]
#: q12: casos en los que no es evidente si la última petición salió bien. Solo importan con Nornas caído.
CAIDAS = [(i, x) for i, x in enumerate(TABLA) if x[2] == "caido"]
RESTO = ("repite", "arranque", "omitido")
DUDOSAS = serie("q-dudosas", [mensaje(s, fila(i, x, 7)) for s in RESTO for i, x in CAIDAS])

# --- q13: la segunda línea, a mano. (lo que no está arriba, lo que se nombra, si dice que puede ser la red del Pi)
NADA = dict(nidavellir="caido", internet_1="caido", internet_2="caido")
SEGUNDAS = [({}, "", False), (dict(nidavellir="caido"), "nidavellir", False), (dict(dns_midgard="caido"), "dns", False), (dict(internet_1="caido"), "", False),
            (dict(internet_2="caido"), "", False), (dict(internet_1="caido", internet_2="caido"), "internet", False),
            (dict(internet_1="caido", internet_2="sin_configurar"), "", False), (dict(internet_1="desconocido", internet_2="caido"), "", False),
            (dict(dns_midgard="caido", **NADA), "nidavellir dns internet", False), (dict(midgard="caido"), "", False),
            (dict(SOLO_NORNAS, dns_midgard="caido", **NADA), "nidavellir dns internet", False), (dict(SOLO_NORNAS, midgard="caido"), "", False),
            (CAIDA, "", False), (dict(CAIDA, nidavellir="caido"), "nidavellir", True), (dict(CAIDA, **NADA), "nidavellir", True),
            (dict(CAIDA, internet_1="caido", internet_2="caido"), "", False), (dict(CAIDA, nidavellir="desconocido"), "", False),
            (dict(nidavellir="sin_configurar", dns_midgard="sin_configurar", internet_1="sin_configurar", internet_2="sin_configurar"), "", False)]
SEGUNDA = [serie("q-segunda-" + s, [mensaje(s, x) for x, _n, _r in SEGUNDAS]) for s in ("fallando", "401")]

# --- q14: lo mismo en otros tamaños
MUESTRA = [mensaje("bueno", dict(dns_midgard="caido", **NADA)), mensaje("fallando", CAIDA), mensaje("fallando", dict(CAIDA, **NADA)), mensaje("viejo", SOLO_NORNAS),
           mensaje("fallando", dict(nornas=("caido", None), dns_midgard="caido", **NADA)), mensaje("viejo", dict(nidavellir="caido")), mensaje("401"),
           mensaje("401", dict(SOLO_NORNAS, midgard="caido")), mensaje("viejo", dict(CAIDA, nornas=("caido", None), midgard=("caido", 26 * HORA))),
           mensaje("fallando", dict(midgard=("caido", None), dns_midgard=("caido", None), nornas=("caido", None))), mensaje("repite"), mensaje()]
TAMANOS = [(80, 24), (100, 26), (119, 40), (120, 30), (240, 67)]
ANCHOS = [serie("q-%dx%d" % t, MUESTRA, t) for t in TAMANOS]


class Q_QueManda(D.ConVor):

    def igual(self, a, b, que):
        """Regla 9: los bloques, con el mismo texto y los mismos colores."""
        self.assertEqual([x for x, (p, q) in enumerate(zip(D.cuerpo(a), D.cuerpo(b))) if p != q], [], "%s: cambian los bloques (regla 9).\n%s\n%s" % (que, a, b))

    def test_q11_la_tabla_completa(self):
        """Las 64 combinaciones de ping, DNS y Nornas con un resumen bueno, fallando, viejo, ausente y con 401; y los bloques, siempre iguales."""
        for ident in COMPLETAS:
            res = self.serie(ident)
            vistas = D.por_mensaje(res)
            for i in range(1, len(TABLA)):
                self.igual(vistas[0][-1], vistas[i][-1], "%s, %s" % (ident, TABLA[i]))

    def test_q12_si_la_ultima_peticion_salio_bien(self):
        """Regla 5: Nornas repite un resumen viejo, aún no ha habido ninguna petición, y el resumen no cabía en el mensaje."""
        self.serie(DUDOSAS)

    def test_q13_la_segunda_linea(self):
        """Regla 6, escrita a mano. No cambia el estado: la primera línea es la misma que sin ese aviso."""
        for ident in SEGUNDA:
            self.serie(ident)
            vistas = D.por_mensaje(self.caso(ident))
            for i, (destinos, nombrados, red) in enumerate(SEGUNDAS):
                with self.subTest(ident, sondeo=destinos):
                    f = vistas[i][-1]
                    self.avisos(f, set(nombrados.split()), red)
                    nornas = destinos.get("nornas") == "caido"
                    texto = (CAIDO if destinos.get("midgard") == destinos.get("dns_midgard") == "caido" else VIVO) if nornas else None
                    self.assertEqual([x for x in (CAIDO, VIVO) if x in f.cabecera], [texto] if texto else [], "%s" % f)
                    if not nornas:
                        self.assertEqual(f.lineas[0], vistas[0][-1].lineas[0], "un aviso cambia la primera línea (regla 6).\n%s" % f)

    def test_q14_en_otros_tamanos(self):
        """Regla 10: entero en 80 columnas, y lo mismo en 100, 119, 120 y 240."""
        for ident in ANCHOS:
            self.serie(ident)

    def test_q15_los_textos_no_cambian_con_el_ancho(self):
        """Las frases fijas se leen sin cortar en todos: es lo que se entiende sin color."""
        for i in range(len(MUESTRA)):
            vistos = {t: [x for x in (CAIDO, VIVO, D.SIN_CONTACTO, D.RED_DEL_PI) + tuple(D.A.TEXTOS.values()) if x in D.por_mensaje(self.caso(ident))[i][-1].cabecera]
                      for t, ident in zip(TAMANOS, ANCHOS)}
            self.assertEqual([x for x in vistos.values() if x != vistos[PEQUENO]], [], vistos)
            self.assertTrue(vistos[PEQUENO], vistos)


if __name__ == "__main__":
    unittest.main()

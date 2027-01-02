"""T-023 (HIG-297) · un sondeo que falta, roto o imposible, textos hostiles y lo que no puede salir nunca: el token y las direcciones.

Oráculo: X1 de T-023, reglas 8 y 10; regla 9 de T-020 («los campos de más se ignoran»); AC-112 y AC-114; decisiones 12 y 13.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t023 as D  # noqa: E402
from apoyo_t023 import CAIDA, CAIDO, NORMAL, PEQUENO, VIVO, mensaje, serie, sondeo  # noqa: E402

A, C = D.A, D.C
FALTA = object()


def con(valor, situacion="fallando"):
    """El mensaje con cualquier cosa en `sondeo`."""
    d = mensaje(situacion)
    if valor is FALTA:
        del d["sondeo"]
    else:
        d["sondeo"] = valor
    return d


def con_uno(destino, lista=None, **cambios):
    """El sondeo con un destino cambiado. `...` quita el campo."""
    res = sondeo(**(CAIDA if lista is None else lista))
    for x in res:
        if x["destino"] == destino:
            x.update(cambios)
            for k in [k for k, v in cambios.items() if v is ...]:
                del x[k]
    return res


# --- x11: sin nada que se entienda, la cabecera es la de siempre.
NADA = [FALTA, None, [], {}, "caido", 5, True, [[]], [None, 5, "x", [], {}, True], {"midgard": "caido"}, [{"destino": "luna", "estado": "caido"}],
        [{"destino": None, "estado": "caido", "ultimo_contacto_s": 1}], [{"destino": ["nornas"], "estado": "caido"}], [{"estado": "caido"}] * 6, [{"destino": "nornas"}],
        [{"destino": "NORNAS", "estado": "caido", "latencia_ms": None, "ultimo_contacto_s": 5}]] + [
            con_uno("nornas", dict(nornas="caido"), estado=x) for x in ("medio", "", None, 1, ["caido"], "CAIDO", ...)]
SIN_NADA = serie("x-nada", [con(x) for x in NADA], libre=True)

# --- x12: una entrada rota no se lleva a las demás. (sondeo, frase)
BASURA = [None, 5, "x", [], {}, {"destino": "luna", "estado": "caido"}, {"destino": "nidavellir"}, {"destino": 7, "estado": "arriba"}]
CAIDOS = [x for x in sondeo(**CAIDA) if x["destino"] != "nidavellir"]
ROTOS = [(BASURA + CAIDOS, CAIDO), (CAIDOS + BASURA, CAIDO), (CAIDOS[::-1], CAIDO), (CAIDOS * 2, CAIDO), ([dict(x, campo_nuevo={"a": [1]}, otro="NORMAL") for x in CAIDOS], CAIDO),
         (con_uno("midgard", dict(nornas="caido", midgard="caido"), estado="medio"), VIVO), ([x for x in CAIDOS if x["destino"] in ("nornas", "dns_midgard", "midgard")], CAIDO),
         (sondeo(**CAIDA) + [{"destino": "luna%d" % i, "estado": "arriba", "latencia_ms": 1, "ultimo_contacto_s": 1} for i in range(3000)], CAIDO),
         (con_uno("internet_1", latencia_ms="lenta"), CAIDO), (con_uno("internet_1", latencia_ms=...), CAIDO), (con_uno("nornas", ultimo_contacto_s=...), CAIDO)]
CON_BASURA = serie("x-rotos", [con(x) for x, _f in ROTOS], libre=True)

# --- x13: cifras imposibles. Lo que se lee del contacto no se fija, pero ni se cae ni sale un número negativo.
CIFRAS = (-1, -5, -10 ** 18, 10 ** 12, 10 ** 18, 2 ** 63, 2 ** 64 - 1, 10 ** 30, 1e300, 725.5, None)
IMPOSIBLES = serie("x-cifras", [con(con_uno("nornas", dict(nornas="caido"), ultimo_contacto_s=x)) for x in CIFRAS] +
                   [con([dict(y, ultimo_contacto_s=x) for y in sondeo(**CAIDA)]) for x in CIFRAS], libre=True)

# --- x14: un fallo que aún no existe, para una sesión abierta que aguanta una actualización de vanaheimd
NUEVO = serie("x-fallo-nuevo", [mensaje("fallando", fallo="cortacircuitos"), mensaje("fallando", dict(nornas="caido"), fallo="cortacircuitos")], libre=True)

# --- x15: el motivo, con órdenes para la terminal, en las dos cabeceras que lo enseñan
#: Los de prueba_t020_mensajes.py. Importarlos de allí ejecutaría también sus casos.
ATAQUES = {
    "borrar": "\x1b[2J\x1b[H", "titulo": "\x1b]0;tomado\x07", "portapapeles": "\x1b]52;c;YQ==\x1b\\", "pregunta": "\x1b[6n\x1bZ\x05",
    "c1": "\x9b2J\x9d0;x\x9c\x90q\x85", "control": "\r\n\t\b\x7f\x00\x0e\x0c", "direccion": "\u202e\u2066\u2067\u200b\u200f\u061c",
    "raro": "\x1bc\x1b(0\x1b[?1049l\x1b[?25h", "suelta": "\x1b", "saltos": "\u2028\u2029\u0085",
    "invisibles": "\u200b\u200c\u200d\u2060\u2063\u00ad\ufeff\U000e0041\U000e007f",
    "variantes": "\ufe0f\ufe0e\ufe00\U000e0100",
}
HOSTILES = [serie("x-hostil-%d" % t[0], [mensaje(s, motivo="antes%sdespues" % x) for x in ATAQUES.values() for s in ("viejo", "401")] +
                  [mensaje(s, motivo=x) for x in ("全角の回線障害" * 40, "x" * 300, "שלום עולם " * 20, "a" + "\u0301" * 200, " ", "") for s in ("viejo", "401")], t, libre=True)
            for t in (PEQUENO, NORMAL)]

# --- x16: nada de lo que no se entiende sale en pantalla
SECRETO = "palabra-que-nunca-sale-en-pantalla"
DIRECCIONES = ("192.0.2.1", "198.51.100.1", "203.0.113.1")
INDISCRETOS = []
for _s, _lista in (("401", {}), ("fallando", CAIDA), ("viejo", dict(CAIDA, nidavellir="caido")), ("bueno", dict(nidavellir="caido", internet_1="caido", internet_2="caido"))):
    _d = mensaje(_s, [dict(x, direccion=DIRECCIONES[i % 3], error="connect %s: %s" % (DIRECCIONES[i % 3], SECRETO)) for i, x in enumerate(sondeo(**_lista))], token=SECRETO)
    _d["hlidskjalf"].update(token=SECRETO, direccion="http://%s:1880/" % DIRECCIONES[0])
    _d["hlidskjalf"]["cabecera"].update(token=SECRETO, detalle=DIRECCIONES[1])
    INDISCRETOS.append(_d)
CALLA = serie("x-indiscretos", INDISCRETOS, libre=True)

# --- x17: los avisos del sondeo y el de un mensaje ilegible, a la vez y en 80 columnas
LLENAS = [dict(nornas="caido", dns_midgard="caido", nidavellir="caido", internet_1="caido", internet_2="caido"), dict(CAIDA, nidavellir="caido")]
ILEGIBLE = b'{"v":1,"tipo":"estado"\n'
A_LA_VEZ = []
for _i, _x in enumerate(LLENAS):
    _m = dict(mensaje("fallando", _x), version=D.marca(0))
    A_LA_VEZ.append((A.caso("x-a-la-vez-%d" % _i, [A.ARRANCA, A.lanzar(PEQUENO, env=A.CONSOLA), A.ver(D.marca(0)), A.orden("malo"), A.ver("ilegible", 4), A.foto("f")],
                            A.servidor([["leer"], ["mandar", A.linea(_m)], ["orden", "malo"], ["mandar", ILEGIBLE]], [["leer"]])), _m))


class X_Mensajes(D.ConVor):

    def legibles(self, ident):
        for i, _d, v, _c in self.todos(ident):
            self.assertNotIn(A.ILEGIBLE, v.texto.lower(), "el sondeo hace ilegible el mensaje %d.\n%s" % (i, v))
            yield i, v

    def test_x11_sin_sondeo(self):
        """Regla 10: falta, es null, está vacío, es de otro tipo o no se entiende: la cabecera funciona sin él."""
        for i, v in self.legibles(SIN_NADA):
            with self.subTest(sondeo=str(NADA[i])[:90]):
                self.estado(v, "DEGRADADA")
                self.nada_del_sondeo(v)

    def test_x12_una_entrada_rota_no_se_lleva_a_las_demas(self):
        """Decisión 12. Destinos desconocidos, repetidos iguales, en otro orden, de menos o a miles."""
        for i, v in self.legibles(CON_BASURA):
            with self.subTest(i=i):
                self.assertEqual([x for x in (CAIDO, VIVO) if x in v.cabecera], [ROTOS[i][1]], "%s" % v)
                self.assertEqual(v.estados(), [], "%s" % v)
                self.avisos(v, set(), False)

    def test_x13_cifras_imposibles(self):
        for i, v in self.legibles(IMPOSIBLES):
            with self.subTest(contacto=CIFRAS[i % len(CIFRAS)]):
                self.assertIn(VIVO if i < len(CIFRAS) else CAIDO, v.cabecera, "una cifra rara no hace que responda.\n%s" % v)
                self.assertNotRegex(v.cabecera, r"-\s?\d", "%s" % v)
                if CIFRAS[i % len(CIFRAS)] is None:
                    self.contacto(v, None, 0, (0, 0))

    def test_x14_un_fallo_que_no_se_conoce(self):
        """Decisión 13: cuenta como una petición que no salió bien."""
        for i, v in self.legibles(NUEVO):
            if i:
                self.assertIn(VIVO, v.cabecera, "%s" % v)
            else:
                self.estado(v, "DEGRADADA")

    def test_x15_un_motivo_hostil(self):
        """AC-114: que no salga ninguna orden lo comprueba `_sano`. Aquí, que el estado y la edad siguen a la vista y nada se descoloca."""
        for ident in HOSTILES:
            for i, v in self.legibles(ident):
                with self.subTest(ident, i=i):
                    self.estado(v, None if i % 2 else "SIN_DATOS")
                    self.assertEqual(v.titulos()[C.RED][0][0], 2, "%s" % v)
                    if not i % 2:
                        self.assertIsNotNone(C.RE_HACE.search(v.cabecera), "el motivo tapa la edad.\n%s" % v)
                    if i < 2 * len(ATAQUES):
                        self.assertIn("antes", v.cabecera, "%s" % v)
                        self.assertIn("despues", v.cabecera, "%s" % v)

    def test_x16_ni_el_token_ni_las_direcciones(self):
        """Regla 8: ni en un campo que Vör no conoce. En ningún byte de lo que escribe."""
        list(self.legibles(CALLA))
        todo = b"".join(x[2] for x in self.caso(CALLA).a.sucesos if x[1] == "s").decode("utf-8", "replace")
        for x in (SECRETO, SECRETO[:10]) + DIRECCIONES:
            self.assertNotIn(x, todo)

    def test_x17_los_avisos_y_un_mensaje_ilegible(self):
        """Decisión 14: caben los dos en 80 columnas, y la primera línea sigue siendo la del último que se entendió."""
        for ident, m in A_LA_VEZ:
            with self.subTest(ident):
                f = self.foto(self.caso(ident), "f")
                e = D.Espera(m)
                self.assertIn(A.ILEGIBLE, f.texto.lower(), "%s" % f)
                self.assertIn(CAIDO if e.que == "caido" else VIVO, f.cabecera, "%s" % f)
                self.avisos(f, e.avisos, e.red_del_pi)


if __name__ == "__main__":
    unittest.main()

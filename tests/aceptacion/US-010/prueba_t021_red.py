"""T-021 (HIG-295) · el bloque RED: una fila por WAN, sus colores y sus umbrales, y el túnel PIA.

Oráculo: X1 de T-021, reglas 1 a 4, 10 y 11; AC-102; `nivelWan`, `enMedicion` y `nivelVelocidad` de la tablet.
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t021 as B  # noqa: E402
from apoyo_t021 import AMBAR, HORA, PIA, RAYA, RED, ROJO, VERDE, casa, serie, wan  # noqa: E402

inc = B.A.inc


def en_filas(*variantes):
    """Una WAN por variante: wan1, wan2…"""
    return tuple(wan("wan%d" % (i + 1), **v) for i, v in enumerate(variantes))


# --- w11: la fila entera, con cada tamaño
DOS = (wan("wan1", perdida_pct=12, latencia_p95_ms=134, bajada_mbps=871, subida_mbps=652, slo_bajada_mbps=540, slo_subida_mbps=540,
           medicion_hace_s=2 * HORA),
       wan("wan2", perdida_pct=7, latencia_p95_ms=219, bajada_mbps=423, subida_mbps=318, slo_bajada_mbps=265, slo_subida_mbps=265,
           medicion_hace_s=25 * 60))
FILAS = [serie("w-filas-%dx%d" % t, [casa(DOS, incidentes=[inc("wan1", "critical", "Pierde paquetes"), inc("wan1", "warning", "Va lenta")])], t, env=e)
         for t, e in ((B.PEQUENO, B.A.CONSOLA), (B.NORMAL, None), ((119, 40), None), ((240, 67), None))]

# --- w12: en ruta, fuera de ruta y sin saberlo
RUTAS = serie("w-ruta", [casa(en_filas({}, {"en_ruta": 0}, {"en_ruta": None}))])

# --- w13: los dos umbrales, por los dos lados. (cambios, nivel)
UMBRALES = [({"perdida_pct": 0.9}, VERDE), ({"perdida_pct": 1}, AMBAR), ({"perdida_pct": 1.1}, AMBAR), ({"latencia_p95_ms": 199}, VERDE),
            ({"latencia_p95_ms": 199.9}, VERDE), ({"latencia_p95_ms": 200}, AMBAR), ({"latencia_p95_ms": 201}, AMBAR), ({"en_ruta": 0}, AMBAR),
            ({"perdida_pct": 100, "latencia_p95_ms": 900, "en_ruta": 0}, AMBAR), ({}, VERDE)]
# --- w14: mientras Sleipnir mide y los 330 s siguientes, la pérdida y la latencia no cuentan
MALA = {"perdida_pct": 5, "latencia_p95_ms": 450}
MIDIENDO = [(dict(MALA, medicion_hace_s=0), VERDE), (dict(MALA, medicion_hace_s=329), VERDE), (dict(MALA, medicion_hace_s=330), AMBAR),
            (dict(MALA, medicion_hace_s=331), AMBAR), (dict(MALA, sleipnir_midiendo=1), VERDE), (dict(MALA, medicion_hace_s=None), AMBAR),
            (dict(MALA, medicion_hace_s=None, sleipnir_midiendo=None), AMBAR), ({"en_ruta": 0, "sleipnir_midiendo": 1}, AMBAR),
            ({"en_ruta": 0, "medicion_hace_s": 10}, AMBAR), ({"up": 0, "sleipnir_midiendo": 1}, ROJO)]
NIVELES = serie("w-niveles", [casa(en_filas(*[v for v, _n in x])) for x in (UMBRALES, MIDIENDO)])

# --- w15: caída
CAIDAS = [{"up": 0}, {"up": 0, "perdida_pct": 100, "latencia_p95_ms": 0}, {"up": 0, "en_ruta": 0, "perdida_pct": 83},
          {"up": 0, "perdida_pct": None, "latencia_p95_ms": None, "bajada_mbps": None, "subida_mbps": None}]
CAIDA = serie("w-caida", [casa(en_filas(*CAIDAS, {}))])

# --- w16: velocidades por debajo de su mínimo. (cambios, qué cifras van en ámbar)
BAJA, SUBE = "bajada_mbps", "subida_mbps"
VELOCIDADES = [({BAJA: 539}, {BAJA}), ({BAJA: 540}, set()), ({BAJA: 541}, set()), ({SUBE: 539}, {SUBE}), ({SUBE: 540}, set()),
               ({BAJA: 311, SUBE: 284}, {BAJA, SUBE}), ({BAJA: 0}, {BAJA}), ({BAJA: 12, "slo_bajada_mbps": None, "slo_subida_mbps": None}, set()),
               ({BAJA: 700, SUBE: 480, "slo_bajada_mbps": 800, "slo_subida_mbps": 400}, {BAJA}), ({BAJA: 311, "sleipnir_midiendo": 1}, {BAJA})]
LENTAS = serie("w-lentas", [casa(en_filas(*[v for v, _n in VELOCIDADES]))])

# --- w19: cada campo sin dato, uno por WAN, y la última sin ninguno
CAMPOS = ("en_ruta", "perdida_pct", "latencia_p95_ms", BAJA, SUBE, "medicion_hace_s")
NADA = {k: None for k in wan() if k != "wan"}
HUECOS = serie("w-huecos", [casa(en_filas({}, *[{c: None} for c in CAMPOS], {"slo_bajada_mbps": None, "slo_subida_mbps": None}, {"up": None}, NADA))])

# --- w20: el túnel. (pia, nivel, lo que se lee, lo que no)
NO_SE = {"tunel_up": None, "desvio_activo": None, "equipos": None}
TUNEL = [("bien", PIA, VERDE, r"\barriba\b.*\b6\b"), ("caído", dict(PIA, tunel_up=0), AMBAR, r"\bca[ií]do\b.*\b6\b"),
         ("sin pasar por él", dict(PIA, desvio_activo=0), AMBAR, r"\barriba\b.*\b6\b"),
         ("caído y sin desvío", dict(PIA, tunel_up=0, desvio_activo=0), AMBAR, r"\bca[ií]do\b.*\b6\b"),
         ("sin equipos", {"tunel_up": 1, "desvio_activo": 0, "equipos": 0}, VERDE, r"\barriba\b.*\b0\b"),
         ("un equipo", dict(PIA, equipos=1), VERDE, r"\barriba\b.*\b1\b"),
         ("no se sabe", NO_SE, None, RAYA), ("sin saber si pasan", dict(PIA, desvio_activo=None), None, r"\barriba\b"),
         ("sin saber cuántos", dict(PIA, equipos=None), VERDE, "arriba.*" + RAYA),
         ("caído, y no se sabe nada más", dict(NO_SE, tunel_up=0), AMBAR, r"\bca[ií]do\b.*" + RAYA)]
PIAS = serie("w-pia", [casa(pia=p) for _n, p, _c, _t in TUNEL])
_SIN = casa()
del _SIN["pia"]
SIN_PIA = serie("w-sin-pia", [_SIN, casa(pia=None)], libre=True)

# --- w21: sin WAN, y sin Mimir
VACIO = serie("w-vacio", [casa(()), dict(casa(()), fuentes={"mimir": False, "gjallarhorn": True}, pia=NO_SE)])


class W_Red(B.ConVor):

    def test_w11_una_fila_por_wan(self):
        """Regla 1 y AC-102: en una línea y en su orden, pérdida, latencia, bajada, subida, mínimo y antigüedad. Los incidentes, debajo."""
        for ident in FILAS:
            with self.subTest(ident):
                f, = self.fotos(ident)
                filas = [B._llano(x) for x in B.renglones(f, RED)]
                for w in DOS:
                    self.cifras_de_wan(f, w)
                i, j = (next(k for k, x in enumerate(filas) if B.empieza(B.renglones(f, RED)[k], n)) for n in ("wan1", "wan2"))
                for titulo in ("Pierde paquetes", "Va lenta"):
                    k = [n for n, x in enumerate(filas) if titulo in x]
                    self.assertTrue(len(k) == 1 and i < k[0] < j, "«%s» va debajo de wan1 y antes de wan2 (regla 1).\n%s" % (titulo, f))
                self.sin_avisar(f)

    def test_w12_en_ruta(self):
        """Regla 1: si está en la ruta se lee, también sin color. Sin saberlo, «—»."""
        f, = self.fotos(RUTAS)
        formas = {}
        for que, n in (("en ruta", "wan1"), ("fuera de ruta", "wan2"), ("no se sabe", "wan3")):
            t = self.wan(f, n)
            hasta = B.cifra(t, 0, t.texto.index(n) + 4)
            self.assertIsNotNone(hasta, str(f))
            formas[que] = t.texto[t.texto.index(n) + 4:hasta[0]].strip()
        self.distintas(formas, "la ruta, entre el nombre y la pérdida")
        self.assertIn(RAYA, formas["no se sabe"], "%s" % f)
        self.nivel(self.wan(f, "wan2"), "wan2", AMBAR, f, "fuera de ruta")

    def por_filas(self, f, casos):
        for i, (cambios, nivel) in enumerate(casos):
            n = "wan%d" % (i + 1)
            with self.subTest(n, **cambios):
                self.nivel(self.wan(f, n), n, nivel, f, str(cambios))

    def test_w13_los_umbrales(self):
        """Regla 2: ámbar con el 1 % de pérdida, con 200 ms o fuera de ruta."""
        self.por_filas(self.fotos(NIVELES)[0], UMBRALES)

    def test_w14_mientras_sleipnir_mide(self):
        """Regla 2: ni la pérdida ni la latencia cuentan hasta 330 s después; caída y fuera de ruta, sí."""
        self.por_filas(self.fotos(NIVELES)[1], MIDIENDO)

    def test_w15_caida(self):
        """Regla 2: en rojo y sin latencia, pérdida ni velocidades, aunque el resumen las traiga."""
        f, = self.fotos(CAIDA)
        for i, d in enumerate(CAIDAS):
            n = "wan%d" % (i + 1)
            with self.subTest(n, **d):
                t = self.wan(f, n)
                self.nivel(t, n, ROJO, f)
                w, desde = wan(n, **d), t.texto.index(n) + len(n)
                for que in ("perdida_pct", "latencia_p95_ms", BAJA, SUBE):
                    if w[que] is not None:
                        self.assertIsNone(B.cifra(t, w[que], desde), "caída, y enseña %s=%s: «%s»\n%s" % (que, w[que], t, f))
                self.assertNotIn(VERDE, t.tonos(), "algo en verde en una WAN caída.\n%s" % f)
        self.nivel(self.wan(f, "wan5"), "wan5", VERDE, f, "sana")

    def test_w16_por_debajo_de_su_minimo(self):
        """Regla 3: en ámbar solo esa cifra; la WAN, sus otras cifras y su nombre, no."""
        f, = self.fotos(LENTAS)
        for i, (cambios, ambar) in enumerate(VELOCIDADES):
            w = wan("wan%d" % (i + 1), **cambios)
            with self.subTest(w["wan"], **cambios):
                t, desde, donde = self.wan(f, w["wan"]), 0, {}
                desde = t.texto.index(w["wan"]) + len(w["wan"])
                for que in ("perdida_pct", "latencia_p95_ms", BAJA, SUBE):
                    donde[que] = B.cifra(t, w[que], desde)
                    self.assertIsNotNone(donde[que], "falta %s: «%s»\n%s" % (que, t, f))
                    desde = donde[que][1]
                for que, tramo in donde.items():
                    self.color(t, tramo, AMBAR if que in ambar else None, f, "%s de %s" % (que, cambios))
                self.nivel(t, w["wan"], VERDE, f, "lenta, pero sana")
                minimo = w["slo_bajada_mbps"] and B.cifra(t, w["slo_bajada_mbps"], desde)
                if minimo:
                    self.assertNotIn(AMBAR, t.tonos(minimo[0]), "el mínimo o la antigüedad, en ámbar: «%s»\n%s" % (t, f))

    def test_w17_el_minimo(self):
        """Regla 1. Decisión del evaluador: si el de bajada y el de subida no son el mismo, se ven los dos."""
        f, = self.fotos(LENTAS)
        t = self.wan(f, "wan9")
        subida = B.cifra(t, 480)
        self.assertIsNotNone(subida, "%s" % f)
        uno = B.cifra(t, 800, subida[1])
        self.assertTrue(uno and B.cifra(t, 400, uno[1]), "faltan los dos mínimos, 800 y 400: «%s»" % t)
        t = self.wan(f, "wan8")
        self.assertIn(RAYA, t.texto, "sin mínimo, «—»: «%s»" % t)

    def test_w18_cada_nivel_se_lee_sin_color(self):
        """Con las mismas cifras o sin ellas, un nivel no se distingue de otro solo por el color."""
        f = self.fotos(NIVELES)[0]
        g, h = self.fotos(CAIDA)[0], self.fotos(HUECOS)[0]
        de = lambda foto, n: B.forma(self.wan(foto, n), [n])  # noqa: E731
        self.distintas({"sana": de(f, "wan1"), "ámbar por pérdida": de(f, "wan2"), "caída": de(g, "wan1"), "sin saber si está arriba": de(h, "wan9")},
                       "una WAN")
        self.assertEqual(de(f, "wan1"), de(f, "wan4"), "dos WAN sanas se leen distinto.\n%s" % f)
        self.assertNotEqual(de(f, "wan4"), de(f, "wan6"), "la latencia de 200 ms solo se nota por el color.\n%s" % f)
        lentas, = self.fotos(LENTAS)
        self.distintas({"dentro del mínimo": de(lentas, "wan2"), "bajada lenta": de(lentas, "wan1"), "subida lenta": de(lentas, "wan4"),
                        "las dos": de(lentas, "wan6")}, "la velocidad")

    def test_w19_lo_que_falta_es_una_raya(self):
        """Regla 10: «—», nunca 0 ni verde."""
        f, = self.fotos(HUECOS)
        entera = self.wan(f, "wan1")
        palabras = lambda t, n: [x for x in t.texto.split() if x != n]  # noqa: E731
        for i, campo in enumerate(CAMPOS + ("slo_bajada_mbps",)):
            n = "wan%d" % (i + 2)
            with self.subTest(campo):
                t = self.wan(f, n)
                nuevas = palabras(t, n)
                for x in palabras(entera, "wan1"):
                    if x in nuevas:
                        nuevas.remove(x)
                self.assertIn(RAYA, "".join(nuevas), "sin %s no pone «—»: «%s»\n%s" % (campo, t, f))
                self.assertFalse([x for x in nuevas if re.search(r"\d", x)], "sin %s pone una cifra: «%s»\n%s" % (campo, t, f))
        for n in ("wan9", "wan10"):
            self.nivel(self.wan(f, n), n, None, f, "sin saber si está arriba")
        t = self.wan(f, "wan10")
        self.assertIsNone(re.search(r"\d", t.texto.replace("wan10", "")), "sin ningún dato, una cifra: «%s»" % t)
        self.assertEqual(t.tonos(), set(), "sin ningún dato, un color: «%s»\n%s" % (t, f))
        # Que falte la pérdida o la latencia no la deja en ámbar ni en rojo.
        for n in ("wan3", "wan4"):
            self.assertLessEqual(B.cabeza(self.wan(f, n), n), {VERDE}, "%s" % f)

    def test_w20_el_tunel_pia(self):
        """Regla 4 y AC-102: arriba o caído y cuántos equipos; ámbar si está caído o si salen sin pasar por él."""
        formas = {}
        for f, (que, pia, nivel, lee) in zip(self.fotos(PIAS), TUNEL):
            with self.subTest(que):
                t = self.wan(f, "PIA")
                formas[que] = B.forma(t)
                self.assertRegex(t.texto, lee, "PIA %s.\n%s" % (que, f))
                self.nivel(t, "PIA", nivel, f, que)
                self.assertNotIn(ROJO, t.tonos(), "PIA nunca va en rojo.\n%s" % f)
                if pia["equipos"] is None:
                    self.assertIsNone(re.search(r"\b0\b", t.texto), "«0» donde falta el dato: «%s»" % t)
                if "arriba" not in lee and "sin saber" not in que:
                    self.assertNotRegex(t.texto, r"\barriba\b", "PIA %s.\n%s" % (que, f))
        self.distintas({k: formas.get(k) for k in ("bien", "caído", "sin pasar por él", "no se sabe")}, "PIA")

    def test_w22_sin_pia_en_el_resumen(self):
        """Un vanaheimd o un Nornas anteriores no lo traen: se lee como que no se sabe."""
        for f in self.fotos(SIN_PIA):
            t = self.wan(f, "PIA")
            self.assertIn(RAYA, t.texto, "%s" % f)
            self.assertEqual((t.tonos(), re.search(r"\d|arriba|ca[ií]do", t.texto)), (set(), None), "afirma algo que no sabe: «%s»\n%s" % (t, f))

    def test_w21_sin_ninguna_wan(self):
        """Regla 10: el bloque no da por buena una red de la que no sabe nada."""
        sin_wan, sin_mimir = self.fotos(VACIO)
        self.wan(sin_wan, "PIA")
        for f in (sin_wan, sin_mimir):
            self.assertNotRegex(f.bloque(RED), r"\bwan\d", "enseña una WAN que no viene.\n%s" % f)
        for x in B.renglones(sin_mimir, RED):
            self.assertEqual(B.Texto([x]).tonos(), set(), "sin Mimir, algo con color.\n%s" % sin_mimir)


if __name__ == "__main__":
    unittest.main()

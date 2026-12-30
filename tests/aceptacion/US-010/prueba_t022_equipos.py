"""T-022 (HIG-296) · el mismo fallo en dos equipos, cuando cada incidente se queda en una línea estrecha: las dos no pueden leerse igual.

Oráculo: la excepción a la decisión 18 que aprobó Jeremi el 2026-12-29 (README, «El equipo antes que una palabra entera») y las decisiones 28 a 31.
Lo que se exige de una línea está en `con_equipo`, y lo que cabe en ella, en `Lectura.cabria` (apoyo_t022).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t022 as C  # noqa: E402
import prueba_t022_estatica as E  # noqa: E402
from apoyo_t022 import DIA, HORA, NORMAL, PEQUENO, aviso, critico, incidente, resumen  # noqa: E402

A, B = C.A, C.B
serie = B.serie

CASA = ("midgard", "nidavellir")
#: (servicio, título, alertas además de la primera, equipos). Con 120 columnas y un nombre de catorce letras, al título le quedan unas 17.
ESTRECHAS = [("respaldo-fotos", "Contenedor caído", 0, CASA), ("traefik", "Reiniciándose", 0, CASA), ("loki", "Servicio sin responder", 0, CASA),
             ("mimir", "Respaldos atrasados", 0, CASA), ("grafana", "Unidad en fallo desde el arranque", 0, CASA), ("tempo", "Contenedor caído", 2, CASA),
             ("ntp", "Desincronizado del todo", 0, ("pi", "nas")), ("valkey", "Contenedor caído", 11, CASA)]
#: Con nombres cortos quedan unas 25: solo falta sitio con el título más largo.
HOLGADAS = [("motor", "Contenedor caído", 0, CASA), ("hive", "Contenedor caído", 2, CASA), ("loki", "Redundancia insuficiente", 2, CASA),
            ("tempo", "Sincronización detenida", 2, CASA), ("mimir", "Cola atascada", 0, CASA), ("nats", "Contenedor caído", 11, CASA)]


def en_dos(lista, hacer=critico, mas=True):
    """Cada fallo en sus dos equipos, seguidos, de más antiguo a más nuevo. Todas las antigüedades ocupan lo mismo."""
    todos = [(ident, titulo, n, x) for ident, titulo, n, equipos in lista for x in equipos]
    return [hacer(ident, titulo, hace=(40 - i) * HORA + 300, host=x, **({"mas": n} if mas else {})) for i, (ident, titulo, n, x) in enumerate(todos)]


def antes(n, hacer=critico):
    """Otros más antiguos, que se quedan con las líneas que sobran."""
    return [hacer("otro-%s" % x, "Fallo sin más", hace=47 * HORA - i * 600) for i, x in enumerate("abcdefghijklmnopqrstuvwxyz"[:n])]


MAS_HOLGADAS = [("dns", "Contenedor caído", 0, CASA), ("ntp", "Reiniciándose", 0, CASA), ("smtp", "Certificados caducados", 2, CASA),
                ("ssh", "Respaldos atrasados", 0, CASA), ("vpn", "Servicio sin responder", 11, CASA)]
VEINTIDOS = antes(6) + en_dos(ESTRECHAS)
#: (qué es, entradas en su orden)
LISTAS = [("doce", en_dos(HOLGADAS)), ("dieciséis", en_dos(ESTRECHAS)), ("veintidós", VEINTIDOS), ("veintidós, nombres cortos", en_dos(HOLGADAS + MAS_HOLGADAS)),
          ("más de los que caben", antes(8) + en_dos(ESTRECHAS)), ("en ámbar", [incidente(c.id, c.titulo, hace=c.hace, host=c.host, mas=c.mas) for c in VEINTIDOS]),
          ("avisos", [critico("primero", "Uno en rojo", hace=3 * DIA)] + en_dos(ESTRECHAS + HOLGADAS[:3], aviso, mas=False))]
JUSTAS = [serie("d-justas-%dx%d" % t, [resumen(x[::-1]) for _n, x in LISTAS], t) for t in (NORMAL, (126, 31), (140, 30))]
#: Aquí cada línea tiene sitio de sobra para el equipo y alguna palabra entera.
ANCHAS = [serie("d-anchas-%dx%d" % t, [resumen(x[::-1]) for _n, x in LISTAS], t) for t in (PEQUENO, (119, 40), (200, 30))]


class D_Equipos(C.ConVor):

    def test_d11_el_equipo_se_ve_aunque_haya_que_partir_una_palabra(self):
        """Doce o más en 120x30 y algo más: donde el equipo cabe, se ve; y el mismo fallo en dos equipos no se lee igual."""
        for ident in JUSTAS:
            for i, (f, (que, cosas)) in enumerate(zip(self.fotos(ident), LISTAS)):
                with self.subTest(ident, lista=que):
                    lee, _fuera = self.repartido(f, cosas, C.pasado(self.caso(ident), i, f))
                    for a, b in zip(lee.vistas, lee.vistas[1:]):
                        if (a.id, a.titulo) == (b.id, b.titulo) and all(C.a_la_vista(lee.textos[c].texto, c.host) for c in (a, b)):
                            x, y = (C.RE_CUANDO.sub("", str(lee.textos[c])) for c in (a, b))
                            self.assertNotEqual(x.split(), y.split(), "no se sabe en qué equipo es cada una.\n%s" % f)

    def test_d12_si_cabe_no_se_parte_nada(self):
        """El caso contrario: con sitio, la primera palabra entera, el equipo a la vista y ninguna palabra a medias."""
        for ident in ANCHAS:
            for i, (f, (que, cosas)) in enumerate(zip(self.fotos(ident), LISTAS)):
                with self.subTest(ident, lista=que):
                    lee, _fuera = self.repartido(f, cosas, C.pasado(self.caso(ident), i, f))
                    for c in lee.vistas:
                        t = lee.textos[c]
                        vistas, _detras = C.palabras_a_la_vista(t, c.titulo, t.texto.index(c.id) + len(c.id))
                        self.assertGreater(vistas, 0, "parte una palabra, y había sitio: «%s»\n%s" % (t, f))
                        self.assertTrue(not c.host or C.a_la_vista(t.texto, c.host), "no dice de qué equipo es: «%s»\n%s" % (t, f))

    def test_d13_la_lectura(self):
        """Las comprobaciones, en pantallas pintadas a mano: aceptan todo lo que vale y rechazan cada defecto."""
        def una(texto, sitio, titulo="Contenedor caído", mas=0, host="midgard", **otra):
            c = critico("motor", titulo, hace=12 * HORA, mas=mas, host=host)
            lee = C.Lectura(E.pintada((" ■ motor %s hace 12 h" % texto.ljust(sitio),) + otra.get("detras", ())), [c])
            return C.ConVor().entrada(lee, c, entero=False)

        fallo, dos_lineas = {"titulo": "Unidad en fallo"}, {"titulo": "Contenedor caído otra vez", "detras": ("         caído",)}
        for sitio, texto, mas in (
                (17, "Conte… en mid…", {}), (17, "Contene… en mid…", {}), (17, "Con… en midgard", {}), (17, "Con... en mid...", {}), (12, "Con… en mid…", {}),
                (19, "Contenedor… en mid…", {}), (24, "Contenedor… en midgard", {}), (11, "Contenedor…", {}), (9, "Contened…", {}), (17, "midgard · Conte…", {}),
                (17, "Con… (+2) en mid…", {"mas": 2}), (17, "Contenedor… (+11)", {"mas": 11}), (17, "Reini… en mid…", {"titulo": "Reiniciándose"}),
                (16, "Contenedo… en pi", {"host": "pi"}), (17, "Unidad… en mid…", fallo), (18, "Unidad en… en mid…", fallo)):
            with self.subTest(texto, sitio=sitio):
                self.assertFalse(una(texto, sitio, **mas))
        self.assertTrue(una("Caído en midgard", 17, titulo="Caído"))
        self.assertTrue(una("Caído en mid…", 14, titulo="Caído"))
        for que, sitio, texto, mas in (
                ("sin equipo, y cabía", 17, "Contenedor…", {}), ("sin equipo, y cabía justo", 12, "Contenedor…", {}), ("parte y no dice el equipo", 17, "Contene…", {}),
                ("parte, y cabía entera", 19, "Contened… en mid…", {}), ("parte por ver más del equipo", 21, "Contene… en midgard", {}),
                ("una letra del equipo", 17, "Contenedo… en m…", {}), ("dos letras del título", 17, "Co… en midgard", {}), ("el equipo que no es", 17, "Conte… en nid…", {}),
                ("parte la segunda", 24, "Contenedor ca… en mid…", {}), ("sin «…»", 17, "Conte en mid…", {}), ("sin «…» y con otro «en»", 17, "Unidad en mid…", fallo),
                ("pierde el +2", 17, "Conte… en mid…", {"mas": 2}), ("nada del título", 17, "en midgard", {}), ("en dos líneas también cabe", 17, "Contenedor…", dos_lineas)):
            with self.subTest(que), self.assertRaises(AssertionError):
                una(texto, sitio, **mas)


if __name__ == "__main__":
    unittest.main()

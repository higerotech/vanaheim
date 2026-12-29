"""T-020 (HIG-291) · qué se ve: la cabecera, los cuatro bloques, las WAN con sus incidentes y el pie; y en cuánto tiempo.

Oráculo: X1 de T-020, reglas 2, 4, 5, 6 y 10; AC-007, AC-100, AC-101 y AC-106.
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t020 as A  # noqa: E402
from apoyo_t020 import (ARRANCA, CONSOLA, esperar, fijo, foto, inc, lanzar, mensaje, orden, resumen, servidor, tam,  # noqa: E402
                        ver)

TITULO = "WAN 02 degradada"
DEGRADADA = mensaje("DEGRADADA", inc("wan2", "warning", TITULO), motivo="Un incidente")

# --- p11: AC-100, en los dos sitios donde corre
CONSOLA_80 = A.caso("consola", [ARRANCA, lanzar((80, 24), env=CONSOLA), ver(TITULO), foto("f")], servidor(fijo(DEGRADADA)))
POR_SSH = A.caso("ssh", [ARRANCA, lanzar((120, 40), uid=A.UID_JALCALA, argv0="vor"), ver(TITULO), foto("f")], servidor(fijo(DEGRADADA)))
ESCUETO = A.caso("escueto", [ARRANCA, lanzar((100, 30), env={}), ver(TITULO), foto("f")], servidor(fijo(DEGRADADA)))

# --- p12: el estado es el de la cabecera, y nada lo cambia
CAIDA = resumen("CRITICA", ({"wan": "wan1", "up": 0, "perdida_pct": 100}, "wan2"), [inc("wan1", "critical", "WAN 01 caída")])
LENTA = resumen("NORMAL", ({"wan": "wan1", "bajada_mbps": 10, "slo_bajada_mbps": 900, "subida_mbps": 1, "slo_subida_mbps": 900}, "wan2"))
ESTADOS = [
    ("NORMAL", mensaje("NORMAL")), ("DEGRADADA", DEGRADADA), ("CRITICA", mensaje("CRITICA", res=CAIDA)),
    ("NORMAL", mensaje("NORMAL", res=LENTA, motivo="WAN por debajo de su mínimo")),  # X1: no añade nada a la cabecera
    ("SIN_DATOS", mensaje("SIN_DATOS", edad_s=75, fallo="sin_respuesta", motivo="Nornas no responde")),  # el resumen decía NORMAL
    ("NORMAL", mensaje("NORMAL", res=CAIDA)),  # el del resumen no manda: manda el de la cabecera
    (None, mensaje(None, res=None, fallo="sin_autorizacion")), ("DEGRADADA", mensaje("DEGRADADA")),
    ("SIN_DATOS", mensaje("SIN_DATOS", res=None, fallo="sin_configurar")),
]


def uno_a_uno(mensajes, final=()):
    """(guion, pasos): cada mensaje sale cuando el anterior ya está en su foto."""
    guion, pasos = [["leer"]], []
    for i, m in enumerate(mensajes):
        guion += [["orden", "o%d" % i], ["mandar", m]]
        pasos += [orden("o%d" % i), foto("f%d" % i, calma=0.6)]
    return guion, pasos + list(final)


_GUION, _PASOS = uno_a_uno([m for _e, m in ESTADOS])
TODOS_LOS_ESTADOS = A.caso("estados", [ARRANCA, lanzar()] + _PASOS, servidor(_GUION))

# --- p13, p14: la gravedad, también sin color
GRAVEDADES = [mensaje("DEGRADADA", inc("wan2", s, "Mismo texto")) for s in ("critical", "warning")] + [mensaje("DEGRADADA")]
_GUION, _PASOS = uno_a_uno(GRAVEDADES)
GRAVEDAD = A.caso("gravedad", [ARRANCA, lanzar()] + _PASOS, servidor(_GUION))
GRAVEDAD_80 = A.caso("gravedad80", [ARRANCA, lanzar((80, 24), env=CONSOLA)] + _PASOS, servidor(_GUION))

# --- p15: varias WAN y varios incidentes
VARIOS = mensaje("CRITICA", inc("wan1", "warning", "Pierde paquetes"), inc("wan1", "critical", "Sin salida"), inc("wan3", "warning", "Va lenta"),
                 inc("wan7", "critical", "No está en la lista"), inc("nidavellir", "critical", "Equipo apagado", tipo="host"),
                 inc("wan2", "critical", "Servicio con nombre raro", tipo="servicio", host="midgard"), wan=("wan1", "wan2", "wan3"))
UNA = mensaje("NORMAL", wan=("wan1",))
_GUION, _PASOS = uno_a_uno([VARIOS, UNA])
VARIAS = A.caso("varias", [ARRANCA, lanzar()] + _PASOS, servidor(_GUION))
MUCHAS = mensaje("DEGRADADA", inc("wan40", "warning", "La del final"), wan=["wan%d" % i for i in range(1, 41)])
DESBORDA = A.caso("desborda", [ARRANCA, lanzar((80, 24)), ver("wan1"), foto("80"), tam(120, 40), foto("120")], servidor(fijo(MUCHAS)))

# --- p16: resúmenes incompletos o sin resumen
INCOMPLETOS = [
    ("DEGRADADA", DEGRADADA), ("DEGRADADA", mensaje("DEGRADADA", res=None, resumen_omitido=True)), ("DEGRADADA", DEGRADADA),
    ("CRITICA", mensaje("CRITICA", res=dict(resumen("CRITICA"), wan=None), incompletas=["wan"])),
    ("DEGRADADA", DEGRADADA), ("CRITICA", mensaje("CRITICA", res=dict(resumen("CRITICA"), incidentes=None), incompletas=["incidentes"])),
    ("DEGRADADA", DEGRADADA), (None, mensaje(None, res=None, fallo="sin_autorizacion")),
    ("NORMAL", mensaje("NORMAL", wan=())),
]
_GUION, _PASOS = uno_a_uno([m for _e, m in INCOMPLETOS])
SIN_RESUMEN = A.caso("sin-resumen", [ARRANCA, lanzar()] + _PASOS, servidor(_GUION))

# --- p17: la distribución
TAMANOS = [(120, 30), (119, 30), (120, 29), (80, 24), (240, 67), (119, 67), (200, 30), (240, 29), (100, 40)]
DISTRIBUCION = A.caso("distribucion", [ARRANCA, lanzar((90, 28)), ver(TITULO)] +
                      [p for c, f in TAMANOS for p in (tam(c, f), foto("%dx%d" % (c, f), calma=0.6))], servidor(fijo(DEGRADADA, cada=5)))

# --- p19: el pie
OTRA_VERSION = mensaje("NORMAL", version="7.8.9-prueba")
_GUION, _PASOS = uno_a_uno([mensaje("NORMAL"), OTRA_VERSION, mensaje("NORMAL")])
PIE = A.caso("pie", [ARRANCA, lanzar((80, 24))] + _PASOS, servidor(_GUION))

# --- p20: la primera pantalla. Van solas, para medir a Vör y no al resto de la suite.
RAPIDA = A.caso("rapida", [ARRANCA, lanzar((240, 67)), ver(TITULO, 6), foto("f")], servidor(fijo(DEGRADADA)), solo=True)
SIN_SERVIDOR = A.caso("sin-servidor", [lanzar((80, 24)), ver("SENSORES", 6), foto("f")], solo=True)
SATURADO = A.caso("saturado", [ARRANCA, lanzar((80, 24)), ver("SENSORES", 6), foto("f")], servidor(cola_llena=True), solo=True)
MUDO = A.caso("mudo", [ARRANCA, lanzar((80, 24)), ver("SENSORES", 6), foto("f")], servidor([]), solo=True)

# --- p21, p22: los datos nuevos, y no repintar lo que no cambia
SEGUIDOS = [mensaje(e, inc("wan2", "warning", "Aviso número %d" % i)) for i, e in enumerate(("DEGRADADA", "CRITICA", "DEGRADADA", "CRITICA"))]
RITMO = A.caso("ritmo", [ARRANCA, lanzar(), esperar(17)], servidor([["leer"], ["todos", SEGUIDOS, 5]]))
OTRO_TITULO = mensaje("DEGRADADA", inc("wan2", "warning", "WAN 02 recuperada"), motivo="Un incidente")
QUIETO = A.caso("quieto", [ARRANCA, lanzar((240, 67)), ver(TITULO), foto("antes", calma=0.8), esperar(10), foto("despues"), orden("cambia"),
                           foto("cambiada", calma=1.5)],
                servidor([["leer"], ["mandar", DEGRADADA], ["esperar", 4], ["mandar", DEGRADADA], ["esperar", 4], ["mandar", DEGRADADA],
                          ["orden", "cambia"], ["mandar", OTRO_TITULO]]))


class P_Pantalla(A.ConVor):

    def test_p11_la_wan_con_su_incidente(self):
        """AC-100, en la consola (80x24, TERM=linux, como login lanza la shell de `vor`), por ssh, y sin ninguna variable."""
        for ident in (CONSOLA_80, POR_SSH, ESCUETO):
            with self.subTest(ident):
                res = self.caso(ident)
                f = self.foto(res, "f")
                self.dice(f, "DEGRADADA", res)
                self.marcada(f, "wan2", TITULO, res)
                self.assertRegex(f.bloque("RED"), r"\bwan1\b", "faltan WAN.\n%s" % f)

    def test_p12_el_mismo_estado_que_el_resumen(self):
        """AC-101. Ni las WAN, ni los incidentes, ni el estado de un resumen viejo cambian lo que dice la cabecera."""
        res = self.caso(TODOS_LOS_ESTADOS)
        for i, (estado, _m) in enumerate(ESTADOS):
            with self.subTest(i=i, estado=estado):
                self.dice(self.foto(res, "f%d" % i), estado, res)

    def test_p13_la_gravedad_no_va_solo_en_el_color(self):
        """Regla 5: con el mismo título, el texto del bloque cambia con la gravedad; y solo en la WAN afectada."""
        for ident in (GRAVEDAD, GRAVEDAD_80):
            with self.subTest(ident):
                res = self.caso(ident)
                fotos = [self.foto(res, "f%d" % i) for i in range(3)]
                for f in fotos[:2]:
                    self.marcada(f, "wan2", "Mismo texto", res)
                textos = [f.bloque("RED") for f in fotos]
                self.assertNotEqual(textos[0], textos[1], "un incidente crítico y un aviso se leen igual.\n%s\n%s" % tuple(fotos[:2]))
                una = [[x for x in f.filas_de("RED") if "wan1" in x] for f in fotos]
                self.assertEqual([len(x) for x in una], [1, 1, 1], "wan1, en una línea suya.\n%s" % fotos[0])
                self.assertEqual((una[0], una[1]), (una[2], una[2]), "marca una WAN que no tiene ningún incidente.\n%s" % fotos[0])

    def test_p14_un_incidente_resuelto_desaparece(self):
        res = self.caso(GRAVEDAD)
        f = self.foto(res, "f2")
        self.assertNotIn("Mismo", f.texto, "queda algo del incidente anterior.\n%s" % f)
        self.assertRegex(f.bloque("RED"), r"\bwan2\b")

    def test_p15_varias_wan_y_varios_incidentes(self):
        """Dos en una WAN, uno en otra y uno de una WAN que no está en la lista. Los de otras cosas no van en el bloque de red."""
        res = self.caso(VARIAS)
        f = self.foto(res, "f0")
        for wan, titulo in (("wan1", "Pierde paquetes"), ("wan1", "Sin salida"), ("wan3", "Va lenta"), ("wan7", "No está en la lista")):
            self.marcada(f, wan, titulo, res)
        self.assertRegex(f.bloque("RED"), r"\bwan2\b")
        for ajeno in ("Equipo apagado", "Servicio con nombre raro"):
            self.assertNotIn(ajeno, f.bloque("RED"), "no es un incidente de una WAN.\n%s" % f)
        f = self.foto(res, "f1")
        self.assertEqual(sorted(set(re.findall(r"\bwan\d+\b", f.bloque("RED")))), ["wan1"], "enseña WAN que ya no están.\n%s" % f)

    def test_p16_sin_resumen_o_incompleto(self):
        """Lo que falta llega como null y no es un mensaje ilegible. De un resumen anterior no queda nada."""
        res = self.caso(SIN_RESUMEN)
        for i, (estado, m) in enumerate(INCOMPLETOS):
            with self.subTest(i=i):
                f = self.foto(res, "f%d" % i)
                self.dice(f, estado, res)
                self.assertNotIn(A.ILEGIBLE, f.texto.lower(), "no es ilegible.\n%s" % f)
                if m is not DEGRADADA:
                    self.assertNotIn(TITULO, f.texto, "enseña un incidente que el mensaje no trae.\n%s" % f)

    def test_p17_dos_columnas_desde_120x30(self):
        res = self.caso(DISTRIBUCION)
        for c, f in TAMANOS:
            with self.subTest("%dx%d" % (c, f)):
                v = self.foto(res, "%dx%d" % (c, f))
                t = {b: x[0] for b, x in v.titulos().items()}
                red, nodos, alertas, sensores = (t[b] for b in A.BLOQUES)
                if c >= A.DOS_COLUMNAS[0] and f >= A.DOS_COLUMNAS[1]:
                    self.assertEqual((red[1], alertas[1]), (nodos[1], sensores[1]), "dos columnas alineadas.\n%s" % v)
                    self.assertGreater(alertas[1], red[1] + c // 4, "alertas y sensores, a la derecha.\n%s" % v)
                    self.assertTrue(red[0] < nodos[0] and alertas[0] < sensores[0], "el orden de cada columna.\n%s" % v)
                    self.assertTrue(alertas[0] < nodos[0] and red[0] < sensores[0], "las dos columnas, una al lado de la otra.\n%s" % v)
                else:
                    self.assertEqual({x[1] for x in t.values()}, {red[1]}, "apilados por debajo de 120x30.\n%s" % v)
                    self.assertTrue(red[0] < nodos[0] < alertas[0] < sensores[0], "apilados, en su orden.\n%s" % v)
                self.dice(v, "DEGRADADA", res)
                self.marcada(v, "wan2", TITULO, res)
                self.assertNotIn(A.RESIDUO, v.texto, "queda sin pintar algo de antes del cambio de tamaño.\n%s" % v)

    def test_p18_ningun_bloque_esta_vacio(self):
        """Los cuatro tienen contenido desde T-022: el incidente está también en ALERTAS, y SENSORES dice que no hay ninguno."""
        for ident in (CONSOLA_80, POR_SSH):
            f = self.foto(self.caso(ident), "f")
            for b in A.BLOQUES:
                self.assertNotIn(A.SIN_CONTENIDO, f.bloque(b).lower(), "«%s» en el bloque %s.\n%s" % (A.SIN_CONTENIDO, b, f))
            self.assertIn(TITULO, f.bloque("ALERTAS"), "%s" % f)
            self.assertIn(A.SIN_SENSORES, f.bloque("SENSORES").lower(), "%s" % f)

    def test_p19_el_pie(self):
        """Reglas 7 y 10: versión y commit, las dos versiones si no coinciden, y solo las teclas que funcionan."""
        res = self.caso(PIE)
        commit = A.entorno().versiones["uno"][2]
        for i in range(3):
            f = self.foto(res, "f%d" % i)
            self.assertIn(A.version_del_arbol(), f.pie, "falta la versión de Vör.\n%s" % f)
            self.assertIn(commit[:7], f.pie, "falta el commit (AC-007).\n%s" % f)
            self.assertEqual("7.8.9-prueba" in f.pie, i == 1, "la versión de vanaheimd, solo si es otra.\n%s" % f)
            self.assertRegex(f.pie, r"(?<!\w)q(?!\w)")
            self.assertIn("Ctrl+C", f.pie)
            self.assertIsNone(re.search(r"\b(Tab|Intro|Enter|Esc|F\d+|ayuda|filtr\w*|flechas)\b|[?↑↓←→⏎]", f.pie, re.I),
                              "anuncia teclas que no hacen nada (regla 7).\n%s" % f)

    def test_p20_primera_pantalla_en_2_s(self):
        """AC-106: con datos, sin servidor, con uno que no da abasto y con uno que acepta y calla."""
        res = self.caso(RAPIDA)
        t = res.a.primera(lambda v: v.completa() and v.estados() == ["DEGRADADA"] and TITULO in v.bloque("RED"))
        self.assertIsNotNone(t, res.ver())
        self.assertLessEqual(t - res.a.t, A.PRIMERA_S, "primera pantalla, con datos.\n" + res.ver())
        for ident in (SIN_SERVIDOR, SATURADO, MUDO):
            with self.subTest(ident):
                res = self.caso(ident)
                t = res.a.primera(lambda v: v.completa() and bool(v.pie))
                self.assertIsNotNone(t, "no pinta nada mientras no hay datos.\n" + res.ver())
                self.assertLessEqual(t - res.a.t, A.PRIMERA_S, "primera pantalla, sin datos.\n" + res.ver())
                self.dice(self.foto(res, "f"), "SIN_DATOS", res)

    def test_p21_cada_mensaje_se_ve_al_llegar(self):
        res = self.caso(RITMO)
        self.assertEqual(len(res.conexiones), 1, "una sola conexión mientras todo va bien.\n" + res.ver())
        for i, m in enumerate(SEGUIDOS):
            self.a_la_vista(res, m, lambda v, i=i: v.completa() and "Aviso número %d" % i in v.bloque("RED"), que=str(i))
        self.assertEqual([v for v in res.a.vistas if v.t > res.enviado(SEGUIDOS[0]) + A.PRONTO_S and v.completa()
                          and v.estados() == ["SIN DATOS"]], [], "dice SIN DATOS con mensajes cada 5 s.\n" + res.ver())

    def test_p22_solo_se_redibuja_lo_que_cambia(self):
        """Regla 6, por los bytes que salen: en 10 s con el mismo mensaje, casi nada; con uno nuevo, poco."""
        res = self.caso(QUIETO)
        self.foto(res, "cambiada")
        quieto, cambio = res.a.bytes_entre("antes", "despues"), res.a.bytes_entre("despues", "cambiada")
        self.assertLess(len(quieto), A.QUIETO_BYTES, "repinta sin que nada cambie: %d bytes en 10 s.\n%s" % (len(quieto), res.ver()))
        self.assertTrue(b"recuperada" in cambio or "recuperada" in self.foto(res, "cambiada").texto, res.ver())
        self.assertLess(len(cambio), A.QUIETO_BYTES, "repinta de más para cambiar un título: %d bytes.\n%s" % (len(cambio), res.ver()))
        self.assertNotIn(b"\x1b[2J", quieto + cambio, "borra la pantalla entera sin que cambie de tamaño.\n" + res.ver())

    def test_p23_lo_que_no_cabe_se_dice(self):
        """Decisión del evaluador: si la lista no cabe, el bloque dice cuántas líneas faltan, con «+N»."""
        res = self.caso(DESBORDA)
        for nombre in ("80", "120"):
            f = self.foto(res, nombre)
            self.dice(f, "DEGRADADA", res)
            vistas = set(re.findall(r"\bwan\d+\b", f.bloque("RED")))
            self.assertTrue(vistas, "no enseña ninguna WAN.\n%s" % f)
            self.assertLess(len(vistas), 40)
            self.assertRegex(f.bloque("RED"), A.RE_MAS, "corta la lista sin decirlo.\n%s" % f)
        for ident in (POR_SSH, CONSOLA_80):
            f = self.foto(self.caso(ident), "f")
            self.assertIsNone(A.RE_MAS.search(f.bloque("RED")), "dice que falta algo, y cabe todo.\n%s" % f)


if __name__ == "__main__":
    unittest.main()

"""T-021 (HIG-295) · que quepa: los tamaños, lo que se ve antes cuando falta sitio, los nombres raros, SIN DATOS y el `vanaheimd` real.

Oráculo: X1 de T-021, reglas 5, 7, 10 y 11; AC-102, AC-103 y AC-114; X1 de T-020, reglas 3 y 9.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t021 as B  # noqa: E402
from apoyo_t021 import (A, AMBAR, ARRANCA, CASA, DIA, GRANDE, NO_RESPONDE, NODOS, NORMAL, NULOS, PEQUENO, PIA, RED, ROJO, SANAS, VERDE,  # noqa: E402
                        actualizacion, casa, foto, fs, lanzar, marca, orden, respaldo, serie, servicios, servidor, ver, wan)

T11 = A.T11

# --- s11: todo bien, en todos los tamaños
TAMANOS = [PEQUENO, (80, 25), (100, 30), (119, 40), NORMAL, (120, 40), GRANDE, (240, 67)]
SANA = [serie("s-sana-%dx%d" % t, [casa()], t, env=A.CONSOLA if t == PEQUENO else None) for t in TAMANOS]

# --- s12: no cabe todo, y lo que falla está al final
MUCHOS = [("equipo-%s" % x, {}) for x in "abcdefghijkl"]
CAIDAS = ["servicio-caido-" + x + y for x in "abcde" for y in "abcdefgh"]
LENTAS = [wan("wan%d" % i, perdida_pct=4) for i in range(3, 23)]
SIN_SITIO = [
    # Un nodo con cuarenta servicios caídos no esconde a los otros dos, que también fallan.
    casa(midgard={"servicios": servicios(60, *CAIDAS)}, nidavellir=dict(NULOS, up=0), vanaheim={"cpu_temperatura_c": 95}),
    # Doce equipos sanos no esconden al último, que no responde.
    casa(mas=MUCHOS + [("ultimo", dict(NULOS, up=0))]),
    # Veinte WAN en ámbar no esconden a la última, caída.
    casa(wans=LENTAS + [wan("wan77", up=0)]),
    # Veinte sanas tampoco esconden a una en ámbar, ni al túnel caído.
    casa(wans=[wan("wan%d" % i) for i in range(3, 23)] + [wan("wan77", perdida_pct=9)], pia=dict(PIA, tunel_up=0)),
    # Todo a la vez, con la red en verde.
    casa(mas=MUCHOS + [("ultimo", {"servicios": servicios(3, "servicio-caido-z")})], midgard={"fs": [fs("/datos", 0.01)]}),
    # Tampoco a uno del que Thor no dice nada (decisión 18).
    casa(mas=MUCHOS + [("ultimo", NULOS)]),
]
APRETADOS = [serie("s-apretado-%dx%d" % t, SIN_SITIO, t) for t in (PEQUENO, NORMAL)]
MENORES = [serie("s-menor-%dx%d" % t, [SIN_SITIO[0], SIN_SITIO[2], casa()], t) for t in ((80, 20), (60, 24), (50, 18))]
DIMINUTOS = A.caso("s-diminutos", [ARRANCA, lanzar(NORMAL), ver(marca(0))] +
                   [p for t in ((79, 23), (40, 12), (20, 8), (10, 4), (3, 3), (1, 1), (119, 29), (300, 10), (30, 100)) for p in (A.tam(*t), A.esperar(0.12))] +
                   [A.tam(*NORMAL), foto("0", calma=0.8)], servidor([["leer"], ["mandar", A.linea(A.objeto("NORMAL", res=SIN_SITIO[0], version=marca(0)))]]))

# --- s13: pocos fallos, y caben
UNOS = casa(wans=(wan("wan1", up=0), SANAS[1]), nidavellir={"servicios": servicios(50, "motor-de-colas")})
CABEN = [serie("s-caben-%dx%d" % t, [UNOS], t) for t in (PEQUENO, NORMAL)]

# --- s14: nombres raros. «antes» y «despues» tienen que leerse.
RAROS = {"orden": "antes\x1b[2J\x1b[H\x1b]0;x\x07despues", "control": "antes\r\n\t\b\x7f\x9b2Jdespues", "direccion": "antes\u202e\u2066\u200bdespues",
         "invisible": "antes\u3164\u00ad\ufeff\U000e0041despues"}
ANCHOS = {"largo": "x" * 300, "largo-con-espacios": "nombre muy largo " * 17, "ancho": "全角の回線障害" * 40, "acentos": "a" + "\u0301" * 200,
          "vacio": "", "blanco": "  "}


def con_nombre(x):
    """El mismo texto en todo lo que tiene nombre: una WAN, un servicio caído, un punto de montaje, un respaldo y un host."""
    return casa(wans=SANAS + (wan(x, perdida_pct=3),), midgard={"servicios": servicios(9, x, "motor-de-colas"), "fs": [fs(x, 0.01)]},
                nidavellir={"fs": [fs(x, montado=0)], "respaldos": [respaldo(x, 40)]}, mas=[(x, {"servicios": servicios(4, x)})])


NOMBRES = {**RAROS, **ANCHOS}
HOSTILES = [serie("s-nombres-%dx%d" % t, [casa()] + [con_nombre(x) for x in NOMBRES.values()], t, libre=True) for t in (PEQUENO, NORMAL, GRANDE)]

# --- s15: cifras imposibles
IMPOSIBLES = [-1, -1e300, 1e300, 10 ** 18, 2 ** 64, 1.5e-9, 0.1 + 0.2]


def con_cifra(v):
    def cambiar(x):
        if isinstance(x, dict):
            return {k: cambiar(y) for k, y in x.items()}
        if isinstance(x, list):
            return [cambiar(y) for y in x]
        return v if isinstance(x, (int, float)) and not isinstance(x, bool) else x
    r = casa()
    return dict(r, **{k: cambiar(r[k]) for k in ("wan", "pia", "host", "hosts")})


CIFRAS = [serie("s-cifras-%dx%d" % t, [con_cifra(v) for v in IMPOSIBLES], t, libre=True) for t in (PEQUENO, GRANDE)]

# --- s16: SIN DATOS. La cabecera de una casa que va mal, primero reciente y luego de hace 75 s.
MALA = casa(wans=(wan("wan1", up=0), wan("wan2", perdida_pct=8)), pia=dict(PIA, desvio_activo=0),
            midgard={"cpu_temperatura_c": 95, "servicios": servicios(12, "motor-de-colas")},
            nidavellir={"respaldos": [respaldo("a", 40)], "actualizacion": actualizacion(40 * DIA, 0)}, vanaheim=dict(NULOS, up=0))
VIEJA = {"estado": "SIN_DATOS", "edad_s": 75, "fallo": "sin_respuesta", "motivo": "Nornas no responde"}
CADUCA = A.caso("s-caduca", [ARRANCA, lanzar(GRANDE)] + [p for i in range(3) for p in (orden("o%d" % i), ver(marca(i)), foto("c%d" % i))],
                servidor([["leer"]] + [x for i, c in enumerate(({}, VIEJA, {})) for x in (["orden", "o%d" % i], ["mandar", A.linea(A.objeto(
                    **dict({"estado": "NORMAL", "res": MALA, "version": marca(i)}, **c)))])]))
CALLADO = A.caso("s-callado", [ARRANCA, lanzar(GRANDE), ver(marca(0)), foto("c0"), A.esperar(11), foto("c1")],
                 servidor([["leer"], ["mandar", A.linea(A.objeto(estado="NORMAL", res=MALA, version=marca(0)))]], [["leer"]]))

# --- s17: nada de esto cambia la cabecera
PEOR = casa(wans=(wan("wan1", up=0), wan("wan2", up=0)), pia=dict(PIA, tunel_up=0), midgard=dict(NULOS, servicios=servicios(3, "a", "b", "c")),
            nidavellir=dict(NULOS, up=0), vanaheim={"cpu_temperatura_c": 99, "fs": [fs("/", 0)]})
CABECERA = [serie("s-cabecera-%d" % i, [(r, {"estado": e, "motivo": "Un motivo"}) for r in (casa(), PEOR, MALA, SIN_SITIO[0], SIN_SITIO[2])], NORMAL)
            for i, e in enumerate(("NORMAL", "DEGRADADA", "CRITICA"))]

# --- s18: el vanaheimd del árbol, con un Nornas falso
REAL = A.caso("s-real", [lanzar(NORMAL), ver("SENSORES"), A.paso("nucleo"), ver("wan2", 14), foto("f", calma=0.6)],
              nucleo={"programa": A.PROGRAMAS + "vanaheimd", "pi": T11.PI, "nornas": T11.MIDGARD, "puerto": T11.PUERTO, "conf": T11.texto_conf(),
                      "token": A.T10.nuevo_token() + "\n", "resumen": A.b64(json.dumps(B.conforme(casa())))})


class S_Sitio(B.ConVor):

    def test_s11_todo_bien_cabe_entero(self):
        """Regla 11: en 80x24 y en cualquiera mayor. Y nada lleva un color de aviso."""
        for ident in SANA:
            with self.subTest(ident):
                f, = self.fotos(ident)
                self.sana(f, casa())
                self.assertEqual(B.nodos_a_la_vista(f), list(CASA), "%s" % f)
                self.assertRegex(self.wan(f, "PIA").texto, r"arriba.*\b6\b")
                self.sin_avisar(f)
                self.otros_bloques(f)
                for b in (RED, NODOS):
                    vistos = set().union(*(B.Texto([x]).tonos() for x in B.renglones(f, b)))
                    self.assertLessEqual(vistos, {VERDE}, "todo va bien, y hay un aviso en %s.\n%s" % (b, f))
                    self.assertNotIn(B.RAYA, f.bloque(b), "no falta ningún dato.\n%s" % f)

    def test_s13_con_dos_fallos_tambien_se_sabe_todo(self):
        """Una WAN caída y un servicio: el otro, los nodos y las WAN siguen a la vista."""
        for ident in CABEN:
            with self.subTest(ident):
                f, = self.fotos(ident)
                self.nivel(self.wan(f, "wan1"), "wan1", ROJO, f)
                self.cifras_de_wan(f, SANAS[1])
                self.assertEqual(B.nodos_a_la_vista(f), list(CASA), "%s" % f)
                self.assertIn("motor-de-colas", self.nodo(f, "nidavellir").texto, "%s" % f)
                self.sin_avisar(f)

    def test_s12_lo_que_falla_antes_que_lo_sano(self):
        """Regla 11: cuando no cabe todo, y lo dice con «+N»."""
        for ident in APRETADOS:
            f = self.fotos(ident)
            with self.subTest(ident, caso="muchos servicios"):
                self.lo_primero(f[0], ident)
                self.assertRegex(f[0].bloque(NODOS), A.RE_MAS, "no caben los cuarenta y no lo dice.\n%s" % f[0])
                self.assertIn("servicio-caido-", self.nodo(f[0], "midgard").texto, "ningún nombre.\n%s" % f[0])
            with self.subTest(ident, caso="muchos equipos"):
                t = self.nodo(f[1], "ultimo", CASA + tuple(n for n, _c in MUCHOS))
                self.assertIn(NO_RESPONDE, t.texto, "%s" % f[1])
                if ident == APRETADOS[0]:
                    self.assertRegex(f[1].bloque(NODOS), A.RE_MAS, "no caben los dieciséis y no lo dice.\n%s" % f[1])
            with self.subTest(ident, caso="muchos equipos y uno que calla"):
                t = self.nodo(f[5], "ultimo", CASA + tuple(n for n, _c in MUCHOS))
                self.assertEqual(t.tonos(), {ROJO}, "«%s»\n%s" % (t, f[5]))
            with self.subTest(ident, caso="muchas WAN"):
                self.nivel(self.wan(f[2], "wan77"), "wan77", ROJO, f[2])
                self.nivel(self.wan(f[3], "PIA"), "PIA", AMBAR, f[3])
                self.nivel(self.wan(f[3], "wan77"), "wan77", AMBAR, f[3])
                for x in f[2:4]:
                    self.assertRegex(x.bloque(RED), A.RE_MAS, "no caben las veintiuna y no lo dice.\n%s" % x)
            with self.subTest(ident, caso="los dos extremos"):
                t = self.nodo(f[4], "ultimo", CASA + tuple(n for n, _c in MUCHOS))
                self.assertIn("2 de 3", t.texto, "%s" % f[4])
                self.assertIn("/datos", self.nodo(f[4], "midgard", CASA + tuple(n for n, _c in MUCHOS) + ("ultimo",)).texto, "%s" % f[4])

    def lo_primero(self, f, ident):
        """El primer caso: los tres nodos fallan, y los tres se ven."""
        self.assertIn("20 de 60", self.nodo(f, "midgard").texto, "%s\n%s" % (ident, f))
        self.assertIn(NO_RESPONDE, self.nodo(f, "nidavellir").texto, "%s\n%s" % (ident, f))
        self.assertIsNotNone(B.cifra(self.nodo(f, "vanaheim"), 95), "%s\n%s" % (ident, f))

    def test_s12b_por_debajo_de_80x24(self):
        """No se fija qué se recorta; sí que lo que falla siga a la vista."""
        for ident in MENORES:
            with self.subTest(ident):
                nodos, red, _sana = self.fotos(ident)
                self.assertIn(NO_RESPONDE, nodos.bloque(NODOS), "%s" % nodos)
                self.nivel(self.wan(red, "wan77"), "wan77", ROJO, red)
        res = self.caso(DIMINUTOS)
        self.lo_primero(self.foto(res, "0"), DIMINUTOS)
        self.assertNotIn(A.RESIDUO, self.foto(res, "0").texto, res.ver())

    def test_s14_nombres_raros(self):
        """AC-114. Que no sale ninguna orden para la terminal lo comprueba `_sano`. Aquí: nada se descoloca ni se pierde."""
        for ident in HOSTILES:
            sana, *resto = self.fotos(ident)
            for f, que in zip(resto, NOMBRES):
                with self.subTest(ident, nombre=que):
                    for b in B.VACIOS:
                        self.assertEqual(f.bloque(b), sana.bloque(b), "un nombre se sale de su bloque.\n%s" % f)
                    cabe = ident != HOSTILES[0]  # en 80x24, lo sano puede quedar fuera
                    for n in ("wan1", "wan2", "PIA") if cabe else ():
                        self.wan(f, n)
                    for n, dato in (("midgard", "7 de 9"), ("nidavellir", B.SIN_MONTAR), ("vanaheim", "4 de 4"))[:3 if cabe else 2]:
                        self.assertIn(dato, self.nodo(f, n).texto, "%s, con un nombre %s en otro sitio.\n%s" % (n, que, f))
                    if cabe:  # las cifras del propio dueño del nombre: la bajada de la WAN, y los servicios y el disco del host
                        for b, datos in ((RED, ("871",)), (NODOS, ("3 de 4", "45 ?%"))):
                            for dato in datos:
                                self.assertRegex(f.bloque(b), r"(?<![0-9])" + dato, "un nombre %s tapa las cifras de su fila.\n%s" % (que, f))
                    if que in RAROS:
                        for b in (RED, NODOS):
                            self.assertIn("antes", f.bloque(b), "%s" % f)
                    if que in ("direccion", "invisible") and cabe:
                        self.assertIn("antesdespues", f.bloque(NODOS), "queda algo en su sitio.\n%s" % f)

    def test_s15_cifras_imposibles(self):
        """Negativas, enormes o diminutas: vanaheimd solo mira que sean números. Vör sigue, y las filas también."""
        for ident in CIFRAS:
            for f, v in zip(self.fotos(ident), IMPOSIBLES):
                with self.subTest(ident, cifra=v):
                    for n in ("wan1", "wan2", "PIA"):
                        self.wan(f, n)
                    self.assertEqual(B.nodos_a_la_vista(f), list(CASA), "%s" % f)
                    self.otros_bloques(f)

    def test_s16_sin_datos_todo_atenuado(self):
        """X1 de T-020, regla 3, y ADR-0002: lo último que se supo sigue ahí, sin ningún color de nivel y con otro estilo."""
        for ident, frescas in ((CADUCA, ("c0", "c2")), (CALLADO, ("c0",))):
            with self.subTest(ident):
                res = self.caso(ident)
                fresca, f = self.foto(res, "c0"), self.foto(res, "c1")
                self.dice(f, "SIN_DATOS", res)
                for b, textos in ((RED, ("wan1", "wan2", "PIA")), (NODOS, CASA + ("motor-de-colas", NO_RESPONDE, "11 de 12"))):
                    for x in B.renglones(f, b):
                        self.assertEqual(B.Texto([x]).tonos(), set(), "%s, con SIN DATOS y un color de nivel.\n%s" % (b, f))
                    for x in textos:
                        antes, ahora = fresca.estilos(b, x), f.estilos(b, x)
                        self.assertTrue(antes and ahora, "«%s» no está en %s.\n%s" % (x, b, f))
                        self.assertFalse(any(p == q for p, q in zip(antes, ahora)), "«%s» se ve igual que si fuera actual.\n%s" % (x, f))
                for nombre in frescas:
                    f = self.foto(res, nombre)
                    self.nivel(self.wan(f, "wan1"), "wan1", ROJO, f, "con datos recientes")
                    t = self.nodo(f, "vanaheim")
                    i = t.texto.index(NO_RESPONDE)
                    self.color(t, (i, i + len(NO_RESPONDE)), ROJO, f, "con datos recientes")

    def test_s17_la_cabecera_no_cambia(self):
        """Regla 11: ni con todo caído. Entre las fotos de una serie lo comprueba `fotos`."""
        for ident, estado in zip(CABECERA, ("NORMAL", "DEGRADADA", "CRITICA")):
            with self.subTest(estado):
                lista = self.fotos(ident)
                for f in lista:
                    self.dice(f, estado, self.caso(ident))
                self.assertIn(NO_RESPONDE, lista[1].bloque(NODOS))

    def test_s18_con_el_vanaheimd_de_verdad(self):
        """De Nornas a la pantalla: los campos nuevos pasan por vanaheimd."""
        f = self.foto(self.caso(REAL), "f")
        self.sana(f, casa())
        self.assertRegex(self.wan(f, "PIA").texto, r"arriba.*\b6\b")


if __name__ == "__main__":
    unittest.main()

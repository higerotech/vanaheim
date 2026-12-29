"""T-021 (HIG-295) · el bloque NODOS Y SERVICIOS: las siete cifras de cada nodo, sus umbrales, y qué se dice cuando faltan.

Oráculo: X1 de T-021, reglas 5 a 10; AC-103; `nivelCpu`, `nivelFs`, `nivelRespaldo` y `estadoHost` de la tablet.
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t021 as B  # noqa: E402
from apoyo_t021 import (AMBAR, CASA, DIA, HORA, NO_RESPONDE, NODOS, NULOS, RAYA, ROJO, SIN_MONTAR, SIN_RESPALDO, VERDE, actualizacion,  # noqa: E402
                        casa, fs, respaldo, serie, servicios)

NADA = NULOS["actualizacion"]


def en_nodos(variantes, nombres=CASA):
    """Los cambios de `variantes` repartidos por los nodos: una casa por cada tantos nombres."""
    n = len(nombres)
    return [casa(**dict(zip(nombres, variantes[i:i + n]))) for i in range(0, len(variantes), n)]


def reparto(variantes, nombres=CASA):
    """(índice de la foto, nodo, variante), en el mismo orden que `en_nodos`."""
    return [(i // len(nombres), nombres[i % len(nombres)], v) for i, v in enumerate(variantes)]


# --- n12: el orden y los que no son de la casa
OTROS = [("almacen", {"cpu_pct": 71}), ("zeta", {"cpu_pct": 72})]
ORDEN = serie("n-orden", [casa(orden=("vanaheim", "nidavellir")), casa(mas=OTROS), casa(quitar=("nidavellir",), mas=OTROS), casa(quitar=CASA[1:])])
_DELANTE = casa(mas=OTROS)
_DELANTE["hosts"].reverse()
DELANTE = serie("n-otros-delante", [_DELANTE])

# --- n13: temperatura
GRADOS = [(79, None), (79.9, None), (80, AMBAR), (81, AMBAR), (89, AMBAR), (89.9, AMBAR), (90, ROJO), (91, ROJO), (0, None)]
TEMPERATURA = serie("n-temperatura", en_nodos([{"cpu_temperatura_c": g} for g, _n in GRADOS]))

# --- n14: CPU y RAM, siempre sin color
CARGAS = [(100, 99.9), (0, 0), (91, 96)]
CARGA = serie("n-carga", en_nodos([{"cpu_pct": c, "memoria_pct": m} for c, m in CARGAS]))

# --- n15: el disco más lleno, por lo que queda libre
LIBRES = [(0.5, None), (0.101, None), (0.10, None), (0.099, AMBAR), (0.031, AMBAR), (0.03, AMBAR), (0.029, ROJO), (0, ROJO), (1, None)]
DISCO = serie("n-disco", en_nodos([{"fs": [fs("/datos", x)]} for x, _n in LIBRES]))
FUERA = dict(tamano=None, libre=None, montado=0)
#: (los sistemas de ficheros, cuál se enseña y su nivel). `None`: no hay ninguno del que decir nada.
ELEGIR = [
    ([fs("/", 0.5), fs("/grande", 0.05, 2e13), fs("/chico", 0.2, 1e10)], "/grande", AMBAR),  # al grande le quedan más bytes libres
    ([fs("/lleno", 0.01), fs("/copias", **FUERA), fs("/", 0.6)], "/copias", ROJO),
    ([fs("/", 0.6), fs("/copias", 0.9, montado=0)], "/copias", ROJO),
    ([fs("/copias", 0.01, tamano=0), fs("/", 0.35)], "/", None), ([fs("/copias", None), fs("/otro", 0.4, tamano_bytes=None), fs("/", 0.45)], "/", None),
    ([], None, None), ([fs("/copias", 0, tamano=0)], None, None), ([fs("/copias", None)], None, None),
    ([fs("/ajeno", 0.4, montado=None)], "/ajeno", None),
]
ELEGIDO = serie("n-elegido", en_nodos([{"fs": x} for x, _p, _n in ELEGIR]))

# --- n16: servicios
CAIDOS = [("todos bien", servicios(23)), ("uno caído", servicios(23, "motor-de-colas")), ("dos caídos", servicios(9, "motor-de-colas", "correo.service")),
          ("todos caídos", servicios(2, "motor-de-colas", "correo.service")), ("uno sin dato", servicios(8, nulos=("motor-de-colas",))),
          ("ninguno", []), ("todos sin dato", servicios(3, nulos=("motor-de-colas", "correo.service", "otro")))]
SERVICIOS = serie("n-servicios", en_nodos([{"servicios": x} for _n, x in CAIDOS]))

# --- n17: respaldos; en vanaheim no hay hasta T-064
CON_RESPALDO = CASA[:2]
COPIAS = [([respaldo("yggdrasil", 25)], None), ([respaldo("yggdrasil", 26)], AMBAR), ([respaldo("yggdrasil", 27)], AMBAR), ([respaldo("yggdrasil", 0)], None),
          ([respaldo("a", 4), respaldo("b", 31), respaldo("c", 7)], AMBAR), ([respaldo("a", 4), respaldo("b", 23)], None),
          ([respaldo("yggdrasil", 24 * 12)], AMBAR), ([], None)]
RESPALDOS = serie("n-respaldos", en_nodos([{"respaldos": x} for x, _n in COPIAS], CON_RESPALDO))
SIN_HORA = [[respaldo("yggdrasil", None)], [respaldo("a", 4), respaldo("b", None)]]
NUNCA = serie("n-nunca", en_nodos([{"respaldos": x} for x in SIN_HORA], CON_RESPALDO))
EL_DE_VANAHEIM = serie("n-vanaheim", [casa(), casa(vanaheim={"respaldos": [respaldo("vanaheim", 7)]})])

# --- n18: la última actualización correcta
ACTUALIZACIONES = [(0, 1, None), (15 * DIA - 1, 1, None), (15 * DIA, 1, None), (15 * DIA + 1, 1, AMBAR), (16 * DIA, 1, AMBAR), (90 * DIA, 1, AMBAR),
                   (3 * DIA, 0, AMBAR), (3 * DIA, 1, None), (30 * DIA, 0, AMBAR), (3 * DIA, None, None)]
ACTUALIZADO = serie("n-actualizado", en_nodos([{"actualizacion": actualizacion(s, r)} for s, r, _n in ACTUALIZACIONES]))
NUNCA_ACTUALIZADO = serie("n-nunca-actualizado", en_nodos([{"actualizacion": actualizacion(None, r)} for r in (0, None, 1)]))

# --- n19: cada dato que falta, y todos
FALTAN = [{"cpu_pct": None}, {"memoria_pct": None}, {"cpu_temperatura_c": None}, {"fs": []}, {"servicios": []}, {"respaldos": []}, {"actualizacion": NADA}]
SUELTOS = [dict(zip(CON_RESPALDO, x)) for x in zip(FALTAN, reversed(FALTAN))]
AUSENTES = serie("n-ausentes", [casa(**x) for x in SUELTOS])
SIN_NADA = serie("n-sin-nada", [casa(midgard=NULOS, nidavellir=dict(NULOS, up=1), vanaheim=dict(NULOS, up=1)),
                                dict(casa(midgard=NULOS, quitar=CASA[1:]), fuentes={"mimir": False, "gjallarhorn": True}),
                                dict(casa(**{n: NULOS for n in CASA}), fuentes={"mimir": False, "gjallarhorn": True})])
SIN_FUENTES = serie("n-sin-fuentes", [dict(casa(midgard=NULOS), fuentes=x) for x in (None, {"mimir": None, "gjallarhorn": True})], libre=True)
# Thor calla, pero queda algo que no viene de él: los servicios, por ejemplo.
MUDO = serie("n-mudo", [casa(**{n: {"thor_hace_s": None}}) for n in CASA])
PARTES = ("host", "hosts", "servicios")
A_NULL = serie("n-a-null", [dict(casa(), **{p: None}) for p in PARTES] + [dict(casa(), **{p: None for p in PARTES}), None], libre=True)
ANTERIOR = serie("n-anterior", [B.sin_los_nuevos(casa())], libre=True)

# Thor responde, y no trae nada más. Y vanaheim, al que le falta algo que no es su respaldo.
INCOMPLETO = serie("n-incompleto", [casa(), casa(**{n: dict(NULOS, thor_hace_s=20) for n in CASA}), casa(vanaheim={"memoria_pct": None})])

# --- n20, n21: el nodo que no contesta y el que tiene datos viejos
MALOS = {"cpu_temperatura_c": 95, "fs": [fs("/", 0.01)], "servicios": servicios(6, "motor-de-colas"), "respaldos": [respaldo("a", 40)],
         "actualizacion": actualizacion(40 * DIA, 0)}
CAIDO = serie("n-caido", [casa(nidavellir=dict(NULOS, up=0)), casa(nidavellir={"up": 0}), casa(nidavellir=dict(NULOS, up=None)), casa()])
EDADES = [(299, False), (300, False), (301, True), (420, True), (13 * HORA, True)]
VIEJOS = serie("n-viejos", [casa(midgard={"thor_hace_s": s}, nidavellir=dict(MALOS, thor_hace_s=s)) for s, _v in EDADES] +
               [casa(vanaheim={"thor_hace_s": 700})])


def servicios_de(t):
    m = re.search(r"\d+ de \d+", t.texto)
    return m and m.span()


class N_Nodos(B.ConVor):

    def variantes(self, ident, lista, nombres=CASA):
        """(foto, nodo, tramo, variante) de cada una."""
        fotos = self.fotos(ident)
        return [(fotos[i], n, self.nodo(fotos[i], n), v) for i, n, v in reparto(lista, nombres)]

    def test_n12_en_su_orden(self):
        """Regla 5: midgard, nidavellir y vanaheim, y detrás los demás, lleguen como lleguen. El que no llega también tiene su línea."""
        nombres = CASA + ("almacen", "zeta")
        al_reves, con_otros, sin_uno, solo = self.fotos(ORDEN)
        delante, = self.fotos(DELANTE)
        self.assertEqual(B.nodos_a_la_vista(al_reves, nombres), list(CASA), "%s" % al_reves)
        for f in (con_otros, delante, sin_uno):
            vistos = B.nodos_a_la_vista(f, nombres)
            self.assertEqual((vistos[:3], sorted(vistos[3:])), (list(CASA), ["almacen", "zeta"]), "%s" % f)
            for n, cambios in OTROS:
                self.assertIsNotNone(B.cifra(self.nodo(f, n, nombres), cambios["cpu_pct"]), "los datos de %s.\n%s" % (n, f))
        for f, faltan in ((sin_uno, CASA[1:2]), (solo, CASA[1:])):
            for n in faltan:
                self.sin_ningun_dato(self.nodo(f, n, nombres), n, f)

    def sin_ningun_dato(self, t, n, f, mudo=False):
        """Regla 10: «—», ninguna cifra, y ni verde ni ámbar. `mudo` (decisión 18): viene en el resumen, Mimir funciona y falta la
        hora de Thor, así que va marcado en rojo; si no, sin marcar. None: no se fija."""
        self.assertIn(RAYA, t.texto, "%s no tiene ningún dato y no lo dice.\n%s" % (n, f))
        self.assertIsNone(re.search(r"\d", t.texto), "una cifra de %s, y no se sabe ninguna: «%s»\n%s" % (n, t, f))
        if mudo is None:
            self.assertLessEqual(t.tonos(), {ROJO}, "%s: «%s»\n%s" % (n, t, f))
        else:
            self.assertEqual(t.tonos(), {ROJO} if mudo else set(), "%s %s ir marcado en rojo: «%s»\n%s" % (n, "tiene que" if mudo else "no puede", t, f))

    def test_n13_temperatura(self):
        """Regla 6: ámbar desde 80 °C y rojo desde 90."""
        formas = {}
        for f, n, t, (grados, nivel) in self.variantes(TEMPERATURA, GRADOS):
            with self.subTest(grados=grados, nodo=n):
                donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], cpu_temperatura_c=grados))[1]["temperatura"]
                self.color(t, donde, nivel, f, "%s °C" % grados)
                formas.setdefault((n, nivel), B.forma(t))
        for n in CASA:
            self.distintas({k[1] or "sin aviso": x for k, x in formas.items() if k[0] == n}, "la temperatura de " + n)

    def test_n14_cpu_y_ram_sin_color(self):
        """Regla 6: aunque estén al 100 %."""
        for f, n, t, (cpu, ram) in self.variantes(CARGA, CARGAS):
            with self.subTest(cpu=cpu, ram=ram):
                donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], cpu_pct=cpu, memoria_pct=ram))[1]
                for que in ("cpu", "ram"):
                    self.assertEqual(t.tonos(*donde[que]), set(), "%s lleva color.\n%s" % (que, f))

    def test_n15_el_disco_mas_lleno(self):
        """Regla 6: ámbar con menos del 10 % libre y rojo con menos del 3 %. Se enseña lo ocupado (decisión del evaluador)."""
        formas = {}
        for f, n, t, (libre, nivel) in self.variantes(DISCO, LIBRES):
            with self.subTest(libre=libre, nodo=n):
                donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], fs=[fs("/datos", libre)]))[1]["disco"]
                self.color(t, donde, nivel, f, "%s libre" % libre)
                formas.setdefault((n, nivel), B.forma(t))
        for n in CASA:
            self.distintas({k[1] or "sin aviso": x for k, x in formas.items() if k[0] == n}, "el disco de " + n)

    def test_n15b_cual_se_ensena(self):
        """Regla 6: el más lleno, por porcentaje; antes que él, uno sin montar. Uno sin tamaño no cuenta."""
        for f, n, t, (lista, punto, nivel) in self.variantes(ELEGIDO, ELEGIR):
            with self.subTest(punto=punto, nodo=n):
                donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], fs=lista))[1]["disco"]
                if punto is None:
                    self.assertEqual(t.tonos(*donde), set(), "sin dato, y con color.\n%s" % f)
                else:
                    self.color(t, donde, nivel, f, punto)
                self.assertEqual(SIN_MONTAR in t.texto, any(x["montado"] == 0 for x in lista), "«%s»\n%s" % (t, f))

    def test_n16_servicios(self):
        """Regla 7: «23 de 23»; si falla alguno, en rojo y con su nombre debajo. Uno sin dato no cuenta ni como bueno ni como caído."""
        for f, n, t, (que, lista) in self.variantes(SERVICIOS, CAIDOS):
            with self.subTest(que):
                donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], servicios=lista))[1]["servicios"]
                caidos = [x["nombre"] for x in lista if x["ok"] == 0]
                self.color(t, donde, ROJO if caidos else None, f, que)
                if "sin dato" in que or not lista:
                    self.sin_marca(t, n, f)
                    self.assertNotIn(VERDE, t.tonos(*donde), "%s, y en verde.\n%s" % (que, f))
                for x in caidos:
                    i = t.texto.find(x)
                    self.assertGreaterEqual(i, 0, "falta el nombre de %s.\n%s" % (x, f))
                    self.assertGreater(t.renglon(i), t.renglon(donde[0]), "%s va debajo.\n%s" % (x, f))
                self.assertNotIn("sano-", t.texto, "nombra un servicio que está bien.\n%s" % f)

    def test_n17_el_respaldo_mas_atrasado(self):
        """Regla 8: el más atrasado, en ámbar desde 26 h. Sin ninguno, «—»."""
        formas = {}
        for f, n, t, (lista, nivel) in self.variantes(RESPALDOS, COPIAS, CON_RESPALDO):
            with self.subTest([x["hace_h"] for x in lista], nodo=n):
                donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], respaldos=lista))[1]["respaldo"]
                self.color(t, donde, nivel, f, "respaldo")
                formas.setdefault((n, nivel if lista else "sin dato"), B.forma(t))
                if not lista:
                    self.assertEqual(t.tonos(*donde), set(), "%s" % f)
        self.distintas({k[1] or "al día": x for k, x in formas.items() if k[0] == "nidavellir"}, "el respaldo")

    def test_n17b_uno_que_nunca_salio_bien(self):
        """Regla 10 y decisión 8: el que no tiene fecha es el más atrasado, en ámbar; no lo tapa otro reciente."""
        for f, n, t, lista in self.variantes(NUNCA, SIN_HORA, CON_RESPALDO):
            with self.subTest([x["hace_h"] for x in lista]):
                donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], respaldos=lista))[1]["respaldo"]
                self.color(t, donde, AMBAR, f, "un respaldo que nunca salió bien")
        ninguno = self.variantes(RESPALDOS, COPIAS, CON_RESPALDO)[-1]
        self.assertEqual((ninguno[1], n), ("nidavellir", "nidavellir"))
        self.assertNotEqual(B.forma(t), B.forma(ninguno[2]), "que nunca salió bien solo lo dice el color.\n%s" % f)

    def test_n17c_vanaheim_sin_respaldo(self):
        """Regla 8: lo dice con esas palabras y sin color. Cuando lo tenga (T-064), el suyo."""
        ahora, luego = self.fotos(EL_DE_VANAHEIM)
        t, donde = self.cifras_de_nodo(ahora, "vanaheim", B.SANOS["vanaheim"])
        self.assertEqual(t.tonos(*donde["respaldo"]), set(), "%s" % ahora)
        self.assertEqual(ahora.bloque(NODOS).count(SIN_RESPALDO), 1, "%s" % ahora)
        self.cifras_de_nodo(luego, "vanaheim", dict(B.SANOS["vanaheim"], respaldos=[respaldo("vanaheim", 7)]))
        self.assertNotIn(SIN_RESPALDO, luego.bloque(NODOS), "%s" % luego)

    def test_n18_la_ultima_actualizacion(self):
        """Regla 9: la antigüedad de la última correcta; ámbar si la última falló o si pasan 15 días."""
        formas = {}
        for f, n, t, (hace_s, resultado, nivel) in self.variantes(ACTUALIZADO, ACTUALIZACIONES):
            with self.subTest(dias=hace_s / DIA, resultado=resultado):
                donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], actualizacion=actualizacion(hace_s, resultado)))[1]["actualizacion"]
                self.color(t, donde, nivel, f, "actualización")
                formas[hace_s, resultado] = B.forma(t, [n])
        # Los tres casos están en midgard.
        self.assertNotEqual(formas[15 * DIA + 1, 1], formas[0, 1].replace("# s", "# d"), "15 días y uno: solo lo dice el color")
        self.assertNotEqual(formas[3 * DIA, 0], formas[0, 1].replace("# s", "# d"), "que la última falló solo lo dice el color")

    def test_n18b_sin_ninguna_correcta(self):
        """Reglas 9 y 10: «—»; en ámbar si se sabe que la última falló."""
        for f, n, t, resultado in self.variantes(NUNCA_ACTUALIZADO, (0, None, 1)):
            with self.subTest(resultado=resultado):
                donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], actualizacion=actualizacion(None, resultado)))[1]["actualizacion"]
                self.assertEqual(t.tonos(*donde), {AMBAR} if resultado == 0 else set(), "%s" % f)

    def test_n19_lo_que_falta_es_una_raya(self):
        """Regla 10: cada dato por su lado, y los demás en su sitio."""
        for f, cambios in zip(self.fotos(AUSENTES), SUELTOS):
            for n, x in cambios.items():
                (campo, _v), = x.items()
                with self.subTest(campo, nodo=n):
                    t, donde = self.cifras_de_nodo(f, n, dict(B.SANOS[n], **x))
                    que = {"cpu_pct": "cpu", "memoria_pct": "ram", "cpu_temperatura_c": "temperatura", "fs": "disco",
                           "respaldos": "respaldo"}.get(campo, campo)
                    self.assertEqual(t.tonos(*donde[que]), set(), "sin dato, y con color: «%s»\n%s" % (t, f))
                    self.sin_marca(t, n, f)

    def test_n19b_sin_ningun_dato(self):
        """Regla 10 y decisión 18: en rojo si es Thor el que calla; sin marcar si no se sabe, porque Mimir está caído."""
        colgados, *sin_mimir = self.fotos(SIN_NADA)
        for f in (colgados, *sin_mimir):
            self.assertEqual(B.nodos_a_la_vista(f), list(CASA), "%s" % f)
            for n in CASA:
                self.sin_ningun_dato(self.nodo(f, n), n, f, mudo=f is colgados)
            # «Mimir no responde» sí puede ir en el bloque: lo pide la regla 8 de T-022.
            self.assertNotIn(NO_RESPONDE, re.sub("(?i)mimir " + NO_RESPONDE, "", f.bloque(NODOS)), "eso es de uno caído, no de uno sin datos.\n%s" % f)
        for n in CASA:
            self.assertNotEqual(B.forma(self.nodo(colgados, n)), B.forma(self.nodo(sin_mimir[1], n)), "que %s calla solo lo dice el color.\n%s" % (n, colgados))
        for f in self.fotos(SIN_FUENTES):
            self.sin_ningun_dato(self.nodo(f, "midgard"), "midgard", f)

    def test_n19e_thor_calla(self):
        """Decisión 18: basta con que falte la hora de Thor, aunque llegue lo demás. Solo se marca ese nodo."""
        for f, mudo in zip(self.fotos(MUDO), CASA):
            with self.subTest(mudo):
                self.assertNotIn(NO_RESPONDE, f.bloque(NODOS), "%s" % f)
                for n in CASA:
                    self.assertEqual(ROJO in self.nodo(f, n).tonos(), n == mudo, "calla %s, y %s: «%s»\n%s" % (mudo, n, self.nodo(f, n), f))

    def sin_marca(self, t, n, f):
        """Decisión 22: a un nodo al que le falta un dato y no le falla nada no se le da por bueno, ni se le marca como si fallara."""
        self.assertEqual(B.cabeza(t, n), set(), "a %s le falta un dato y lleva la marca de uno sano o de uno que falla: «%s»\n%s" % (n, t, f))
        self.assertLessEqual(t.tonos(), {VERDE}, "no le falla nada: «%s»\n%s" % (t, f))

    def test_n22_con_datos_que_faltan_no_va_en_verde(self):
        """Regla 10 y decisión 22. Cada dato por su lado lo miran n16 y n19. «sin respaldo», en vanaheim, no es un dato que falte."""
        sana, vacia, sin_ram = self.fotos(INCOMPLETO)
        for n in CASA:
            self.assertEqual(B.cabeza(self.nodo(sana, n), n), B.cabeza(self.nodo(sana, "midgard"), "midgard"), "los tres están igual de bien.\n%s" % sana)
            self.sin_ningun_dato(self.nodo(vacia, n), n, vacia)
        self.sin_marca(self.nodo(sin_ram, "vanaheim"), "vanaheim", sin_ram)

    def test_n19c_partes_a_null(self):
        """Lo que vanaheimd deja a null (T-010): ni tumba a Vör ni se lleva a los demás nodos."""
        fotos = self.fotos(A_NULL)
        self.cifras_de_nodo(fotos[0], "nidavellir", B.SANOS["nidavellir"])
        self.cifras_de_nodo(fotos[1], "midgard", B.SANOS["midgard"])
        self.cifras_de_nodo(fotos[2], "midgard", dict(B.SANOS["midgard"], servicios=[]))
        for n in CASA[1:]:
            self.sin_ningun_dato(self.nodo(fotos[1], n), n, fotos[1])
        for f in fotos[3:]:
            self.assertIsNone(re.search(r"\d", f.bloque(NODOS)), "una cifra, y no se sabe ninguna.\n%s" % f)
            self.assertEqual(set().union(*(B.Texto([x]).tonos() for x in B.renglones(f, NODOS))) - {ROJO}, set(), "%s" % f)

    def test_n19d_un_vanaheimd_anterior(self):
        """Sin los campos nuevos: el mensaje se lee, lo de antes sigue y lo nuevo es «—»."""
        f, = self.fotos(ANTERIOR)
        m = B.SANOS["midgard"]
        self.cifras_de_nodo(f, "midgard", dict(m, cpu_pct=None, memoria_pct=None, actualizacion=NADA))
        n = B.SANOS["nidavellir"]
        self.cifras_de_nodo(f, "nidavellir", dict(n, cpu_pct=None, memoria_pct=None, actualizacion=NADA, respaldos=[]))
        t = self.nodo(f, "vanaheim")
        self.assertGreaterEqual(t.texto.count(RAYA), 3, "«%s»\n%s" % (t, f))
        self.assertNotIn(ROJO, t.tonos() | self.nodo(f, "midgard").tonos(), "%s" % f)

    def test_n20_no_responde(self):
        """Regla 10: con esas palabras, en rojo como en la tablet, y nada suyo en verde. Uno que no se sabe si responde no lo dice, y va
        en rojo porque Thor calla (decisión 18)."""
        sin_datos, con_datos, no_se_sabe, sano = self.fotos(CAIDO)
        for f in (sin_datos, con_datos):
            t = self.nodo(f, "nidavellir")
            i = t.texto.find(NO_RESPONDE)
            self.assertGreaterEqual(i, 0, "no dice «%s»: «%s»\n%s" % (NO_RESPONDE, t, f))
            self.color(t, (i, i + len(NO_RESPONDE)), ROJO, f, "un nodo caído")
            self.assertNotIn(VERDE, t.tonos(), "%s" % f)
            for n in ("midgard", "vanaheim"):
                self.cifras_de_nodo(f, n, B.SANOS[n])
        self.assertNotIn(NO_RESPONDE, no_se_sabe.bloque(NODOS), "%s" % no_se_sabe)
        self.sin_ningun_dato(self.nodo(no_se_sabe, "nidavellir"), "nidavellir", no_se_sabe, mudo=True)
        self.assertNotIn(NO_RESPONDE, sano.bloque(NODOS), "%s" % sano)

    def test_n21_datos_viejos(self):
        """Regla 10: con más de 5 min, su antigüedad, y el nodo atenuado: ninguna cifra lleva el color de un nivel."""
        fotos = self.fotos(VIEJOS)
        fresca = fotos[0]
        for f, (segundos, viejo) in zip(fotos, EDADES):
            for n in ("midgard", "nidavellir"):
                with self.subTest(segundos=segundos, nodo=n):
                    self.comprobar_viejo(f, n, segundos, viejo, fresca)
            self.cifras_de_nodo(f, "vanaheim", B.SANOS["vanaheim"])
            self.assertEqual(f.estilos(NODOS, "vanaheim"), fresca.estilos(NODOS, "vanaheim"), "atenúa un nodo con datos recientes.\n%s" % f)
        self.comprobar_viejo(fotos[-1], "vanaheim", 700, True, fresca)

    def comprobar_viejo(self, f, n, segundos, viejo, fresca):
        t = self.nodo(f, n)
        if viejo:
            self.assertIsNotNone(B.edad(t, segundos), "no dice de cuándo son los datos: «%s»\n%s" % (t, f))
        else:
            # Las otras antigüedades del nodo son de horas o de días.
            self.assertIsNone(re.search(r"\d+ ?(?:s|min)\b", t.texto), "la antigüedad, solo si es de más de 5 min: «%s»\n%s" % (t, f))
            self.assertEqual(f.estilos(NODOS, n), fresca.estilos(NODOS, n), "atenuado con datos recientes.\n%s" % f)
            return
        iguales = [a == b for a, b in zip(f.estilos(NODOS, n), fresca.estilos(NODOS, n))]
        self.assertFalse(any(iguales), "%s se ve igual que con datos recientes.\n%s" % (n, f))
        self.assertLessEqual(t.tonos(), {AMBAR}, "«%s»\n%s" % (t, f))
        dato = servicios_de(t)
        self.assertIsNotNone(dato, "un nodo con datos viejos los sigue enseñando: «%s»\n%s" % (t, f))
        self.assertEqual(t.tonos(*dato), set(), "atenuado, y con el color de un nivel: «%s»\n%s" % (t, f))
        antes = self.nodo(fresca, n)
        a, b = t.estilos[dato[0]], antes.estilos[servicios_de(antes)[0]]
        self.assertNotEqual(a, b, "los servicios se ven igual que con datos recientes.\n%s" % f)


if __name__ == "__main__":
    unittest.main()

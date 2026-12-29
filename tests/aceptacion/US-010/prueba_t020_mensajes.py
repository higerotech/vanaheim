"""T-020 (HIG-291) · lo que llega por el socket: ilegible, incompleto, enorme, a trozos, a ráfagas o con órdenes para la terminal.

Oráculo: X1 de T-020, regla 9; AC-114; contratos/ipc-v1.schema.json. En todos los casos, además, la terminal de prueba falla si
sale de Vör una secuencia, un carácter de control o uno de dirección que no esperaba (apoyo_t020, `_sano`).
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t020 as A  # noqa: E402
from apoyo_t020 import (ARRANCA, CONSOLA, copiar, fijo, foto, inc, lanzar, linea, mensaje, objeto, orden, resumen, servidor, teclas,  # noqa: E402
                        ver)

TITULO = "WAN 02 degradada"
BUENO = mensaje("DEGRADADA", inc("wan2", "warning", TITULO))
DESPUES = mensaje("CRITICA", inc("wan1", "critical", "WAN 01 caída"))
LIMITE = A.T12.MENSAJE_MAXIMO


def con(ruta, valor):
    """El mensaje NORMAL con un campo cambiado; `...` lo quita."""
    d = objeto("NORMAL")
    x = d
    for k in ruta[:-1]:
        x = x[k]
    if valor is ...:
        del x[ruta[-1]]
    else:
        x[ruta[-1]] = valor
    return linea(d)


CABECERA = ("hlidskjalf", "cabecera")
ENTERO = linea(objeto("NORMAL"))
ILEGIBLES = {
    "truncado": ENTERO[:len(ENTERO) // 2] + b"\n", "texto": b"hola\n", "vacio": b"\n", "lista": b"[1]\n", "nulo": b"null\n",
    "no-utf8": ENTERO.replace(b"NORMAL", b"NORM\xff\xfeAL"), "anidado": b"[" * 200_000 + b"\n", "dos-en-una": ENTERO[:-1] + ENTERO,
    "version-2": con(("v",), 2), "sin-version": con(("v",), ...), "otro-tipo": con(("tipo",), "serie"), "sin-tipo": con(("tipo",), ...),
    "sin-hlidskjalf": con(("hlidskjalf",), ...), "sin-cabecera": con(CABECERA, None), "estado-nuevo": con(CABECERA + ("estado",), "ESTUPENDA"),
    "estado-numero": con(CABECERA + ("estado",), 1), "resumen-texto": con(("hlidskjalf", "resumen"), "x"),
    "enorme": con(("hlidskjalf", "relleno"), "x" * (LIMITE + 60_000)),
}
for _n, _m in ILEGIBLES.items():
    # Tras un mensaje ilegible, seguir en la misma conexión o abrir otra es cosa de Vör.
    A.caso("ilegible-" + _n, [ARRANCA, lanzar(), ver(TITULO), orden("malo"), foto("malo", calma=1.2), orden("bueno"), ver("CRITICA", 9), foto("bueno")],
           servidor([["leer"], ["mandar", BUENO], ["orden", "malo"], ["mandar", _m], ["orden", "bueno"], ["mandar", DESPUES]], fijo(DESPUES)))


# --- campos que no se conocen, en todas partes


def con_extras(d):
    if isinstance(d, dict):
        return dict({k: con_extras(v) for k, v in d.items()}, campo_nuevo={"a": [1, None, "NORMAL"]}, Otro="CRITICA")
    return [con_extras(x) for x in d] if isinstance(d, list) else d


EXTRAS = linea(con_extras(objeto("DEGRADADA", inc("wan2", "warning", TITULO))))
DESCONOCIDOS = A.caso("desconocidos", [ARRANCA, lanzar(), ver(TITULO), foto("f")], servidor(fijo(EXTRAS)))

# --- los null que pone vanaheimd donde faltaba algo (T-010), uno a uno


def con_nulos():
    base = objeto("DEGRADADA", inc("wan2", "warning", TITULO))
    r = base["hlidskjalf"]["resumen"]
    res = []

    def quitar(camino, valor):
        d = copiar(base)
        x = d["hlidskjalf"]["resumen"]
        for k in camino[:-1]:
            x = x[k]
        x[camino[-1]] = valor
        d["hlidskjalf"]["incompletas"] = [camino[0]]
        A.BUENOS.append(d)
        res.append(linea(d))

    for parte in r:
        quitar((parte,), None)
    for campo in r["wan"][0]:
        if campo != "wan":
            quitar(("wan", 0, campo), None)
    for campo in r["incidentes"][0]:
        if campo != "id":
            quitar(("incidentes", 0, campo), None)
    for campo in ("tipo", "id", "host"):
        quitar(("incidentes", 0, "entidad", campo), None)
    quitar(("estado_global", "estado"), None)
    return res


NULOS = A.caso("nulos", [ARRANCA, lanzar(), ver("CRITICA", 25), foto("f")], servidor([["leer"], ["todos", con_nulos(), 0.1], ["mandar", DESPUES]]))

# --- textos hostiles

ATAQUES = {
    "borrar": "\x1b[2J\x1b[H", "titulo": "\x1b]0;tomado\x07", "portapapeles": "\x1b]52;c;YQ==\x1b\\", "pregunta": "\x1b[6n\x1bZ\x05",
    "c1": "\x9b2J\x9d0;x\x9c\x90q\x85", "control": "\r\n\t\b\x7f\x00\x0e\x0c", "direccion": "\u202e\u2066\u2067\u200b\u200f\u061c",
    "raro": "\x1bc\x1b(0\x1b[?1049l\x1b[?25h", "suelta": "\x1b", "saltos": "\u2028\u2029\u0085",
    "invisibles": "\u200b\u200c\u200d\u2060\u2063\u00ad\ufeff\U000e0041\U000e007f",
    "variantes": "\ufe0f\ufe0e\ufe00\U000e0100",
}
HOSTILES = []
for _n, _x in ATAQUES.items():
    _t = "antes%sdespues" % _x
    _d = objeto("DEGRADADA", inc("wan2", "warning", _t), inc("wan1", _t, "Título de prueba"), wan=("wan1", "wan2", "red" + _x), motivo=_t, version="9.9" + _x,
                otro=_t)
    _d["hlidskjalf"].update(aviso_version=_t, incompletas=[_t], fallo=None)
    HOSTILES.append(linea(_d))
_PASOS = [p for i in range(len(HOSTILES)) for p in (orden("o%d" % i), foto("f%d" % i, calma=0.5))]
_GUION = [["leer"]] + [x for i, m in enumerate(HOSTILES) for x in (["orden", "o%d" % i], ["mandar", m])]
HOSTIL = A.caso("hostil", [ARRANCA, lanzar((160, 50))] + _PASOS, servidor(_GUION))
HOSTIL_80 = A.caso("hostil80", [ARRANCA, lanzar((80, 24), env=CONSOLA)] + _PASOS, servidor(_GUION))
#: Invisibles que no son de formato: el relleno del hangul, los selectores del mongol y el unidor de grafemas.
RELLENOS = "\u3164\u115f\u1160\uffa0\u180b\u180e\u034f"
RELLENO = A.caso("relleno", [ARRANCA, lanzar(), ver("antes"), foto("f")],
                 servidor(fijo(linea(objeto("DEGRADADA", inc("wan2", "warning", "antes%sdespues" % RELLENOS))))))
TEXTO_HOSTIL = A.caso("texto-hostil", [ARRANCA, lanzar(), foto("f", calma=1.5)],
                      servidor(fijo(linea(objeto("DEGRADADA", texto="".join(ATAQUES[x] for x in ("suelta", "c1", "saltos", "direccion")) + " DEGRADADA " + ATAQUES["direccion"])))))

#: No ocupan sitio ni se ven: al quitarlos, lo de antes y lo de después quedan juntos.
SIN_HUECO = ("direccion", "invisibles", "variantes")

# --- títulos difíciles

LARGO = "Principio del título " + "larguísimo y con eñes " * 13
TITULOS = [LARGO[:300], "全角の回線障害" * 40, "🌳🌲" * 100, "Conexio\u0301n perdida " * 12, "שלום עולם " * 25, "x" * 300, "a" + "\u0301" * 200, " ", ""]
TITULOS_MENSAJES = [mensaje("DEGRADADA", inc("wan1", "critical", t), inc("wan2", "warning", TITULO)) for t in TITULOS]
_PASOS = [p for i in range(len(TITULOS)) for p in (orden("o%d" % i), foto("f%d" % i, calma=0.5))]
_GUION = [["leer"]] + [x for i, m in enumerate(TITULOS_MENSAJES) for x in (["orden", "o%d" % i], ["mandar", m])]
DIFICILES = A.caso("titulos", [ARRANCA, lanzar()] + _PASOS, servidor(_GUION))
DIFICILES_81 = A.caso("titulos81", [ARRANCA, lanzar((81, 25))] + _PASOS, servidor(_GUION))

#: (tamaño, lo que mide el título): con el nombre de la WAN y la gravedad delante, cabe de sobra en una línea o en dos.
CON_SITIO = [((240, 67), 90), ((119, 67), 90), ((120, 40), 40), ((80, 24), 50)]
ENTERO_HASTA = "Principio del título " + "larguísimo y con eñes " * 3 + "que no acaba nunca."


def titulo_de(n):
    """Un título de `n` caracteres que acaba en «fin»: si se corta, no se ve."""
    return ENTERO_HASTA[:n - 4].strip().ljust(n - 4, "x") + " fin"


for (_c, _f), _n in CON_SITIO:
    A.caso("con-sitio-%d" % _c, [ARRANCA, lanzar((_c, _f)), ver("Principio"), foto("f")],
           servidor(fijo(mensaje("DEGRADADA", inc("wan2", "warning", titulo_de(_n))))))

# --- tamaños y ritmos

_SERVICIO = {"tipo": "unidad", "nombre": "x" * 210, "ok": 1}
_UNO = len(A.T12.compacto(_SERVICIO)) + 1
_BASE = resumen("DEGRADADA", incidentes=[inc("wan2", "warning", TITULO)])
_CABEN = (LIMITE - 200 - len(linea(objeto("DEGRADADA", res=_BASE)))) // _UNO
GRANDE = mensaje("DEGRADADA", res=dict(_BASE, servicios=[_SERVICIO] * _CABEN))
A_TROZOS = A.caso("a-trozos", [ARRANCA, lanzar(), ver(TITULO, 14), foto("f")], servidor([["leer"], ["trozos", BUENO, 300, 6]]))
ENORME = A.caso("cabe-justo", [ARRANCA, lanzar(), ver(TITULO, 14), foto("f"), orden("otro"), ver("CRITICA"), foto("otro")],
                servidor([["leer"], ["mandar", GRANDE], ["mandar", GRANDE], ["orden", "otro"], ["mandar", DESPUES]]))
RAFAGA = [mensaje("NORMAL", inc("wan2", "warning", "Aviso número %d" % i)) for i in range(150)] + [DESPUES]
DE_GOLPE = A.caso("de-golpe", [ARRANCA, lanzar(), ver("CRITICA"), foto("f")], servidor([["leer"], ["juntos", RAFAGA]]))
INUNDADO = A.caso("inundado", [ARRANCA, lanzar(), ver(TITULO), foto("antes", calma=2), teclas(b"q"), A.paso("fin", plazo=5)],
                  servidor([["leer"], ["inundar", BUENO, 8]]))


class M_Mensajes(A.ConVor):

    def test_m11_uno_ilegible_conserva_el_anterior_y_se_dice(self):
        for nombre in ILEGIBLES:
            with self.subTest(nombre):
                res = self.caso("ilegible-" + nombre)
                f = self.foto(res, "malo")
                self.dice(f, "DEGRADADA", res)
                self.marcada(f, "wan2", TITULO, res)
                self.assertIn(A.ILEGIBLE, f.texto.lower(), "no dice que ha llegado un mensaje ilegible.\n%s\n%s" % (f, res.ver()))
                f = self.foto(res, "bueno")
                self.dice(f, "CRITICA", res)
                self.assertNotIn(A.ILEGIBLE, f.texto.lower(), "lo sigue diciendo con uno bueno.\n%s" % f)

    def test_m12_los_campos_desconocidos_se_ignoran(self):
        res = self.caso(DESCONOCIDOS)
        f = self.foto(res, "f")
        self.dice(f, "DEGRADADA", res)
        self.marcada(f, "wan2", TITULO, res)
        self.assertNotIn(A.ILEGIBLE, f.texto.lower(), "un campo de más no hace ilegible el mensaje.\n%s" % f)

    def test_m13_los_null_de_un_resumen_incompleto(self):
        res = self.caso(NULOS)
        malas = [v for v in res.a.vistas if A.ILEGIBLE in v.texto.lower()]
        self.assertEqual([str(v) for v in malas[:1]], [], "da por ilegible un resumen incompleto.\n" + res.ver())
        self.dice(self.foto(res, "f"), "CRITICA", res)
        self.assertEqual(len(res.conexiones), 1, res.ver())

    def test_m14_ningun_texto_da_ordenes_a_la_terminal(self):
        """Que no sale ninguna secuencia lo comprueba `_sano`. Aquí, que lo legible sigue estando y nada se descoloca."""
        for ident in (HOSTIL, HOSTIL_80):
            res = self.caso(ident)
            for i, nombre in enumerate(ATAQUES):
                with self.subTest("%s, %s" % (ident, nombre)):
                    f = self.foto(res, "f%d" % i)
                    self.dice(f, "DEGRADADA", res)
                    self.assertIn("antes", f.bloque("RED"), "%s" % f)
                    self.assertIn("despues", f.bloque("RED"), "se pierde el texto que va detrás.\n%s" % f)
                    self.assertIn("9.9", f.pie, "%s" % f)
                    if nombre in SIN_HUECO:
                        self.assertIn("antesdespues", f.bloque("RED"), "queda algo en su sitio.\n%s" % f)
        res = self.caso(TEXTO_HOSTIL)
        self.dice(self.foto(res, "f"), "DEGRADADA", res)

    def test_m20_todos_los_invisibles(self):
        """ADR-0002, punto 5: también los que Unicode da por invisibles sin ser de formato (Default_Ignorable_Code_Point)."""
        res = self.caso(RELLENO)
        self.assertIn("antesdespues", self.foto(res, "f").bloque("RED"), res.ver())

    def test_m15_titulos_dificiles(self):
        """Larguísimos, con acentos, de doble ancho o vacíos: se cortan donde toca y no descolocan nada."""
        for ident in (DIFICILES, DIFICILES_81):
            res = self.caso(ident)
            # NODOS Y SERVICIOS lleva datos desde T-021 y puede ceder sitio a un título de varias líneas, y ALERTAS enseña ese título desde
            # T-022: se miran aparte.
            normal = self.foto(res, "f%d" % (len(TITULOS) - 1)).bloque("SENSORES")
            for i, t in enumerate(TITULOS):
                with self.subTest("%s, %d" % (ident, i)):
                    f = self.foto(res, "f%d" % i)
                    self.dice(f, "DEGRADADA", res)
                    self.assertEqual(f.bloque("SENSORES"), normal, "se sale de su bloque.\n%s" % f)
                    visto = f.bloque("RED")
                    self.assertIn("wan2", visto, "%s" % f)
                    if t.strip():
                        self.assertNotIn(A.plano(t)[:6], f.bloque("NODOS Y SERVICIOS"), "se sale de su bloque.\n%s" % f)
                        for x in (visto, f.bloque("ALERTAS")):
                            self.assertIn(A.plano(t)[:6], x, "no se ve el principio del título.\n%s" % f)

    def test_m19_un_titulo_que_cabe_se_ve_entero(self):
        """Solo se corta lo que no cabe."""
        for (c, _filas), n in CON_SITIO:
            with self.subTest("%d columnas, %d caracteres" % (c, n)):
                res = self.caso("con-sitio-%d" % c)
                self.marcada(self.foto(res, "f"), "wan2", titulo_de(n), res)

    def test_m16_cabe_justo_y_a_trozos(self):
        """Casi 512 KiB; y el mismo mensaje partido en 300 trozos durante 6 s."""
        res = self.caso(ENORME)
        self.assertGreater(len(GRANDE), LIMITE - 2000)
        self.a_la_vista(res, GRANDE, lambda v: v.completa() and TITULO in v.bloque("RED"), plazo=3)
        self.dice(self.foto(res, "f"), "DEGRADADA", res)
        self.dice(self.foto(res, "otro"), "CRITICA", res)
        res = self.caso(A_TROZOS)
        self.a_la_vista(res, BUENO, lambda v: v.completa() and TITULO in v.bloque("RED"))
        self.assertEqual(len(res.conexiones), 1, "corta un mensaje que está llegando.\n" + res.ver())

    def test_m17_de_golpe(self):
        """151 mensajes en un envío: queda el último. Con mensajes sin parar, las teclas siguen funcionando."""
        res = self.caso(DE_GOLPE)
        self.a_la_vista(res, DESPUES, A.con_estado("CRITICA"))
        self.dice(self.foto(res, "f"), "CRITICA", res)
        res = self.caso(INUNDADO)
        self.assertIsNotNone(res.a.fin, res.ver())
        self.assertLess(res.a.fin - res.a.marcas["antes"][0], A.SALIR_S + 0.3, "tarda en salir.\n" + res.ver())
        self.assertEqual(res.a.rc, 0, res.ver())

    def test_m18_los_ejemplos_lo_son(self):
        """Los ilegibles no cumplen el contrato, y el de los campos de más solo falla por ellos."""
        for nombre, m in ILEGIBLES.items():
            if nombre == "enorme":
                self.assertGreater(len(m), LIMITE)
                continue
            try:
                d = json.loads(m)
            except (ValueError, RecursionError):
                continue
            self.assertNotEqual(A.T12.errores_de_contrato(d), [], nombre)
        self.assertEqual([e for e in A.T12.errores_de_contrato(json.loads(EXTRAS)) if "sobra" not in e], [])


if __name__ == "__main__":
    unittest.main()

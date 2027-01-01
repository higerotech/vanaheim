"""T-022 (HIG-296) · dos huecos: la lista de incidentes que llegó incompleta, y la cabecera cuando el resumen se hace viejo entre dos mensajes.

Oráculo: los dos comportamientos que aprobó Jeremi el 2026-12-29 (README, «Los dos huecos»); reglas 4, 7 y 9 de la X1 de T-022; reglas 2 y 3 y
decisión 3 de T-020; ADR-0002, punto 5; ipc-v1.schema.json (`incompletas`, `edad_s` y `cabecera`).
"""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t022 as C  # noqa: E402
import prueba_t022_estatica as E  # noqa: E402
import prueba_t022_sitio as S  # noqa: E402
from apoyo_t022 import ALERTAS, GRANDE, HORA, NORMAL, PEQUENO, RED, ROJO, VERDE, aviso, critico, incidente, resumen, silenciada  # noqa: E402

A, B = C.A, C.B
serie, marca, T11 = B.serie, B.marca, A.T11

#: Lo que se dice si falta algo en la lista y aun así queda algún incidente. No afirma que falten.
PUEDE_HABER = "puede haber más incidentes"
RE_FRASE = re.compile(r"\s+".join(PUEDE_HABER.split()), re.I)
FALTA = {"incompletas": ["contadores", "incidentes"]}

# --- i11: cuándo se dice
DOS = [critico("motor", "Contenedor caído", hace=25 * 60, host="nidavellir", mas=2), incidente("hive", "Objetivo agotado")]
APARTE = [aviso("pago", "Vence pronto"), silenciada("correo", "Cola atascada")]
CALLA = {"mimir": True, "gjallarhorn": False}
#: (qué es, el resumen, lo que cambia del mensaje, si lo dice, si dice «no se sabe»)
CUANDO = [("queda alguno", resumen(DOS + APARTE), FALTA, True, False),
          ("están todos", resumen(DOS + APARTE), {}, False, False),
          ("faltan otras partes", resumen(DOS + APARTE), {"incompletas": ["wan", "contadores", "avisos", "hallazgos"]}, False, False),
          ("queda uno, y solo", resumen(DOS[1:]), FALTA, True, False),
          ("la lista vacía", resumen(APARTE), FALTA, False, True),
          ("la lista a null", dict(resumen([]), incidentes=None), FALTA, False, True),
          ("Gjallarhorn no responde", resumen(DOS, fuentes=CALLA), FALTA, True, None),
          ("datos viejos", resumen(DOS + APARTE), dict(FALTA, edad_s=75, estado="SIN_DATOS", fallo="sin_respuesta", motivo="Nornas no responde"), True, False)]
DICE = serie("i-cuando", [(r, c) for _q, r, c, _d, _n in CUANDO], GRANDE, libre=True)

# --- i12: qué cede cuando falta sitio. Las listas de c12, y otras alrededor de lo que cabe justo en 80x24.
LISTAS = [(n, x, {}) for n, x in S.LISTAS if n in ("once", "cuarenta", "uno en rojo y larguísimo", "solo larguísimos", "uno larguísimo y silenciadas", "tres y un aviso")]
JUSTAS = [("de %d" % n, S.varios(n, critico, "rojo") + APARTE[:1], {}) for n in range(4, 11)]
#: Los cuatro bloques fallando: es cuando ALERTAS tiene menos sitio.
ARDE = [("todo mal, %d" % len(S.TODO_MAL[i]), S.TODO_MAL[i], S.CAIDAS) for i in (0, 1, 3)]
APRETADAS = [(serie("i-sitio-%dx%d" % t, [(resumen(x, **casa), FALTA) for _n, x, casa in lista], t, env=A.CONSOLA if t == PEQUENO else None), lista)
             for t, lista in ((PEQUENO, LISTAS + JUSTAS + ARDE), ((100, 26), LISTAS), (NORMAL, LISTAS))]
MENOR = serie("i-menor", [(resumen(LISTAS[0][1]), FALTA)], (50, 18))

# --- i14: con el vanaheimd del árbol. A uno le falta `id`, y vanaheimd lo quita de la lista.
PERDIDO = critico("perdido", "Este no llega")
del PERDIDO.json["id"]
REAL = A.caso("i-real", [A.lanzar(NORMAL), A.ver("SENSORES"), A.paso("nucleo"), A.ver("wan2", 14), A.foto("f", calma=0.6)],
              nucleo={"programa": A.PROGRAMAS + "vanaheimd", "pi": T11.PI, "nornas": T11.MIDGARD, "puerto": T11.PUERTO, "conf": T11.texto_conf(),
                      "token": A.T10.nuevo_token() + "\n", "resumen": A.b64(json.dumps(resumen([PERDIDO] + DOS)))})

# --- k11: la cabecera según la edad del resumen, sin esperar: un mensaje de 61 s es uno de 55 al que se le suman 6
MOTIVO, DE_NORNAS = "Motivo de antes", "Nornas no responde"


def omitido(edad_s):
    """El resumen no cabe en el mensaje, pero su estado y su edad sí van."""
    h = A.objeto("NORMAL", res=None)["hlidskjalf"]
    return None, {"hlidskjalf": dict(h, edad_s=edad_s), "resumen_omitido": True}


#: (qué es, mensaje, lo que dice la cabecera)
CABECERAS = [("60 s", (resumen(DOS), {"edad_s": 60, "motivo": MOTIVO}), "NORMAL"), ("61 s", (resumen(DOS), {"edad_s": 61, "motivo": MOTIVO}), "SIN_DATOS"),
             ("vuelve", (resumen(DOS), {"edad_s": 0, "estado": "CRITICA"}), "CRITICA"), ("sin edad", (resumen(DOS), {"edad_s": None, "motivo": MOTIVO}), "SIN_DATOS"),
             ("lo dice vanaheimd", (resumen(DOS), {"edad_s": 75, "estado": "SIN_DATOS", "fallo": "sin_respuesta", "motivo": DE_NORNAS}), "SIN_DATOS"),
             ("sin autorización", (None, {"estado": None, "fallo": "sin_autorizacion"}), None),
             ("ni resumen ni edad", (None, {"resumen_omitido": True}), "NORMAL"), ("omitido, 60 s", omitido(60), "NORMAL"), ("omitido, 61 s", omitido(61), "SIN_DATOS")]
POR_EDAD = serie("k-por-edad", [m for _q, m, _e in CABECERAS], libre=True)

# --- k12 y k13: 55 s al llegar. A los 6 ya son 61, y aún no han pasado los 10 sin mensajes.
EDAD, QUEDAN = 55, 6
M0, M1 = (A.linea(A.objeto("NORMAL", res=resumen(DOS), version=marca(i), edad_s=s, motivo=MOTIVO)) for i, s in ((0, EDAD), (1, 0)))
SE_PASA = A.caso("k-se-pasa", [A.ARRANCA, A.lanzar(NORMAL), A.ver(marca(0)), A.esperar(8.5), A.orden("vuelve"), A.ver(marca(1)), A.foto("vuelto")],
                 A.servidor([["leer"], ["mandar", M0], ["orden", "vuelve"], ["mandar", M1]], [["leer"], ["orden", "vuelve"], ["mandar", M1]]), pulso=True)
CALLADO = A.caso("k-callado", [A.ARRANCA, A.lanzar(NORMAL), A.ver(marca(0)), A.esperar(11.5), A.foto("f", calma=0.1)], A.servidor([["leer"], ["mandar", M0]], [["leer"]]))


class SinFrase(A.Vista):
    """La misma pantalla sin la frase, para leer lo demás con las comprobaciones de siempre. La frase puede ir en el título de ALERTAS, en una línea suya (o
    en dos) o al lado de otra cosa. Las líneas que solo la llevan a ella se quitan. En `frase`, sus colores; None si no está."""

    def __init__(self, f):
        self.__dict__.update(f.__dict__)
        self.vista, self.frase, self.menos = f, None, 0
        self.celdas = [list(x) for x in f.celdas]
        f0, f1, c0, c1 = f.rectangulo(ALERTAS)
        texto, donde = "", []
        for i in range(f0 - 1, f1):
            for c in range(c0, c1):
                x = re.sub(r"[─-╿│|]", " ", self.celdas[i][c][0])
                texto += x
                donde += [(i, c)] * len(x)
        m = RE_FRASE.search(texto)
        if m is None:
            return
        suyas = [donde[i] for i in range(*m.span()) if not texto[i].isspace()]
        self.frase = {B.tono(self.celdas[i][c][1]) for i, c in suyas} - {None}
        for i, c in suyas:
            self.celdas[i][c] = (" ", self.celdas[i][c][1])
        vacias = {i for i, _c in suyas if i >= f0 and not re.search(r"\w", "".join(x[0] for x in self.celdas[i][c0:c1]))}
        self.menos = len(vacias)
        quedan = [self.celdas[i][c0:c1] for i in range(f0, f1) if i not in vacias] + [[(" ", B.SIN_ESTILO)] * (c1 - c0)] * self.menos
        for i, x in zip(range(f0, f1), quedan):
            self.celdas[i][c0:c1] = x
        self.lineas = ["".join(x[0] for x in y) for y in self.celdas]

    def rectangulo(self, bloque):
        f0, f1, c0, c1 = super().rectangulo(bloque)
        return f0, f1 - (self.menos if bloque == ALERTAS else 0), c0, c1

    def __str__(self):
        return str(self.vista)


class I_Incompletos(C.ConVor):

    def la_frase(self, f):
        """La pantalla sin ella, después de comprobar que está y que no lleva ningún color de nivel."""
        g = SinFrase(f)
        self.assertIsNotNone(g.frase, "ALERTAS tiene que decir «%s».\n%s" % (PUEDE_HABER, f))
        self.assertEqual(g.frase, set(), "no se sabe si los hay: sin color de nivel (decisión).\n%s" % f)
        return g

    def test_i11_cuando_se_dice(self):
        """Solo si `incompletas` lleva los incidentes y queda alguno. También con Gjallarhorn caído y con datos viejos."""
        res = self.caso(DICE)
        for i, (que, r, _c, dice, no_se) in enumerate(CUANDO):
            with self.subTest(que):
                f = self.foto(res, str(i))
                g = self.la_frase(f) if dice else f
                if not dice:
                    self.assertIsNone(SinFrase(f).frase, "no viene a cuento.\n%s" % f)
                self.assertIsNone(C.frase(f, ALERTAS, C.SIN_INCIDENTES), "los hay, o no se sabe.\n%s" % f)
                if no_se is not None:
                    self.assertEqual(C.frase(f, ALERTAS, C.NO_SE_SABE) is not None, no_se, "«%s», solo si no queda ninguno.\n%s" % (C.NO_SE_SABE, f))
                cosas = [c for c in DOS + APARTE if c.json in (r["incidentes"] or []) + r["avisos"] + r["hallazgos"]]
                lee = self.leer(g, cosas)
                self.ordenadas(lee)
                for c in cosas if que != "datos viejos" else ():
                    self.entrada(lee, c)
                if que == "datos viejos":
                    self.assertEqual(C.tonos_de(f, ALERTAS), set(), "%s" % f)

    def test_i12_cuando_falta_sitio(self):
        """Regla 9: lo más grave se queda, `+N` cuenta entradas y no la frase, y no sobran líneas. Lo que se exige está en `repartido`."""
        for ident, lista in APRETADAS:
            for i, (f, (que, cosas, _casa)) in enumerate(zip(self.fotos(ident), lista)):
                with self.subTest(ident, lista=que):
                    self.repartido(self.la_frase(f), cosas, C.pasado(self.caso(ident), i, f))

    def test_i13_por_debajo_de_80x24(self):
        """Ahí la frase puede faltar; lo más grave, no."""
        f, = self.fotos(MENOR)
        lee = self.leer(SinFrase(f), LISTAS[0][1], todas=False)
        self.assertEqual([(c.id, lee.textos[c].tonos()) for c in lee.vistas[:1]], [("grave", {ROJO})], "no enseña lo más grave.\n%s" % f)

    def test_i14_con_el_vanaheimd_de_verdad(self):
        f = self.foto(self.caso(REAL), "f")
        lee = self.leer(self.la_frase(f), DOS)
        for c in DOS:
            self.entrada(lee, c, (0, 15))
        self.assertNotIn(PERDIDO.titulo, f.texto, "entorno: vanaheimd tenía que quitarlo.\n%s" % f)

    def test_i15_la_lectura(self):
        """Los mensajes cumplen el contrato, y la lectura encuentra la frase esté donde esté."""
        for m in [x for _q, x, _e in CABECERAS] + [(r, c) for _q, r, c, _d, _n in CUANDO]:
            self.assertEqual(A.T12.errores_de_contrato(A.objeto(**dict({"res": m[0]}, **m[1]))), [])
        p, resto = E.PANTALLA[:-1], E.PANTALLA[-1]
        for lineas, titulo in (((" ? Puede haber más incidentes",) + p + (resto,), " ALERTAS"), (p + ("   puede haber más", "   incidentes", resto), " ALERTAS"),
                               (p + (resto + " · puede haber más incidentes",), " ALERTAS"), (p + (resto, " puede haber más incidentes"), " ALERTAS"),
                               (p + (resto,), " ALERTAS · puede haber más incidentes · hace 2 min")):
            g = SinFrase(E.pintada(lineas, titulo))
            lee = C.Lectura(g, E.LISTA)
            self.assertEqual([lee.lineas.get(c) for c in E.LISTA], [2, 1, 1, 1], "%s" % g)
            self.assertEqual((lee.resto, C.en_blanco(g, ALERTAS)), (4, 0), "%s" % g)
            self.sensores(g)
        self.assertEqual(SinFrase(E.pintada((" ▲ hive puede haber más incidentes",))).frase, {C.AMBAR})
        self.assertIsNone(SinFrase(E.pintada(E.PANTALLA)).frase)


def de_arriba(f):
    """La cabecera, con sus estilos."""
    return B.Texto(f.celdas[:f.titulos()[RED][0][0]])


def rotulo(f, texto):
    """Los estilos del estado."""
    t = de_arriba(f)
    i = t.texto.index(texto)
    return t.estilos[i:i + len(texto)]


class K_Cabecera(C.ConVor):

    def resumen_viejo(self, f, res, desde=None, hasta=None):
        """SIN DATOS, sin nada del estado anterior y sin decir que lo viejo sea el último mensaje. Si dice «hace N», es la edad del resumen."""
        self.dice(f, "SIN_DATOS", res)
        t = de_arriba(f)
        self.assertNotIn(VERDE, t.tonos(), "en verde, con datos viejos.\n%s" % f)
        self.assertNotIn(MOTIVO, f.cabecera, "el motivo es el del estado anterior (decisión).\n%s" % f)
        self.assertNotRegex(f.cabecera.lower(), r"(último|ningún) mensaje|vanaheimd no responde", "los mensajes de vanaheimd siguen llegando.\n%s" % f)
        for m in C.RE_HACE.finditer(f.cabecera):
            self.assertIsNotNone(desde is not None and C.entre(m.group(), desde, hasta) or None, "«%s» no es la edad del resumen.\n%s" % (m.group(), f))

    def test_k11_segun_la_edad(self):
        """Más de 60 s, o sin saberse, es SIN DATOS diga lo que diga el mensaje. Si no trae resumen ni edad, manda el mensaje."""
        res = self.caso(POR_EDAD)
        vistas = [C.fotogramas(res, i) for i in range(len(CABECERAS))]
        self.assertTrue(all(vistas), res.ver())
        fotos = {q: v[0] for (q, _m, _e), v in zip(CABECERAS, vistas)}
        for i, (que, _m, estado) in enumerate(CABECERAS):
            edad = {"60 s": 60, "omitido, 60 s": 60, "61 s": 61, "omitido, 61 s": 61}.get(que)
            for f in vistas[i]:
                with self.subTest(que, t=f.t):
                    contado = C.como_mucho(res, i, f)
                    # A los 60 s aún no: solo si puede haber pasado ya un segundo entero se admite que lo dé por viejo.
                    viejo = que == "sin edad" or edad is not None and C.ya_viejo(edad, f, contado, lambda v: v.estados() == ["SIN DATOS"])
                    self.dice(f, "SIN_DATOS" if viejo else estado, res)
                    if viejo:
                        self.resumen_viejo(f, res, *((edad, edad + contado) if edad else ()))
                        self.assertEqual(rotulo(f, "SIN DATOS"), rotulo(fotos["lo dice vanaheimd"], "SIN DATOS"),
                                         "SIN DATOS se ve igual lo diga quien lo diga (decisión).\n%s" % f)
        self.assertIn(DE_NORNAS, fotos["lo dice vanaheimd"].cabecera, "se pierde el motivo de vanaheimd (decisión).\n%s" % fotos["lo dice vanaheimd"])

    def test_k12_se_hace_viejo_entre_dos_mensajes(self):
        """A la vez que los bloques, en cada fotograma; y con un resumen reciente, como al principio."""
        res = self.caso(SE_PASA)
        vuelto, vistas = self.foto(res, "vuelto"), C.fotogramas(res)
        self.assertTrue(vistas, res.ver())
        empieza, mandado = C.mandado(res, 0)
        for f in (vistas[0], vuelto):
            self.dice(f, "NORMAL", res)
        self.assertEqual(rotulo(vuelto, "NORMAL"), rotulo(vistas[0], "NORMAL"), "%s" % vuelto)
        for v in vistas:
            caduco = C.RE_HACE.search(C.cabecera_de(v, RED)) is not None
            self.assertEqual(v.estados(), ["SIN DATOS" if caduco else "NORMAL"], "la cabecera y los bloques no cambian a la vez.\n%s" % v)
            if caduco:
                self.resumen_viejo(v, res, EDAD, EDAD + C.como_mucho(res, 0, v))
        cambio = next((v.t for v in vistas if v.estados() == ["SIN DATOS"]), None)
        self.assertIsNotNone(cambio, res.ver())
        # Nunca antes, por cargado que esté el equipo. Después, lo que tarde en repintar, sin contar el rato que el equipo estuvo parado.
        self.assertGreaterEqual(cambio - empieza, QUEDAN - 0.1, "llega con %d s, y cambia antes de los 61.\n%s" % (EDAD, res.ver()))
        self.assertLess(cambio - mandado, QUEDAN + 1.5 + C.frenado(res, mandado + QUEDAN - 0.1, cambio), "llega con %d s, y tarda en cambiar.\n%s" % (EDAD, res.ver()))

    def test_k13_y_ademas_10_s_sin_mensajes(self):
        """Regla 3 de T-020: entonces sí, «hace N s» es lo que hace del último mensaje."""
        res = self.caso(CALLADO)
        f = self.foto(res, "f")
        self.dice(f, "SIN_DATOS", res)
        m = A.RE_HACE.search(f.cabecera)
        self.assertIsNotNone(m, "la cabecera no dice «hace N s» (regla 3 de T-020).\n%s" % f)
        self.assertLessEqual(abs(int(m.group(1)) + 0.5 - (f.t - res.enviado(M0))), 1.7, "%s" % f)


if __name__ == "__main__":
    unittest.main()

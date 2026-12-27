"""T-010 (HIG-283) · AC-112 y definición de hecho: los textos se limpian y el token no sale por ninguna parte.

Oráculo: ADR-0006, punto 6 («Textos» y «Token») y la definición de hecho de T-010: «el token no aparece en ninguna
salida, registro ni error, tampoco con una respuesta hostil» y «ningún carácter de control del resumen llega a la
salida». Que el límite cuente caracteres Unicode después de limpiar, y que el token se oculte antes de cortar, es de la
interfaz acordada (README).
"""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t010 as A  # noqa: E402

MAX = A.TEXTO_MAXIMO
CONTROLES = [chr(c) for c in list(range(0, 32)) + list(range(127, 160))]
#: Pueden pasar a espacio o desaparecer. Los demás desaparecen.
BLANCOS = "\t\n\x0b\x0c\r\x85\u2028\u2029"
#: Los que no se ven o invierten el texto (CP-2.1), y los vecinos de cada tramo, que se conservan.
INVISIBLES = sorted(A.INVISIBLES)
VECINOS = "".join(map(chr, (0xAC, 0xAE, 0x34E, 0x350, 0x61B, 0x61D, 0x115E, 0x1161, 0x180A, 0x1810, 0x200A, 0x2010, 0x2027,
                            0x202F, 0x205F, 0x2070, 0x3163, 0x3165, 0xFDFF, 0xFE10, 0xFEFE, 0xFF00, 0xFF9F, 0xFFA1,
                            0xFFF8, 0xFFFC, 0xE1000)))


def en_todos_los_textos(texto):
    """El ejemplo con `texto` en campos de texto de todas las partes que los tienen."""
    d = A.ejemplo()
    d["estado_global"]["motivo"] = texto
    d["alertas"][0]["resumen"] = texto
    d["wan"][0]["wan"] = texto
    d["host"]["discos"][0]["disco"] = texto
    d["host"]["fs"][0]["punto"] = texto
    d["host"]["respaldos"][0]["nombre"] = texto
    d["servicios"][0]["nombre"] = texto
    d["hosts"][0]["nombre"] = texto
    d["hosts"][0]["servicios"][0]["nombre"] = texto
    d["incidentes"][0]["titulo"] = texto
    d["incidentes"][0]["entidad"]["id"] = texto
    d["incidentes"][0]["alertas"][0]["desde"] = texto
    d["avisos"][0]["alerta"]["titulo"] = texto
    d["hallazgos"][0]["silencio"]["comentario"] = texto
    d["frescura"][2]["entidad"] = texto
    return d


def textos_vistos(res):
    d = res.json["resumen"]
    return {
        "cabecera.motivo": res.json["cabecera"]["motivo"], "estado_global.motivo": d["estado_global"]["motivo"],
        "alertas": d["alertas"][0]["resumen"], "wan": d["wan"][0]["wan"], "discos": d["host"]["discos"][0]["disco"],
        "fs": d["host"]["fs"][0]["punto"], "respaldos": d["host"]["respaldos"][0]["nombre"],
        "servicios": d["servicios"][0]["nombre"], "hosts": d["hosts"][0]["nombre"],
        "hosts.servicios": d["hosts"][0]["servicios"][0]["nombre"], "incidentes.titulo": d["incidentes"][0]["titulo"],
        "incidentes.entidad": d["incidentes"][0]["entidad"]["id"],
        "incidentes.desde": d["incidentes"][0]["alertas"][0]["desde"], "avisos": d["avisos"][0]["alerta"]["titulo"],
        "hallazgos": d["hallazgos"][0]["silencio"]["comentario"], "frescura": d["frescura"][2]["entidad"],
    }


# --------------------------------------------------------------------------------------------- longitud y control

#: nombre -> (texto que llega, texto completo ya limpio). Letras distintas en cada extremo, para ver qué se conserva.
LARGOS = {
    "300-ascii": ("a" * 299 + "z",) * 2, "301-ascii": ("a" * 299 + "yz",) * 2,
    "300-de-dos-bytes": ("ñ" * 299 + "Ñ",) * 2, "301-de-dos-bytes": ("ñ" * 299 + "ÑÑ",) * 2,
    "300-emojis": ("🌊" * 299 + "🌳",) * 2, "301-emojis": ("🌊" * 299 + "🌳🌳",) * 2,
    "300-tras-limpiar": ("\x1b\x07" * 40 + "b" * 299 + "\x00z", "b" * 299 + "z"),
    "300-tras-quitar-invisibles": ("\u200b\u202e" * 40 + "d" * 299 + "\ufe0fz", "d" * 299 + "z"),
    "301-tras-quitar-invisibles": ("e\u2060" * 299 + "yz", "e" * 299 + "yz"), "5000": ("c" * 5000,) * 2,
}
for _n, (_t, _l) in LARGOS.items():
    A.caso("largo-" + _n, [A.r(en_todos_los_textos(_t))])

_TODOS = "".join("i%sf " % c for c in CONTROLES)
A.caso("controles", [A.r(en_todos_los_textos(_TODOS))])
A.caso("ansi", [A.r(en_todos_los_textos("\x1b[2J\x1b[31mrojo\x1b[0m\x9b1m\x1b]0;titulo\x07fin"))])
CORRIENTE = "Pérdida del 5,0 % en «wan2» — ¿qué año? 3 € <b>x</b> \"y\" \\ 日本 🌳"
A.caso("texto-corriente", [A.r(en_todos_los_textos(CORRIENTE))])
#: Uno de cada tramo (y sus extremos) en todos los campos; el conjunto entero, solo en dos, para no pasar de 256 KB.
_MUESTRA = [c for c in INVISIBLES if ord(c) < 0xE0000] + [chr(c) for c in (0xE0000, 0xE0001, 0xE0041, 0xE01EF, 0xE0FFF)]
A.caso("invisibles", [A.r(en_todos_los_textos("i%sf" % "".join(c for c in _MUESTRA if c not in BLANCOS)))])
A.caso("invisibles-blancos", [A.r(en_todos_los_textos("i\u2028f i\u2029f"))])
_todos = A.ejemplo()
_todos["estado_global"]["motivo"] = _todos["incidentes"][0]["titulo"] = "i%sf" % "".join(c for c in INVISIBLES
                                                                                         if c not in BLANCOS)
A.caso("invisibles-todos", [A.r(_todos)])
A.caso("vecinos", [A.r(en_todos_los_textos(VECINOS))])
_clave = A.ejemplo()
_clave["\x1b[2Jclave"] = "\x1b[2Jvalor"
_clave["wan"][0]["\x1b]0;x\x07"] = 1
A.caso("control-en-claves", [A.r(_clave)])

# --------------------------------------------------------------------------------------------- token en la respuesta

_T = A.nuevo_token(48)
HOSTILES = {
    "solo": _T, "en-medio": "antes " + _T + " después", "dos-veces": _T + _T, "con-bearer": "Bearer " + _T,
    # Si se cortara antes de ocultar, quedaría el principio del token.
    "en-el-corte": "x" * 280 + _T, "asoma-en-el-corte": "x" * 290 + _T, "tras-el-corte": "x" * 252 + _T + "y",
    # Si se ocultara antes de limpiar, al quitar los controles el token quedaría entero.
    "partido-por-controles": _T[:20] + "\x00" + _T[20:30] + "\x1b" + _T[30:],
    # Partido por caracteres que no se ven, se leería entero en la pantalla.
    "partido-por-invisibles": _T[:12] + "\u200b" + _T[12:24] + "\u00ad" + _T[24:36] + "\U000e0041" + _T[36:],
    "partido-por-inversion": "\u202e" + _T[:20] + "\u2066" + _T[20:40] + "\ufeff" + _T[40:],
    "partido-por-todo": "\u2060\x00".join(_T), "partido-e-invisible-en-el-corte": "x" * 285 + "\u200d".join(_T),
    "partido-y-en-el-corte": "x" * 285 + _T[:9] + "\x07" + _T[9:],
}
for _n, _t in HOSTILES.items():
    A.caso("hostil-" + _n, [A.r(en_todos_los_textos(_t))], valor_token=_T)
_claves = A.ejemplo(**{_T: _T})
_claves["wan"][0][_T] = {_T: _T}
_claves["estado_global"]["estado"] = _T
_claves["servicios"][1] = {_T: 1}
A.caso("hostil-en-claves-y-estado", [A.r(_claves)], valor_token=_T)
_cab = [("X-Eco", _T), ("Set-Cookie", "t=" + _T), ("Location", "http://192.0.2.9/" + _T)]
#: El token en la línea de estado, en las cabeceras y en el cuerpo de cada clase de respuesta que no vale.
FALLIDAS = {
    "401": A.r('{"error":"%s"}' % _T, 401, motivo=_T, cabeceras=_cab), "500": A.r(_T, 500, motivo=_T, cabeceras=_cab),
    "302": A.r(_T, 302, motivo=_T, cabeceras=_cab), "no-es-json": A.r(_T, motivo=_T, cabeceras=_cab),
    "json-cortado": A.r('{"version": 2, "%s": "%s' % (_T, _T), cabeceras=_cab),
    "no-es-objeto": A.r('"%s"' % _T, cabeceras=_cab),
    "no-es-http": A.r(crudo=A.b64(_T + "\r\n\r\n")), "cabecera-rota": A.r(crudo=A.b64("HTTP/1.1 200 OK\r\n" + _T + "\r\n\r\n")),
}
for _n, _r in FALLIDAS.items():
    A.caso("hostil-fallo-" + _n, [_r], valor_token=_T)

# --------------------------------------------------------------------------------------------- sustitutos UTF-16 sueltos

# Nornas recorta los textos con `slice`, que cuenta unidades UTF-16: puede partir un emoji, y JSON.stringify manda la
# mitad que queda como un escape sin pareja. El cuerpo se escribe a mano, con los escapes ya puestos en lugar de MARCA.
MARCA = "@@AQUI@@"


def con_escapes(d, escapes):
    """El cuerpo, en bytes, con `escapes` tal cual en cada MARCA."""
    texto = json.dumps(d, ensure_ascii=False)
    assert MARCA in texto
    return texto.replace(MARCA, escapes).encode("utf-8")


FFFD = "\ufffd"
#: nombre -> (lo que va en el cuerpo, seis caracteres ASCII por escape; lo que se espera leer).
SUELTOS = {
    "alto-al-final": (r"mar \ud83d", "mar " + FFFD), "alto-en-medio": (r"mar \ud83d sol", "mar " + FFFD + " sol"),
    "bajo": (r"mar \udf33 sol", "mar " + FFFD + " sol"), "solo": (r"\ud83d", FFFD),
    "dos-altos": (r"a\ud83d\ud83db", "a" + FFFD * 2 + "b"), "bajo-y-alto": (r"a\udf33\ud83cb", "a" + FFFD * 2 + "b"),
    "alto-y-pareja": (r"a\ud83d\ud83c\udf33b", "a" + FFFD + "🌳b"), "pareja-y-bajo": (r"a\ud83c\udf33\udf33b", "a🌳" + FFFD + "b"),
    "alto-y-otro-escape": (r"a\ud83d\u0062c", "a" + FFFD + "bc"), "mayusculas": (r"a\uD83Db", "a" + FFFD + "b"),
    "alto-y-comilla": (r"a\ud83d\"b", "a" + FFFD + '"b'), "tras-una-barra": (r"a\\\ud83db", "a\\" + FFFD + "b"),
    # Lo que manda Nornas si el corte cae en un emoji (299 unidades y «…»), y lo mismo sin la marca de corte.
    "corte-de-nornas": ("a" * 298 + r"\ud83d" + "…", "a" * 298 + FFFD + "…"),
    "en-el-300": ("a" * 299 + r"\ud83d", "a" * 299 + FFFD),
}
#: Se parecen, pero son correctos: no cambia nada.
CORRECTOS = {
    "pareja": (r"a\ud83c\udf33b", "a🌳b"), "pareja-en-mayusculas": (r"a\uD83C\uDF33b", "a🌳b"),
    "barra-escapada": (r"a\\ud83db", "a\\ud83db"), "dos-barras-escapadas": (r"a\\\\ud83db", "a\\\\ud83db"),
    "barra-escapada-y-pareja": (r"\\ud83d\ud83c\udf33", "\\ud83d🌳"),
}
for _n, (_e, _x) in {**SUELTOS, **CORRECTOS}.items():
    A.caso("utf16-" + _n, [A.r(con_escapes(en_todos_los_textos(MARCA), _e))])

_d = A.ejemplo(nota=MARCA)
_d["wan"][0]["nota"] = [MARCA]
A.caso("utf16-campo-desconocido", [A.r(con_escapes(_d, r"x\ud83d"))])
_d = A.ejemplo(**{MARCA: 1, "estado_global" + MARCA: {"estado": "NORMAL", "motivo": None}})
_d["wan"][0]["up" + MARCA] = 7
A.caso("utf16-clave", [A.r(con_escapes(_d, r"\ud83d"))])
A.caso("utf16-estado", [A.r(con_escapes(A.con_estado("NORMAL" + MARCA), r"\ud83d"))])
#: Trozos de 7: menos que los 8 que cuentan como fuga, así que solo se ve si alguien los vuelve a juntar.
_TROZOS = [_T[i:i + 7] for i in range(0, len(_T), 7)]
for _n, _e in (("altos", r"\ud83d"), ("bajos", r"\udf33"), ("con-invisibles", r"\u200b\ud83d\u0000")):
    A.caso("utf16-token-" + _n, [A.r(con_escapes(en_todos_los_textos(MARCA), _e.join(_TROZOS)))], valor_token=_T)
#: Arreglar los sustitutos no puede dar por bueno lo que no es JSON.
NO_JSON = {"escape-cortado": '"' + r"a\ud83" + '"', "escape-que-no-es": '"' + r"a\ud83g" + '"', "fuera-de-un-texto": r"\ud83d"}
for _n, _e in NO_JSON.items():
    A.caso("utf16-no-json-" + _n, [A.r(json.dumps(A.ejemplo(nota=MARCA), ensure_ascii=False).replace('"%s"' % MARCA, _e))])


class T10_Textos(A.CasoBinario):

    def test_t11_300_caracteres_despues_de_limpiar(self):
        for n, (_enviado, limpio) in LARGOS.items():
            res = self.bueno("largo-" + n, "CRITICA")
            for campo, visto in textos_vistos(res).items():
                with self.subTest(caso=n, campo=campo):
                    if len(limpio) <= MAX:
                        self.assertEqual(visto, limpio, "un texto de %d caracteres se conserva entero" % len(limpio))
                    else:
                        # El último carácter puede ser una marca de corte (…).
                        self.assertTrue(len(visto) in (MAX - 1, MAX) and visto[:MAX - 1] == limpio[:MAX - 1],
                                        "se esperaban los primeros %d caracteres; tiene %d" % (MAX, len(visto)))

    def test_t12_ningun_caracter_de_control(self):
        res = self.bueno("controles", "CRITICA")
        # «i<control>f» por cada control: «if», o «i f» si es un salto o un tabulador.
        patron = "".join("i ?f ?" if c in BLANCOS else "if ?" for c in CONTROLES)
        for campo, visto in textos_vistos(res).items():
            with self.subTest(campo=campo):
                self.assertTrue(re.fullmatch(patron, visto), "%s: %r" % (campo, visto[:200]))

    def test_t13_las_secuencias_ansi_quedan_en_texto_inofensivo(self):
        for campo, visto in textos_vistos(self.bueno("ansi", "CRITICA")).items():
            with self.subTest(campo=campo):
                # Se exige quitar los caracteres de control. Quitar además el resto de la secuencia también vale.
                self.assertTrue(visto.endswith("fin") and "rojo" in visto, repr(visto))

    def test_t14_un_texto_corriente_no_cambia(self):
        for campo, visto in textos_vistos(self.bueno("texto-corriente", "CRITICA")).items():
            with self.subTest(campo=campo):
                self.assertEqual(visto, CORRIENTE)

    def test_t16_ningun_caracter_invisible_ni_que_invierta_el_texto(self):
        for campo, visto in textos_vistos(self.bueno("invisibles", "CRITICA")).items():
            with self.subTest(campo=campo):
                self.assertEqual(visto, "if")
        for campo, visto in textos_vistos(self.bueno("invisibles-blancos", "CRITICA")).items():
            with self.subTest(campo=campo, caso="U+2028 y U+2029"):
                self.assertTrue(re.fullmatch("i ?f i ?f", visto), "%s: %r" % (campo, visto[:80]))
        vistos = textos_vistos(self.bueno("invisibles-todos", "CRITICA"))
        for campo in ("cabecera.motivo", "estado_global.motivo", "incidentes.titulo"):
            with self.subTest(campo=campo, caso="los %d" % len(INVISIBLES)):
                self.assertEqual(vistos[campo], "if")

    def test_t17_los_vecinos_del_conjunto_se_conservan(self):
        for campo, visto in textos_vistos(self.bueno("vecinos", "CRITICA")).items():
            with self.subTest(campo=campo):
                self.assertEqual(["U+%04X" % ord(c) for c in visto], ["U+%04X" % ord(c) for c in VECINOS])

    def test_t15_controles_en_las_claves(self):
        self.mismo_resumen(self.bueno("control-en-claves", "CRITICA"), A.ejemplo())


class T20_Token(A.CasoBinario):

    def test_t21_el_token_en_los_textos_del_resumen(self):
        for n in HOSTILES:
            with self.subTest(caso=n):
                res = self.bueno("hostil-" + n, "CRITICA")
                self.assertFalse(res.fuga, "el token, o un trozo de 8 caracteres o más, sale en la salida.\n" + res.ver())

    def test_t22_el_token_en_claves_y_en_el_estado(self):
        res = self.bueno("hostil-en-claves-y-estado", "SIN_DATOS")
        self.assertFalse(res.fuga, "el token sale en la salida.\n" + res.ver())

    def test_t23_el_token_en_respuestas_que_no_valen(self):
        fallos = {"401": ("sin_autorizacion",), "500": ("http",), "302": ("http",), "no-es-http": A.FALLOS,
                  "cabecera-rota": A.FALLOS}
        for n in FALLIDAS:
            with self.subTest(caso=n):
                res = self.fallido("hostil-fallo-" + n, *fallos.get(n, ("ilegible",)))
                self.assertFalse(res.fuga, "el token sale en la salida.\n" + res.ver())

    def test_t24_en_ningun_caso_de_la_suite(self):
        """Lo común a todos los casos, también los del servicio: ni el token (o la clave de la URL), ni un carácter de
        control o invisible, ni un pánico, ni una muerte por señal."""
        for ident in A.CASOS:
            res = self.resultado(ident)
            with self.subTest(caso=ident):
                self.assertFalse(res.fuga, "el token sale en la salida.\n" + res.ver())
                en_json = sorted({"U+%04X" % ord(c) for s in A.cadenas(res.json) for c in s
                                  if c in CONTROLES or c in A.INVISIBLES})
                self.assertEqual((res.controles, en_json), ([], []), "caracteres de control o invisibles en la salida.\n" + res.ver())
                self.assertTrue(res.utf8, "stdout no es UTF-8.\n" + res.ver())
                self.assertIn(res.rc, (None, 0, 1, 2), "terminó con un código imprevisto o por una señal.\n" + res.ver())
                self.assertFalse(any("panicked at" in x for _t, x in res.lineas), "pánico.\n" + res.ver())


class T30_SustitutosSueltos(A.CasoBinario):
    """AC-113: un emoji partido no puede dejar sin resumen. Lo suelto sale como U+FFFD y el resto se conserva."""

    def escapes(self, casos):
        for n, (_e, esperado) in casos.items():
            with self.subTest(caso=n):
                res = self.bueno("utf16-" + n, "CRITICA")
                self.mismo_resumen(res, en_todos_los_textos(esperado))
                self.assertEqual(res.json["cabecera"]["motivo"], esperado)

    def test_t31_un_sustituto_suelto_sale_como_fffd_y_la_parte_esta_completa(self):
        self.escapes(SUELTOS)

    def test_t32_una_pareja_correcta_y_una_barra_escapada_no_cambian(self):
        self.escapes(CORRECTOS)

    def test_t33_en_un_campo_desconocido_o_en_una_clave(self):
        for n in ("campo-desconocido", "clave"):
            with self.subTest(caso=n):
                res = self.bueno("utf16-" + n, "CRITICA")
                self.mismo_resumen(res, A.ejemplo())
                self.assertEqual((res.json["version"], res.json["aviso_version"]), (2, None), res.ver())

    def test_t34_en_el_estado_es_sin_datos(self):
        self.bueno("utf16-estado", "SIN_DATOS")

    def test_t35_un_token_partido_no_se_vuelve_a_juntar(self):
        for n in ("altos", "bajos", "con-invisibles"):
            with self.subTest(caso=n):
                res = self.bueno("utf16-token-" + n, "CRITICA")
                self.assertFalse(res.fuga, "el token sale junto.\n" + res.ver())

    def test_t36_lo_que_no_es_json_sigue_siendo_ilegible(self):
        for n in NO_JSON:
            with self.subTest(caso=n):
                self.fallido("utf16-no-json-" + n, "ilegible")


if __name__ == "__main__":
    unittest.main()

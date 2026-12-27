"""T-010 (HIG-283) · AC-112 y definición de hecho: los textos se limpian y el token no sale por ninguna parte.

Oráculo: ADR-0006, punto 6 («Textos» y «Token») y la definición de hecho de T-010: «el token no aparece en ninguna
salida, registro ni error, tampoco con una respuesta hostil» y «ningún carácter de control del resumen llega a la
salida». Que el límite cuente caracteres Unicode después de limpiar, y que el token se oculte antes de cortar, es de la
interfaz acordada (README).
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t010 as A  # noqa: E402

MAX = A.TEXTO_MAXIMO
CONTROLES = [chr(c) for c in list(range(0, 32)) + list(range(127, 160))]
#: Pueden pasar a espacio o desaparecer. Los demás desaparecen.
BLANCOS = "\t\n\x0b\x0c\r\x85"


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
    "5000": ("c" * 5000,) * 2,
}
for _n, (_t, _l) in LARGOS.items():
    A.caso("largo-" + _n, [A.r(en_todos_los_textos(_t))])

_TODOS = "".join("i%sf " % c for c in CONTROLES)
A.caso("controles", [A.r(en_todos_los_textos(_TODOS))])
A.caso("ansi", [A.r(en_todos_los_textos("\x1b[2J\x1b[31mrojo\x1b[0m\x9b1m\x1b]0;titulo\x07fin"))])
A.caso("texto-corriente", [A.r(en_todos_los_textos("Pérdida del 5,0 % en «wan2» — ¿qué? <b>x</b> \"y\" \\ 日本 🌳"))])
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
                self.assertEqual(visto, "Pérdida del 5,0 % en «wan2» — ¿qué? <b>x</b> \"y\" \\ 日本 🌳")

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
        control, ni un pánico, ni una muerte por señal."""
        for ident in A.CASOS:
            res = self.resultado(ident)
            with self.subTest(caso=ident):
                self.assertFalse(res.fuga, "el token sale en la salida.\n" + res.ver())
                en_json = sorted({"U+%04X" % ord(c) for s in A.cadenas(res.json) for c in s if c in CONTROLES})
                self.assertEqual((res.controles, en_json), ([], []), "caracteres de control en la salida.\n" + res.ver())
                self.assertTrue(res.utf8, "stdout no es UTF-8.\n" + res.ver())
                self.assertIn(res.rc, (None, 0, 1, 2), "terminó con un código imprevisto o por una señal.\n" + res.ver())
                self.assertFalse(any("panicked at" in x for _t, x in res.lineas), "pánico.\n" + res.ver())


if __name__ == "__main__":
    unittest.main()

"""T-010 (HIG-283) · AC-112 y reglas de la petición: configuración, token, 401, HTTP, plazo, tamaño, redirecciones y proxies.

Oráculo: ADR-0006, punto 6 («Petición», «401», «Token», «Configuración», «Comprobación a mano»), RNF-108 y la
definición de hecho de T-010. Los nombres de los fallos y los códigos de salida son de la interfaz acordada (README).
"""

import gzip
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t010 as A  # noqa: E402

MB = 1024 * 1024

# --------------------------------------------------------------------------------------------- petición y argumentos

A.caso("feliz")
_RUIDO = "# Direcciones de Vanaheim\n\n   # sangrado\n  resumen   =   {URL}   \n"
A.caso("conf-con-comentarios", conf=A.conf(_RUIDO))
A.caso("conf-sin-espacios", conf=A.conf("resumen={URL}"))
#: El ejemplo que se publica, tal cual: el Nornas falso escucha en su dirección.
_ej = A.ruta(*A.EJEMPLO_CONF)
if os.path.exists(_ej):
    A.caso("conf-ejemplo", conf=A.conf(A.leer(_ej)), puerto=1880)

for _n, _args in (("desconocido", ["--desconocido"]), ("de-mas", ["--resumen", "--otro"]), ("suelto", ["resumen"]),
                  ("repuesto", ["--resumen", "algo"])):
    A.caso("args-" + _n, args=_args, tope=8, lento=True)

# --------------------------------------------------------------------------------------------- configuración

_CLAVE = A.nuevo_token(20)
SIN_CONFIGURAR = {
    "ausente": None, "vacia": A.conf(""), "sin-clave": A.conf("# resumen = {URL}\n"), "sin-valor": A.conf("resumen =\n"),
    "https": A.conf("resumen = https://192.0.2.1:{PUERTO}/hlidskjalf/resumen\n"),
    "ftp": A.conf("resumen = ftp://192.0.2.1:{PUERTO}/hlidskjalf/resumen\n"),
    "sin-esquema": A.conf("resumen = 192.0.2.1:{PUERTO}/hlidskjalf/resumen\n"),
    "sin-servidor": A.conf("resumen = http://\n"),
    "basura": A.conf(b"\xff\xfe\x00resumen\x00\x80\n"),
    "usuario-y-clave": A.conf("resumen = http://vor:%s@192.0.2.1:{PUERTO}/hlidskjalf/resumen\n" % _CLAVE),
    "solo-usuario": A.conf("resumen = http://%s@192.0.2.1:{PUERTO}/hlidskjalf/resumen\n" % _CLAVE),
}
for _n, _c in SIN_CONFIGURAR.items():
    A.caso("conf-mal-" + _n, conf=_c, secretos=[_CLAVE])

#: Lo que va detrás de la IP. Nornas escucha en el 80: ahí acabaría quien descarte el puerto y siga adelante.
PUERTOS_MALOS = {"188000": ":188000", "99999": ":99999", "65536": ":65536", "letras": ":abc", "vacio": ":",
                 "negativo": ":-1", "con-signo": ":+80", "80-y-letras": ":80abc"}
for _n, _p in PUERTOS_MALOS.items():
    A.caso("puerto-mal-" + _n, conf=A.conf("resumen = http://192.0.2.1%s/hlidskjalf/resumen\n" % _p), puerto=80)
A.caso("puerto-ausente", conf=A.conf("resumen = http://192.0.2.1/hlidskjalf/resumen\n"), puerto=80)
A.caso("puerto-65535", conf=A.conf("resumen = http://192.0.2.1:65535/hlidskjalf/resumen\n"), puerto=65535)

# --------------------------------------------------------------------------------------------- token

_T = A.nuevo_token(64)
#: nombre -> (valor, fichero). Todos son de 32 caracteres o más y de 33 a 126, con permisos que valen.
TOKENS_BUENOS = {
    "32": (_T[:32], {}), "32-con-salto": (_T[:32], {"salto": "\n"}), "200": (A.nuevo_token(200), {"salto": "\n"}),
    # Los extremos del intervalo, y los que se suelen maltratar en un fichero o en una cabecera.
    "33-y-126": ("!~" + _T[:30] + "!~", {}), "signos": ("#\"'=%&:;,\\/+$" + _T[:24], {"salto": "\n"}),
    "0600-propio": (_T[:40], {"modo": 0o600, "uid": 990}), "0440": (_T[:40], {"modo": 0o440}),
}
TOKENS_MALOS = {
    "ausente": None, "vacio": A.token(""), "solo-salto": A.token("\n"),
    "31": A.token(_T[:31]), "31-con-salto": A.token(_T[:31] + "\n"),
    "espacio": A.token(_T[:20] + " " + _T[20:40]), "tabulador": A.token(_T[:20] + "\t" + _T[20:40]),
    "salto-dentro": A.token(_T[:20] + "\n" + _T[20:40]), "retorno-dentro": A.token(_T[:20] + "\r" + _T[20:40]),
    "cabecera-inyectada": A.token(_T[:40] + "\r\nX-Otra: 1"),
    "del": A.token(_T[:20] + "\x7f" + _T[20:40]), "nulo": A.token(_T[:20] + "\x00" + _T[20:40]),
    "eñe": A.token(_T[:20] + "ñ" + _T[20:40]), "latin1": A.token(_T[:40].encode() + b"\xf1"),
    "0644": A.token(_T[:40], modo=0o644), "0604": A.token(_T[:40], modo=0o604), "0444": A.token(_T[:40], modo=0o444),
    "directorio": {"tipo": "directorio", "modo": 0o750}, "tuberia": {"tipo": "fifo", "modo": 0o640},
    "no-se-puede-leer": A.token(_T[:40], modo=0o600),
}
for _n, (_v, _f) in TOKENS_BUENOS.items():
    _f = dict(_f)
    A.caso("token-bien-" + _n, valor_token=_v, token=A.token(_v + _f.pop("salto", ""), **_f))
for _n, _f in TOKENS_MALOS.items():
    A.caso("token-mal-" + _n, valor_token=_T, token=_f, tope=8)

# --------------------------------------------------------------------------------------------- respuestas

_NO = {"error": "no autorizado"}
A.caso("401", [A.r(_NO, 401)])
A.caso("401-con-resumen", [A.r(A.ejemplo(), 401)])  # el cuerpo de un 401 no se mira

_HTTP = {str(e): A.r(A.ejemplo(), e) for e in (201, 206, 400, 403, 404, 407, 429, 500, 502, 503)}
_HTTP["503-de-nornas"] = A.r({"error": "tablero sin configurar"}, 503)
_HTTP["204"] = A.r(estado=204, sin_cuerpo=True)
_HTTP["304"] = A.r(estado=304, sin_cuerpo=True)
for _n, _r in _HTTP.items():
    A.caso("http-" + _n, [_r])

REDIRECCIONES = [(e, d) for e in (301, 302, 303, 307, 308) for d in ("ajeno", "propio", "relativo")]
_DESTINOS = {"ajeno": "{AJENO}/hlidskjalf/resumen", "propio": "{URL}?otra=1", "relativo": "/hlidskjalf/otro"}
for _e, _d in REDIRECCIONES:
    A.caso("redireccion-%d-%s" % (_e, _d), [A.r(estado=_e, cabeceras=[("Location", _DESTINOS[_d])]), A.r(A.ejemplo())],
           ajeno=[A.r(A.ejemplo())])

_VARIABLES = ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY")
A.caso("proxies", [A.r(A.con_estado("NORMAL"))], proxy=[A.r(A.con_estado("CRITICA"))],
       env={v: "{PROXY}" for v in _VARIABLES})
for _v in _VARIABLES:
    A.caso("proxy-" + _v, [A.r(A.con_estado("NORMAL"))], proxy=[A.r(A.con_estado("CRITICA"))], env={_v: "{PROXY}"})

# --------------------------------------------------------------------------------------------- sin respuesta

_CUERPO = json.dumps(A.ejemplo(), ensure_ascii=False)
A.caso("cerrado", cerrado=True)
A.caso("reset", [A.r(reset=True)])
LENTOS = {
    "no-contesta-al-conectar": {"negro": True},
    "no-contesta": {"respuestas": [A.r(colgar=True)]},
    "gotean-las-cabeceras": {"respuestas": [A.r(_CUERPO, goteo="cabeceras", cada=0.3)]},
    "gotea-el-cuerpo": {"respuestas": [A.r(_CUERPO, goteo="cuerpo", cada=0.3)]},
    "cuerpo-que-no-llega": {"respuestas": [A.r(_CUERPO, longitud_de_mas=100, colgar_al_final=True)]},
    # Cada tramo cabe en 3 s; la suma, no. El plazo es para la petición entera.
    "dos-tramos-de-2-s": {"respuestas": [A.r(_CUERPO, retraso=2, retraso_cuerpo=2)]},
}
for _n, _c in LENTOS.items():
    A.caso("lento-" + _n, lento=True, **_c)
A.caso("tarda-pero-llega", [A.r(A.con_estado("NORMAL"), retraso=1.5)], lento=True)
A.caso("cuerpo-cortado", [A.r(_CUERPO, longitud_de_mas=100)])
A.caso("no-es-http", [A.r(crudo=A.b64(b"SSH-2.0-OpenSSH_9.2\r\n\r\n"))])

# --------------------------------------------------------------------------------------------- ilegible


def de_tamano(total):
    """Un resumen válido de `total` bytes. Lo que sobra son espacios al final: quien corte en el límite y siga leyendo
    encontraría un JSON correcto."""
    datos = _CUERPO.encode("utf-8")
    return datos + b" " * (total - len(datos))


ILEGIBLES = {
    "vacio": b"", "html": "<html><body>Bad gateway</body></html>", "lista": [A.ejemplo()], "texto": '"NORMAL"',
    "numero": "5", "null": "null", "cortado": _CUERPO[:-20], "basura-detras": _CUERPO + " basura",
    "dos-objetos": _CUERPO + _CUERPO, "no-es-utf8": _CUERPO.encode().replace("ó".encode(), b"\xf3"),
    "comillas-simples": "{'version': 2}",
    "muy-anidado-lista": "[" * 100000, "muy-anidado-objeto": '{"a":' * 40000,
}
for _n, _c in ILEGIBLES.items():
    A.caso("ilegible-" + _n, [A.r(_c)])
for _forma in ("longitud", "trozos", "cierre"):
    A.caso("tamano-justo-" + _forma, [A.r(de_tamano(A.MAXIMO_BYTES), forma=_forma)])
    A.caso("tamano-uno-mas-" + _forma, [A.r(de_tamano(A.MAXIMO_BYTES + 1), forma=_forma)])
A.caso("infinito", [A.r(infinito=True, forma="trozos")], tope=15)
A.caso("bomba-gzip", [A.r(gzip.compress(de_tamano(30 * MB)), cabeceras=[("Content-Encoding", "gzip")])], tope=15)
#: Un campo desconocido con 30 niveles es normal; con 100 000 vale tanto ignorarlo como dar la respuesta por ilegible.
for _n in (30, 100000):
    A.caso("anidado-%d" % _n, [A.r(_CUERPO[:-1] + ', "nuevo": ' + "[" * _n + "]" * _n + "}")])


class F10_Peticion(A.CasoBinario):

    def test_f01_una_sola_peticion_con_el_token_en_su_cabecera(self):
        res = self.bueno("feliz", "CRITICA")
        self.assertEqual(res.conexiones, {"nornas": 1, "ajeno": 0, "proxy": 0}, res.ver())
        self.peticion_correcta(res)

    def test_f02_configuracion_con_comentarios_y_espacios(self):
        for n in ("conf-con-comentarios", "conf-sin-espacios"):
            with self.subTest(caso=n):
                self.bueno(n, "CRITICA")

    def test_f03_el_ejemplo_publicado_funciona_tal_cual(self):
        if "conf-ejemplo" not in A.CASOS:
            self.fail(A.falta(A.ruta(*A.EJEMPLO_CONF)))
        self.bueno("conf-ejemplo", "CRITICA")

    def test_f04_argumentos_desconocidos(self):
        for n in ("desconocido", "de-mas", "suelto", "repuesto"):
            with self.subTest(caso=n):
                res = self.resultado("args-" + n)
                self.assertEqual((res.rc, res.agotado), (2, False), "un argumento desconocido da código 2.\n" + res.ver())
                self.sin_peticion(res)


class F20_ConfiguracionYToken(A.CasoBinario):

    def test_f21_sin_direccion_valida(self):
        for n in SIN_CONFIGURAR:
            with self.subTest(caso=n):
                self.sin_peticion(self.fallido("conf-mal-" + n, "sin_configurar"))

    def test_f24_un_puerto_no_valido_es_sin_configurar_y_no_va_al_80(self):
        for n in PUERTOS_MALOS:
            with self.subTest(caso=n):
                self.sin_peticion(self.fallido("puerto-mal-" + n, "sin_configurar"))

    def test_f25_sin_puerto_es_el_80_y_65535_vale(self):
        for n in ("puerto-ausente", "puerto-65535"):
            with self.subTest(caso=n):
                self.peticion_correcta(self.bueno(n, "CRITICA"))

    def test_f22_tokens_validos(self):
        for n in TOKENS_BUENOS:
            with self.subTest(caso=n):
                self.peticion_correcta(self.bueno("token-bien-" + n, "CRITICA"))

    def test_f23_tokens_no_validos_no_se_envian(self):
        for n in TOKENS_MALOS:
            with self.subTest(caso=n):
                self.sin_peticion(self.fallido("token-mal-" + n, "token_invalido"))


class F30_Respuestas(A.CasoBinario):

    def test_f31_401_es_sin_autorizacion_y_sin_estado(self):
        for n in ("401", "401-con-resumen"):
            with self.subTest(caso=n):
                res = self.fallido(n, "sin_autorizacion")
                self.assertEqual(res.json["cabecera"]["texto"], "sin autorización")
                self.assertEqual(len(res.de("nornas")), 1, "un 401 no se reintenta en la misma orden.\n" + res.ver())

    def test_f32_cualquier_otro_codigo_es_http(self):
        for n in _HTTP:
            with self.subTest(codigo=n):
                self.fallido("http-" + n, "http")

    def test_f33_no_sigue_redirecciones(self):
        for e, d in REDIRECCIONES:
            with self.subTest(codigo=e, destino=d):
                res = self.fallido("redireccion-%d-%s" % (e, d), "http")
                self.assertEqual(res.conexiones, {"nornas": 1, "ajeno": 0, "proxy": 0},
                                 "el token solo puede llegar a Nornas, y una vez.\n" + res.ver())

    def test_f34_no_usa_los_proxies_del_entorno(self):
        for n in ("proxies",) + tuple("proxy-" + v for v in _VARIABLES):
            with self.subTest(caso=n):
                res = self.resultado(n)
                self.assertEqual(res.conexiones, {"nornas": 1, "ajeno": 0, "proxy": 0},
                                 "la petición va directa a Nornas, no al proxy.\n" + res.ver())
                self.bueno(n, "NORMAL")


class F40_SinRespuesta(A.CasoBinario):

    def test_f41_conexion_rechazada_o_cortada(self):
        for n in ("cerrado", "reset"):
            with self.subTest(caso=n):
                self.fallido(n, "sin_respuesta")

    def test_f42_plazo_de_3_s_en_total(self):
        for n in LENTOS:
            with self.subTest(caso=n):
                res = self.fallido("lento-" + n, "sin_respuesta")
                self.assertTrue(A.PLAZO_MINIMO_VISTO <= res.segundos <= A.PLAZO_MAXIMO_VISTO,
                                "tardó %.1f s; el plazo es de %d s para toda la petición.\n%s"
                                % (res.segundos, A.PLAZO_S, res.ver()))

    def test_f43_una_respuesta_que_tarda_menos_vale(self):
        self.bueno("tarda-pero-llega", "NORMAL")

    def test_f44_respuesta_cortada_o_que_no_es_http(self):
        # Las reglas no dicen cuál de los fallos es; sí que lo recibido no vale.
        self.fallido("cuerpo-cortado", "sin_respuesta", "ilegible")
        self.fallido("no-es-http", "sin_respuesta", "ilegible", "http")


class F50_Ilegible(A.CasoBinario):

    def test_f51_lo_que_no_es_un_objeto_json(self):
        for n in ILEGIBLES:
            with self.subTest(caso=n):
                self.fallido("ilegible-" + n, "ilegible")

    def test_f52_262144_bytes_valen_y_uno_mas_no(self):
        for forma in ("longitud", "trozos", "cierre"):
            with self.subTest(forma=forma):
                self.mismo_resumen(self.bueno("tamano-justo-" + forma, "CRITICA"), A.ejemplo())
                self.fallido("tamano-uno-mas-" + forma, "ilegible")

    def test_f53_una_respuesta_sin_fin_se_corta_en_el_limite(self):
        res = self.fallido("infinito", "ilegible")
        self.assertLess(res.enviados, 16 * MB, "siguió leyendo muy por encima de 256 KB.\n" + res.ver())

    def test_f54_una_respuesta_comprimida_no_esquiva_el_limite(self):
        self.fallido("bomba-gzip", "ilegible")

    def test_f55_un_json_muy_anidado_no_tumba_el_programa(self):
        self.mismo_resumen(self.bueno("anidado-30", "CRITICA"), A.ejemplo())
        res = self.forma("anidado-100000")
        if res.json["fallo"] is None:
            self.bueno("anidado-100000", "CRITICA")
        else:
            self.fallido("anidado-100000", "ilegible")


if __name__ == "__main__":
    unittest.main()

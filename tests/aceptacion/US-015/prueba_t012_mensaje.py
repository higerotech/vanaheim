"""T-012 (HIG-287) · AC-153, AC-110, AC-112, AC-121: qué lleva el mensaje de estado, qué pasa con los datos viejos y cuánto ocupa.

Oráculo: ADR-0002, «Contenido», «Datos viejos» y «Tamaño»; ipc-v1.schema.json (`estado` y `sondeo`), que se comprueba en todos
los mensajes de todos los casos (apoyo_t012.py); ADR-0006, punto 6.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t012 as A  # noqa: E402

T10, T11 = A.T10, A.T11
ERROR = A.r({"error": "tablero sin configurar"}, 503)
MARCA = "MOTIVO-DEL-RESUMEN"


def normal(estado="NORMAL", **mas):
    return A.r(T10.con_estado(estado, MARCA, generado="@GENERADO@", **mas))


# --- todo bien, un destino que falla de cada manera, y `--resumen` a la vez
GUION = {"midgard": [{"tras": 0.4}], "nidavellir": ["no"], "internet_1": ["no", "si"], "internet_2": ["si", "no"]}
PATRONES = {"midgard": "BBB", "nidavellir": "FFF", "internet_1": "FBB", "internet_2": "BFF", "dns_midgard": "BBB", "nornas": "BBB"}
_COMPLETO = T10.ejemplo("critica", generado="@GENERADO@")
A.caso("contenido", 26, guion=GUION, respuestas=[A.r(_COMPLETO)], acciones=[
    A.entra(0.3, "pronto", "vor"), A.entra(4, "vor", "vor"), A.cuando(8, "a_mano", nombre="a mano")])

# --- el último resumen bueno se conserva. Una petición cada 5 s, y las sesiones reciben 2 s después de cada una.
_VIEJO = {k: v for k, v in T10.con_estado("DEGRADADA", MARCA, version=3, generado="@GENERADO@").items() if k != "wan"}
A.caso("conserva", 33, respuestas=[A.r(_VIEJO), A.r(_VIEJO), ERROR, A.r("esto no es JSON"), {"colgar": True}, {"colgar": True}, normal()], acciones=[
    A.cuando(1, "a_mano", nombre="a mano"), A.entra(2, "vor", "vor")])

# --- datos viejos: un solo resumen y después nada. Sin dirección para nidavellir, durante más de 30 s.
A.caso("caduca", 74, conf=T11.conf("nidavellir"), respuestas=[normal(), ERROR], acciones=[A.entra(1, "vor", "vor")])

#: Nornas contesta siempre, pero con el mismo resumen: el `generado` no cambia.
A.caso("congelado", 74, respuestas=[A.r(T10.con_estado("NORMAL", MARCA))], acciones=[A.entra(1, "vor", "vor")])

# --- un 401, y después otros fallos
_BIEN, _MAL = normal(), A.r({"error": "no autorizado"}, 401)
A.caso("sin_autorizacion", 41, respuestas=[_BIEN, _BIEN, _MAL, _MAL, ERROR, _BIEN], acciones=[
    A.entra(2, "vor", "vor"), A.cuando(12.8, "a_mano", nombre="a mano"),  # el cuarto; después, un 503 a los 15 s
    A.cuando(18, "poner", fichero="vanaheimd.conf", f=T11.conf("resumen")),
    A.cuando(23, "cerrar_nornas"), A.cuando(23.1, "poner", fichero="vanaheimd.conf", f=T11.conf()),
    A.cuando(33, "abrir_nornas")])

# --- sin nada que contar todavía
A.caso("sin_nada", 8, conf=None, token=None, acciones=[A.entra(0.5, "vor", "vor"), A.cuando(2, "a_mano", nombre="a mano")])
A.caso("nornas_mudo", 9, respuestas=[{"colgar": True}], acciones=[A.entra(0.4 + 0.7 * i, "s%d" % i, "vor") for i in range(6)])

# --- tamaños
A.caso("tamanos", 15.5, respuestas=[A.r(A.compacto(A.resumen_que_crece(A.MENSAJE_MAXIMO + d)[0])) for d in (-6000, 6000)] + [normal()],
       acciones=[A.entra(2, "vor", "vor")])

# --- el token, dentro del resumen
_ECO = T10.nuevo_token()
_CON_TOKEN = T10.con_estado("NORMAL", "el token es %s." % _ECO, avisos=[], incidentes=[
    dict(T10.ejemplo("critica")["incidentes"][0], id="inc-%s" % _ECO, titulo=_ECO[:20] + "\n" + _ECO[20:])])
A.caso("token_en_el_resumen", 7, token=T11.token(_ECO), respuestas=[A.r(_CON_TOKEN)], acciones=[A.entra(2, "vor", "vor")])
T11._SECRETOS["token_en_el_resumen"].append(_ECO)

# --- el sondeo se bloquea, como en l51 de T-011
A.caso("sondeo_bloqueado", {"tras_destapar": 9.5}, tapable=True, tope=85, acciones=[
    A.entra(0.5, "vor", "vor"), T11.tras(1, 4, "poner", fichero="vanaheimd.conf", f=T11.conf("nidavellir")),
    T11.tras(1, 4.5, "tapar"), {"cuando": {"callado": 43}, "hacer": "destapar"}])


def cabecera(m):
    h = m["hlidskjalf"]
    return h["cabecera"]["estado"], h["fallo"]


class M10_Contenido(A.CasoSocket):

    def test_m11_el_resumen_entero_y_la_version(self):
        res = self.servicio("contenido")
        s = self.atendida(res, "vor")
        version = A.T1.cargar_toml("Cargo.toml")["workspace"]["package"]["version"]
        for _t, m in s.mensajes:
            h = m["hlidskjalf"]
            self.assertEqual(m["version"], version)
            self.assertEqual((h["cabecera"], h["fallo"]), ({"estado": "CRITICA", "texto": "CRITICA", "motivo": _COMPLETO["estado_global"]["motivo"]}, None))
            self.assertEqual(T10.diferencias(dict(_COMPLETO, generado=h["resumen"]["generado"]), h["resumen"]), [])
            self.assertIn(h["edad_s"], range(6), "llega un resumen cada 5 s")

    def test_m12_hlidskjalf_es_lo_mismo_que_da_resumen(self):
        """Con un resumen, con uno de otra versión al que le falta una parte, tras un 401 y sin configuración."""
        for ident, sesion in (("contenido", "vor"), ("conserva", "vor"), ("sin_autorizacion", "vor"), ("sin_nada", "vor")):
            with self.subTest(caso=ident):
                res = self.servicio(ident)
                a_mano = res.a_mano["a mano"]
                hecho = next(t for t, q in res.hechas if q == "a_mano")
                h = min(res.sesiones[sesion].mensajes, key=lambda x: abs(x[0] - hecho - 0.5))[1]["hlidskjalf"]
                self.assertEqual(sorted(h), sorted(a_mano), res.ver())
                for clave in a_mano:
                    if clave == "edad_s":
                        continue
                    if clave == "resumen" and a_mano[clave]:
                        a_mano[clave]["generado"] = h[clave]["generado"]
                    self.assertEqual(h[clave], a_mano[clave], "«%s» no es lo que da vanaheimd --resumen.\n%s" % (clave, res.ver()))

    def test_m13_los_seis_destinos_con_latencia_y_ultimo_contacto(self):
        res = self.servicio("contenido")
        self.assertGreaterEqual(self.sondeo_segun(res, self.atendida(res, "vor"), PATRONES, {"midgard": 0.4}), 3, res.ver())
        t, m = self.atendida(res, "pronto").mensajes[0]
        if t < res.ciclos[0] + 1:  # el primer sondeo de nidavellir no ha acabado
            self.assertEqual([(x["estado"], x["latencia_ms"], x["ultimo_contacto_s"]) for x in m["sondeo"] if x["destino"] == "nidavellir"],
                             [("desconocido", None, None)], res.ver())

    def test_m14_sin_direccion_es_sin_configurar_tambien_a_los_30_s(self):
        res = self.servicio("caduca")
        s = self.atendida(res, "vor")
        patrones = dict({d: "B" * 9 for d in T11.DESTINOS}, nidavellir="-")
        self.assertGreaterEqual(self.sondeo_segun(res, s, patrones), 5, res.ver())
        self.assertGreater(s.mensajes[-1][0] - res.inicio, 60, res.ver())

    def test_m15_sin_resumen_todavia_el_mensaje_llega_igual(self):
        res = self.servicio("sin_nada")
        for _t, m in self.atendida(res, "vor").mensajes[1:]:
            self.assertEqual((cabecera(m), m["hlidskjalf"]["resumen"], m["hlidskjalf"]["edad_s"]), (("SIN_DATOS", "sin_configurar"), None, None))
            self.assertEqual({x["estado"] for x in m["sondeo"]}, {"sin_configurar"}, res.ver())
        res = self.servicio("nornas_mudo")  # también con la petición a medias: nadie espera a que acabe
        for i in range(6):
            for _t, m in self.atendida(res, "s%d" % i).mensajes:
                self.assertIn(cabecera(m), (("SIN_DATOS", None), ("SIN_DATOS", "sin_respuesta")), res.ver())
                self.assertEqual((m["hlidskjalf"]["resumen"], m["hlidskjalf"]["edad_s"]), (None, None), res.ver())

    def test_m16_un_sondeo_bloqueado_mas_de_30_s_es_desconocido(self):
        res = self.crudo("sondeo_bloqueado")
        self.assertIsNotNone(res.abierto, "no se abrió %s.\n%s" % (A.SOCKET, res.ver()))
        self.assertIn("destapar", [x[1] for x in res.hechas], "entorno: el sondeo no se bloqueó con el registro sin leer: hace falta "
                      "otra forma de bloquearlo, avisa al evaluador (US-012, l51).\n" + res.ver())
        res = self.servicio("sondeo_bloqueado")
        s = self.atendida(res, "vor")
        destapado = next(t for t, q in res.hechas if q == "destapar")
        ultimo, vuelta = max(t for t in res.ciclos if t < destapado), next(t for t in res.ciclos if t > destapado)
        seguro = max(res.ciclos[0], ultimo - T11.CICLO_S)  # el último que acabó con seguridad
        fases = {"antes": 0, "bloqueado": 0, "vuelta": 0}
        for t, m in s.mensajes:
            fase = ("antes" if res.ciclos[0] + T11.ASENTADO_S < t <= seguro + 20 else "bloqueado" if ultimo + 35 <= t < destapado
                    else "vuelta" if t > vuelta + T11.ASENTADO_S else None)
            if fase is None:
                continue
            fases[fase] += 1
            for x in m["sondeo"]:
                if x["destino"] == "nidavellir":
                    continue  # se queda sin dirección justo antes
                visto = (x["estado"], x["latencia_ms"] is not None)
                self.assertEqual(visto, ("desconocido", False) if fase == "bloqueado" else ("arriba", True),
                                 "%s en %.1f s (%s): el último sondeo acabó hace %.0f s.\n%s" % (x, t, fase, t - ultimo, res.ver()))
                if fase == "bloqueado":  # AC-121: el último contacto se sigue diciendo
                    self.assertTrue(t - ultimo - 2 <= (x["ultimo_contacto_s"] or 0) <= t - seguro + 1, "%s en %.1f s.\n%s" % (x, t, res.ver()))
        self.assertTrue(all(fases.values()), "entorno: faltan mensajes de alguna fase: %s.\n%s" % (fases, res.ver()))


class M20_DatosViejos(A.CasoSocket):

    def test_m21_se_conserva_el_ultimo_resumen_con_su_fallo(self):
        res = self.servicio("conserva")
        s = self.atendida(res, "vor")
        # La petición del `--resumen` a mano gasta la segunda respuesta; el servicio ve el resumen, 503, basura, silencio y otro nuevo.
        esperados = [None, "http", "ilegible", "sin_respuesta", None]
        self.assertGreaterEqual(len(s.mensajes), 6, res.ver())
        vistos, base = [], s.mensajes[0][1]["hlidskjalf"]
        for t, m in s.mensajes:
            h = m["hlidskjalf"]
            if not vistos or vistos[-1] != h["fallo"]:
                vistos.append(h["fallo"])
            if h["cabecera"]["estado"] == "DEGRADADA":
                self.assertEqual((h["resumen"], h["version"], h["aviso_version"], h["incompletas"], h["cabecera"]),
                                 (base["resumen"], 3, base["aviso_version"], ["wan"], base["cabecera"]),
                                 "en %.1f s, con el fallo %s: el resumen conservado cambia.\n%s" % (t, h["fallo"], res.ver()))
            else:
                self.assertEqual((h["cabecera"]["estado"], h["version"], h["aviso_version"], h["incompletas"]), ("NORMAL", 2, None, []), res.ver())
        self.assertEqual(vistos, esperados, res.ver())
        self.assertTrue(base["aviso_version"] and base["resumen"], res.ver())
        self.assertEqual(s.mensajes[-1][1]["hlidskjalf"]["cabecera"]["estado"], "NORMAL", res.ver())

    def test_m22_la_antiguedad_crece_y_pasados_60_s_es_sin_datos_con_el_resumen(self):
        self.envejece(self.servicio("caduca"), "http")

    def test_m24_un_resumen_congelado_envejece_igual(self):
        """T-010: con el mismo `generado`, la antigüedad no se renueva aunque Nornas conteste."""
        self.envejece(self.servicio("congelado"), None)

    def envejece(self, res, fallo):
        s = self.atendida(res, "vor")
        llegada = res.peticiones[0]["t_fin"]
        vistos = set()
        for t, m in s.mensajes:
            h = m["hlidskjalf"]
            contexto = "en %.1f s, %.1f después del resumen.\n%s" % (t, t - llegada, res.ver())
            self.assertIsNotNone(h["edad_s"], contexto)
            self.assertIn(h["fallo"], (None, fallo), contexto)
            self.assertLess(abs(h["edad_s"] + 0.5 - (t - llegada)), 1.2, "antigüedad " + contexto)
            self.assertEqual((h["resumen"] or {}).get("estado_global"), {"estado": "NORMAL", "motivo": MARCA}, "falta el resumen " + contexto)
            if h["edad_s"] != A.VIGENCIA_S:  # con 60 justos y sin decimales no se sabe
                viejo = h["edad_s"] > A.VIGENCIA_S
                self.assertEqual((h["cabecera"]["estado"], h["cabecera"]["texto"]), ("SIN_DATOS", "SIN DATOS") if viejo else ("NORMAL", "NORMAL"), contexto)
                vistos.add(viejo)
        self.assertEqual(vistos, {True, False}, res.ver())

    def test_m23_tras_un_401_nada_del_resumen_hasta_el_siguiente(self):
        res = self.servicio("sin_autorizacion")
        s = self.atendida(res, "vor")
        fases = []
        for (t, m), linea in zip(s.mensajes, s.lineas):
            h, estado = m["hlidskjalf"], cabecera(m)
            if not fases or fases[-1] != estado:
                fases.append(estado)
            if estado == ("NORMAL", None):
                self.assertTrue(h["resumen"], res.ver())
                continue
            self.assertEqual((h["resumen"], h["version"], h["aviso_version"], h["incompletas"]), (None, None, None, []), "en %.1f s.\n%s" % (t, res.ver()))
            self.assertNotIn(MARCA.encode(), linea, "algo del resumen anterior al 401 sale en %.1f s.\n%s" % (t, res.ver()))
        self.assertEqual(fases, [("NORMAL", None), (None, "sin_autorizacion"), ("SIN_DATOS", "sin_configurar"),
                                 ("SIN_DATOS", "sin_respuesta"), ("NORMAL", None)], res.ver())


class M30_Tamano(A.CasoSocket):

    def test_m31_con_512_kib_o_menos_va_entero_y_con_mas_sin_el_resumen(self):
        res = self.servicio("tamanos")
        s = self.atendida(res, "vor")
        self.assertEqual(len(s.mensajes), 3, res.ver())
        for i, ((_t, m), linea) in enumerate(zip(s.mensajes, s.lineas)):
            h = m["hlidskjalf"]
            if i < 2:
                esperado = dict(A.resumen_que_crece(A.MENSAJE_MAXIMO + (-6000, 6000)[i])[1], generado=(h["resumen"] or {}).get("generado"))
                self.assertEqual((h["fallo"], h["cabecera"], h["version"], h["incompletas"]),
                                 (None, {"estado": "NORMAL", "texto": "NORMAL", "motivo": MARCA}, 2, ["wan"]), res.ver())
                self.assertIn(h["edad_s"], range(6), res.ver())
            else:
                esperado = dict(T10.con_estado("NORMAL", MARCA), generado=h["resumen"]["generado"])
            if i == 1:
                self.assertEqual((h["resumen"], m.get("resumen_omitido")), (None, True), "pasaba de 512 KiB.\n" + res.ver())
                self.assertLess(len(linea), 4096)
            else:
                self.assertNotIn("resumen_omitido", m, "%d bytes caben.\n%s" % (len(linea), res.ver()))
                self.assertEqual(T10.diferencias(esperado, h["resumen"]), [], res.ver())
        self.assertGreater(len(s.lineas[0]), A.MENSAJE_MAXIMO - 7000, "entorno: el resumen del caso ya no se acerca a 512 KiB")

    def test_m32_el_token_no_sale_aunque_venga_en_el_resumen(self):
        """La búsqueda del token se hace en todos los mensajes de todos los casos; aquí, además, viene de Nornas."""
        res = self.servicio("token_en_el_resumen")
        for _t, m in self.atendida(res, "vor").mensajes:
            h = m["hlidskjalf"]
            self.assertEqual(h["cabecera"]["motivo"], "el token es [oculto].", res.ver())
            self.assertEqual(h["resumen"]["estado_global"]["motivo"], "el token es [oculto].", res.ver())


if __name__ == "__main__":
    unittest.main()

"""T-010 (HIG-283) · AC-110, AC-112 y el servicio: `vanaheimd` sin argumentos, con el reloj de verdad.

Oráculo: AC-110 (más de 60 s: SIN DATOS) y ADR-0006, punto 6 («Petición», «Antigüedad», «Fallo de red», «401»,
«Token», «Configuración» y «Registro»). Las fronteras exactas de 60 s están en prueba_t010_dominio.py; aquí se ve que el
servicio las aplica, con holgura para un PC cargado.
"""

import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t010 as A  # noqa: E402

LARGO = 74  # s: 60 de vigencia, un ciclo y margen
CADA = "@GENERADO@"  # el banco lo cambia por un número que sube en cada petición


def nuevo(estado="NORMAL", motivo=None, **mas):
    return A.r(A.con_estado(estado, motivo, generado=CADA), **mas)


def fijo(estado="NORMAL"):
    return A.r(A.con_estado(estado))


NO = A.r({"error": "no autorizado"}, 401)
HTTP = A.r({"error": "tablero sin configurar"}, 503)

# --- cadencia y registro
A.bucle("bucle-responde-lento", [nuevo(retraso=2)], fin={"peticiones": 5}, tope=45)
A.bucle("bucle-no-responde", [A.r(colgar=True)], fin={"peticiones": 5}, tope=50)

# --- antigüedad, con más de 60 s reales
_sin_generado = A.con_estado("NORMAL")
del _sin_generado["generado"]
A.bucle("bucle-nuevos", [nuevo()], fin={"segundos": LARGO}, tope=LARGO + 10)
A.bucle("bucle-sin-generado", [A.r(_sin_generado)], fin={"segundos": LARGO}, tope=LARGO + 10)
A.bucle("bucle-503", [nuevo(), HTTP], fin={"segundos": LARGO}, tope=LARGO + 10)
A.bucle("bucle-cuelgue", [nuevo("DEGRADADA"), A.r(colgar=True)], fin={"segundos": LARGO}, tope=LARGO + 10)
A.bucle("bucle-generado-parado", [fijo()] * 14 + [nuevo()], fin={"peticiones": 15}, tope=95)
A.bucle("bucle-401-largo", [nuevo(), NO], fin={"segundos": LARGO}, tope=LARGO + 10)

# --- fallos y recuperación
A.bucle("bucle-fallos", [nuevo("DEGRADADA"), HTTP, HTTP, A.r("<html>"), A.r(reset=True), A.r(estado=302, cabeceras=[
    ("Location", "{AJENO}/")]), nuevo("DEGRADADA")], fin={"peticiones": 7}, tope=55)
A.bucle("bucle-401-y-otros", [nuevo(), NO, HTTP, A.r("<html>"), A.r(reset=True), NO, nuevo()], fin={"peticiones": 7}, tope=55)
A.bucle("bucle-ilegible-al-empezar", [A.r("[]"), nuevo()], fin={"peticiones": 2}, tope=30)

# --- ficheros que se leen en cada petición
_VIEJO, _NUEVO = A.nuevo_token(), A.nuevo_token()


def exige(valor, respuesta):
    return dict(respuesta, exige=A.b64(valor))


def cambio(fichero, f, **cuando):
    return dict({"fichero": {"token": "hlidskjalf.token", "conf": "vanaheimd.conf"}[fichero], "f": f}, **cuando)


A.bucle("bucle-token-corregido", [exige(_NUEVO, nuevo())], valor_token=_VIEJO, secretos=[_NUEVO],
        cambios=[cambio("token", A.token(_NUEVO + "\n"), tras=2)], fin={"peticiones": 4}, tope=40)
A.bucle("bucle-token-rotado", [exige(_VIEJO, nuevo())] * 2 + [exige(_NUEVO, nuevo())], valor_token=_VIEJO,
        secretos=[_NUEVO], cambios=[cambio("token", A.token(_NUEVO), tras=2)], fin={"peticiones": 4}, tope=40)
A.bucle("bucle-token-estropeado", [nuevo()], valor_token=_VIEJO, secretos=[_NUEVO],
        cambios=[cambio("token", A.token(_NUEVO[:31]), tras=2)], fin={"segundos": 18}, tope=30)
A.bucle("bucle-otra-direccion", [nuevo()], ajeno=[nuevo("CRITICA")],
        cambios=[cambio("conf", A.conf("resumen = {AJENO}/hlidskjalf/resumen\n"), tras=2)],
        fin={"peticiones": 2, "de": "ajeno"}, tope=40)
A.bucle("bucle-sin-conf", [nuevo()], conf=None, cambios=[cambio("conf", A.conf(), en=8)], fin={"peticiones": 2}, tope=40)
A.bucle("bucle-sin-token", [nuevo()], token=None, valor_token=_NUEVO, cambios=[cambio("token", A.token(_NUEVO), en=8)],
        fin={"peticiones": 2}, tope=40)
A.bucle("bucle-sin-nada", [nuevo()], conf=None, token=None, fin={"segundos": 12}, tope=30)

# --- cambios de CP-2.1: 401 y después un fallo local, fallo local con un resumen reciente, y mismo `generado`
_CORTO = cambio("token", A.token(_NUEVO[:31]), tras=2)
#: Peticiones a los 0 y 5 s; a los 10 s no hay; a los 15 s, el 503; a los 20 s, el resumen bueno.
A.bucle("bucle-401-y-token", [nuevo(), NO, HTTP, nuevo("CRITICA")], valor_token=_VIEJO, secretos=[_NUEVO],
        cambios=[_CORTO, cambio("token", A.token(_VIEJO), en=12.5)], fin={"peticiones": 4}, tope=45)
A.bucle("bucle-401-y-conf", [nuevo(), NO, HTTP, nuevo("CRITICA")],
        cambios=[cambio("conf", None, tras=2), cambio("conf", A.conf(), en=12.5)], fin={"peticiones": 4}, tope=45)
A.bucle("bucle-conf-quitada", [nuevo("DEGRADADA")], cambios=[cambio("conf", None, tras=1)], fin={"segundos": LARGO},
        tope=LARGO + 10)
A.bucle("bucle-mismo-generado", [fijo(e) for e in ["NORMAL"] * 2 + ["VERDE"] + ["CRITICA"] * 11] + [nuevo()],
        fin={"peticiones": 15}, tope=95)

# --- respuesta hostil: el motivo intenta colar otra línea en el registro
_H = A.nuevo_token()
_FALSA = "\nresumen: estado=NORMAL fallo=ninguno\n\x1b[2J\u202e\u200b" + _H
A.bucle("bucle-hostil", [nuevo("CRITICA", _FALSA), A.r(_FALSA, 500, motivo=_H, cabeceras=[("X-Eco", _H)]),
                         A.r("{" + _FALSA), nuevo("DEGRADADA", _FALSA)], valor_token=_H, fin={"peticiones": 4}, tope=40)


class B10_Cadencia(A.CasoBinario):

    def exigir_cadencia(self, res):
        t = [p["t"] for p in res.de("nornas")]
        medio = (t[-1] - t[0]) / (len(t) - 1)
        self.assertTrue(4.5 <= medio <= 5.9, "una petición cada %d s, de inicio a inicio; se vio una cada %.1f s: %s\n%s"
                        % (A.CICLO_S, medio, ["%.1f" % x for x in t], res.ver()))

    def test_b11_cada_5_s_de_inicio_a_inicio_aunque_tarde(self):
        res, _ = self.exigir_transiciones("bucle-responde-lento", [("NORMAL", "ninguno")])
        self.exigir_cadencia(res)

    def test_b12_cada_5_s_aunque_no_responda(self):
        res, _ = self.exigir_transiciones("bucle-no-responde", [("SIN_DATOS", "sin_respuesta")])
        self.exigir_cadencia(res)

    def test_b13_sin_cambios_no_escribe_mas(self):
        res, _ = self.exigir_transiciones("bucle-nuevos", [("NORMAL", "ninguno")])
        self.assertGreaterEqual(len(res.de("nornas")), 13, res.ver())
        self.exigir_cadencia(res)


class B20_Antiguedad(A.CasoBinario):

    def exigir_caducidad(self, res, lista, i):
        """La transición i es el paso a SIN_DATOS: pasados 60 s desde que llegó el último resumen nuevo, y como mucho
        un ciclo después."""
        llegada = res.de("nornas")[0]
        edad_maxima = lista[i][0] - llegada["t"]
        edad_minima = lista[i][0] - llegada["t_fin"]
        self.assertTrue(edad_maxima > A.VIGENCIA_S and edad_minima <= A.VIGENCIA_S + A.CICLO_S + A.RETRASO_REGISTRO,
                        "pasó a SIN_DATOS con el resumen de hace %.1f s; se esperaba entre 60 y 65.\n%s"
                        % (edad_minima, res.ver()))

    def test_b21_un_503_conserva_el_estado_hasta_los_60_s(self):
        res, lista = self.exigir_transiciones("bucle-503", [("NORMAL", "ninguno"), ("NORMAL", "http"), ("SIN_DATOS", "http")])
        self.exigir_caducidad(res, lista, 2)

    def test_b22_igual_si_nornas_no_contesta(self):
        res, lista = self.exigir_transiciones("bucle-cuelgue", [
            ("DEGRADADA", "ninguno"), ("DEGRADADA", "sin_respuesta"), ("SIN_DATOS", "sin_respuesta")])
        self.exigir_caducidad(res, lista, 2)

    def test_b23_el_mismo_generado_caduca_y_uno_nuevo_lo_recupera(self):
        res, lista = self.exigir_transiciones("bucle-generado-parado", [
            ("NORMAL", "ninguno"), ("SIN_DATOS", "ninguno"), ("NORMAL", "ninguno")])
        self.exigir_caducidad(res, lista, 1)

    def test_b25_un_fallo_local_conserva_el_estado_hasta_los_60_s(self):
        res, lista = self.exigir_transiciones("bucle-conf-quitada", [
            ("DEGRADADA", "ninguno"), ("DEGRADADA", "sin_configurar"), ("SIN_DATOS", "sin_configurar")])
        self.exigir_caducidad(res, lista, 2)
        self.assertEqual(len(res.peticiones), 1, "sin dirección no hay más peticiones.\n" + res.ver())

    def test_b26_el_mismo_generado_con_otro_estado_no_renueva_la_edad(self):
        res, lista = self.exigir_transiciones("bucle-mismo-generado", [
            ("NORMAL", "ninguno"), ("SIN_DATOS", "ninguno"), ("CRITICA", "ninguno"), ("SIN_DATOS", "ninguno"),
            ("NORMAL", "ninguno")])
        self.exigir_caducidad(res, lista, 3)

    def test_b24_sin_generado_no_caduca(self):
        self.exigir_transiciones("bucle-sin-generado", [("NORMAL", "ninguno")])


class B30_Fallos(A.CasoBinario):

    def test_b31_cada_fallo_conserva_el_estado_y_se_recupera(self):
        res, _ = self.exigir_transiciones("bucle-fallos", [
            ("DEGRADADA", "ninguno"), ("DEGRADADA", "http"), ("DEGRADADA", "ilegible"), ("DEGRADADA", "sin_respuesta"),
            ("DEGRADADA", "http"), ("DEGRADADA", "ninguno")])
        self.assertEqual(res.conexiones["ajeno"], 0, "siguió una redirección.\n" + res.ver())

    def test_b32_401_desde_la_primera_y_hasta_el_siguiente_resumen(self):
        res, lista = self.exigir_transiciones("bucle-401-y-otros", [
            ("NORMAL", "ninguno"), ("SIN_AUTORIZACION", "sin_autorizacion"), ("NORMAL", "ninguno")])
        segunda = res.de("nornas")[1]
        self.assertLess(lista[1][0] - segunda["t"], A.CICLO_S - 0.5, "tiene que decirlo con el primer 401.\n" + res.ver())

    def test_b33_401_no_pasa_a_sin_datos_a_los_60_s(self):
        self.exigir_transiciones("bucle-401-largo", [("NORMAL", "ninguno"), ("SIN_AUTORIZACION", "sin_autorizacion")])

    def test_b36_un_fallo_local_sustituye_al_401_sin_recuperar_el_estado(self):
        for ident, fallo in (("bucle-401-y-token", "token_invalido"), ("bucle-401-y-conf", "sin_configurar")):
            with self.subTest(fallo=fallo):
                res, _ = self.exigir_transiciones(ident, [
                    ("NORMAL", "ninguno"), ("SIN_AUTORIZACION", "sin_autorizacion"), ("SIN_DATOS", fallo),
                    ("SIN_DATOS", "http"), ("CRITICA", "ninguno")])
                self.assertEqual(len(res.peticiones), 4, res.ver())

    def test_b34_empieza_con_un_fallo(self):
        self.exigir_transiciones("bucle-ilegible-al-empezar", [("SIN_DATOS", "ilegible"), ("NORMAL", "ninguno")])

    def test_b35_un_motivo_hostil_no_falsifica_el_registro(self):
        res, _ = self.exigir_transiciones("bucle-hostil", [
            ("CRITICA", "ninguno"), ("CRITICA", "http"), ("CRITICA", "ilegible"), ("DEGRADADA", "ninguno")])
        self.assertFalse(res.fuga, "el token sale en el registro.\n" + res.ver())


class B40_FicherosEnCadaPeticion(A.CasoBinario):

    def usaron(self, res, valor):
        """Qué peticiones llevaban ese token (no se enseña ninguno)."""
        return [[base64.b64decode(v) for k, v in p["cabeceras"] if k == "authorization"] == [b"Bearer " + valor.encode()]
                for p in res.peticiones]

    def test_b41_un_token_corregido_vale_sin_reiniciar(self):
        res, _ = self.exigir_transiciones("bucle-token-corregido", [
            ("SIN_AUTORIZACION", "sin_autorizacion"), ("NORMAL", "ninguno")])
        self.assertEqual(self.usaron(res, _NUEVO), [False, False, True, True], res.ver())

    def test_b42_un_token_rotado_no_se_nota(self):
        res, _ = self.exigir_transiciones("bucle-token-rotado", [("NORMAL", "ninguno")])
        self.assertEqual(self.usaron(res, _NUEVO), [False, False, True, True], res.ver())

    def test_b43_un_token_estropeado_no_se_envia_y_se_dice(self):
        res, _ = self.exigir_transiciones("bucle-token-estropeado", [("NORMAL", "ninguno"), ("NORMAL", "token_invalido")])
        self.assertEqual(self.usaron(res, _VIEJO), [True, True], "tras estropearse no se envía ninguna petición.\n" + res.ver())

    def test_b44_una_direccion_nueva_vale_sin_reiniciar(self):
        res, _ = self.exigir_transiciones("bucle-otra-direccion", [("NORMAL", "ninguno"), ("CRITICA", "ninguno")])
        # Peticiones, no conexiones: el sondeo de T-011 también conecta con Nornas, sin enviar nada.
        self.assertEqual(len(res.de("nornas")), 2, res.ver())

    def test_b45_sin_direccion_sigue_en_marcha_y_lo_dice(self):
        self.exigir_transiciones("bucle-sin-conf", [("SIN_DATOS", "sin_configurar"), ("NORMAL", "ninguno")])

    def test_b46_sin_token_sigue_en_marcha_y_lo_dice(self):
        self.exigir_transiciones("bucle-sin-token", [("SIN_DATOS", "token_invalido"), ("NORMAL", "ninguno")])

    def test_b47_sin_ninguno_de_los_dos(self):
        # Las reglas no dicen cuál se nombra primero.
        res, lista = self.transiciones("bucle-sin-nada")
        self.assertEqual([x[1] for x in lista], ["SIN_DATOS"], res.ver())
        self.assertIn(lista[0][2], ("sin_configurar", "token_invalido"), res.ver())
        self.sin_peticion(res)


if __name__ == "__main__":
    unittest.main()

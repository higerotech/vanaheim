"""T-010 (HIG-283) · AC-101: el estado global es el mismo valor que `estado_global.estado` del resumen.

Oráculo: AC-101 y ADR-0006, punto 6, «Estado global: el mismo valor; si falta o no se reconoce, SIN DATOS, nunca NORMAL».
"""

import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "US-011"))

import apoyo_t010 as A  # noqa: E402

for _e in A.ESTADOS:
    A.caso("estado-" + _e, [A.r(A.con_estado(_e, "motivo de prueba"))])
for _n in ("critica", "degradada", "sin-datos"):
    A.caso("ejemplo-" + _n, [A.r(A.ejemplo(_n))])

#: Lo que dicen las alertas no cambia el estado: lo decide Nornas.
A.caso("normal-con-incidentes", [A.r(A.con_estado("NORMAL"))])
A.caso("critica-sin-incidentes", [A.r(A.con_estado("CRITICA", incidentes=[], alertas=[], avisos=[]))])

#: `estado_global` que no se reconoce. Ninguno puede acabar en NORMAL, aunque se le parezca.
IRRECONOCIBLES = {
    "minusculas": {"estado": "normal", "motivo": None}, "espacio-detras": {"estado": "NORMAL ", "motivo": None},
    "espacio-delante": {"estado": " NORMAL", "motivo": None}, "otro": {"estado": "VERDE", "motivo": None},
    "con-espacio": {"estado": "SIN DATOS", "motivo": None}, "vacio": {"estado": "", "motivo": None},
    # Al limpiar los caracteres de control quedaría NORMAL: el estado se compara tal como llega.
    "control": {"estado": "NOR\x07MAL", "motivo": None}, "nulo-delante": {"estado": "\x00NORMAL", "motivo": None},
    "ansi": {"estado": "\x1b[2JNORMAL", "motivo": None}, "invisible": {"estado": "NOR\u200bMAL", "motivo": None},
}
#: `estado_global` sin un estado legible: además, la parte queda incompleta.
ILEGIBLES = {
    "sin-estado": {"motivo": None}, "numero": {"estado": 0, "motivo": None}, "null": {"estado": None, "motivo": None},
    "lista": {"estado": ["NORMAL"], "motivo": None}, "parte-null": None, "parte-texto": "NORMAL", "parte-lista": ["NORMAL"],
}
for _n, _v in {**IRRECONOCIBLES, **ILEGIBLES}.items():
    A.caso("raro-" + _n, [A.r(A.ejemplo(estado_global=_v))])
_sin = A.ejemplo()
del _sin["estado_global"]
A.caso("raro-parte-ausente", [A.r(_sin)])

_SECUENCIA = ("NORMAL", "NORMAL", "DEGRADADA", "CRITICA", "CRITICA", "SIN_DATOS", "NORMAL")
A.bucle("bucle-estados", [A.r(A.con_estado(e, generado="@GENERADO@")) for e in _SECUENCIA],
        fin={"peticiones": len(_SECUENCIA)}, tope=50)


class E10_EstadoGlobal(A.CasoBinario):

    def test_e01_los_cuatro_estados_con_el_mismo_valor(self):
        for e in A.ESTADOS:
            with self.subTest(estado=e):
                res = self.bueno("estado-" + e, e)
                self.assertEqual(res.json["cabecera"]["motivo"], "motivo de prueba", res.ver())
                self.assertEqual(res.json["resumen"]["estado_global"], {"estado": e, "motivo": "motivo de prueba"})

    def test_e02_los_ejemplos_de_nornas_llegan_enteros(self):
        for nombre, estado in (("critica", "CRITICA"), ("degradada", "DEGRADADA"), ("sin-datos", "SIN_DATOS")):
            with self.subTest(ejemplo=nombre):
                res = self.bueno("ejemplo-" + nombre, estado)
                esperado = A.ejemplo(nombre)
                self.mismo_resumen(res, esperado)
                self.assertEqual((res.json["version"], res.json["aviso_version"]), (2, None), res.ver())
                self.assertEqual(res.json["cabecera"]["motivo"], esperado["estado_global"]["motivo"], res.ver())

    def test_e03_el_estado_no_se_deduce_de_las_alertas(self):
        self.bueno("normal-con-incidentes", "NORMAL")
        self.bueno("critica-sin-incidentes", "CRITICA")

    def test_e04_un_estado_que_no_se_reconoce_es_sin_datos(self):
        for n in IRRECONOCIBLES:
            with self.subTest(caso=n):
                self.bueno("raro-" + n, "SIN_DATOS")

    def test_e05_sin_estado_legible_es_sin_datos_y_el_resto_sigue(self):
        for n in list(ILEGIBLES) + ["parte-ausente"]:
            with self.subTest(caso=n):
                res = self.bueno("raro-" + n, "SIN_DATOS")
                self.assertEqual(res.json["incompletas"], ["estado_global"], res.ver())
                visto = dict(res.json["resumen"], estado_global=None)
                self.assertEqual(A.diferencias(A.ejemplo(estado_global=None), visto), [])

    def test_e06_el_servicio_registra_cada_cambio_de_estado_una_vez(self):
        self.exigir_transiciones("bucle-estados", [(e, "ninguno") for e in
                                                   ("NORMAL", "DEGRADADA", "CRITICA", "SIN_DATOS", "NORMAL")])


if __name__ == "__main__":
    unittest.main()

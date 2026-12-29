"""T-021 (HIG-295) · AC-102, AC-103 y AC-113: los campos que añadió el resumen v2 para Vör pasan por `vanaheimd`, y un Nornas que no
los manda sigue valiendo.

Oráculo: hlidskjalf-resumen-v2.schema.json, ADR-0006, punto 6, y el alcance de T-021 (plan-construccion.yaml). Que cada campo se
queda en null y su parte incompleta si llega de otro tipo lo comprueban, uno por uno, p22, p23 y p26b, con el esquema.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t010 as A  # noqa: E402

EJEMPLOS = {"critica": "CRITICA", "degradada": "DEGRADADA", "sin-datos": "SIN_DATOS"}
for _n in EJEMPLOS:
    A.caso("anterior-" + _n, [A.r(A.anterior(A.ejemplo(_n)))])

# --- valores: decimales, ceros, null y lo que no se esperaba, tal como llegan
VACIA = {"ultimo_exito": None, "hace_s": None, "resultado": None}
VALORES = A.ejemplo(pia={"tunel_up": 0, "desvio_activo": None, "equipos": 0})
VALORES["host"].update(cpu_pct=0, memoria_pct=99.9, actualizacion=VACIA)
VALORES["hosts"][0].update(cpu_pct=None, memoria_pct=100, respaldos=[], actualizacion={"ultimo_exito": 1796585100, "hace_s": 0, "resultado": 0})
VALORES["hosts"].append(dict(VALORES["hosts"][0], nombre="vanaheim", cpu_pct=3.4, respaldos=[{"nombre": "otro", "ultimo_exito": None, "hace_h": None}]))
A.caso("valores-t021", [A.r(VALORES)])
A.caso("nulos-t021", [A.r(A.ejemplo(pia=dict.fromkeys(("tunel_up", "desvio_activo", "equipos"))))])

# --- textos: el nombre de un respaldo de otro host es el único nuevo
SUCIO = A.ejemplo()
SUCIO["hosts"][0]["respaldos"] = [{"nombre": "hi\x1b[2Jve\u202e\u200b" + "x" * 400, "ultimo_exito": 1, "hace_h": 2}]
A.caso("respaldo-sucio", [A.r(SUCIO)])

# --- lo que no es suyo dentro de un campo nuevo, y varias partes mal a la vez
DE_MAS = A.ejemplo()
DE_MAS["pia"]["servidor"] = "x"
DE_MAS["host"]["actualizacion"]["paquetes"] = ["x"]
DE_MAS["hosts"][0]["respaldos"][0]["ruta"] = "/x"
A.caso("de-mas-t021", [A.r(DE_MAS)])
MAL = A.ejemplo(pia={"tunel_up": True, "desvio_activo": "1", "equipos": 4})
MAL["host"]["actualizacion"] = [1]
MAL["hosts"][0]["respaldos"] = [{"nombre": "hive", "ultimo_exito": 5, "hace_h": "3"}, {"ultimo_exito": 5, "hace_h": 3}, 7]
A.caso("mal-t021", [A.r(MAL)])

# --- null donde va un objeto o una lista, cada uno por su lado: (parte, campo)
NULL = [("host", "actualizacion"), ("hosts", "actualizacion"), ("hosts", "respaldos")]


def con_null(parte, campo):
    d = A.ejemplo()
    (d["host"] if parte == "host" else d["hosts"][0])[campo] = None
    return d


for _p, _c in NULL:
    A.caso("null-%s-%s" % (_p, _c), [A.r(con_null(_p, _c))])


class P50_Nodos(A.CasoBinario):

    def test_p51_un_nornas_anterior(self):
        """Sin los campos nuevos: el mismo estado, lo demás igual, y ninguna parte incompleta ni aviso de versión."""
        for n, estado in EJEMPLOS.items():
            with self.subTest(n):
                res = self.bueno("anterior-" + n, estado)
                self.mismo_resumen(res, A.anterior(A.ejemplo(n)))
                self.assertIsNone(res.json["aviso_version"], res.ver())

    def test_p52_los_valores_pasan_tal_cual(self):
        """Un 0 es un 0 y un null es un null. Null no hace incompleta la parte: es que Mimir no tiene el dato."""
        res = self.bueno("valores-t021", "CRITICA")
        self.mismo_resumen(res, VALORES)
        visto = res.json["resumen"]
        self.assertEqual((visto["pia"], visto["host"]["actualizacion"]), (VALORES["pia"], VACIA), res.ver())
        self.assertEqual([h["respaldos"] for h in visto["hosts"]], [h["respaldos"] for h in VALORES["hosts"]], res.ver())
        self.mismo_resumen(self.bueno("nulos-t021", "CRITICA"), A.ejemplo(pia=dict.fromkeys(("tunel_up", "desvio_activo", "equipos"))))

    def test_p53_el_nombre_de_un_respaldo_se_limpia(self):
        """Regla «Textos»: sin caracteres de control, de dirección ni invisibles, y 300 como mucho."""
        res = self.bueno("respaldo-sucio", "CRITICA")
        (host,) = res.json["resumen"]["hosts"]
        self.assertIn("respaldos", host, res.ver())
        (r,) = host["respaldos"]
        self.assertEqual((len(r["nombre"]), r["ultimo_exito"], r["hace_h"]), (300, 1, 2), res.ver())
        self.assertRegex(r["nombre"], r"^hi ?\[2Jvex+$")
        self.assertEqual(res.json["incompletas"], [], res.ver())

    def test_p54_lo_desconocido_dentro_se_ignora(self):
        self.mismo_resumen(self.bueno("de-mas-t021", "CRITICA"), A.ejemplo())

    def test_p55_mal_puestos_a_la_vez(self):
        """Lo legible se queda: el estado no cambia, y de cada parte solo se pierde lo que no vale."""
        esperado = A.ejemplo(pia={"tunel_up": None, "desvio_activo": None, "equipos": 4})
        esperado["host"]["actualizacion"] = None
        esperado["hosts"][0]["respaldos"] = [{"nombre": "hive", "ultimo_exito": 5, "hace_h": None}]
        self.mismo_resumen(self.bueno("mal-t021", "CRITICA"), esperado, ["pia", "host", "hosts"])

    def test_p56_null_donde_va_un_objeto_o_una_lista(self):
        """El esquema no lo admite: sin datos, el objeto viene con sus campos a null, y la lista, vacía. Que `pia` sea null lo mira p27."""
        for parte, campo in NULL:
            with self.subTest(parte, campo=campo):
                self.mismo_resumen(self.bueno("null-%s-%s" % (parte, campo), "CRITICA"), con_null(parte, campo), [parte])


if __name__ == "__main__":
    unittest.main()

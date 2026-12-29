"""T-010 (HIG-283) · AC-113: campos desconocidos, otra versión y partes incompletas.

Oráculo: AC-113 y ADR-0006, punto 6 («se usa lo que se entiende y se avisa de la versión; una parte mal formada queda
marcada como incompleta y el resto sigue»). Qué campos hay y de qué tipo lo dice el esquema v2: `campos_rotos` lo
recorre y rompe cada campo obligatorio, uno por uno, de las dos maneras (que falte y que sea de otro tipo).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t010 as A  # noqa: E402

# --------------------------------------------------------------------------------------------- desconocidos y versión


def con_desconocidos():
    """El ejemplo, con un campo desconocido en cada objeto que tenga una forma fija."""
    def poner(v, camino):
        if isinstance(v, list):
            return [poner(x, camino) for x in v]
        if isinstance(v, dict):
            v = {k: poner(x, camino + [k]) for k, x in v.items()}
            v["campo_nuevo"] = {"wan": "wan9", "lista": [1, "dos", None]}
        return v
    return poner(A.ejemplo(), [])


A.caso("desconocidos", [A.r(con_desconocidos())])
A.caso("desconocido-solo-arriba", [A.r(A.ejemplo(sensores=[{"id": "tanque"}], nota="x"))])

for _v in (1, 3, 300):
    A.caso("version-%d" % _v, [A.r(A.con_estado("NORMAL", version=_v))])
A.caso("version-3-con-cambios", [A.r(dict(con_desconocidos(), version=3, host="ahora es un texto"))])

#: El resumen de la versión 1 no traía las partes que añadió la 2.
SOLO_V2 = ("estado_global", "contadores", "incidentes", "avisos", "hallazgos", "frescura")
_v1 = {k: v for k, v in A.anterior(A.ejemplo(version=1)).items() if k not in SOLO_V2}
A.caso("version-1-real", [A.r(_v1)])

_sin_version = A.ejemplo()
del _sin_version["version"]
A.caso("version-ausente", [A.r(_sin_version)])
A.caso("version-texto", [A.r(A.ejemplo(version="2"))])

# --------------------------------------------------------------------------------------------- partes incompletas

# Desde T-021 el esquema tiene campos que un Nornas anterior no manda (A.DE_T021): si faltan, nada queda incompleto.
CAMPOS = A.campos_rotos()
for _i, _c in enumerate(CAMPOS):
    A.caso("campo-%d" % _i, [A.r(_c.enviado)])

ENTERAS = [p for p in A.PARTES if p not in ("version", "estado_global")]  # las otras dos tienen sus pruebas
for _p in ENTERAS:
    _sin = A.ejemplo()
    del _sin[_p]
    A.caso("parte-falta-" + _p, [A.r(_sin)])
    A.caso("parte-tipo-" + _p, [A.r(A.ejemplo(**{_p: "otra cosa"}))])
    A.caso("parte-null-" + _p, [A.r(A.ejemplo(**{_p: None}))])

_e = A.ejemplo()
_e["wan"] = [5, None, "wan1", _e["wan"][0], ["wan2"]]
A.caso("elementos-que-no-son-objetos", [A.r(_e)])
_e = A.ejemplo()
del _e["wan"][0]["up"], _e["wan"][1]["up"], _e["host"]["fs"][1]["punto"], _e["frescura"]
_e["hosts"][0]["servicios"][2]["nombre"] = 4
A.caso("varias-partes", [A.r(_e)])
A.caso("objeto-vacio", [A.r("{}")])
A.caso("listas-vacias", [A.r(A.con_estado("NORMAL", **{p: [] for p in A.PARTES if isinstance(A.ejemplo()[p], list)}))])


class P10_Version(A.CasoBinario):

    def test_p11_los_campos_desconocidos_se_ignoran_y_lo_demas_sigue(self):
        for n in ("desconocidos", "desconocido-solo-arriba"):
            with self.subTest(caso=n):
                res = self.bueno(n, "CRITICA")
                self.mismo_resumen(res, A.ejemplo())
                self.assertEqual((res.json["version"], res.json["aviso_version"]), (2, None),
                                 "con la versión 2, un campo desconocido se ignora sin avisar.\n" + res.ver())

    def test_p12_con_otra_version_sigue_y_avisa(self):
        for v in (1, 3, 300):
            with self.subTest(version=v):
                res = self.bueno("version-%d" % v, "NORMAL")
                self.mismo_resumen(res, A.con_estado("NORMAL", version=v))
                self.assertEqual(res.json["version"], v, res.ver())
                self.assertIn(str(v), res.json["aviso_version"] or "", "el aviso cita la versión recibida.\n" + res.ver())

    def test_p13_otra_version_con_una_parte_distinta(self):
        res = self.bueno("version-3-con-cambios", "CRITICA")
        self.mismo_resumen(res, A.ejemplo(version=3, host=None), ["host"])
        self.assertIn("3", res.json["aviso_version"] or "", res.ver())

    def test_p14_un_resumen_de_la_version_1(self):
        res = self.bueno("version-1-real", "SIN_DATOS")
        self.mismo_resumen(res, _v1, SOLO_V2)
        self.assertIn("1", res.json["aviso_version"] or "", res.ver())

    def test_p15_sin_version_legible_lo_dice(self):
        for n in ("version-ausente", "version-texto"):
            with self.subTest(caso=n):
                res = self.bueno(n, "CRITICA")
                self.assertIsNone(res.json["version"], res.ver())
                self.assertEqual(A.diferencias(A.ejemplo(version=None), res.json["resumen"]), [])
                self.assertTrue(res.json["aviso_version"] or "version" in res.json["incompletas"],
                                "no sabe qué versión recibió y no lo dice.\n" + res.ver())
                self.assertLessEqual(set(res.json["incompletas"]), {"version"}, res.ver())


class P20_Incompletas(A.CasoBinario):

    def campos_de(self, partes):
        hechos = 0
        for i, c in enumerate(CAMPOS):
            if c.parte in partes:
                hechos += 1
                with self.subTest(campo=c.ruta, clase=c.clase):
                    estado = "SIN_DATOS" if c.ruta == "estado_global.estado" else "CRITICA"
                    self.mismo_resumen(self.bueno("campo-%d" % i, estado), c.esperado, c.incompletas)
        self.assertGreater(hechos, 0, "la prueba no recorrió ningún campo")

    def test_p21_campos_de_wan_y_hogar(self):
        self.campos_de(("wan", "hogar"))

    def test_p22_campos_de_host(self):
        self.campos_de(("host",))

    def test_p23_campos_de_hosts_y_servicios(self):
        self.campos_de(("hosts", "servicios"))

    def test_p24_campos_de_alertas_e_incidentes(self):
        self.campos_de(("alertas", "incidentes"))

    def test_p25_campos_de_avisos_y_hallazgos(self):
        self.campos_de(("avisos", "hallazgos"))

    def test_p26_campos_de_estado_contadores_fuentes_y_frescura(self):
        self.campos_de(("estado_global", "contadores", "fuentes", "frescura"))

    def test_p26b_campos_de_pia(self):
        self.campos_de(("pia",))

    def test_p27_una_parte_entera_que_falta_o_es_de_otro_tipo(self):
        # Una lista ilegible no puede salir vacía: «sin alertas» y «no se sabe si hay alertas» no son lo mismo.
        for p in ENTERAS:
            for clase in ("falta", "tipo", "null"):
                with self.subTest(parte=p, clase=clase):
                    incompletas = [] if clase == "falta" and p in A.DE_T021[""] else [p]
                    self.mismo_resumen(self.bueno("parte-%s-%s" % (clase, p), "CRITICA"), A.ejemplo(**{p: None}), incompletas)

    def test_p28_elementos_que_no_son_objetos(self):
        res = self.bueno("elementos-que-no-son-objetos", "CRITICA")
        self.mismo_resumen(res, A.ejemplo(wan=[A.ejemplo()["wan"][0]]), ["wan"])

    def test_p29_varias_partes_a_la_vez_cada_una_una_vez(self):
        esperado = A.ejemplo(frescura=None)
        for w in esperado["wan"]:
            w["up"] = None
        del esperado["host"]["fs"][1], esperado["hosts"][0]["servicios"][2]
        self.mismo_resumen(self.bueno("varias-partes", "CRITICA"), esperado, ["wan", "host", "hosts", "frescura"])

    def test_p30_un_objeto_vacio_no_es_un_fallo_pero_tampoco_normal(self):
        res = self.bueno("objeto-vacio", "SIN_DATOS")
        self.assertLessEqual(set(A.PARTES) - {"version", *A.DE_T021[""]}, set(res.json["incompletas"]), res.ver())
        self.assertNotIn("pia", res.json["incompletas"], "la añadió T-021, y puede faltar.\n" + res.ver())

    def test_p31_las_listas_vacias_son_correctas(self):
        res = self.bueno("listas-vacias", "NORMAL")
        vacias = {p: [] for p in A.PARTES if isinstance(A.ejemplo()[p], list)}
        self.mismo_resumen(res, A.con_estado("NORMAL", **vacias))
        self.assertEqual({p: res.json["resumen"].get(p) for p in vacias}, vacias)


class P40_ElPropioOraculo(unittest.TestCase):

    def test_p41_se_rompe_cada_campo_obligatorio_del_esquema(self):
        """El recorrido llega a todos los objetos del esquema (si los ejemplos dejan de cubrirlo, se nota aquí)."""
        rutas = {c.ruta for c in CAMPOS}
        self.assertEqual({c.parte for c in CAMPOS}, set(A.PARTES) - {"version", "generado"})
        for r in ("wan[].wan", "host.discos[].salud", "hosts[].fs[].punto", "hosts[].servicios[].ok", "host.respaldo.hace_h",
                  "incidentes[].alertas[].nombre", "incidentes[].impactos[].desde", "incidentes[].entidad.id",
                  "avisos[].alerta.titulo", "hallazgos[].silencio.alerta.resumen", "hallazgos[].contador.disco",
                  "frescura[].fuente", "pia.equipos", "host.cpu_pct", "host.actualizacion", "host.actualizacion.hace_s", "hosts[].memoria_pct",
                  "hosts[].respaldos", "hosts[].respaldos[].nombre", "hosts[].actualizacion.resultado"):
            self.assertIn(r, rutas)
        self.assertEqual(len(CAMPOS), 2 * len(rutas))
        self.assertEqual(sorted(c.ruta for c in CAMPOS if not c.incompletas), sorted(
            ("%s.%s" % (p.replace("hosts", "hosts[]"), k)) for p, ks in A.DE_T021.items() if p for k in ks))


if __name__ == "__main__":
    unittest.main()

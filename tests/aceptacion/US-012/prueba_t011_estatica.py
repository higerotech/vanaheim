"""T-011 (HIG-284) · nivel 1 (estático): el ejemplo de configuración, el dominio puro, los datos reales y el propio oráculo.

Oráculo: ADR-0006, «Direcciones» del sondeo local; AGENTS.md (datos reales, dominio puro); AC-124.
"""

import ipaddress
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t011 as A  # noqa: E402

RFC5737 = [ipaddress.ip_network(x) for x in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")]


def de_documentacion(texto):
    try:
        ip = ipaddress.IPv4Address(texto)
    except ValueError:
        return False
    return any(ip in red for red in RFC5737)


class S10_Estatica(unittest.TestCase):

    def exigir(self, *partes):
        p = A.ruta(*partes)
        if not os.path.exists(p):
            self.fail(A.falta(p))
        return p

    def test_s01_el_ejemplo_lleva_las_claves_nuevas_con_direcciones_de_documentacion(self):
        texto = A.leer(self.exigir(*A.EJEMPLO_CONF))
        claves = {}
        for linea in texto.splitlines():
            if linea.strip() and not linea.strip().startswith("#"):
                k, igual, v = linea.partition("=")
                self.assertTrue(igual, "línea que no es «clave = valor»: %r" % linea)
                claves.setdefault(k.strip(), []).append(v.strip())
        for k in ("midgard", "nidavellir", "internet_1", "internet_2"):
            with self.subTest(clave=k):
                self.assertEqual(len(claves.get(k, [])), 1, "la clave aparece una vez, sin comentar")
                self.assertTrue(de_documentacion(claves[k][0]), "%s tiene que ser una IPv4 de RFC 5737" % k)
        self.assertEqual(len(claves.get("dns_nombre", [])), 1, "la clave dns_nombre aparece una vez, sin comentar")
        self.assertRegex(claves["dns_nombre"][0], r"^[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})*$")

    def test_s02_sin_direcciones_reales(self):
        for base in (("deploy", "vanaheimd"), A.CRATE, A.MODULO_SONDEO):
            for d, _dirs, ficheros in os.walk(self.exigir(*base)):
                for f in ficheros:
                    p = os.path.join(d, f)
                    texto = A.leer(p)
                    malas = [x for x in A.RE_IPV4.findall(texto)
                             if not de_documentacion(x) and not x.startswith("127.") and x != "0.0.0.0"]
                    self.assertEqual(len(malas) + len(A.T1.RE_MAC.findall(texto)), 0,
                                     "%s: solo direcciones RFC 5737 o loopback, y ninguna MAC" % A.rel(p))

    def test_s03_dominio_sin_dependencias(self):
        self.exigir(*A.MODULO_SONDEO)
        tablas = A.T1.tablas_de_dependencias(A.T1.cargar_toml("crates", "dominio", "Cargo.toml"))
        self.assertEqual([t for t, deps in tablas if t != "dev-dependencies" and deps], [], "dominio no tiene dependencias")

    def test_s04_la_unidad_no_gana_capacidades(self):
        u = A.T4.cargar_unidad("vanaheimd")
        self.assertEqual(u.capacidades("CapabilityBoundingSet"), ("solo", set()), "CapabilityBoundingSet= vacío (definición de hecho)")
        self.assertEqual(u.capacidades("AmbientCapabilities"), ("solo", set()), "AmbientCapabilities= vacío (definición de hecho)")

    def test_s05_el_propio_oraculo(self):
        """El modelo, contra ejemplos escritos a mano desde AC-124; y el lector del formato, contra textos que no lo son."""
        for patron, estados in (("FF", "dd"), ("FFF", "ddc"), ("FFFF", "ddcc"), ("BFF", "aaa"), ("BFFF", "aaac"),
                                ("BFFFF", "aaacc"), ("BFFFB", "aaaca"), ("BFFBFFBF", "aaaaaaaa")):
            self.assertEqual("".join(e[0] for e in A.modelo(patron)), estados, patron)
        self.assertEqual(A.leer_metricas('# TYPE a gauge\na{b="c"} 1.5\na{b="d"} 2e-3\n'),
                         ({"a": "gauge"}, {("a", (("b", "c"),)): 1.5, ("a", (("b", "d"),)): 0.002}))
        for malo in ("a 1", 'a{b=c} 1\n', "a uno\n", "a\n", "a 1\na 2\n", "a 1\n# TYPE a gauge\n", "a 1\r\n", "a 1\nb 1\na{c=\"d\"} 1\n"):
            with self.assertRaises(A.Formato, msg=repr(malo)):
                A.leer_metricas(malo)
        self.assertIsNone(re.match(A.RE_SONDEO, "sondeo: destino=192.0.2.1 estado=arriba"))


if __name__ == "__main__":
    unittest.main()

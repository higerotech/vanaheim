"""Nivel 1 (estático, sin Docker) de las pruebas de aceptación protegidas de T-007 (HIG-321).

Mira el código de `crates/instalar/src` fuera de `preparar/` (que es de T-005) y comprueba que el `deploy/` real es el
que la suite supone al fabricar sus paquetes. Que no haya opciones nuevas ni variables de entorno ya lo comprueban e03
y e04 de T-005 y k02 de T-003.
"""

import re
import unittest

import apoyo_t001 as T1
import apoyo_t003 as T3
import apoyo_t007 as A


class K_Codigo(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.fuentes = {}
        for p in T1.ficheros_rust(*(T3.CRATE + ("src",))):
            if "/preparar/" in A.rel(p).replace("\\", "/"):
                continue
            # Sin comentarios: solo cuentan los literales del código.
            cls.fuentes[A.rel(p)] = re.sub(r"(?m)^\s*//.*$", "", A.leer(p))

    def literales(self, rx):
        return ["%s: %s" % (p, m.group(1)) for p, t in self.fuentes.items()
                for m in re.finditer(r'"([^"\n]*)"', t) if re.search(rx, m.group(1))]

    def test_k01_usa_sysusers_y_tmpfiles(self):
        for programa in ("systemd-sysusers", "systemd-tmpfiles"):
            with self.subTest(programa=programa):
                self.assertTrue(self.literales(re.escape(programa)), "X1 punto 2: las cuentas y los directorios los crea "
                                "%s con el fichero del paquete; crates/instalar/src no lo llama" % programa)

    def test_k02_no_borra_cuentas(self):
        self.assertEqual(self.literales(r"\b(userdel|groupdel|deluser|delgroup)\b"), [],
                         "X1 punto 6: instalar y --volver no borran nunca usuarios ni grupos")

    def test_k03_programas_por_ruta_absoluta(self):
        malos = ["%s: %s" % (p, m.group(1)) for p, t in self.fuentes.items()
                 for m in re.finditer(r'Command\s*::\s*new\s*\(\s*"([^"/][^"]*)"', t)]
        self.assertEqual(malos, [], "el instalador corre como root y no busca programas en el PATH")


class D_Deploy(unittest.TestCase):

    def test_d01_el_deploy_es_el_que_supone_la_suite(self):
        d = A.deploy_real()
        self.assertEqual({p for p in d if p.startswith("systemd/")},
                         {"systemd/%s.service" % u for u in A.REALES} | {"systemd/" + A.DROPIN_SLICE},
                         "deploy/systemd ha cambiado: hay que ampliar la suite de T-007 a lo nuevo")
        for u in A.REALES:
            with self.subTest(unidad=u):
                exe = re.findall(rb"(?m)^ExecStart=(.*)$", d["systemd/%s.service" % u])
                self.assertEqual(exe, [(A.PREFIJO + u).encode()], "un solo ExecStart, en %s" % A.PREFIJO)

    def test_d02_los_paquetes_cambian_lo_que_dicen(self):
        """Los paquetes de la propia suite: qué cambia y qué no entre N y N+1."""
        n, n1 = A.contenido_de("n")[1], A.contenido_de("n1")[1]

        def iguales(u):
            return tuple(n.get(p) == n1.get(p) for p in ("bin/" + u, "deploy/systemd/%s.service" % u))

        self.assertEqual({u: iguales(u) for u in ("vanaheimd", "vanaheim-acciones", "vanaheim-energia", "urd")},
                         {"vanaheimd": (False, True), "vanaheim-acciones": (True, True),
                          "vanaheim-energia": (True, False), "urd": (False, True)})


if __name__ == "__main__":
    unittest.main()

"""T-020 (HIG-291) · con el `vanaheimd` de verdad, y la versión y el commit del programa.

Oráculo: X1 de T-020, reglas 1, 3 y 10; AC-007, AC-100 y AC-153.
"""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t020 as A  # noqa: E402
from apoyo_t020 import esperar, foto, inc, lanzar, no_ver, paso, resumen, ver  # noqa: E402

TITULO = "WAN 02 degradada"
T11 = A.T11
RESUMEN = resumen("DEGRADADA", incidentes=[inc("wan2", "warning", TITULO)])
REAL = A.caso(
    "real", [lanzar(en="a"), ver("SENSORES"), paso("nucleo"), lanzar((80, 24), en="b", uid=A.UID_JALCALA, argv0="vor"),
             ver(TITULO, 14, en="a"), ver(TITULO, 14, en="b"), foto("a"), foto("b", en="b"), paso("matar_nucleo"), esperar(1), paso("nucleo"),
             ver("SIN DATOS", 9), no_ver("SIN DATOS", 9), ver(TITULO, 9), no_ver("SIN DATOS", 9, en="b"), foto("vuelto", calma=1.5),
             foto("vuelto-b", en="b")],
    nucleo={"programa": A.PROGRAMAS + "vanaheimd", "pi": T11.PI, "nornas": T11.MIDGARD, "puerto": T11.PUERTO, "conf": T11.texto_conf(),
            "token": A.T10.nuevo_token() + "\n", "resumen": A.b64(json.dumps(RESUMEN))})


class R_Real(A.ConVor):

    def test_r11_con_el_vanaheimd_de_verdad(self):
        """Dos sesiones, la de `vor` y la de jalcala; y vanaheimd se muere y vuelve."""
        res = self.caso(REAL)
        for nombre, en in (("a", "a"), ("b", "b"), ("vuelto", "a"), ("vuelto-b", "b")):
            with self.subTest(nombre):
                f = self.foto(res, nombre, en=en)
                self.dice(f, "DEGRADADA", res)
                self.marcada(f, "wan2", TITULO, res)
                self.assertNotIn(A.ILEGIBLE, f.texto.lower(), "%s" % f)
                self.assertNotIn("vanaheimd", f.pie, "las dos versiones son la misma.\n%s" % f)

    def test_r12_version_y_commit(self):
        """`vor --version`: la del workspace y el commit del que se compiló, también tras otro commit y sin .git."""
        v = A.entorno().versiones
        version = A.version_del_arbol()
        self.assertNotEqual(v["uno"][2], v["dos"][2])
        for clave in ("uno", "dos"):
            rc, salida, commit = v[clave]
            with self.subTest(clave):
                self.assertEqual((rc, salida.count("\n")), (0, 1), salida)
                self.assertTrue(salida.startswith("vor %s (" % version), salida)
                self.assertIn(commit[:7], salida, "no es el commit del que se compiló")
        rc, salida, _ = v["sin git"]
        self.assertEqual(rc, 0, salida)
        self.assertIn("desconocido", salida)
        self.assertIsNone(re.search(r"[0-9a-f]{7}", salida), "sin .git no se sabe el commit: " + salida)


if __name__ == "__main__":
    unittest.main()

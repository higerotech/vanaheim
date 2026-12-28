"""T-012 (HIG-287) · el socket con `deploy/systemd/vanaheimd.service` sin tocarla, y sysusers y tmpfiles reales, con systemd 252.

Oráculo: ADR-0002, punto 2 (dueño, grupo, modo y carpeta); AC-153; AC-014 (MemoryMax=30M, sin reinicios); THR-027. El cliente es la
sonda del crate `ipc`, así que aquí hablan los dos extremos de verdad.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t012 as A  # noqa: E402


class U10_Unidad(A.CasoSocket):

    def setUp(self):
        super().setUp()
        self.u = self.unidad()
        self.contexto = "%s\narranque: %s\n%s\n%s" % (self.u["show"], self.u["arranque"], self.u["salida"][-3000:], "\n".join(self.u["registro"][-20:]))

    def parte(self, nombre):
        """[(orden, resultado)] de una sonda."""
        return [tuple(x.split(" ", 2)[::2]) for x in self.u["partes"].get(nombre, "").splitlines()]

    def test_u11_la_unidad_publicada_abre_el_socket_con_su_grupo(self):
        self.assertEqual(self.u["partes"].get("igual"), "si", "entorno: la unidad que corre no es la publicada.\n" + self.contexto)
        self.assertEqual(self.u["show"]["DropInPaths"], "", self.contexto)
        self.assertEqual(self.u["partes"].get("socket"), "660 vanaheim vanaheim-lectura socket\nestado.sock", self.contexto)
        self.assertEqual(self.u["partes"].get("carpeta"), "1775 root root", "la carpeta la crea tmpfiles y nadie la toca.\n" + self.contexto)

    def test_u12_vor_y_jalcala_reciben_el_estado(self):
        for quien in ("vor", "jalcala"):
            with self.subTest(quien=quien):
                pasos = self.parte(quien)
                self.assertEqual([x[:2] for x in pasos[:2]], [("A", "ok"), ("E", "ok")], self.contexto)
                m = json.loads(pasos[2][1])
                self.mensaje(m)

    def mensaje(self, m):
        self.assertEqual(A.errores_de_contrato(m), [])
        self.assertEqual(m["hlidskjalf"]["cabecera"]["estado"], "NORMAL", self.contexto)
        self.assertGreater(len(m["hlidskjalf"]["resumen"]["servicios"]), 500, "entorno: el resumen no es el grande")

    def test_u13_los_demas_no_y_el_cliente_reconoce_al_servidor(self):
        for quien in ("root", "vanaheim"):  # el kernel los deja pasar; vanaheimd, no
            pasos = self.parte(quien)
            self.assertEqual(pasos[0], ("A", "ok"), self.contexto)
            self.assertEqual(pasos[-1], ("R", "error UnexpectedEof"), "%s: %s\n%s" % (quien, pasos, self.contexto))
        self.assertEqual(self.parte("urd"), [("A", "error PermissionDenied")], self.contexto)
        self.assertEqual(self.parte("otro-servidor"), [("A", "error PermissionDenied")], "se esperaba a acciones y contesta vanaheimd")

    def test_u14_dieciseis_sesiones_dentro_de_memorymax(self):
        pasos = self.parte("dieciseis")
        self.assertEqual([o for o, _x in pasos], ["A", "E", "R", "R"] * 16, self.contexto)
        malos = [x for o, x in pasos if (x != "ok" if o in "AE" else int(x.split()[0]) < 250000 if x[0].isdigit() else True)]
        self.assertEqual(malos, [], "las 16 reciben dos mensajes de más de 250 KB.\n" + self.contexto)
        memoria = dict(x.split()[:2] for x in self.u["partes"]["memoria"].splitlines())
        self.assertEqual(memoria["oom_kill"], "0", self.contexto)
        self.assertLess(int(memoria["VmHWM:"]) * 1024, A.MEMORIA_MAXIMA, memoria)
        m = self.u["muestra"]
        self.assertTrue(m and m.buena, self.contexto)
        self.assertEqual(self.sesiones_vor(m), (0, 0), m.texto)

        self.assertEqual(self.parte("novena")[-1:], [("R", "error UnexpectedEof")], "la novena de jalcala.\n" + self.contexto)

    def test_u15_tras_una_muerte_brusca_el_socket_abandonado_se_sustituye(self):
        self.assertEqual((self.u["show"]["ActiveState"], self.u["show"]["NRestarts"]), ("active", "1"), "un solo reinicio, el del kill -9.\n" + self.contexto)
        self.assertEqual([x for _o, x in self.parte("reinicio")][:2], ["ok", "ok"], self.contexto)
        self.assertNotIn("error", self.parte("reinicio")[-1][1], self.contexto)

    def test_u16_registro_y_token(self):
        self.assertFalse(self.u["fuga"], "el token sale en el journal o por el socket")
        lineas = [A.T11.RE_SOCKET.match(x) for x in self.u["registro"]]
        self.assertEqual([m.group(1) for m in lineas if m], ["escuchando"] * 2, "una vez por arranque.\n" + self.contexto)
        conocidas = (A.T11.RE_SOCKET, A.T11.RE_SONDEO, A.T11.RE_METRICAS, A.T10.RE_LINEA)
        self.assertEqual([x for x in self.u["registro"] if not any(p.match(x) for p in conocidas)], [], self.contexto)


if __name__ == "__main__":
    unittest.main()

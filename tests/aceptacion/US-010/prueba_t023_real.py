"""T-023 (HIG-297) · con el `vanaheimd` del árbol, que sondea de verdad dentro del contenedor: Nornas se para, midgard desaparece y todo vuelve.

Oráculo: X1 de T-023, reglas 2 a 6 y 8; AC-112, AC-121, AC-122 y AC-124 (tres sondeos fallidos, uno cada 10 s).
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t023 as D  # noqa: E402
from apoyo_t023 import CAIDO, CAUSA_401, NORMAL, PEQUENO, VIVO  # noqa: E402

A, C, T11 = D.A, D.C, D.T11
TOKEN = A.T10.nuevo_token()
CAE_S = (18, 38)  # desde que deja de contestar: tres sondeos, uno cada 10 s, con 2 s de plazo, y el mensaje siguiente, a los 5
VECINOS = [T11.NIDAVELLIR, T11.INTERNET_1, T11.INTERNET_2]


def nucleo(**mas):
    return dict({"programa": A.PROGRAMAS + "vanaheimd", "pi": T11.PI, "nornas": T11.MIDGARD, "puerto": T11.PUERTO, "conf": T11.texto_conf(), "token": TOKEN + "\n",
                 "resumen": A.b64(json.dumps(C.resumen(D.COSAS)))}, **mas)


def real(ident, pasos, tam=PEQUENO, **mas):
    # 1,5 s: con todo en marcha, un sondeo bueno de cada uno.
    return A.caso(ident, [A.lanzar(tam), A.ver("SENSORES"), A.paso("nucleo"), A.ver("wan2", 14), A.esperar(1.5), A.foto("bien")] + pasos, nucleo=nucleo(**mas), tope=110)


#: Solo se para Nornas; el ping lo contesta el kernel, y el DNS, el banco. Después vuelve, y luego no acepta el token.
SIN_NORNAS = real("r-sin-nornas", [A.paso("marca", nombre="para"), A.paso("nornas", parar=True), A.ver(VIVO, 45), A.foto("vivo"), A.paso("nornas", arrancar=True),
                                   A.no_ver(VIVO, 13), A.foto("vuelto"), A.paso("nornas", codigo=401), A.ver("sin autorización", 13), A.foto("401")], vecinos=VECINOS)
#: Midgard y nidavellir desaparecen de la red a la vez.
SIN_MIDGARD = real("r-sin-midgard", [A.paso("marca", nombre="para"), A.paso("nornas", parar=True), A.paso("quitar", ips=[T11.MIDGARD, T11.NIDAVELLIR]), A.ver(CAIDO, 45),
                                     A.esperar(5.2), A.foto("caido"), A.paso("poner", ips=[T11.MIDGARD, T11.NIDAVELLIR]), A.paso("nornas", arrancar=True),
                                     A.no_ver(CAIDO, 13), A.no_ver(VIVO, 13), A.foto("vuelto")], tam=NORMAL, vecinos=VECINOS)
#: Vanaheimd arranca con midgard ya apagado, y no hay token ni resumen que valga.
NUNCA = A.caso("r-nunca", [A.lanzar(PEQUENO), A.paso("quitar", ips=[T11.MIDGARD]), A.paso("nucleo"), A.ver(CAIDO, 45), A.foto("f", calma=5.5)],
               nucleo=nucleo(vecinos=VECINOS), tope=90)


class R_Real(D.ConVor):

    def bien(self, res, nombre):
        f = self.foto(res, nombre)
        self.estado(f, "NORMAL")
        self.nada_del_sondeo(f)
        return f

    def cayo(self, res, frase, desde="para"):
        """Cuánto tardó en verse, desde que dejó de contestar."""
        t0 = res.a.marcas[desde][0]
        t = res.a.primera(lambda v: v.completa() and frase in v.cabecera, t0)
        self.assertIsNotNone(t, res.ver())
        self.assertTrue(CAE_S[0] <= t - t0 <= CAE_S[1], "«%s» a los %.1f s.\n%s" % (frase, t - t0, res.ver()))
        return t0

    def contacto_real(self, f, res, t0):
        """El último contacto fue un sondeo de antes de que dejara de contestar: como mucho, 12 s antes."""
        visto = self.dicho(f)
        self.assertIsNotNone(C.entre(visto.group(2), f.t - t0 - 1, f.t - t0 + 13), "dejó de contestar hace %.1f s.\n%s" % (f.t - t0, f))
        self.assertIn(visto.group(1), D.horas(D.pared(res, t0) - 13, D.pared(res, t0) + 1, (D.pared(res, f.t),) * 2), "%s" % f)

    def sin_token(self, res):
        todo = b"".join(x[2] for x in res.a.sucesos if x[1] == "s").decode("utf-8", "replace")
        self.assertFalse(any(TOKEN[i:i + 8] in todo for i in range(len(TOKEN) - 7)), "el token sale en la pantalla (regla 8)")
        self.assertNotRegex(todo, r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", "una dirección sale en la pantalla")

    def test_r21_se_para_nornas_y_vuelve(self):
        res = self.caso(SIN_NORNAS)
        self.bien(res, "bien")
        t0 = self.cayo(res, VIVO)
        f = self.foto(res, "vivo")
        self.contacto_real(f, res, t0)
        self.avisos(f, set(), False)
        self.assertEqual(f.estados(), [], "%s" % f)
        self.assertEqual(self.foto(res, "vuelto").estados(), ["NORMAL"], "se recupera con el primer resumen.\n%s" % self.foto(res, "vuelto"))
        f = self.foto(res, "401")
        self.estado(f, None)
        self.causa(f, CAUSA_401)
        self.sin_token(res)

    def test_r22_desaparece_midgard_y_vuelve(self):
        res = self.caso(SIN_MIDGARD)
        self.bien(res, "bien")
        t0 = self.cayo(res, CAIDO)
        f = self.foto(res, "caido")
        self.contacto_real(f, res, t0)
        self.avisos(f, {"nidavellir"}, True)
        f = self.foto(res, "vuelto")
        self.assertEqual(f.estados(), ["NORMAL"], "%s" % f)
        self.assertNotIn(D.RED_DEL_PI, f.cabecera, "%s" % f)
        self.sin_token(res)

    def test_r23_midgard_nunca_contesto(self):
        res = self.caso(NUNCA)
        f = self.foto(res, "f")
        self.assertIn(CAIDO, f.cabecera, "%s" % f)
        self.contacto(f, None, 0, (0, 0))
        self.avisos(f, set(), False)
        self.sin_token(res)


if __name__ == "__main__":
    unittest.main()

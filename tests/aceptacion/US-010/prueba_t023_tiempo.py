"""T-023 (HIG-297) · lo que cambia con el tiempo: el resumen que cumple los 60 s, su causa, el 401, el silencio de vanaheimd y un apagado de verdad.

Oráculo: X1 de T-023, reglas 1, 5, 7 y 8; AC-110 (fronteras 59, 60 y 61; «con más de 60 s nunca se muestra NORMAL») y AC-112; regla 3 de T-020.
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t023 as D  # noqa: E402
from apoyo_t023 import CAIDA, CAIDO, CAUSA, CAUSA_401, DIA, HORA, MIN, NORMAL, PEQUENO, SIN_CONTACTO, SOLO_NORNAS, VIVO, mensaje, serie  # noqa: E402

A, C = D.A, D.C

# --- y11: BVA. Quien lo decide puede ser cualquiera de los dos: con 61 s, un vanaheimd que aún diga NORMAL tampoco vale.
SONDEOS = [{}, dict(nornas=("desconocido", 65)), dict(nornas="sin_configurar"), SOLO_NORNAS, CAIDA, dict(nidavellir="caido", dns_midgard="caido")]
FRONTERA = serie("y-frontera", [mensaje("fallando", s, estado=e, edad_s=edad, fallo=f) for s in SONDEOS for edad in (59, 60, 61)
                                for e, f in (("NORMAL", "sin_respuesta"), ("CRITICA", None))])

# --- y12: llega con 60 s y los cumple a la vista, con cada fallo. La causa la pone Vör.
FALLOS = ("sin_respuesta", "http", "ilegible", "sin_configurar", "token_invalido", None)
CUMPLE = [mensaje("fallando", estado="NORMAL", edad_s=60, fallo=f) for f in FALLOS]
#: SIN DATOS, pero del propio resumen: Gjallarhorn callaba. A los 61 s es viejo, y eso ya no es la causa.
CUMPLE.append(mensaje("fallando", estado="SIN_DATOS", edad_s=60, motivo="Gjallarhorn no responde"))
#: Con Nornas caído manda el sondeo, antes y después.
CUMPLE.append(mensaje("fallando", SOLO_NORNAS, estado="NORMAL", edad_s=60))
AL_CUMPLIR = [serie("y-al-cumplir-%d" % i, CUMPLE[i::2], t, calma=2.3) for i, t in enumerate((PEQUENO, NORMAL))]

# --- y13: lo decide vanaheimd, con las causas que escribe de verdad.
DE_VANAHEIMD = [("sin_respuesta", CAUSA), ("sin_respuesta", "Nornas no respondió en 3 s"), ("http", "Nornas respondió con el código 503"),
                ("ilegible", "la respuesta no es un objeto JSON que se pueda leer"), ("sin_configurar", "no se pudo leer /etc/vanaheim/vanaheimd.conf"),
                ("token_invalido", "hlidskjalf.token no tiene un token válido de 32 caracteres o más"),
                ("token_invalido", "cualquier usuario puede leer hlidskjalf.token; tiene que ser 640"), (None, "Nornas repite un resumen de hace más de 60 s"),
                ("http", "Principio reconocible de una causa larguísima " + "que no cabe " * 20)]
EDADES = (61, 75, 15 * MIN, 47 * HORA, 3 * DIA)
LO_DICE = [serie("y-lo-dice-%d" % t[0], [mensaje("viejo", edad_s=s, fallo=f, motivo=m) for f, m in DE_VANAHEIMD for s in EDADES] +
                 [mensaje("ausente", fallo=f, motivo=m) for f, m in DE_VANAHEIMD], t) for t in (PEQUENO, NORMAL)]

# --- y14: un 401, y lo que pasa después
SECUENCIA_401 = [mensaje("bueno"), mensaje("401"), mensaje("401", dict(nidavellir="caido")), mensaje("401", SOLO_NORNAS), mensaje("401", CAIDA), mensaje("401"),
                 mensaje("bueno", estado="CRITICA"), mensaje("401", motivo="Nornas no acepta el token " + "y lo explica muy despacio " * 9)]
TRAS_401 = serie("y-401", SECUENCIA_401)

# --- y15: más de 10 s sin mensajes. Lo último que se supo era midgard caído, y el resumen también era ya viejo.
ULTIMO = dict(mensaje("viejo", dict(CAIDA, nidavellir="caido", internet_1="caido", internet_2="caido")), version=D.marca(0))
SIGUE = dict(mensaje("fallando", SOLO_NORNAS), version=D.marca(1))
M0, M1 = A.linea(ULTIMO), A.linea(SIGUE)
SILENCIO = A.caso("y-silencio", [A.ARRANCA, A.lanzar(PEQUENO, env=A.CONSOLA), A.esperar(1.2), A.orden("o0"), A.ver(D.marca(0)), A.esperar(13), A.foto("callado"),
                                 A.orden("o1"), A.ver(D.marca(1), 9), A.foto("vuelto")],
                  A.servidor([["leer"], ["orden", "o0"], ["mandar", M0]], [["leer"], ["orden", "o1"], ["mandar", M1]]), pulso=True)

# --- y16: se apaga midgard. Primero deja de contestar Nornas; minuto y medio después, el ping y el DNS; luego, nidavellir. Y vuelve.
#: (qué pasa, mensaje, lo que se lee, cuánto hace del último contacto, avisos)
APAGADO = [("todo bien", mensaje("bueno"), "NORMAL", None, ""),
           ("falla la primera petición", mensaje("bueno", dict(nornas=("arriba", 6)), edad_s=9, fallo="sin_respuesta"), "NORMAL", None, ""),
           ("dos sondeos fallidos", mensaje("bueno", dict(nornas=("arriba", 26)), edad_s=29, fallo="sin_respuesta"), "NORMAL", None, ""),
           ("tres", mensaje("bueno", dict(nornas=("caido", 36)), edad_s=34, fallo="sin_respuesta"), VIVO, 36, ""),
           ("el resumen pasa de 60 s", mensaje("viejo", dict(nornas=("caido", 66)), edad_s=64), VIVO, 66, ""),
           ("el DNS cae antes que el ping", mensaje("viejo", dict(nornas=("caido", 126), dns_midgard=("caido", 31)), edad_s=124), VIVO, 126, "dns"),
           ("cae el ping", mensaje("viejo", dict(nornas=("caido", 131), dns_midgard=("caido", 36), midgard=("caido", 32)), edad_s=129), CAIDO, 32, ""),
           ("cae nidavellir", mensaje("viejo", dict(nornas=("caido", 201), dns_midgard=("caido", 106), midgard=("caido", 102), nidavellir=("caido", 33)), edad_s=199), CAIDO,
            102, "nidavellir"),
           ("vuelve nidavellir", mensaje("viejo", dict(nornas=("caido", 901), dns_midgard=("caido", 806), midgard=("caido", 802)), edad_s=899), CAIDO, 802, ""),
           ("midgard contesta al ping", mensaje("viejo", dict(nornas=("caido", 941), dns_midgard=("caido", 846)), edad_s=939), VIVO, 941, "dns"),
           ("llega un resumen antes que el sondeo", mensaje("bueno", dict(nornas=("caido", 971), dns_midgard=("caido", 876)), edad_s=1, estado="DEGRADADA"), "DEGRADADA", None, "dns"),
           ("todo bien otra vez", mensaje("bueno"), "NORMAL", None, "")]
APAGA = serie("y-apagado", [x[1] for x in APAGADO])


class Y_Tiempo(D.ConVor):

    def test_y11_la_frontera_de_los_60_s(self):
        """AC-110: a los 59 y 60 s vale, a los 61 no, y nunca NORMAL con más. El sondeo caído manda antes y después."""
        self.serie(FRONTERA)
        for _i, d, v, _c in self.todos(FRONTERA):
            if d["hlidskjalf"]["edad_s"] > D.RESUMEN_S:
                self.assertNotRegex(v.texto, r"(?<!\w)NORMAL(?!\w)", "%s" % v)

    def test_y12_se_hace_viejo_a_la_vista(self):
        """Regla 7: lo decide Vör entre dos mensajes, y también dice la edad y la causa. Cada fallo, la suya."""
        finales = {}
        for n, ident in enumerate(AL_CUMPLIR):
            self.serie(ident)
            res = self.caso(ident)
            for i, d in enumerate(D.SERIES[ident]):
                f = self.foto(res, str(i))
                fallo, nornas = d["hlidskjalf"]["fallo"], D.Espera(d).que
                with self.subTest(fallo=fallo, nornas=nornas):
                    self.assertEqual((f.estados(), C.RE_HACE.search(f.cabecera) is not None), ([] if nornas else ["SIN DATOS"], True),
                                     "han pasado más de 2 s, y el resumen llegó con 60: tiene que decir de cuándo es.\n%s" % f)
                    if not nornas and d["hlidskjalf"]["cabecera"]["estado"] == "NORMAL":
                        finales[fallo] = re.sub(r"\d+ ?(s|min)\b", "·", f.cabecera).rstrip("….")
        self.assertEqual(len(finales), len(FALLOS), finales)
        self.assertEqual(len(set(finales.values())), len(FALLOS), "dos fallos distintos se leen igual: %s" % finales)

    def test_y13_la_causa_que_da_vanaheimd(self):
        """Reglas 7 y 10: con la edad delante, en 80 y en 120 columnas. Una causa larga no tapa la edad."""
        for ident in LO_DICE:
            self.serie(ident)

    def test_y14_sin_autorizacion(self):
        """Regla 8 y AC-112: la causa y ningún estado, tampoco el de antes. Si después cae Nornas, manda el sondeo (decisión 8)."""
        self.serie(TRAS_401)
        vistas = D.por_mensaje(self.caso(TRAS_401))
        for i, frase in enumerate(("NORMAL", "sin autorización", "sin autorización", VIVO, CAIDO, "sin autorización", "CRITICA", "sin autorización")):
            f = vistas[i][-1]
            self.assertIn(frase, f.cabecera, "%s" % f)
            self.assertEqual(CAUSA_401 in f.cabecera, frase == "sin autorización", "%s" % f)

    def test_y15_el_sondeo_viejo_no_se_ensena(self):
        """Regla 1: con más de 10 s sin mensajes manda SIN DATOS, aunque lo último fuera midgard caído. Tampoco antes del primero."""
        res = self.caso(SILENCIO)
        empieza, acaba = next(c["empezados"][0][0] for c in res.conexiones if c["empezados"]), res.enviado(M0)
        vuelve = next(c["empezados"][0][0] for c in res.conexiones if c["t"] > acaba and c["empezados"])
        antes = [v for v in res.a.vistas if v.completa() and v.t < empieza]
        self.assertTrue(antes, res.ver())
        for v in antes:
            self.nada_del_sondeo(v)
        callado = [v for v in res.a.vistas if v.completa() and acaba + 1.5 < v.t < vuelve]
        for v in callado:
            with self.subTest(t=v.t):
                # A los 10 s, los dos valen mientras la medida no distinga cuál toca; antes y después, uno solo.
                viejo = v.estados() == ["SIN DATOS"]
                if v.t - empieza < A.VIGENCIA_S:
                    self.assertFalse(viejo, "SIN DATOS antes de los 10 s.\n%s" % v)
                elif v.t - acaba > A.VIGENCIA_S + 1.5 + C.frenado(res, acaba + A.VIGENCIA_S - 1, v.t):
                    self.assertTrue(viejo, "sigue con lo que ya no sabe.\n%s" % v)
                if not viejo:
                    self.assertIn(CAIDO, v.cabecera, "%s" % v)
                    self.avisos(v, {"nidavellir"}, True)
                    continue
                self.nada_del_sondeo(v)
                edad = A.RE_HACE.search(v.cabecera)
                self.assertIsNotNone(edad, "no dice «hace N s» (regla 3 de T-020).\n%s" % v)
                self.assertLessEqual(int(edad.group(1)), v.t - empieza + 0.1, "no es lo que hace del último mensaje.\n%s" % v)
        self.assertEqual(self.foto(res, "callado").estados(), ["SIN DATOS"])
        f = self.foto(res, "vuelto")
        self.cabecera(f, SIGUE, f.t - vuelve + 0.01, (D.pared(res, vuelve), D.pared(res, f.t)))

    def test_y16_un_apagado_y_la_vuelta(self):
        """Regla 5: cambia en cuanto el sondeo declara la caída, y se recupera con el primer resumen. Escrito a mano."""
        self.serie(APAGA)
        vistas = D.por_mensaje(self.caso(APAGA))
        for i, (que, _m, frase, hace, avisos) in enumerate(APAGADO):
            with self.subTest(que):
                f = vistas[i][0]
                self.assertIn(frase, f.cabecera, "%s" % f)
                self.avisos(f, set(avisos.split()), que == "cae nidavellir")
                if hace:
                    self.assertIsNotNone(C.entre(self.dicho(f).group(2), hace, hace + 2), "%s" % f)
                else:
                    self.assertNotRegex(f.cabecera, "último contacto|" + SIN_CONTACTO, "%s" % f)


if __name__ == "__main__":
    unittest.main()

"""T-023 (HIG-297) · nivel 1 (estático): el oráculo dice lo que dice la X1, los ejemplos cumplen los contratos y la lectura de la cabecera lee bien.

Oráculo: X1 de T-023, reglas 1 a 7; ipc-v1.schema.json; AGENTS.md.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t023 as D  # noqa: E402
import prueba_t023_contacto  # noqa: E402,F401  (registran sus mensajes, que mira e42)
import prueba_t023_mensajes  # noqa: E402,F401
import prueba_t023_tabla  # noqa: E402,F401
import prueba_t023_tiempo  # noqa: E402,F401
from apoyo_t023 import CAIDA, CAUSA, CAUSA_401, SOLO_NORNAS, local, manda, mensaje  # noqa: E402

A, B, C = D.A, D.B, D.C
DE_DOCUMENTACION = ("192.0.2.", "198.51.100.", "203.0.113.", "127.", "0.0.0.0")

#: Con Nornas caído: filas, el ping; columnas, el DNS. En el orden de ESTADOS: arriba, caído, desconocido y sin configurar.
CON_NORNAS_CAIDO = ("vivo", "vivo", "vivo", "vivo"), ("vivo", "caido", None, "caido"), ("vivo", None, None, None), ("vivo", "caido", None, None)

ROJO, AMBAR, NADA = "\x1b[30;41m", "\x1b[30;43m", "\x1b[0m"
AHORA = (local(2027, 3, 10, 21, 17, 10), local(2027, 3, 10, 21, 17, 30))
M_CAIDO = mensaje("fallando", dict(CAIDA, nidavellir="caido"))
M_VIVO = mensaje("viejo", dict(SOLO_NORNAS, dns_midgard="caido"))
M_VIEJO, M_401 = mensaje("viejo"), mensaje("401")
CUMPLE_60 = mensaje("fallando", estado="NORMAL", edad_s=60)
L_CAIDO = ROJO + " midgard no responde (sondeo local) " + NADA + "  último contacto 21:05, hace 12 min"
L_VIVO = AMBAR + " midgard vivo, Yggdrasil sin responder " + NADA + " último contacto 21:05, hace 12 min"
L_VIEJO = " SIN DATOS   el resumen es de hace 75 s · " + CAUSA[:30] + "…"
A_CAIDO = " nidavellir tampoco responde: puede ser la red del Pi"
A_VIVO = " el DNS de midgard no responde"


def pintada(primera, segunda="", ancho=80):
    t = A.Terminal(ancho, 12)
    for i, x in enumerate((primera, segunda, " RED", " wan1", " NODOS Y SERVICIOS", " midgard", " ALERTAS", " a", " SENSORES", " b", "", "pie")):
        t.escribir(("\x1b[%d;1H%s\x1b[0m" % (i + 1, x)).encode())
    return A.Vista(t, 0)


class E_Oraculo(unittest.TestCase):

    def test_e41_la_tabla_de_la_x1(self):
        """Las 64 combinaciones, contra una transcripción a mano."""
        for bien in (False, True):
            for i, ping in enumerate(D.ESTADOS):
                for j, dns in enumerate(D.ESTADOS):
                    for nornas in D.ESTADOS:
                        esperado = CON_NORNAS_CAIDO[i][j] if nornas == "caido" and not bien else None
                        self.assertEqual(manda(ping, dns, nornas, bien), esperado, (ping, dns, nornas, bien))

    def test_e42_los_mensajes_cumplen_el_contrato(self):
        self.assertGreater(len(D.CUMPLEN), 500)
        for d in D.CUMPLEN:
            self.assertEqual(A.T12.errores_de_contrato(d), [])
        self.assertEqual(B.errores_del_resumen(D.RESUMEN), [])
        for lista in D.SERIES.values():
            self.assertLessEqual(max(len(A.linea(d)) for d in lista), A.T12.MENSAJE_MAXIMO)

    def test_e43_sin_direcciones_reales(self):
        for f in os.listdir(D.AQUI):
            if "t023" in f and f.endswith(".py"):
                texto = A.leer(os.path.join(D.AQUI, f))
                self.assertEqual([x for x in A.T11.RE_IPV4.findall(texto) if not x.startswith(DE_DOCUMENTACION)], [], f)
                self.assertEqual(A.T1.RE_MAC.findall(texto), [], f)

    def test_e44_las_horas(self):
        """Del mismo día, sin él; y el día cambia a la hora local."""
        ahora = (local(2027, 3, 10, 0, 5), local(2027, 3, 10, 0, 5))
        self.assertEqual(D.horas(ahora[0] - 60, ahora[0] - 60, ahora), {"00:04"})
        self.assertEqual(D.horas(ahora[0] - 600, ahora[0] - 600, ahora), {"09/03 23:55"})
        self.assertEqual(D.horas(ahora[0] - 301, ahora[0] - 299, ahora), {"09/03 23:59", "00:00"})
        self.assertEqual(D.horas(-60, -60, (5, 5)), {"05:29"})

    def lee(self, mensaje_, *lineas, contado=0.0, **mas):
        D.ConVor().cabecera(pintada(*lineas, **mas), mensaje_, contado, AHORA)

    def test_e45_lo_que_tiene_que_aceptar(self):
        self.lee(M_CAIDO, L_CAIDO, A_CAIDO)
        self.lee(M_CAIDO, ROJO + "midgard no responde (sondeo local)" + NADA, " último contacto 21:05, hace 725 s · puede ser la red del Pi (caído: nidavellir)")
        self.lee(M_VIVO, L_VIVO, A_VIVO)
        self.lee(M_VIEJO, L_VIEJO)
        self.lee(M_VIEJO, " SIN DATOS  hace 1 min", " " + CAUSA)
        self.lee(M_401, " sin autorización  " + CAUSA_401)
        self.lee(CUMPLE_60, " NORMAL  " + D.MOTIVO, contado=1.5)
        self.lee(CUMPLE_60, " SIN DATOS  el resumen es de hace 61 s · Nornas no responde", contado=1.5)
        self.lee(mensaje("bueno", dict(midgard="caido")), " NORMAL")

    def test_e46_lo_que_tiene_que_rechazar(self):
        """Cada una con un solo defecto: si alguna pasara, la comprobación no miraría nada."""
        sin_color = lambda x: x.replace(ROJO, "").replace(AMBAR, "").replace(NADA, "")  # noqa: E731
        rojo = lambda x: x.replace(AMBAR, ROJO)  # noqa: E731
        malas = {
            "el estado del resumen": (M_CAIDO, " DEGRADADA", A_CAIDO), "además del estado": (M_CAIDO, L_CAIDO, A_CAIDO + " · DEGRADADA"),
            "sin color": (M_CAIDO, sin_color(L_CAIDO), A_CAIDO), "vivo, en rojo": (M_VIVO, rojo(L_VIVO), A_VIVO), "otra frase": (M_CAIDO, L_CAIDO.replace("(sondeo local)", ""), A_CAIDO),
            "la otra": (M_CAIDO, L_VIVO, A_CAIDO), "sin la hora": (M_CAIDO, L_CAIDO.replace("21:05, ", ""), A_CAIDO), "la hora en UTC": (M_CAIDO, L_CAIDO.replace("21:05", "15:35"), A_CAIDO),
            "otra antigüedad": (M_CAIDO, L_CAIDO.replace("12 min", "3 min"), A_CAIDO), "con el día sin que toque": (M_CAIDO, L_CAIDO.replace("21:05", "10/03 21:05"), A_CAIDO),
            "sin contacto, y lo hubo": (M_CAIDO, L_CAIDO.replace("último contacto 21:05, hace 12 min", D.SIN_CONTACTO), A_CAIDO), "sin el aviso": (M_CAIDO, L_CAIDO),
            "el aviso, en la primera": (M_VIVO, L_VIVO.replace("responder ", "responder DNS"), A_VIVO), "sin la red del Pi": (M_CAIDO, L_CAIDO, " nidavellir no responde"),
            "la red del Pi, con midgard vivo": (M_VIVO, L_VIVO, A_VIVO + ", puede ser la red del Pi"), "avisa del DNS": (M_CAIDO, L_CAIDO, A_CAIDO + " · DNS"),
            "avisa de internet": (M_VIVO, L_VIVO, A_VIVO + " · internet"), "no dice qué le pasa": (M_VIVO, L_VIVO, " DNS"), "el motivo de antes": (M_CAIDO, L_CAIDO, A_CAIDO + D.MOTIVO),
            "viejo, sin edad": (M_VIEJO, " SIN DATOS  " + CAUSA), "viejo, sin causa": (M_VIEJO, " SIN DATOS  hace 75 s"), "la causa, cortada sin decirlo": (M_VIEJO, L_VIEJO[:-1]),
            "viejo, otra edad": (M_VIEJO, L_VIEJO.replace("75", "15")), "viejo, NORMAL": (M_VIEJO, " NORMAL  hace 75 s · " + CAUSA[:30] + "…"),
            "con un estado": (M_401, " sin autorización (antes, NORMAL)  " + CAUSA_401), "sin la causa": (M_401, " sin autorización"),
            "ilegible": (M_401, " sin autorización  " + CAUSA_401, " mensaje ilegible")}
        for que, x in malas.items():
            with self.subTest(que), self.assertRaises(AssertionError):
                self.lee(*x)
        for que, x in {"antes de tiempo": (CUMPLE_60, " SIN DATOS  el resumen es de hace 60 s · Nornas"), "con el motivo de antes": (CUMPLE_60, " SIN DATOS  hace 61 s · " + D.MOTIVO)}.items():
            with self.subTest(que), self.assertRaises(AssertionError):
                self.lee(*x, contado=0.5 if que == "antes de tiempo" else 1.5)


if __name__ == "__main__":
    unittest.main()

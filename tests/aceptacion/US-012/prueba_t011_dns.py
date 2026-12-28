"""T-011 (HIG-284) · AC-120: el sondeo del DNS de midgard: qué se pregunta y qué respuestas valen.

Oráculo: ADR-0006, «DNS: se pregunta por un nombre de la casa [...]. Solo vale una respuesta con dirección», y la
interfaz (README): respuesta de ese servidor a esa pregunta, sin error y con al menos una dirección A.
"""

import base64
import os
import struct
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t011 as A  # noqa: E402

#: Respuestas que no valen. Se prueban de dos en dos, después de una buena: tras cada una tiene que faltar la latencia.
MALAS = ("nxdomain_con_a", "servfail", "servfail_con_a", "refused", "sin_respuestas", "solo_aaaa", "solo_cname", "otro_id",
         "otro_nombre", "otro_origen", "otro_puerto", "truncada", "es_pregunta", "vacia", "corta", "solo_cabecera",
         "cortada_en_la_a", "a_de_3_bytes", "longitud_enorme", "faltan_respuestas", "puntero_en_bucle", "puntero_fuera",
         "pregunta_en_bucle", "basura")
PAREJAS = [MALAS[i:i + 2] for i in range(0, len(MALAS), 2)]
for _p in PAREJAS:
    A.caso("dns-" + "-".join(_p), {"dns_midgard": ["normal"] + list(_p)}, fin={"ciclo": 3, "mas": 5})

#: Respuestas correctas con formas distintas.
BUENAS = (("cname_y_a", "varias_a", "sin_compresion"), ("aaaa_y_a", "mayusculas", "con_edns"), ("sin_autoridad",))
for _i, _b in enumerate(BUENAS):
    A.caso("dns-buenas-%d" % _i, {"dns_midgard": list(_b)}, fin={"ciclo": len(_b), "mas": 5})

A.caso("dns-nxdomain-siempre", {"dns_midgard": ["nxdomain"]}, fin={"ciclo": 3, "mas": 5})
A.caso("dns-cerrado", {"dns_midgard": ["no"]}, dns_cerrado=True, fin={"ciclo": 3, "mas": 5})

NOMBRES_BUENOS = {"una-etiqueta": "midgard", "mayusculas-y-cifras": "Host-01.Casa.example", "etiqueta-de-63": "a" * 63 + ".example",
                  "253-en-total": ".".join(["a" * 63, "b" * 63, "c" * 63, "d" * 61])}
NOMBRES_MALOS = {"vacio": "", "etiqueta-vacia": "midgard..example", "etiqueta-de-64": "a" * 64 + ".example",
                 "254-en-total": ".".join(["a" * 63, "b" * 63, "c" * 63, "d" * 62]), "con-espacio": "mid gard.example",
                 "control": "mid\x07gard.example", "enorme": "a." * 4000 + "example", "no-ascii": "peña.example"}
for _n, _v in NOMBRES_BUENOS.items():
    A.caso("nombre-bien-" + _n, conf=A.conf(dns_nombre=_v), rapido=True)
_SIN_DNS = {"ping": {A.MIDGARD, A.NIDAVELLIR, A.INTERNET_1, A.INTERNET_2}, "dns": set(), "tcp": {(A.MIDGARD, A.PUERTO)}}
for _n, _v in NOMBRES_MALOS.items():
    A.caso("nombre-mal-" + _n, conf=A.conf(dns_nombre=_v), trafico=_SIN_DNS, rapido=True)
A.caso("nombre-mal-ausente", conf=A.conf("dns_nombre"), trafico=_SIN_DNS, rapido=True)
A.caso("nombre-mal-repetido", conf=A.conf(detras="dns_nombre = %s\n" % A.NOMBRE), trafico=_SIN_DNS, rapido=True)


def leer_pregunta(q):
    """(bandera de respuesta, operación, nombre, tipo, clase) de una consulta con una sola pregunta."""
    _id, flags, qd, an, ns, ar = struct.unpack("!6H", q[:12])
    if (qd, an, ns) != (1, 0, 0) or ar > 1:  # se admite un EDNS
        raise ValueError("%d preguntas, %d respuestas, %d y %d más" % (qd, an, ns, ar))
    etiquetas, i = [], 12
    while q[i]:
        etiquetas.append(q[i + 1:i + 1 + q[i]].decode("ascii"))
        i += 1 + q[i]
    tipo, clase = struct.unpack("!HH", q[i + 1:i + 5])
    if ar == 0 and len(q) != i + 5:
        raise ValueError("sobran %d bytes detrás de la pregunta" % (len(q) - i - 5))
    return flags >> 15, (flags >> 11) & 15, ".".join(etiquetas), tipo, clase


class N10_Dns(A.CasoBinario):

    def preguntas(self, res):
        return [base64.b64decode(x[4]) for x in res.trafico if x[1] == "dns"]

    def exigir_pregunta(self, res, nombre):
        lista = self.preguntas(res)
        self.assertTrue(lista, "no preguntó nada al DNS.\n" + res.ver())
        for q in lista:
            try:
                respuesta, operacion, visto, tipo, clase = leer_pregunta(q)
            except (ValueError, IndexError, struct.error) as e:
                self.fail("la consulta DNS no se puede leer (%s): %s" % (e, q.hex()))
            self.assertEqual((respuesta, operacion, visto.lower(), tipo, clase), (0, 0, nombre.lower(), 1, 1),
                             "se esperaba una consulta estándar de tipo A, clase IN, por el nombre configurado")

    def test_n11_pregunta_al_dns_de_midgard_por_el_nombre_configurado(self):
        self.exigir_pregunta(self.servicio("completo_dns"), A.NOMBRE)
        for n, nombre in NOMBRES_BUENOS.items():
            with self.subTest(nombre=n):
                res = self.servicio("nombre-bien-" + n)
                self.exigir_pregunta(res, nombre)
                self.seguir(res, "dns_midgard", "B")

    def test_n12_un_nombre_que_no_vale_es_sin_configurar_y_no_se_pregunta(self):
        for n in list(NOMBRES_MALOS) + ["ausente", "repetido"]:
            with self.subTest(nombre=n):
                res = self.servicio("nombre-mal-" + n)
                self.assertEqual([e for _t, e in res.sondeo["dns_midgard"] if e != "desconocido"], ["sin_configurar"], res.ver())
                self.assertEqual({m.arriba("dns_midgard") for m in res.muestras}, {None}, res.ver())
                self.seguir(res, "midgard", "B")

    def test_n13_respuestas_que_no_valen(self):
        for p in PAREJAS:
            with self.subTest(respuestas=p):
                self.seguir_guion("dns-" + "-".join(p))

    def test_n14_respuestas_que_valen(self):
        for i, b in enumerate(BUENAS):
            with self.subTest(respuestas=b):
                self.seguir_guion("dns-buenas-%d" % i)

    def test_n15_nxdomain_y_puerto_cerrado_acaban_en_caido_sin_pasar_por_arriba(self):
        for n in ("dns-nxdomain-siempre", "dns-cerrado"):
            with self.subTest(caso=n):
                self.seguir_guion(n)


A.caso("completo_dns", fin={"ciclo": 2, "mas": 5})


if __name__ == "__main__":
    unittest.main()

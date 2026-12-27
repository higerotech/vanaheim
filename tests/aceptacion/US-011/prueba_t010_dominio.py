"""T-010 (HIG-283) · AC-110: la antigüedad y los fallos en `dominio::estado`, sin esperar 60 s.

Oráculo: obligación de prueba de AC-110 (59, 60 y 61 s; con más de 60 s nunca NORMAL) y ADR-0006, punto 6
(«Antigüedad», «Fallo de red» y «401»). El modelo de d10 es la transcripción de esas reglas.
"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t010 as A  # noqa: E402

S = 1_000_000_000  # nanosegundos
LIMITE = A.VIGENCIA_S * S
DE_RED = ("sin_respuesta", "http", "ilegible")  # no tapan un 401; los de A.LOCALES, sí
G = 1796585100


def recibir(t, generado, estado):
    return "R %d %s %s" % (t, "-" if generado is None else generado, estado or "-")


def cabecera(t):
    return "C %d" % t


class D10_Dominio(A.CasoDominio):

    def test_d01_textos_exactos_de_los_estados(self):
        malos = ["", "normal", "Normal", "SIN DATOS", "SIN-DATOS", "CRÍTICA", " NORMAL", "NORMAL ", "NORMAL\n",
                 "\x00NORMAL", "NORMALES", "SINDATOS"]
        visto = self.sonda(["T " + x.encode("utf-8").hex() for x in list(A.ESTADOS) + malos])
        self.assertEqual(visto, [(e, e) for e in A.ESTADOS] + [("-", "-")] * len(malos))

    def test_d02_fronteras_de_60_s(self):
        edades = ((0, True), (59 * S, True), (LIMITE - 1, True), (LIMITE, True), (LIMITE + 1, False),
                  (LIMITE + S // 2, False), (61 * S, False), (86400 * S, False))
        tabla = [(t0, estado, edad, vale) for t0 in (0, 7 * S, 10**6 * S + 123) for estado in A.ESTADOS
                 for edad, vale in edades]
        visto = self.sonda([x for t0, estado, edad, _ in tabla
                            for x in ("N", recibir(t0, G, estado), cabecera(t0 + edad))])
        self.assertEqual(len(visto), len(tabla))
        for (t0, estado, edad, vale), v in zip(tabla, visto):
            with self.subTest(t0=t0, estado=estado, edad_ns=edad):
                self.assertEqual(v, (estado if vale else "SIN_DATOS", str(edad), "-"))

    def test_d03_sin_ningun_resumen(self):
        visto = self.sonda(["N", cabecera(0), cabecera(100 * S)]
                           + [x for f in A.FALLOS if f != "sin_autorizacion" for x in ("N", "F " + f, cabecera(S))])
        self.assertEqual(visto, [("SIN_DATOS", "-", "-")] * 2
                         + [("SIN_DATOS", "-", f) for f in A.FALLOS if f != "sin_autorizacion"])

    def test_d04_el_mismo_generado_no_renueva_la_edad(self):
        visto = self.sonda(["N", recibir(0, G, "NORMAL"), recibir(30 * S, G, "NORMAL"), cabecera(30 * S),
                            recibir(59 * S, G, "NORMAL"), cabecera(60 * S), recibir(61 * S, G, "NORMAL"), cabecera(61 * S),
                            recibir(65 * S, G + 1, "NORMAL"), cabecera(66 * S)])
        self.assertEqual(visto, [("NORMAL", str(30 * S), "-"), ("NORMAL", str(60 * S), "-"),
                                 ("SIN_DATOS", str(61 * S), "-"), ("NORMAL", str(S), "-")])

    def test_d05_el_mismo_generado_borra_el_fallo(self):
        visto = self.sonda(["N", recibir(0, G, "CRITICA"), "F http", cabecera(5 * S), recibir(10 * S, G, "CRITICA"),
                            cabecera(10 * S)])
        self.assertEqual(visto, [("CRITICA", str(5 * S), "http"), ("CRITICA", str(10 * S), "-")])

    def test_d12_el_mismo_generado_con_otro_estado_cambia_el_estado_y_no_la_edad(self):
        visto = self.sonda(["N", recibir(0, G, "NORMAL"), recibir(30 * S, G, "CRITICA"), cabecera(30 * S),
                            recibir(40 * S, G, None), cabecera(40 * S), recibir(50 * S, G, "DEGRADADA"), cabecera(60 * S),
                            cabecera(61 * S)])
        self.assertEqual(visto, [("CRITICA", str(30 * S), "-"), ("SIN_DATOS", str(40 * S), "-"),
                                 ("DEGRADADA", str(60 * S), "-"), ("SIN_DATOS", str(61 * S), "-")])

    def test_d06_sin_generado_cuenta_como_nuevo(self):
        visto = self.sonda(["N", recibir(0, None, "NORMAL"), recibir(50 * S, None, "NORMAL"), cabecera(100 * S),
                            recibir(110 * S, G, "NORMAL"), recibir(150 * S, None, "NORMAL"), cabecera(200 * S)])
        self.assertEqual(visto, [("NORMAL", str(50 * S), "-")] * 2)

    def test_d07_un_generado_distinto_cuenta_como_nuevo_aunque_sea_menor(self):
        # Pasa si el reloj de midgard se atrasa. La antigüedad no mira la hora, solo si el resumen es otro.
        visto = self.sonda(["N", recibir(0, G, "NORMAL"), recibir(50 * S, G - 3600, "NORMAL"), cabecera(100 * S)])
        self.assertEqual(visto, [("NORMAL", str(50 * S), "-")])

    def test_d08_un_fallo_conserva_el_resumen_hasta_los_60_s(self):
        for f in DE_RED + A.LOCALES:
            with self.subTest(fallo=f):
                visto = self.sonda(["N", recibir(S, G, "DEGRADADA"), "F " + f, cabecera(2 * S), "F " + f,
                                    cabecera(S + LIMITE), cabecera(2 * S + LIMITE), recibir(70 * S, G + 1, "NORMAL"),
                                    cabecera(71 * S)])
                self.assertEqual(visto, [("DEGRADADA", str(S), f), ("DEGRADADA", str(LIMITE), f),
                                         ("SIN_DATOS", str(LIMITE + S), f), ("NORMAL", str(S), "-")])

    def test_d09_el_401_se_mantiene_hasta_el_siguiente_resumen(self):
        ordenes = ["N", recibir(0, G, "NORMAL"), "F sin_autorizacion", cabecera(S)]
        for f in DE_RED + ("sin_autorizacion",):
            ordenes += ["F " + f, cabecera(2 * S)]
        ordenes += [cabecera(100 * S)]
        visto = self.sonda(ordenes)
        self.assertEqual([(x[0], x[2]) for x in visto], [("-", "sin_autorizacion")] * 6)
        for ahora, generado, esperado in ((10 * S, G + 1, ("NORMAL", "0", "-")), (10 * S, G, ("NORMAL", str(10 * S), "-")),
                                          (61 * S, G, ("SIN_DATOS", str(61 * S), "-"))):
            with self.subTest(ahora=ahora, mismo_generado=generado == G):
                visto = self.sonda(["N", recibir(0, G, "NORMAL"), "F sin_autorizacion", recibir(ahora, generado, "NORMAL"),
                                    cabecera(ahora)])
                self.assertEqual(visto, [esperado])

    def test_d13_un_fallo_local_sustituye_al_401_y_el_estado_anterior_no_vuelve(self):
        for local in A.LOCALES:
            for otro in DE_RED + A.LOCALES:
                with self.subTest(local=local, despues=otro):
                    visto = self.sonda(["N", recibir(0, G, "NORMAL"), "F sin_autorizacion", "F " + local, cabecera(S),
                                        "F " + otro, cabecera(2 * S), "F sin_autorizacion", cabecera(3 * S), "F " + local,
                                        cabecera(4 * S), recibir(5 * S, G, "NORMAL"), cabecera(5 * S), "F " + local,
                                        cabecera(6 * S)])
                    # La antigüedad que acompaña a un estado anulado por el 401 no está fijada.
                    self.assertEqual([(x[0], x[2]) for x in visto[:4]], [
                        ("SIN_DATOS", local), ("SIN_DATOS", otro), ("-", "sin_autorizacion"), ("SIN_DATOS", local)])
                    self.assertEqual(visto[4:], [("NORMAL", str(5 * S), "-"), ("NORMAL", str(6 * S), local)])

    def test_d14_un_401_sin_ningun_resumen_antes(self):
        visto = self.sonda(["N", "F sin_autorizacion", cabecera(S), "F token_invalido", cabecera(2 * S), "F http",
                            cabecera(3 * S), recibir(4 * S, None, "NORMAL"), cabecera(4 * S)])
        self.assertEqual([(x[0], x[2]) for x in visto], [("-", "sin_autorizacion"), ("SIN_DATOS", "token_invalido"),
                                                         ("SIN_DATOS", "http"), ("NORMAL", "-")])

    def test_d10_sin_estado_reconocible_es_sin_datos(self):
        visto = self.sonda(["N", recibir(0, G, "NORMAL"), recibir(5 * S, G + 1, None), cabecera(6 * S), "F http",
                            cabecera(7 * S), recibir(10 * S, G + 2, "NORMAL"), cabecera(10 * S)])
        self.assertEqual(visto, [("SIN_DATOS", str(S), "-"), ("SIN_DATOS", str(2 * S), "http"), ("NORMAL", "0", "-")])

    def test_d11_secuencias_al_azar_contra_las_reglas(self):
        """400 secuencias (semilla fija). Invariante de AC-110: con más de 60 s, nunca NORMAL."""
        azar = random.Random(283)
        for n in range(4):
            ordenes, esperado, contexto = [], [], []
            for _ in range(100):
                ordenes.append("N")
                t, g, estado, recibido, generado, fallo = azar.randrange(10**6) * S, G, None, None, None, None
                anulado = False  # un 401 desde el último resumen
                inicio = len(ordenes)
                for _ in range(30):
                    t += azar.choice((0, 1, S // 3, 5 * S, 5 * S, 5 * S, 20 * S, 59 * S, 60 * S, 60 * S + 1, 61 * S))
                    op = azar.random()
                    if op < 0.45:
                        repetido = recibido is not None and generado is not None and azar.random() < 0.4
                        if not repetido:
                            g += azar.choice((1, 5, 60))
                            generado = None if azar.random() < 0.15 else g
                            recibido = t
                        estado = azar.choice(A.ESTADOS + (None,))
                        fallo, anulado = None, False
                        ordenes.append(recibir(t, generado, estado))
                    elif op < 0.65:
                        nuevo = azar.choice(A.FALLOS)
                        if nuevo == "sin_autorizacion":
                            anulado = True
                        if fallo != "sin_autorizacion" or nuevo in A.LOCALES:
                            fallo = nuevo
                        ordenes.append("F " + nuevo)
                    ordenes.append(cabecera(t))
                    contexto.append((inicio, len(ordenes)))
                    if fallo == "sin_autorizacion":
                        esperado.append(("-", None, fallo))
                    elif anulado:
                        esperado.append(("SIN_DATOS", None, fallo))
                    elif recibido is None:
                        esperado.append(("SIN_DATOS", "-", fallo or "-"))
                    else:
                        viejo = t - recibido > LIMITE
                        esperado.append(("SIN_DATOS" if viejo or estado is None else estado, str(t - recibido), fallo or "-"))
            visto = self.sonda(ordenes)
            self.assertEqual(len(visto), len(esperado))
            for v, e, (a, b) in zip(visto, esperado, contexto):
                if e[1] is None:  # la antigüedad de un estado anulado por un 401 no está fijada
                    v, e = (v[0], v[2]), (e[0], e[2])
                self.assertEqual(v, e, "tras:\n%s" % "\n".join(ordenes[a:b]))


if __name__ == "__main__":
    unittest.main()

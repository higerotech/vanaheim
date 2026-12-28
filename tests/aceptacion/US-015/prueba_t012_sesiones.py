"""T-012 (HIG-287) · AC-153: varias sesiones a la vez, sin que una afecte a otra. Ritmo, límites, entradas y la métrica.

Oráculo: ADR-0002, «Ritmo», «Tamaño», «Sesiones independientes» y «Métrica»; ipc-v1.schema.json (`suscribir`);
contratos/metricas.md; AC-014 (MemoryMax=30M).
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t012 as A  # noqa: E402

T10, T11 = A.T10, A.T11
S = A.SUSCRIBIR
KIB = 1024
GRANDE = [A.r(A.compacto(A.resumen_grande()))]

# --- dieciséis sesiones con un resumen cerca de 256 KiB
A.caso("dieciseis", 23, respuestas=GRANDE, acciones=[
    A.entra(1 + 0.25 * i, "%s%d" % (u, i // 2 + 1), u) for i, u in enumerate(("vor", "jalcala") * 8)])

# --- ocho por usuario
A.caso("ocho_por_usuario", 15, acciones=(
    [A.http(0.5, "sin nadie")] + [A.entra(1 + 0.05 * i, "j%d" % i) for i in range(8)] + [A.entra(2, "j-novena")]
    + [A.entra(2.5, "maria", "maria")] + [A.entra(3 + 0.05 * i, "v%d" % i, "vor") for i in range(8)] + [A.entra(4, "v-novena", "vor")]
    + [A.http(5, "llenos"), A.sale(8, "j3"), A.http(8 + A.ENSEGUIDA_S, "uno menos"), A.entra(9.1, "j-otra"), A.http(10, "otra vez llenos"),
       A.sale(12, "v0"), A.sale(12, "v1"), A.http(12 + A.ENSEGUIDA_S, "dos menos")]))

# --- quien no se suscribe
A.caso("sin_suscribirse", 14, acciones=[
    A.entra(0.5, "testigo"), A.entra(1, "muda", "maria", enviar=()), A.entra(1, "a medias", "maria", enviar=(S[:12],)),
    A.entra(1, "sin salto", "maria", enviar=(S[:-1],)),
    A.entra(1, "goteo", "maria", enviar=[S[i:i + 1] for i in range(len(S))], pausa=0.3), A.http(1.8, "con mudas"),
    A.cuando(6, "callar_socket", n=200, quien=A.QUIEN["jalcala"]), A.entra(6.5, "vor", "vor"), A.http(6.8, "con 200 mudas"),
    A.entra(9.5, "jalcala otra vez")])


# --- lo que no está previsto
def relleno(total):
    """Una suscripción correcta de `total` bytes con el salto de línea, rellena con espacios."""
    return S[:-2] + b" " * (total - len(S)) + b"}\n"


MALAS = {
    "v 2": b'{"v":2,"tipo":"suscribir"}\n', "v texto": b'{"v":"1","tipo":"suscribir"}\n', "v true": b'{"v":true,"tipo":"suscribir"}\n',
    "sin v": b'{"tipo":"suscribir"}\n', "sin tipo": b'{"v":1}\n', "tipo desconocido": b'{"v":1,"tipo":"abrir"}\n',
    "tipo null": b'{"v":1,"tipo":null}\n', "tipo parecido": b'{"v":1,"tipo":"Suscribir "}\n',
    "campo de mas": b'{"v":1,"tipo":"suscribir","cada_s":1}\n', "detalle": b'{"v":1,"tipo":"detalle","id":"contenedor/nornas"}\n',
    "estado": b'{"v":1,"tipo":"estado"}\n', "lista": b'[{"v":1,"tipo":"suscribir"}]\n', "tupla": b'[1,"suscribir"]\n',
    "null": b"null\n", "texto": b'"suscribir"\n', "linea vacia": b"\n" + S, "sin llave": S[:-2] + b"\n", "dos objetos": S[:-1] + S,
    "resto detras": S[:-1] + b"x\n", "basura": bytes(range(1, 10)) + bytes(range(11, 256)) + b"\n", "no UTF-8": b'{"v":1,"tipo":"suscribir\xff"}\n',
    "nulos": b"\0" * 64 + b"\n", "anidada": b"[" * 8000 + b"\n", "http": b"GET /metrics HTTP/1.1\r\nHost: x\r\n\r\n",
    "v repetida": b'{"v":1,"v":1,"tipo":"suscribir"}\n', "tipo repetido": b'{"v":1,"tipo":"estado","tipo":"suscribir"}\n',
    # Una clave interna de la biblioteca de JSON más usada en Rust, con la suscripción dentro. Para el contrato, otro campo de más.
    "RawValue": json.dumps({"$serde_json::private::RawValue": S.decode().strip()}).encode() + b"\n",
    "mas de 8 KiB": relleno(8 * KIB + 2), "mas de 8 KiB sin salto": b" " * (64 * KIB),
}
BUENAS = {
    "8 KiB justos": (relleno(8 * KIB),), "campos al reves": (b'{"tipo":"suscribir","v":1}\n',),
    "con espacios": (b' { "v" : 1 ,\t"tipo" : "suscribir" } \n',), "a trozos": (S[:3], S[3:17], S[17:]),
}
DESPUES = {"otra suscripcion": S, "basura": b"hola\n", "detalle": MALAS["detalle"], "8 KiB sin salto": b" " * (9 * KIB)}
_USUARIOS = ("jalcala", "maria", "vor")
A.caso("entradas", 24, acciones=(
    [A.entra(0.5, "testigo", "vor")]
    + [A.entra(1 + 0.15 * i, "mala " + n, _USUARIOS[i % 3], enviar=(x,)) for i, (n, x) in enumerate(MALAS.items())]
    + [A.entra(1 + 0.15 * len(MALAS), "mala dos en un envio", enviar=(S + S,))]
    + [A.entra(8 + 0.1 * i, "buena " + n, "maria", enviar=x, pausa=0.4) for i, (n, x) in enumerate(BUENAS.items())]
    + [A.sale(15 + 0.1 * i, "buena " + n) for i, n in enumerate(BUENAS)]
    + [A.entra(16 + 0.1 * i, "despues " + n, "jalcala", (1.5, x)) for i, (n, x) in enumerate(DESPUES.items())]
    + [A.http(22.5, "al final")]))

# --- quien deja de leer
A.caso("no_lee", 24, respuestas=GRANDE, acciones=[
    A.entra(1, "vor", "vor"), A.entra(1.3, "atascada", leer=False), A.entra(1.6, "jalcala")])

# --- el proceso entero se para 17 s: a cada sesión se le pasan tres mensajes
PARADO = (8, 25)
A.caso("pausa", 38, cada=0, acciones=[
    A.entra(1, "vor", "vor"), A.entra(3.5, "jalcala"), A.cuando(PARADO[0], "parar"), A.cuando(PARADO[1], "seguir")])

# --- muchas idas y venidas
A.caso("vaiven", 13, acciones=[
    A.entra(0.5, "testigo", "vor"), A.cuando(1, "rafaga", nombre="entran y salen", n=60, quien=A.QUIEN["jalcala"], datos=A.b64(S), esperar=True),
    A.cuando(5, "rafaga", nombre="rechazados", n=1000, quien=A.QUIEN["intruso"], datos=A.b64(S)), A.http(5.1, "al final"),
    A.entra(5.2, "jalcala")])


class S10_Ritmo(A.CasoSocket):

    def test_s11_dieciseis_sesiones_a_su_ritmo_y_una_sola_consulta_para_todas(self):
        res = self.servicio("dieciseis")
        for nombre in res.sesiones:
            self.assertGreaterEqual(len(self.atendida(res, nombre).mensajes), 4, res.ver())
        self.exigir_ritmo(res, [p["t"] for p in res.peticiones], T11.CICLO_RESUMEN_S, "petición a Nornas con 16 sesiones")
        self.exigir_ritmo(res, res.ciclos, T11.CICLO_S, "sondeo con 16 sesiones")
        self.assertEqual(len(res.conexiones(T11.MIDGARD, T11.PUERTO, con_datos=True)), len(res.peticiones), res.ver())

    def test_s12_memoria_con_dieciseis_sesiones_y_un_resumen_grande(self):
        res = self.servicio("dieciseis")
        self.assertGreater(len(res.sesiones["vor1"].lineas[-1]), 250 * KIB, "entorno: el resumen no es grande")
        self.assertLess(res.hwm, A.MEMORIA_MAXIMA, "VmHWM = %.1f MB" % (res.hwm / KIB / KIB))

    def test_s13_un_resumen_cerca_de_256_kib_llega_entero_a_todas(self):
        res = self.servicio("dieciseis")
        esperado = A.resumen_grande()
        for nombre in res.sesiones:
            for _t, m in self.atendida(res, nombre).mensajes:
                resumen = m["hlidskjalf"]["resumen"]
                self.assertEqual(T10.diferencias(dict(esperado, generado=(resumen or {}).get("generado")), resumen), [], res.ver())

    def test_s14_tras_una_pausa_no_llegan_de_golpe_los_atrasados(self):
        res = self.servicio("pausa")
        parado, sigue = (next(t for t, q in res.hechas if q == x) for x in ("parar", "seguir"))
        for nombre in ("vor", "jalcala"):
            s = res.sesiones[nombre]
            self.assertTrue(s.fin is None or s.fin[0] >= res.final - 0.1, "la pausa cierra la sesión %s.\n%s" % (nombre, res.ver()))
            self.assertEqual([t for t in s.llegadas if parado + 0.5 < t < sigue], [], "entorno: el proceso no se paró.\n" + res.ver())
            despues = [t for t in s.llegadas if t >= sigue]
            self.assertTrue(despues and despues[0] - sigue < A.CICLO_S + A.MARGEN_CICLO_S, "%s no vuelve a recibir.\n%s" % (nombre, res.ver()))
            saltos = [b - a for a, b in zip(despues, despues[1:])]
            self.assertGreaterEqual(len(saltos), 1, res.ver())
            self.assertTrue(all(abs(x - A.CICLO_S) <= A.MARGEN_CICLO_S for x in saltos), "%s, tras la pausa: uno y luego uno cada %d s; "
                            "se vio %s.\n%s" % (nombre, A.CICLO_S, ["%.1f" % x for x in saltos], res.ver()))


class S20_Limites(A.CasoSocket):

    def test_s21_ocho_por_usuario_y_la_novena_no_molesta(self):
        res = self.servicio("ocho_por_usuario")
        for u in ("j", "v"):
            self.echada(res, u + "-novena")
            for i in range(8):
                self.atendida(res, "%s%d" % (u, i))

    def test_s22_las_de_un_usuario_no_quitan_sitio_a_otro(self):
        res = self.servicio("ocho_por_usuario")
        self.atendida(res, "maria")  # la novena por ssh, pero la primera suya
        self.atendida(res, "v7")

    def test_s23_una_plaza_se_libera_al_cerrar(self):
        self.atendida(self.servicio("ocho_por_usuario"), "j-otra")


class S30_Entradas(A.CasoSocket):

    def test_s31_sin_suscribirse_en_2_s_se_cierra(self):
        res = self.servicio("sin_suscribirse")
        for n in ("muda", "a medias", "sin salto", "goteo"):
            with self.subTest(sesion=n):
                self.echada(res, n, entre=A.CALLADA_S, desde=res.sesiones[n].t)
        self.atendida(res, "testigo")

    def test_s32_doscientas_conexiones_mudas_no_molestan_a_nadie(self):
        res = self.servicio("sin_suscribirse")
        self.assertEqual(res.mudas[0], 200, "entorno: no se abrieron las 200 conexiones.\n" + res.ver())
        self.assertEqual(res.mudas[1], 0, "quedan conexiones mudas abiertas.\n" + res.ver())
        for n in ("vor", "testigo", "jalcala otra vez"):
            self.atendida(res, n)

    def test_s33_lo_no_previsto_cierra_solo_esa(self):
        res = self.servicio("entradas")
        for n in MALAS:
            with self.subTest(entrada=n):
                self.echada(res, "mala " + n)
        s = res.sesiones["mala dos en un envio"]  # puede llegar el primer estado antes del cierre
        self.assertTrue(s.fin and s.fin[0] - s.enviado <= A.CIERRE_S and len(s.mensajes) <= 1, res.ver())
        self.atendida(res, "testigo")

    def test_s34_una_suscripcion_correcta_escrita_de_otra_forma_vale(self):
        res = self.servicio("entradas")
        for n in BUENAS:
            with self.subTest(entrada=n):
                self.atendida(res, "buena " + n)

    def test_s35_ya_suscrita_tampoco_puede_enviar_nada_mas(self):
        res = self.servicio("entradas")
        for n in DESPUES:
            with self.subTest(entrada=n):
                self.echada(res, "despues " + n, mensajes=1)
        self.respondio(res, "al final")

    def test_s36_la_que_no_lee_se_cierra_y_no_retrasa_a_nadie(self):
        res = self.servicio("no_lee")
        s = res.sesiones["atascada"]
        self.assertTrue(s.fin and s.fin[0] - s.t <= A.ATASCADA_S, "una sesión que no lee sigue abierta a los %d s.\n%s" % (A.ATASCADA_S, res.ver()))
        for n in ("vor", "jalcala"):
            self.atendida(res, n)
        self.exigir_ritmo(res, [p["t"] for p in res.peticiones], T11.CICLO_RESUMEN_S, "petición a Nornas")
        self.exigir_ritmo(res, res.ciclos, T11.CICLO_S, "sondeo")
        for m in [m for m in res.muestras if m.t < res.final - 1]:  # al final se para el servicio
            self.assertTrue(m.buena and m.dt < 2, "/metrics en %.1f s: %s, %.1f s.\n%s" % (m.t, m.error, m.dt, res.ver()))
            if m.t > s.fin[0] + A.ENSEGUIDA_S:
                self.assertEqual(self.sesiones_vor(m), (1, 1), "la que se cerró sigue contando en %.1f s.\n%s" % (m.t, res.ver()))


class S40_Metrica(A.CasoSocket):

    def test_s41_cuenta_por_origen_y_baja_enseguida(self):
        res = self.servicio("ocho_por_usuario")
        for nombre, consola, ssh in (("sin nadie", 0, 0), ("llenos", 8, 9), ("uno menos", 8, 8), ("otra vez llenos", 8, 9), ("dos menos", 6, 9)):
            with self.subTest(momento=nombre):
                self.cuenta(res, nombre, consola, ssh)

    def test_s42_solo_cuentan_las_suscritas(self):
        res = self.servicio("sin_suscribirse")
        self.cuenta(res, "con mudas", 0, 1)
        self.cuenta(res, "con 200 mudas", 1, 1)


class S50_Registro(A.CasoSocket):

    def test_s51_ni_las_sesiones_ni_mil_rechazos_se_registran(self):
        res = self.servicio("vaiven")  # `servicio` ya rechaza cualquier línea que no sea un cambio de estado
        entran, fuera = res.rafagas["entran y salen"], res.rafagas["rechazados"]
        self.assertEqual((entran["n"], entran["errores"]), (60, 0), "%s\n%s" % (entran, res.ver()))
        self.assertGreater(entran["bytes"], 60 * 1000, "no todas reciben su mensaje: %s" % entran)
        self.assertEqual((fuera["n"], fuera["cerradas"], fuera["bytes"], fuera["errores"]), (1000, 1000, 0, 0), "%s\n%s" % (fuera, res.ver()))
        self.assertEqual([e for _t, e in res.socket], ["escuchando"], res.ver())
        for n in ("testigo", "jalcala"):
            self.atendida(res, n)
        self.respondio(res, "al final")


if __name__ == "__main__":
    unittest.main()

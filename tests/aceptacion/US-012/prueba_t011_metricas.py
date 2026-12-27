"""T-011 (HIG-284) · AC-123: /metrics en el 9472: formato, series, antigüedad del resumen, clientes hostiles y puerto ocupado.

Oráculo: docs/02-design/contratos/metricas.md; ADR-0006, «Métricas» y «Puerto 9472 ocupado» del sondeo local y «Antigüedad»
del resumen; AC-014 (MemoryMax=30M); la definición de hecho de T-011; y la interfaz (README).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t011 as A  # noqa: E402

MB = 1024 * 1024


def http(nombre, **mas):
    return dict({"hacer": "http", "nombre": nombre}, **mas)


def en_ciclo(ciclo, desde, acciones, cada=0.0):
    return [dict(a, cuando={"ciclo": ciclo, "mas": desde + i * cada}) for i, a in enumerate(acciones)]


def trozos(*partes):
    return [A.b64(x) for x in partes]


OTRAS_RUTAS = ("/", "/otra", "/metricsx", "/metric", "/metrics/x", "/hlidskjalf/resumen")
PETICION = b"GET /metrics HTTP/1.1\r\nHost: x\r\n\r\n"
A.caso("feliz", fin={"ciclo": 1, "mas": 9}, acciones=en_ciclo(1, 3.5, (
    [http("ruta " + x, ruta=x) for x in OTRAS_RUTAS]
    + [http("por " + ip, ip=ip) for ip in ("127.0.0.1", A.PI, A.MIDGARD)]
    + [http("HTTP/1.0", version="1.0"), http("a trozos", trozos=trozos(b"GET /met", PETICION[8:20], PETICION[20:]), pausa=0.3)])))

# --- clientes que callan
A.caso("callan", fin={"ciclo": 2, "mas": 5}, acciones=en_ciclo(1, 3.5, [
    {"hacer": "callar", "n": 1, "prefijo": ""}, http("con uno callado"),
    {"hacer": "callar", "n": 1, "prefijo": A.b64(b"GET /met")}, http("con otro a medias")]))
A.caso("callan-50", fin={"ciclo": 3, "mas": 5}, acciones=en_ciclo(1, 3.5, [
    {"hacer": "callar", "n": 50, "prefijo": ""}] + [http("intento %d" % i) for i in range(6)], cada=2.5))

# --- peticiones que no lo son
BASURA = {
    "vacia": b"\r\n\r\n", "solo-get": b"GET\r\n\r\n", "sin-version": b"GET /metrics\r\n\r\n", "version-9": b"GET /metrics HTTP/9.9\r\n\r\n",
    "nulos": b"\x00" * 100 + b"\r\n\r\n", "bytes-altos": bytes(range(128, 256)) + b"\r\n\r\n", "tls": b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03" + b"a" * 200,
    "ruta-no-utf8": b"GET /\xff\xfe HTTP/1.1\r\n\r\n", "longitud-negativa": b"GET /metrics HTTP/1.1\r\nContent-Length: -5\r\n\r\n",
    "longitud-enorme": b"GET /metrics HTTP/1.1\r\nContent-Length: 99999999999999999999999\r\n\r\n",
    "falsa-linea": b"GET /x%0Asondeo:\nsondeo: destino=midgard estado=caido\n HTTP/1.1\r\n\r\n",
    "post": b"POST /metrics HTTP/1.1\r\nContent-Length: 4\r\n\r\nhola",
}
A.caso("basura", fin={"ciclo": 3, "mas": 5}, acciones=en_ciclo(1, 3.5, [
    http("basura " + n, trozos=trozos(x), plazo=0.5) for n, x in BASURA.items()] + [http("después")]))
_LINEA = {"prefijo": A.b64(b"GET /"), "bloque": A.b64(b"a" * 1024), "repetir": 64}
_CABECERAS = {"prefijo": A.b64(b"GET /metrics HTTP/1.1\r\n"), "bloque": A.b64(b"X-Nada: " + b"b" * 54 + b"\r\n"), "repetir": 1024}
_CUERPO = {"prefijo": A.b64(b"POST /metrics HTTP/1.1\r\nContent-Length: 999999999\r\n\r\n"), "bloque": A.b64(b"c" * 1024), "repetir": 64}
A.caso("enormes", fin={"ciclo": 3, "mas": 5}, tope=60, acciones=en_ciclo(1, 3.5, [
    dict({"hacer": "inundar", "nombre": n, "total": 64 * MB}, **x) for n, x in (
        ("linea", _LINEA), ("cabeceras", _CABECERAS), ("cuerpo", _CUERPO))]
    + [{"hacer": "callar", "n": 200, "prefijo": A.b64(b"GET /" + b"d" * 4000)}]) + en_ciclo(2, 9, [http("después", plazo=5)]))

A.caso("cpu", fin={"ciclo": 1, "mas": 5}, tope=40, acciones=en_ciclo(1, 3.5, [{"hacer": "cpu", "nombre": "cpu"}]))

# --- puerto ocupado
#: Se libera a los 6 s o a los 21,5: así se nota un reintento cada 20 s o más, caiga donde caiga.
OCUPADO = {"puerto-ocupado-6": (6, 3), "puerto-ocupado-21": (21.5, 4)}
for _n, (_t, _c) in OCUPADO.items():
    A.caso(_n, ocupado=True, fin={"en": _t + 20}, acciones=[A.en(_t, "soltar")])

# --- antigüedad del resumen, una petición cada 5 s
_FIJO = A.r(A.T10.con_estado("NORMAL"))
_NUEVO = A.r(A.T10.con_estado("NORMAL", generado="@GENERADO@"))
_HTTP = A.r({"error": "tablero sin configurar"}, 503)
#: 1, resumen nuevo; 0, uno con el mismo `generado`; None, ninguno.
EDADES = ((_HTTP, None), (_HTTP, None), (_FIJO, 1), (_FIJO, 0), (_FIJO, 0), (_NUEVO, 1), (_HTTP, None), (_NUEVO, 1))
A.caso("antiguedad", nornas={"ip": A.MIDGARD, "puerto": A.PUERTO, "respuestas": [x for x, _ in EDADES]}, cada=0.7,
       fin={"ciclo": 4, "mas": 9.3})

# --- vanaheimd --resumen
_SOLO_TCP = {"ping": set(), "dns": set(), "tcp": {(A.MIDGARD, A.PUERTO)}}
A.caso("a-mano", args=["--resumen"], cada=0.2, fin=None, tope=12, trafico=_SOLO_TCP,
       nornas={"ip": A.MIDGARD, "puerto": A.PUERTO, "respuestas": [A.r(A.T10.ejemplo(), retraso=2)]})


class M10_Formato(A.CasoBinario):

    def test_m11_con_todo_bien_salen_todas_las_series(self):
        res = self.seguir_guion("feliz")
        m = res.muestras[-1]
        self.assertEqual({k: v for k, v in m.series.items() if k[0] == "vanaheim_sondeo_arriba"},
                         {("vanaheim_sondeo_arriba", (("destino", d),)): 1 for d in A.DESTINOS}, m.texto)
        self.assertEqual(sorted(k[1][0][1] for k in m.series if k[0] == "vanaheim_sondeo_rtt_segundos"), sorted(A.DESTINOS), m.texto)
        self.assertIsNotNone(m.edad, m.texto)
        self.assertEqual([e for _t, e in res.metricas], ["escuchando"], "registro del puerto.\n" + res.ver())

    def test_m12_solo_metrics_por_todas_las_interfaces(self):
        res = self.servicio("feliz")
        for x in OTRAS_RUTAS:
            with self.subTest(ruta=x):
                m = res.http["ruta " + x]
                self.assertEqual((m.error, m.estado), (None, 404), "GET %s" % x)
                self.assertNotIn("vanaheim_sondeo", m.texto)
        for n in ["por " + ip for ip in ("127.0.0.1", A.PI, A.MIDGARD)] + ["HTTP/1.0", "a trozos"]:
            with self.subTest(peticion=n):
                self.respondio(res, n)

    def test_m13_memoria_y_cpu_son_las_del_proceso(self):
        res = self.servicio("feliz")
        for m in [x for x in res.muestras if x.buena and x.rss]:
            vista = m.valor("process_resident_memory_bytes")
            self.assertLessEqual(abs(vista - m.rss), max(MB, m.rss * 0.25),
                                 "process_resident_memory_bytes = %d; el kernel dice %d" % (vista, m.rss))
        self.assertLess(res.hwm, A.MEMORIA_MAXIMA, "memoria máxima por encima de MemoryMax")
        res = self.servicio("cpu")
        m = self.respondio(res, "cpu")
        self.assertGreaterEqual(m.cpu, 0.3, "entorno: no se consiguió que gastara CPU")
        vista = m.valor("process_cpu_seconds_total")
        self.assertLessEqual(abs(vista - m.cpu), 0.15, "process_cpu_seconds_total = %r; el kernel dice %.2f s" % (vista, m.cpu))
        lista = [x.valor("process_cpu_seconds_total") for x in res.muestras if x.buena]
        self.assertEqual(lista, sorted(lista), "un contador no baja")

    def test_m14_el_resumen_a_mano_ni_sondea_ni_abre_el_puerto(self):
        res = self.crudo("a-mano")
        self.assertEqual((res.vivo, res.rc), (False, 0), res.ver())
        self.assertGreater(res.final - res.inicio, 1.9, "entorno: terminó antes de que se pudiera mirar el puerto")
        self.assertGreaterEqual(len(res.muestras), 5, "entorno: no se miró el puerto")
        self.assertEqual({m.error for m in res.muestras}, {"ConnectionRefusedError"}, "algo escucha en el 9472 con --resumen")
        self.trafico_permitido(res)
        self.assertEqual(len(res.trafico), 1, "con --resumen solo sale una conexión, la de la petición: %s" % res.trafico)
        self.assertEqual([x for x in res.lineas if x[1].startswith(("sondeo:", "metricas:"))], [], res.ver())


class M20_Hostiles(A.CasoBinario):

    def sigue_sondeando(self, res, ciclos):
        for d in A.DESTINOS:
            self.assertEqual([e for _t, e in res.sondeo[d] if e != "desconocido"], ["arriba"], res.ver(d))
        self.exigir_ritmo(res, res.ciclos, A.CICLO_S, "ciclo con clientes hostiles")
        self.assertGreaterEqual(len(res.ciclos), ciclos, res.ver())

    def test_m21_quien_conecta_y_calla_no_bloquea_a_los_demas(self):
        res = self.servicio("callan")
        self.respondio(res, "con uno callado")
        self.respondio(res, "con otro a medias")
        self.assertEqual([m.error or m.estado for m in res.muestras if not m.buena and m.t > res.ciclos[0] + 3], [],
                         "lecturas que fallaron con dos clientes callados.\n" + res.ver())

    def test_m22_con_50_callados_responde_antes_de_15_s(self):
        res = self.servicio("callan-50")
        self.assertTrue([1 for i in range(6) if res.http["intento %d" % i].estado == 200],
                        "50 conexiones calladas dejan /metrics sin respuesta más de 15 s.\n" + res.ver())
        self.sigue_sondeando(res, 3)
        self.assertTrue(res.muestras[-1].buena, "no se recupera.\n" + res.ver())

    def test_m23_peticiones_que_no_lo_son(self):
        # Qué se contesta a cada una no está fijado. `servicio` comprueba que no termina y que no escriben en el registro.
        res = self.servicio("basura")
        self.respondio(res, "después")
        self.sigue_sondeando(res, 3)

    def test_m24_peticiones_enormes_no_agotan_la_memoria(self):
        res = self.servicio("enormes")
        self.assertLess(res.hwm, A.MEMORIA_MAXIMA, "llegó a %d MB; MemoryMax es 30: systemd lo habría matado.\n%s"
                        % (res.hwm // MB, res.ver()))
        self.respondio(res, "después", 5)
        self.sigue_sondeando(res, 3)


class M30_Puerto(A.CasoBinario):

    def test_m31_puerto_ocupado_sigue_sondeando_y_lo_reintenta(self):
        for ident, (_t, ciclos) in OCUPADO.items():
            with self.subTest(caso=ident):
                self.exigir_reintento(self.servicio(ident), ciclos)

    def exigir_reintento(self, res, ciclos):
        soltado = res.hechas[0][0]
        self.assertEqual([e for _t, e in res.metricas], ["sin_puerto", "escuchando"], "registro del puerto.\n" + res.ver())
        self.assertLess(res.metricas[0][0] - res.inicio, A.ARRANQUE_S, res.ver())
        primera = next((m for m in res.muestras if m.buena), None)
        self.assertIsNotNone(primera, "nunca sirvió /metrics.\n" + res.ver())
        for que, t in (("lo registró", res.metricas[1][0]), ("respondió", primera.t)):
            self.assertTrue(0 <= t - soltado <= A.REINTENTO_PUERTO_S + 1, "se liberó el puerto y %s %.1f s después; se esperaban "
                            "menos de 15.\n%s" % (que, t - soltado, res.ver()))
        self.exigir_ritmo(res, res.ciclos, A.CICLO_S, "ciclo con el puerto ocupado")
        self.assertGreaterEqual(len(res.ciclos), ciclos, res.ver())
        for d in A.DESTINOS:
            visto = [(t, e) for t, e in res.sondeo[d] if e != "desconocido"]
            self.assertEqual([e for _t, e in visto], ["arriba"], res.ver(d))
            self.assertLess(visto[0][0] - res.ciclos[0], A.ASENTADO_S, "el puerto ocupado retrasó el sondeo.\n" + res.ver(d))
            self.assertEqual(primera.arriba(d), 1, "la primera lectura ya trae los sondeos anteriores.\n" + res.ver(d))


class M40_Antiguedad(A.CasoBinario):

    def comparar(self, res, llegadas):
        """La antigüedad de cada lectura, contra la hora en que llegó el último resumen nuevo."""
        vistas = 0
        for m in [x for x in res.muestras if x.buena]:
            if any(abs(m.t - t) < 0.5 or m.t <= t <= m.t + m.dt for t in llegadas):
                continue  # justo mientras llega uno
            antes = [t for t in llegadas if t < m.t]
            contexto = "en %.1f s; llegaron resúmenes nuevos en %s.\n%s" % (m.t, ["%.1f" % t for t in llegadas], res.ver())
            if not antes:
                self.assertIsNone(m.edad, "publica antigüedad sin haber recibido ningún resumen, " + contexto)
                continue
            self.assertIsNotNone(m.edad, "falta vanaheim_resumen_edad_segundos " + contexto)
            self.assertTrue(-0.5 <= m.edad - (m.t - antes[-1]) <= 1.0, "antigüedad de %.1f s; se esperaba %.1f, %s"
                            % (m.edad, m.t - antes[-1], contexto))
            vistas += 1
        return vistas

    def test_m41_ausente_hasta_el_primero_crece_y_solo_la_renueva_uno_nuevo(self):
        res = self.servicio("antiguedad")
        self.assertGreaterEqual(len(res.peticiones), len(EDADES), res.ver())
        llegadas = [p["t_fin"] for p, (_r, nuevo) in zip(res.peticiones, EDADES) if nuevo]
        self.assertGreater(llegadas[0] - res.inicio, 8, "el primer resumen bueno es la tercera respuesta de Nornas, y llegó "
                           "antes de tiempo: algo más que el resumen le hace peticiones.\n" + res.ver())
        self.assertGreater(self.comparar(res, llegadas + [p["t_fin"] for p in res.peticiones[len(EDADES):]]), 20)

    def test_m42_sigue_creciendo_por_encima_de_60_s(self):
        res = self.servicio("completo")
        self.comparar(res, [res.peticiones[0]["t_fin"]])
        self.assertGreater(res.muestras[-1].edad, 70, res.ver())


if __name__ == "__main__":
    unittest.main()

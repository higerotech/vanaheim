"""T-011 (HIG-284) · AC-120, AC-123 y AC-124: el servicio de verdad, con el reloj de verdad.

Oráculo: ADR-0006, punto 6, «Reglas del sondeo local» («Destinos», «Ritmo», «Caído o recuperado», «Métricas» y
«Registro»). Cada caso es un guion: qué contesta cada destino en cada ciclo. Lo que se espera sale de `A.modelo`.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t011 as A  # noqa: E402

B, F = "si", "no"
EN_NORNAS = {"resumen": "http://%s:%d/hlidskjalf/resumen" % (A.NORNAS, A.PUERTO)}
APARTE = {"ip": A.NORNAS, "puerto": A.PUERTO}
BUEN_RESUMEN = A.r(A.T10.con_estado("NORMAL", generado="@GENERADO@"))
HTTP = A.r({"error": "tablero sin configurar"}, 503)


def dns(patron):
    return [{"B": "normal", "F": "no"}[x] for x in patron]


def ping(patron):
    return [{"B": B, "F": F}[x] for x in patron]


#: Cada destino con su propio guion a la vez: 2, 3 y 4 fallos, fallos no seguidos, arranque con fallos y recuperación.
A.caso("completo", {"midgard": ping("BFFBFFFFB"), "nidavellir": ping("FFBFFFBFF"), "internet_1": ping("FFFFBBBFB"),
                    "internet_2": ping("BBBBBBBBB"), "dns_midgard": dns("BFBFFBFFF")},
       patron_nornas="BBFFFBBBB", conf=A.conf(**EN_NORNAS), ips=[A.NORNAS], fin={"ciclo": 9, "mas": 5},
       nornas=dict(APARTE, respuestas=[BUEN_RESUMEN, HTTP]),
       acciones=[A.tras(2, 4, "quitar_ip", ip=A.NORNAS), A.tras(5, 4, "poner_ip", ip=A.NORNAS)])

#: Nornas rechaza la conexión, en la dirección de midgard, que sigue arriba.
A.caso("nornas_rechaza", patron_nornas="BFFBFFFB", fin={"ciclo": 8, "mas": 5}, acciones=[
    A.tras(1, 4, "cerrar_nornas"), A.tras(3, 4, "abrir_nornas"), A.tras(4, 4, "cerrar_nornas"), A.tras(7, 4, "abrir_nornas")])

_NADIE = {x: [F] for x in ("midgard", "nidavellir", "internet_1", "internet_2", "dns_midgard")}
#: Nadie contesta a nada, como con el switch apagado.
A.caso("todos_callan", _NADIE, patron_nornas="FFFF", conf=A.conf(**EN_NORNAS), ips=[], fin={"ciclo": 4, "mas": 5},
       nornas=dict(APARTE, escucha=False))
#: Igual, pero Nornas acepta la conexión y no contesta al resumen: se ve el ritmo del resumen y el del sondeo por separado.
A.caso("nornas_se_cuelga", _NADIE, patron_nornas="BBBB", fin={"ciclo": 4, "mas": 5},
       nornas={"ip": A.MIDGARD, "puerto": A.PUERTO, "respuestas": [A.r(colgar=True)]})
#: Sin cable: cada envío falla al instante. A los 34 s vuelve.
A.caso("sin_ruta", sin_ruta=True, conf=A.conf(**EN_NORNAS), ips=[], nornas=dict(APARTE, escucha=False), tope=65,
       acciones=[A.en(34, "poner_ruta")])

_CASI = {"tras": 1.6}
_TARDE = {"tras": 2.6}
A.caso("responden_en_1600_ms", dict({x: [_CASI] for x in _NADIE}, dns_midgard=[dict(_CASI, modo="normal")]),
       fin={"ciclo": 2, "mas": 5})
A.caso("responden_en_2600_ms", dict({x: [_TARDE] for x in _NADIE}, dns_midgard=[dict(_TARDE, modo="normal")]),
       fin={"ciclo": 3, "mas": 5})
A.caso("latencias", {"midgard": [B, {"tras": 0.9}, {"tras": 0.3}], "nidavellir": [{"tras": 0.6}, B, {"tras": 1.2}],
                     "dns_midgard": [{"tras": 0.5, "modo": "normal"}, "normal", {"tras": 1.0, "modo": "normal"}]},
       fin={"ciclo": 3, "mas": 5})
A.caso("respuestas_que_no_valen", {"midgard": ["otro_origen"], "nidavellir": ["otro_id"], "internet_1": ["vieja"],
                                   "internet_2": ["inalcanzable"], "dns_midgard": ["nxdomain"]}, fin={"ciclo": 3, "mas": 5})
A.caso("ajenas_y_despues_la_buena", {x: ["ajenas_y_buena"] for x in _NADIE}, fin={"ciclo": 2, "mas": 5})
#: El kernel no deja hacer ping sin privilegios (net.ipv4.ping_group_range).
A.caso("sin_permiso_de_ping", ping_group_range="1 0", fin={"ciclo": 3, "mas": 5})

#: Nadie lee el registro y su tubería se llena, como con journald atascado. Tras el ciclo 1 desaparece nidavellir, así que el
#: siguiente ciclo tiene algo que registrar y se queda esperando. Se vuelve a leer 49 s después del último sondeo.
A.caso("sondeo_bloqueado", tapable=True, tope=85, fin={"tras_destapar": 5}, acciones=[
    A.tras(1, 4, "poner", fichero="vanaheimd.conf", f=A.conf("nidavellir")), A.tras(1, 4.5, "tapar"),
    {"cuando": {"callado": 49}, "hacer": "destapar"}])

IPS = {"midgard": A.MIDGARD, "nidavellir": A.NIDAVELLIR, "internet_1": A.INTERNET_1, "internet_2": A.INTERNET_2}


class L10_Guiones(A.CasoBinario):

    def test_l11_cada_destino_por_su_cuenta(self):
        res = self.seguir_guion("completo")
        self.sin_huecos(res)
        for destino, ip in IPS.items():
            self.exigir_ritmo(res, res.envios("ping", ip), A.CICLO_S, "ping a " + destino)
            self.assertEqual(len(res.envios("ping", ip)), 9, "un solo ping por ciclo a %s.\n%s" % (destino, res.ver()))
        self.exigir_ritmo(res, res.envios("dns", A.MIDGARD), A.CICLO_S, "consulta DNS")
        self.assertEqual(len(res.envios("dns", A.MIDGARD)), 9, "una sola consulta DNS por ciclo.\n" + res.ver())

    def test_l12_nornas_rechaza_la_conexion_y_midgard_sigue(self):
        res = self.seguir_guion("nornas_rechaza")
        self.assertEqual([e for _t, e in res.sondeo["midgard"] if e != "desconocido"], ["arriba"], res.ver())

    def test_l13_respuestas_que_llegan_a_tiempo_y_tarde(self):
        self.seguir_guion("responden_en_1600_ms")
        self.seguir_guion("responden_en_2600_ms")

    def test_l14_la_latencia_es_la_del_ultimo_sondeo_y_en_segundos(self):
        self.seguir_guion("latencias")

    def test_l15_una_respuesta_que_no_es_la_suya_no_vale(self):
        # Otra máquina, otro identificador, la del ping de hace 10 s, «destino inalcanzable» y NXDOMAIN.
        self.seguir_guion("respuestas_que_no_valen")

    def test_l16_una_respuesta_ajena_no_tapa_a_la_buena(self):
        self.seguir_guion("ajenas_y_despues_la_buena")


class L20_Ritmo(A.CasoBinario):

    def a_la_vez(self, res):
        """Todos los sondeos de un ciclo salen juntos, aunque ninguno conteste."""
        for i, t in enumerate(res.ciclos):
            primeros = {x: [h - t for h in res.envios("ping", ip) if 0 <= h - t < 5] for x, ip in IPS.items()}
            primeros["dns_midgard"] = [h - t for h in res.envios("dns", A.MIDGARD) if 0 <= h - t < 5]
            for destino, horas in primeros.items():
                self.assertEqual(len(horas), 1, "%s: un envío en el ciclo %d; se vieron en %s.\n%s" % (destino, i + 1, horas, res.ver()))
                self.assertLess(horas[0], A.A_LA_VEZ_S, "%s salió %.1f s después que el primero del ciclo %d: no van a la vez.\n%s"
                                % (destino, horas[0], i + 1, res.ver()))

    def test_l21_con_todos_caidos_el_ciclo_sigue_en_10_s(self):
        res = self.seguir_guion("todos_callan")
        self.sin_huecos(res)
        self.a_la_vez(res)
        self.exigir_ritmo(res, res.ciclos, A.CICLO_S, "ciclo con todos caídos")
        # Las conexiones a Nornas, del resumen (cada 5 s) y del sondeo (cada 10 s), que nadie contesta.
        horas = [x[0] for x in res.trafico if x[1] == "tcp"]
        grupos = [t for i, t in enumerate(horas) if i == 0 or t - horas[i - 1] > 2.5]
        self.exigir_ritmo(res, grupos, A.CICLO_RESUMEN_S, "intentos de conectar con Nornas")
        for i, t in enumerate(res.ciclos):
            juntas = [h for h in horas if -0.5 <= h - t < 2]
            self.assertEqual(len(juntas), 2, "en el ciclo %d se esperaban 2 conexiones a Nornas, la del sondeo y la del "
                                             "resumen; se vieron %d.\n%s" % (i + 1, len(juntas), res.ver()))

    def test_l22_ni_el_sondeo_retrasa_al_resumen_ni_al_reves(self):
        res = self.seguir_guion("nornas_se_cuelga")
        self.sin_huecos(res)
        self.a_la_vez(res)
        self.exigir_ritmo(res, res.ciclos, A.CICLO_S, "ciclo con Nornas colgado")
        self.exigir_ritmo(res, [p["t"] for p in res.peticiones], A.CICLO_RESUMEN_S, "petición del resumen con todos caídos")
        self.exigir_ritmo(res, res.conexiones(A.MIDGARD, A.PUERTO, con_datos=False), A.CICLO_S, "sondeo de Nornas")

    def test_l23_sin_red_no_acelera_ni_se_queda_atascado(self):
        res = self.servicio("sin_ruta")
        vuelve = res.ciclos[0]
        for destino in A.DESTINOS:
            lineas = [x for x in res.sondeo[destino] if x[1] != "desconocido"]
            esperado = ["caido"] if destino == "nornas" else ["caido", "arriba"]  # Nornas no llega a escuchar
            self.assertEqual([e for _t, e in lineas], esperado, res.ver(destino))
            caido = lineas[0][0] - res.inicio
            self.assertTrue(18.5 <= caido <= 26, "%s: caído a los %.1f s; el tercer sondeo es a los 20.\n%s"
                            % (destino, caido, res.ver(destino)))
            for m in [m for m in res.muestras if m.buena]:
                t = m.t - res.inicio
                if t < 18:
                    self.assertIsNone(m.arriba(destino), "%s a los %.1f s: todavía es desconocido.\n%s" % (destino, t, res.ver(destino)))
                elif 26 < t and m.t < vuelve - 0.5:
                    self.assertEqual((m.arriba(destino), m.rtt(destino)), (0, None), res.ver(destino))
        cpu = max(m.cpu for m in res.muestras if m.cpu is not None)
        self.assertLess(cpu, 2, "gastó %.1f s de CPU sin red: reintenta sin parar.\n%s" % (cpu, res.ver()))

    def test_l24_los_sondeos_de_un_ciclo_salen_juntos_y_el_primero_al_arrancar(self):
        for ident in ("completo", "latencias", "responden_en_1600_ms"):
            with self.subTest(caso=ident):
                res = self.servicio(ident)
                self.a_la_vez(res)
                self.assertLess(res.ciclos[0] - res.inicio, A.ARRANQUE_S, "el primer sondeo tarda.\n" + res.ver())


class L30_Nornas(A.CasoBinario):

    def test_l31_el_sondeo_solo_conecta_y_el_resumen_sigue_aparte(self):
        res = self.seguir_guion("latencias")
        sondeos = res.conexiones(A.MIDGARD, A.PUERTO, con_datos=False)
        self.assertEqual(len(sondeos), 3, "en 3 ciclos, 3 conexiones sin un solo byte; se vieron en %s.\n%s"
                         % (["%.1f" % x for x in sondeos], res.ver()))
        self.exigir_ritmo(res, sondeos, A.CICLO_S, "sondeo de Nornas")
        self.exigir_ritmo(res, [p["t"] for p in res.peticiones], A.CICLO_RESUMEN_S, "petición del resumen")
        self.assertEqual(len(res.conexiones(A.MIDGARD, A.PUERTO, con_datos=True)), len(res.peticiones),
                         "hay conexiones con datos que no son la petición del resumen.\n" + res.ver())


class L40_SinPermiso(A.CasoBinario):

    def test_l41_sin_permiso_de_ping_nada_sale_arriba_y_lo_demas_sigue(self):
        res = self.servicio("sin_permiso_de_ping")
        for destino in IPS:
            self.assertNotIn("arriba", [e for _t, e in res.sondeo[destino]], res.ver(destino))
            for m in res.muestras:
                self.assertIn(m.arriba(destino), (None, 0), "%s sale arriba sin haber contestado.\n%s" % (destino, res.ver(destino)))
        self.seguir(res, "dns_midgard", "BBB")
        self.seguir(res, "nornas", "BBB")


class L50_Bloqueado(A.CasoBinario):

    def test_l51_un_sondeo_bloqueado_mas_de_30_s_deja_de_publicarse_y_vuelve(self):
        res = self.crudo("sondeo_bloqueado")
        self.assertIn("destapar", [x[1] for x in res.hechas], "entorno: el sondeo no se bloqueó con el registro sin leer, así "
                      "que este caso no prueba nada. Hace falta otra forma de bloquearlo: avisa al evaluador.\n" + res.ver())
        res = self.servicio("sondeo_bloqueado")
        tapado, destapado = (next(t for t, q in res.hechas if q == x) for x in ("tapar", "destapar"))
        primero, vuelta = res.ciclos[0], next(t for t in res.ciclos if t > destapado)
        ultimo = max(t for t in res.ciclos if t < destapado)
        seguro = max(primero, ultimo - A.CICLO_S)  # el último que terminó con seguridad: el siguiente pudo quedarse a medias
        siguen = [d for d in A.DESTINOS if d != "nidavellir"]
        lecturas = {"antes": 0, "bloqueado": 0, "vuelta": 0}
        for m in res.muestras:
            if m.t < primero + A.ASENTADO_S:
                continue
            self.assertTrue(m.buena, "/metrics dejó de responder en %.1f s, con el sondeo bloqueado desde %.1f.\n%s"
                            % (m.t, tapado, res.ver()))
            self.assertIsNotNone(m.edad, "falta la antigüedad del resumen en %.1f s.\n%s" % (m.t, res.ver()))
            for d in siguen:
                visto = (m.arriba(d), m.rtt(d) is not None)
                if m.t + m.dt <= seguro + 20:
                    self.assertEqual(visto, (1, True), "%s: a los %.1f s de su último sondeo todavía se publica.\n%s"
                                     % (d, m.t - seguro, res.ver(d)))
                    lecturas["antes"] += 1
                elif ultimo + 45 <= m.t and m.t + m.dt < destapado:
                    self.assertEqual(visto, (None, False), "%s: a los %.1f s de su último sondeo no se publica nada; el tope son "
                                     "%d.\n%s" % (d, m.t - ultimo, A.BLOQUEADO_S, res.ver(d)))
                    lecturas["bloqueado"] += 1
                elif m.t >= vuelta + A.ASENTADO_S:
                    self.assertEqual(visto, (1, True), "%s: vuelve el sondeo y no vuelven sus series.\n%s" % (d, res.ver(d)))
                    lecturas["vuelta"] += 1
        self.assertTrue(all(lecturas.values()), "entorno: faltan lecturas de alguna fase: %s.\n%s" % (lecturas, res.ver()))
        self.exigir_ritmo(res, [p["t"] for p in res.peticiones], A.CICLO_RESUMEN_S, "petición del resumen con el sondeo bloqueado")


if __name__ == "__main__":
    unittest.main()

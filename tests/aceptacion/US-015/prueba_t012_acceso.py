"""T-012 (HIG-287) · ADR-0002: quién entra en el socket de estado, con qué permisos y qué pasa si no se puede abrir.

Oráculo: ADR-0002, punto 2 (0660, vanaheim-lectura, SO_PEERCRED) y «Quién entra» y «Si el socket no se puede abrir» del punto 5;
contratos/metricas.md. Lo que decidió el evaluador (la línea del registro, el reintento) está en el README.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t012 as A  # noqa: E402

T10, T11 = A.T10, A.T11
S = A.SUSCRIBIR

# --- quién entra
A.caso("quien_entra", 16, acciones=(
    [A.entra(0.5, "vor", "vor"), A.entra(0.6, "jalcala"), A.entra(0.7, "maria", "maria"), A.entra(0.8, "ajeno", "ajeno")]
    + [A.entra(1 + 0.1 * i, n, n) for i, n in enumerate(A.RECHAZADOS)] + [A.http(2, "tras los rechazos")]
    # Los miembros cambian con el servicio en marcha.
    + [A.cuando(6, "escribir", f=A.etc_group("vor,jalcala,intruso")), A.entra(7, "maria ya no", "maria"), A.entra(7.1, "intruso ahora si", "intruso")]))
#: `vor` y `jalcala` son nombres, no números: aquí tienen otros, y el 470 y el 1000 no son de nadie declarado.
A.caso("otros_uid", 5, ficheros=[A.etc_passwd(vor=1470, jalcala=2000), A.etc_group()], acciones=[
    A.entra(0.5, "vor", (1470, 1470, [A.G_LECTURA])), A.entra(0.6, "jalcala", (2000, 2000, [A.G_LECTURA])),
    A.entra(0.7, "470", "vor"), A.entra(0.8, "1000", "jalcala"), A.http(2, "uno de cada")])
#: Un byte que no es UTF-8 en las cuentas, en cada fichero por separado.
RARAS = {"passwd_no_utf8": [A.PASSWD_RARO, A.etc_group()], "group_no_utf8": [A.etc_passwd(), A.GROUP_RARO]}
for _n, _f in RARAS.items():
    A.caso(_n, 7, ficheros=_f, acciones=[A.entra(0.5, "vor", "vor"), A.entra(0.6, "jalcala"), A.entra(0.7, "maria", "maria"),
                                         A.entra(0.8, "intruso", "intruso")])
A.caso("por_que_permisos_pasa", 3, vigilar=True, acciones=[A.entra(1, "vor", "vor")])

# --- abrirlo cuando ya hay algo, o cuando no se puede
#: Se arregla a los 8 s: el reintento tiene que verlo.
_AL_ARREGLARLO = {"fin": {"abierto": 6.5}, "tope": 8 + A.REINTENTO_S + 14}


def caso_que_se_arregla(ident, *arreglo, **mas):
    A.caso(ident, acciones=[T11.en(7.5, "mirar", nombre="antes")] + [T11.en(8, *arreglo[0], **arreglo[1])]
           + [A.entra(0.5, "vor", "vor")], **_AL_ARREGLARLO, **mas)


A.caso("abandonado", 7, antes=[{"que": "abandonado"}], acciones=[A.entra(0.5, "vor", "vor"), A.entra(0.6, "jalcala")])
caso_que_se_arregla("de_otro_proceso", ("matar_otro",), {}, antes=[{"que": "vivo"}])
# Con la carpeta 0775 y su grupo: si no, el kernel ya impediría conectar o borrarlo, y no se vería si el servicio lo intenta.
caso_que_se_arregla("de_otro_dueno", ("borrar_socket",), {}, antes=[{"que": "abandonado", "uid": 991, "gid": A.G_LECTURA}], directorio=0o775)
caso_que_se_arregla("sin_directorio", ("crear_directorio",), {"modo": 0o1775}, directorio=None)
caso_que_se_arregla("sin_permiso", ("crear_directorio",), {"modo": 0o1775}, directorio=0o755)
caso_que_se_arregla("sin_grupo", ("escribir",), {"f": A.etc_group()}, ficheros=[A.etc_passwd(), A.etc_group(quitar=(A.GRUPO,))])
SE_ARREGLAN = ("de_otro_proceso", "de_otro_dueno", "sin_directorio", "sin_permiso", "sin_grupo")
NO_SON_SOCKETS = ("fichero", "directorio", "tuberia", "enlace")
for _n in NO_SON_SOCKETS:
    A.caso("hay_" + _n, {"en": 14}, tope=20, antes=[{"que": _n}])
A.caso("cola_llena", {"en": 14}, tope=20, antes=[{"que": "cola_llena"}])
#: Como si la unidad no diera el grupo vanaheim-lectura: no se le puede poner al socket.
A.caso("sin_poder_poner_el_grupo", {"en": 14}, tope=20, grupos=[], acciones=[T11.en(13, "mirar", nombre="antes")])

# --- `--resumen`
_SOLO_TCP = {"ping": set(), "dns": set(), "tcp": {(T11.MIDGARD, T11.PUERTO)}}
for _n, _antes in (("a_mano", []), ("a_mano_con_uno_abandonado", [{"que": "abandonado"}])):
    A.caso(_n, None, args=["--resumen"], cada=0, tope=12, trafico=_SOLO_TCP, antes=_antes)


class A10_QuienEntra(A.CasoSocket):

    def test_a11_los_miembros_declarados(self):
        res = self.servicio("quien_entra")
        for n in ("vor", "jalcala"):
            self.atendida(res, n)
        self.assertTrue(res.sesiones["maria"].mensajes, res.ver())

    def test_a12_los_demas_no_aunque_los_permisos_los_dejen(self):
        """root, el propio vanaheim, el grupo suplementario sin declarar, el principal, y un uid sin nombre."""
        res = self.servicio("quien_entra")
        for n in A.RECHAZADOS:
            with self.subTest(quien=n):
                self.echada(res, n)
        self.cuenta(res, "tras los rechazos", 1, 2)

    def test_a13_sin_el_grupo_no_deja_ni_conectar(self):
        res = self.servicio("quien_entra")
        self.assertEqual(res.sesiones["ajeno"].error, "PermissionError", "los permisos del socket.\n" + res.ver())

    def test_a14_un_cambio_en_etc_group_vale_para_la_siguiente_conexion(self):
        res = self.servicio("quien_entra")
        self.echada(res, "maria ya no")
        self.atendida(res, "intruso ahora si")

    def test_a15_se_mira_el_nombre_y_no_un_numero_fijo(self):
        res = self.servicio("otros_uid")
        for n in ("vor", "jalcala"):
            self.atendida(res, n)
        for n in ("470", "1000"):
            self.echada(res, n)
        self.cuenta(res, "uno de cada", 1, 1)

    def test_a16_sin_un_momento_con_permisos_de_mas(self):
        res = self.servicio("por_que_permisos_pasa")
        self.atendida(res, "vor")
        self.assertIn([A.os.path.basename(A.SOCKET), A.MODO, A.UID, A.G_LECTURA], res.vigilado, "entorno: el vigilante no vio el socket abierto")
        for nombre, modo, _uid, gid in res.vigilado:
            abierto_a_otros = modo & 0o002 or (modo & 0o020 and gid != A.G_LECTURA)
            self.assertFalse(abierto_a_otros, "mientras se abre, %s pasa por el modo %o con el grupo %d: %s" % (nombre, modo, gid, res.vigilado))

    def test_a17_una_cuenta_que_no_es_utf8_no_deja_fuera_a_los_demas(self):
        for ident in RARAS:
            with self.subTest(caso=ident):
                res = self.servicio(ident)
                for n in ("vor", "jalcala", "maria"):
                    self.atendida(res, n)
                self.echada(res, "intruso")


class A20_Abrir(A.CasoSocket):

    def lo_demas_sigue(self, res):
        self.exigir_ritmo(res, [p["t"] for p in res.peticiones], T11.CICLO_RESUMEN_S, "petición a Nornas")
        self.assertGreaterEqual(len(res.ciclos), 2, res.ver())
        for m in [m for m in res.muestras if res.inicio + 2 < m.t < res.final - 1]:  # al final se para el servicio
            self.assertTrue(m.buena, "/metrics en %.1f s: %s.\n%s" % (m.t, m.error, res.ver()))
            self.assertNotIn(None, self.sesiones_vor(m), "las dos series de vanaheim_sesiones_vor están siempre.\n" + m.texto)

    def test_a21_uno_abandonado_se_sustituye(self):
        res = self.servicio("abandonado")
        self.assertLess(res.abierto - res.inicio, 3, "se sustituye al arrancar.\n" + res.ver())
        self.assertEqual([e for _t, e in res.socket], ["escuchando"], res.ver())
        for n in ("vor", "jalcala"):
            self.atendida(res, n)

    def test_a22_si_no_se_puede_el_servicio_sigue_lo_dice_una_vez_y_reintenta(self):
        for ident in SE_ARREGLAN:
            with self.subTest(caso=ident):
                res = self.crudo(ident)
                if ident in ("de_otro_proceso", "de_otro_dueno"):
                    self.assertEqual(res.mirado["antes"]["hay"], res.previo["hay"], "no era suyo y lo ha tocado.\n" + res.ver())
                self.assertIsNotNone(res.abierto, "no lo reintenta.\n" + res.ver())
                res = self.servicio(ident)
                self.assertEqual([e for _t, e in res.socket], ["sin_socket", "escuchando"], res.ver())
                self.assertLess(res.socket[0][0] - res.inicio, 3, res.ver())
                self.assertLess(res.abierto - res.inicio, 8 + A.REINTENTO_S, res.ver())
                self.atendida(res, "vor")
                self.lo_demas_sigue(res)

    def test_a23_lo_que_no_es_un_socket_no_se_toca(self):
        for n in NO_SON_SOCKETS:
            with self.subTest(hay=n):
                res = self.servicio("hay_" + n, abre=False)
                self.assertEqual((res.mirado["final"]["hay"], res.mirado["final"]["lista"]), (res.previo["hay"], res.previo["lista"]), res.ver())
                self.assertEqual([e for _t, e in res.socket], ["sin_socket"], res.ver())
                self.lo_demas_sigue(res)

    def test_a24_uno_vivo_que_no_da_abasto_tampoco(self):
        """Su dueño vive, pero tiene la cola llena y no acepta: conectar no falla como con uno abandonado."""
        res = self.servicio("cola_llena", abre=False)
        self.assertEqual(res.mirado["final"]["hay"], res.previo["hay"], res.ver())
        self.assertNotIn("escuchando", [e for _t, e in res.socket], res.ver())
        self.lo_demas_sigue(res)

    def test_a25_sin_poder_ponerle_su_grupo_no_queda_abierto(self):
        res = self.servicio("sin_poder_poner_el_grupo", abre=False)
        self.assertEqual([e for _t, e in res.socket], ["sin_socket"], res.ver())
        for momento in ("antes", "final"):
            hay = res.mirado[momento]["hay"]
            self.assertFalse(hay and hay["modo"] & 0o022, "queda un socket con otro grupo y permiso para conectar: %s.\n%s" % (hay, res.ver()))
        self.lo_demas_sigue(res)

    def test_a26_resumen_a_mano_no_toca_el_socket(self):
        for ident in ("a_mano", "a_mano_con_uno_abandonado"):
            with self.subTest(caso=ident):
                res = self.crudo(ident)
                self.assertEqual((res.rc, res.agotado), (0, False), res.ver())
                self.assertEqual((res.mirado["final"]["hay"], res.mirado["final"]["lista"]), (res.previo["hay"], res.previo["lista"]), res.ver())
                self.assertEqual(res.socket, [], res.ver())


if __name__ == "__main__":
    unittest.main()

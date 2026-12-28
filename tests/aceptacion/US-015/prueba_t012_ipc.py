"""T-012 (HIG-287) · THR-027: la conexión de cliente del crate `ipc`, que comprueba quién es el servidor antes de enviar nada.

Oráculo: ADR-0002, punto 2 («El cliente también comprueba al servidor») y tamaños del punto 5; la definición de hecho de T-012; y la
interfaz del README («Crate ipc»), que definió el evaluador.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t012 as A  # noqa: E402

SUSCRIBIR = 'E {"v":1,"tipo":"suscribir"}'
MAX = A.MENSAJE_MAXIMO
RESPUESTA = '{"v":1,"tipo":"estado","ñ":"€"}'.encode()

A.caso_ipc("ipc_bueno", [SUSCRIBIR, "V 2000", "E {}", "S 300"], [("esperar", 0.2), ("mandar", RESPUESTA + b"\n")])

# --- otro en el sitio del servidor. La sonda se queda viva 1,5 s: el corte lo hace el crate, no el fin del proceso.
IMPOSTORES = {"ipc_impostor_acciones": 991, "ipc_impostor_root": 0, "ipc_impostor_vor": 470}
for _n, _uid in IMPOSTORES.items():
    A.caso_ipc(_n, [SUSCRIBIR, "R 300", "S 1500"], [("mandar", RESPUESTA + b"\n")], uid=_uid)
A.caso_ipc("ipc_acciones", [SUSCRIBIR, "S 200"], uid=991, usuario="vanaheim-acciones")
A.caso_ipc("ipc_usuario_que_no_existe", [SUSCRIBIR, "S 1500"], uid=990, usuario="vanaheim-nadie")
A.caso_ipc("ipc_sin_servidor", [SUSCRIBIR], uid=None)

# --- tamaños
A.caso_ipc("ipc_justo", ["R 5000", "R 2000"], [("mandar", b"a" * (MAX - 1) + b"\n" + b"b\n")])
A.caso_ipc("ipc_de_mas", ["R 5000", "S 1500", "R 300"], [("mandar", b"a" * (MAX + 1) + b"\nb\n")])
A.caso_ipc("ipc_sin_fin", ["R 5000", "S 1500", "R 300"], [("mandar", b"a" * 65536)] * 512)
# El resto y otro mensaje van en un solo envío: cuando el cliente corta, el kernel ya los tiene en cola.
A.caso_ipc("ipc_de_mas_en_cola", ["R 5000", "R 300", "R 0", "R 300"],
           [("mandar", b"a" * (MAX - 1000)), ("esperar", 0.5), ("mandar", b"a" * 20000 + b"\notro\n")])
A.caso_ipc("ipc_enviar", ["N %d" % (A.ENTRADA_MAXIMA + 1), "L", "N %d" % (A.ENTRADA_MAXIMA - 1), "S 300"])

# --- mensajes partidos y plazos
A.caso_ipc("ipc_seguidos", ["R 2000", "R 2000", "R 0", "R 2000"], [("esperar", 0.3), ("mandar", b"uno\ndos\ntres\ncu"), ("esperar", 0.5), ("mandar", b"atro\n")])
A.caso_ipc("ipc_plazo", ["R 400", "R 0", "R 3000", "R 0"], [("mandar", b"primera mitad, "), ("esperar", 1.2), ("mandar", b"segunda\n")])
A.caso_ipc("ipc_goteo", ["R 600", "R 600"], [("mandar", b"x"), ("esperar", 0.1)] * 40)

A.caso_ipc("ipc_ya_estaba", ["S 700", "R 0", "R 0", "R 0"], [("mandar", b"a" * 100000 + b"\nb\n")])
A.caso_ipc("ipc_sin_plazo", ["M", "M"], [("esperar", 1.2), ("mandar", b"uno\n"), ("esperar", 0.5), ("cerrar", None)])

# --- el servidor se va
# Sin leer lo que se le envió, como hace vanaheimd con quien no admite: el kernel lo presenta como un error de la conexión.
A.caso_ipc("ipc_cierra_sin_leer", [SUSCRIBIR, "R 3000", "R 300"], [("esperar", 0.7), ("soltar", None)], lee=False)
A.caso_ipc("ipc_cuentas_raras", [SUSCRIBIR, "R 2000"], [("esperar", 0.2), ("mandar", b"uno\n")], ficheros=[A.PASSWD_RARO, A.GROUP_RARO])
A.caso_ipc("ipc_cierra", ["R 2000", "R 2000", "R 300"], [("mandar", b"uno\na medias"), ("esperar", 0.3), ("cerrar", None)])


class I10_Servidor(A.CasoIpc):

    def test_i11_con_el_servidor_esperado_envia_y_recibe(self):
        res = self.sonda("ipc_bueno")
        self.assertEqual([(o, x) for o, _ms, x in res.pasos], [("A", "ok"), ("E", "ok"), ("V", RESPUESTA.decode()), ("E", "ok")], res.ver())
        self.assertEqual(res.recibido, b'{"v":1,"tipo":"suscribir"}\n{}\n', "cada mensaje, tal cual y con su salto de línea.\n" + res.ver())

    def test_i12_con_otro_uid_corta_sin_enviar_ni_un_byte(self):
        for ident in IMPOSTORES:
            with self.subTest(caso=ident):
                res = self.sonda(ident)
                self.assertEqual([(o, x) for o, _ms, x in res.pasos], [("A", "error PermissionDenied")], res.ver())
                self.assertEqual((res.servidor["conexiones"], res.recibido), (1, b""), res.ver())
                self.assertIsNotNone(res.servidor["cierre"], res.ver())
                self.assertLess(res.servidor["cierre"], 1.2, "no corta: la conexión sigue abierta mientras vive el proceso.\n" + res.ver())

    def test_i13_se_puede_pedir_otro_usuario(self):
        res = self.sonda("ipc_acciones")
        self.assertEqual([x for _o, _ms, x in res.pasos], ["ok", "ok"], res.ver())

    def test_i14_sin_usuario_o_sin_servidor_es_un_error(self):
        res = self.sonda("ipc_usuario_que_no_existe")
        self.assertTrue(res.pasos and res.pasos[0][2].startswith("error"), res.ver())
        self.assertEqual(res.recibido, b"", res.ver())
        res = self.sonda("ipc_sin_servidor")
        self.assertEqual([x for _o, _ms, x in res.pasos], ["error NotFound"], res.ver())

    def test_i15_una_cuenta_que_no_es_utf8_no_estorba(self):
        res = self.sonda("ipc_cuentas_raras")
        self.assertEqual([x for _o, _ms, x in res.pasos], ["ok", "ok", A.suma(b"uno")], res.ver())


class I20_Mensajes(A.CasoIpc):

    def test_i21_hasta_512_kib(self):
        res = self.sonda("ipc_justo")
        self.assertEqual([x for _o, _ms, x in res.pasos], ["ok", A.suma(b"a" * (MAX - 1)), A.suma(b"b")], res.ver())

    def test_i22_con_mas_corta(self):
        for ident in ("ipc_de_mas", "ipc_sin_fin"):
            with self.subTest(caso=ident):
                res = self.sonda(ident)
                self.assertEqual(res.pasos[1][2], "error InvalidData", res.ver())
                self.assertTrue(res.pasos[2][2].startswith("error"), "después de cortar no se recibe nada más.\n" + res.ver())
                self.assertIsNotNone(res.servidor["cierre"], res.ver())
                self.assertLess(res.servidor["cierre"], 1.4, "no corta la conexión.\n" + res.ver())
                self.assertLess(res.servidor["enviados"], 2 * MAX, "sigue leyendo después del límite")

    def test_i23_no_envia_lo_que_no_cabe_ni_dos_mensajes_en_uno(self):
        res = self.sonda("ipc_enviar")
        self.assertEqual([x for _o, _ms, x in res.pasos], ["ok", "error InvalidInput", "error InvalidInput", "ok"], res.ver())
        self.assertEqual(res.recibido, b"x" * (A.ENTRADA_MAXIMA - 1) + b"\n", "de lo rechazado no sale nada, y la conexión sigue")

    def test_i24_varios_en_un_envio_y_uno_partido(self):
        res = self.sonda("ipc_seguidos")
        self.assertEqual([x for _o, _ms, x in res.pasos], ["ok"] + [A.suma(x) for x in (b"uno", b"dos", b"tres", b"cuatro")], res.ver())

    def test_i25_el_plazo_es_total_y_no_pierde_lo_que_ya_llego(self):
        res = self.sonda("ipc_plazo")
        self.assertEqual([x for _o, _ms, x in res.pasos],
                         ["ok", "error TimedOut", "error TimedOut", A.suma(b"primera mitad, segunda"), "error TimedOut"], res.ver())
        self.assertTrue(300 <= res.pasos[1][1] <= 900 and res.pasos[2][1] <= 200, "plazos de 400 y 0 ms.\n" + res.ver())
        res = self.sonda("ipc_goteo")
        for _o, ms, x in res.pasos[1:]:
            self.assertEqual(x, "error TimedOut", res.ver())
            self.assertTrue(500 <= ms <= 1200, "el plazo es para el mensaje entero, no para cada trozo.\n" + res.ver())

    def test_i26_si_el_servidor_se_va_se_dice_y_lo_que_quedo_a_medias_no_es_un_mensaje(self):
        res = self.sonda("ipc_cierra")
        self.assertEqual([x for _o, _ms, x in res.pasos[:3]], ["ok", A.suma(b"uno"), "error UnexpectedEof"], res.ver())
        self.assertTrue(res.pasos[3][2].startswith("error"), res.ver())

    def test_i27_que_el_servidor_cierre_sin_leer_es_un_cierre(self):
        """Es lo que ve la novena sesión, y quien no está declarado."""
        res = self.sonda("ipc_cierra_sin_leer")
        self.assertEqual([x for _o, _ms, x in res.pasos[:3]], ["ok", "ok", "error UnexpectedEof"], res.ver())
        self.assertTrue(res.pasos[3][2].startswith("error"), res.ver())

    def test_i28_con_plazo_cero_sale_entero_lo_que_ya_llego(self):
        res = self.sonda("ipc_ya_estaba")
        self.assertEqual(res.servidor["enviados"], 100003, "entorno: el mensaje no cabía en la cola del kernel.\n" + res.ver())
        self.assertEqual([x for _o, _ms, x in res.pasos], ["ok", A.suma(b"a" * 100000), A.suma(b"b"), "error TimedOut"], res.ver())
        self.assertLess(res.pasos[3][1], 200, "con plazo cero no se espera.\n" + res.ver())

    def test_i29_despues_de_cortar_no_se_entrega_lo_que_quedaba_en_cola(self):
        res = self.sonda("ipc_de_mas_en_cola")
        self.assertEqual(res.servidor["enviados"], MAX - 1000 + 20006, "entorno: el segundo envío no llegó entero a la cola.\n" + res.ver())
        self.assertEqual(res.pasos[1][2], "error InvalidData", res.ver())
        self.assertEqual([x for _o, _ms, x in res.pasos[2:] if not x.startswith("error")], [],
                         "entrega el resto del mensaje rechazado, o el siguiente.\n" + res.ver())

    def test_i30_el_plazo_mas_largo_espera(self):
        res = self.sonda("ipc_sin_plazo")
        self.assertEqual([x for _o, _ms, x in res.pasos], ["ok", "uno", "error UnexpectedEof"], res.ver())
        self.assertGreater(res.pasos[1][1], 900, "no espera a que llegue.\n" + res.ver())


if __name__ == "__main__":
    unittest.main()

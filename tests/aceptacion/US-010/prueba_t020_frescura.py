"""T-020 (HIG-291) · con quién habla y qué dice cuando deja de saber: vanaheimd parado, reiniciado, mudo, lento o de otro.

Oráculo: X1 de T-020, reglas 1 y 3; ADR-0002, punto 5 («Lo que le toca a Vör»); THR-027; AC-153.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t020 as A  # noqa: E402
from apoyo_t020 import (ARRANCA, esperar, fijo, foto, inc, lanzar, mensaje, orden, paso, resumen, servidor, teclas,  # noqa: E402
                        ver)

TITULO = "WAN 02 degradada"
VIEJO = mensaje("DEGRADADA", inc("wan2", "warning", TITULO))
NUEVO = mensaje("CRITICA", inc("wan1", "critical", "WAN 01 caída"))
NORMAL = mensaje("NORMAL")
PARA = paso("parar_servidor")

# Un mensaje y silencio, con el socket abierto. Las conexiones siguientes callan hasta que se les dice.
CALLADO = A.caso("callado", [ARRANCA, lanzar(), ver(TITULO), foto("fresco"), ver("SIN DATOS", 14), foto("viejo"), esperar(6), foto("mas-viejo"),
                             orden("vuelve"), ver("CRITICA", 14), foto("vuelto")],
                 servidor(fijo(VIEJO), [["leer"], ["orden", "vuelve"], ["mandar", NUEVO], ["esperar", 4], ["cada", NUEVO, 4]]))
# Cada 8 s: por debajo de los 10 s nunca es viejo.
LENTO = A.caso("lento", [ARRANCA, lanzar(), ver(TITULO), esperar(19)], servidor(fijo(VIEJO, cada=8)))
# Sin servidor al empezar, y aparece después.
TARDE = A.caso("tarde", [lanzar((80, 24)), ver("SENSORES"), esperar(6.5), foto("nada"), ARRANCA, ver(TITULO, 9), foto("vuelto")],
               servidor(fijo(VIEJO, cada=4)))
# vanaheimd se reinicia: el socket desaparece y vuelve a los 2 s.
REINICIO = A.caso("reinicio", [ARRANCA, lanzar(), ver(TITULO), esperar(1), PARA, esperar(2), paso("servidor", n=1), ver("CRITICA", 10),
                               foto("vuelto")], servidor(fijo(VIEJO)), servidor(fijo(NUEVO, cada=4)))
# Se corta a mitad de un mensaje.
A_MEDIAS = A.caso("a-medias", [ARRANCA, lanzar(), ver(TITULO), esperar(2.5), foto("cortado"), ver("CRITICA", 10), foto("vuelto")],
                  servidor([["leer"], ["mandar", VIEJO], ["esperar", 1], ["medio", NORMAL], ["cerrar"]], fijo(NUEVO, cada=4)))
# Cierra según llega, y contesta una vez y cierra.
ECHADO = A.caso("echado", [ARRANCA, lanzar(), esperar(17), foto("f")], servidor([["cerrar"]]))
FUGAZ = A.caso("fugaz", [ARRANCA, lanzar(), esperar(17), foto("f")], servidor([["leer"], ["mandar", VIEJO], ["cerrar"]]))
# Otro proceso en el sitio del socket: manda un estado bueno sin esperar a nada. Después vuelve el de verdad.
IMPOSTOR = A.caso("impostor", [ARRANCA, lanzar(), ver("SENSORES"), esperar(6), foto("falso"), PARA, paso("servidor", n=1), ver(TITULO, 9),
                               foto("vuelto")], servidor([["mandar", NORMAL], ["cada", NORMAL, 1]], uid=A.UID_AJENO), servidor(fijo(VIEJO, cada=4)))
IMPOSTOR_ROOT = A.caso("impostor-root", [ARRANCA, lanzar(uid=A.UID_JALCALA), ver("SENSORES"), esperar(2), foto("falso")],
                       servidor([["mandar", NORMAL], ["cada", NORMAL, 1]], uid=0))
SIN_CUENTA = A.caso("sin-cuenta", [ARRANCA, lanzar(), ver("SENSORES"), esperar(2), foto("falso")], servidor(fijo(NORMAL)),
                    passwd="root:x:0:0::/:/bin/sh\nvor:x:470:470::/:/bin/sh\n")
# Mensajes sí, pero ninguno que se pueda leer.
BASURA = b'{"v":1,"tipo":"estado"\n'
SOLO_BASURA = A.caso("solo-basura", [ARRANCA, lanzar(), ver("NORMAL"), foto("bien"), ver("SIN DATOS", 14), foto("f")],
                     servidor(fijo(NORMAL, BASURA, cada=2), fijo(BASURA, cada=2)))
# El reloj de pared salta una hora adelante, dos atrás y vuelve.
RELOJ = A.caso("reloj", [ARRANCA, lanzar(reloj=True), ver(TITULO), paso("reloj", s=3600), foto("adelante", calma=1.5), paso("reloj", s=-7200),
                         foto("atras", calma=1.5), ver("SIN DATOS", 14), paso("reloj", s=86400), foto("viejo", calma=1.2), orden("vuelve"),
                         ver("CRITICA", 14), foto("vuelto")],
               servidor(fijo(VIEJO), [["leer"], ["orden", "vuelve"], ["mandar", NUEVO]]))
# Dos a la vez: uno se cierra con `q`, y al otro no le pasa nada.
DOS = A.caso("dos", [ARRANCA, lanzar(en="a"), lanzar((80, 24), en="b", uid=A.UID_JALCALA, argv0="vor"), ver(TITULO, en="a"), ver(TITULO, en="b"),
                     foto("suya", en="b"), teclas(b"q", en="b"), paso("fin", plazo=3, en="b"), orden("sigue"), ver("CRITICA", en="a"), foto("f")],
             servidor([["leer"], ["mandar", VIEJO], ["orden", "sigue"], ["mandar", NUEVO]]))
# Silencio, y alguien pulsando teclas todo el rato: antes de los 10 s, en el cambio y después.
SIN_EFECTO = [b"x", b" ", b"\x1b[A", b"\r", b"\t", b"Q", b"\x1bOP", b"?"]
TECLEANDO = A.caso("tecleando", [ARRANCA, lanzar(), ver(TITULO), teclas(*SIN_EFECTO * 4, pausa=0.4), foto("viejo", calma=0.1),
                                 teclas(*SIN_EFECTO, pausa=0.4), foto("mas-viejo", calma=0.1)], servidor(fijo(VIEJO), [["leer"]]))
# vanaheimd contesta, pero lo que enseña es de hace más de 60 s: Nornas no responde. Después, vuelve.
CADUCADO = mensaje("SIN_DATOS", inc("wan2", "warning", TITULO), edad_s=75, fallo="sin_respuesta", motivo="Nornas no responde",
                   res=resumen("DEGRADADA", incidentes=[inc("wan2", "warning", TITULO)]))
CADUCA = A.caso("caduca", [ARRANCA, lanzar(), foto("fresco", calma=1), orden("caduca"), foto("caducado", calma=0.8), orden("vuelve"),
                           foto("vuelto", calma=0.8)],
                servidor([["leer"], ["mandar", VIEJO], ["orden", "caduca"], ["mandar", CADUCADO], ["orden", "vuelve"], ["mandar", VIEJO]]))


class F_Frescura(A.ConVor):

    def edad(self, res, f, m):
        """Regla 3: SIN DATOS y «hace N s», contados desde el último mensaje."""
        self.dice(f, "SIN_DATOS", res)
        x = A.RE_HACE.search(f.cabecera)
        self.assertIsNotNone(x, "la cabecera no dice «hace N s».\n%s" % f)
        self.assertLessEqual(abs(int(x.group(1)) + 0.5 - (f.t - res.enviado(m))), 1.7, "la antigüedad es la del último mensaje, enviado en "
                             "%.1f; la foto es de %.1f.\n%s" % (res.enviado(m), f.t, f))
        return int(x.group(1))

    def atenuado(self, fresco, viejo):
        """Las WAN, con incidente o sin él, y su título: cada carácter con otro estilo."""
        for texto in ("wan1", "wan2", TITULO):
            a, b = fresco.estilos("RED", texto), viejo.estilos("RED", texto)
            self.assertTrue(a and b, "«%s» no está en una línea del bloque.\n%s" % (texto, viejo))
            self.assertTrue(all(x != y for x, y in zip(a, b)), "«%s» se ve igual que si fuera actual.\n%s" % (texto, viejo))

    def separadas(self, res, maximo=A.SEPARACION_S[1]):
        """Un reintento cada 5 s, contados de un intento a otro."""
        t = [c["t"] for c in res.conexiones]
        saltos = [b - a for a, b in zip(t, t[1:])]
        self.assertTrue(saltos, "no lo vuelve a intentar.\n" + res.ver())
        self.assertTrue(all(A.SEPARACION_S[0] <= x <= maximo for x in saltos),
                        "un reintento cada 5 s; se vio %s.\n%s" % (["%.1f" % x for x in saltos], res.ver()))

    def de_una_en_una(self, res):
        """vanaheimd admite 8 sesiones por usuario: no se deja abierta la anterior."""
        for a, b in zip(res.conexiones, res.conexiones[1:]):
            self.assertTrue(a["fin"] is not None and a["fin"] <= b["t"] + 0.5, "deja abierta la conexión anterior.\n" + res.ver())

    def test_f11_mas_de_10_s_sin_mensajes(self):
        res = self.caso(CALLADO)
        t0 = res.enviado(VIEJO)
        cambio = res.a.primera(A.con_estado("SIN DATOS"), t0 + A.PRONTO_S)
        self.assertIsNotNone(cambio, "sigue enseñando un estado que ya no sabe.\n" + res.ver())
        self.assertTrue(A.VIGENCIA_S - 0.2 <= cambio - t0 <= A.VIGENCIA_S + 2.5, "SIN DATOS a los %.1f s.\n%s" % (cambio - t0, res.ver()))
        a, b = self.edad(res, self.foto(res, "viejo"), VIEJO), self.edad(res, self.foto(res, "mas-viejo"), VIEJO)
        self.assertGreater(b, a + 3, "la antigüedad tiene que ir creciendo")
        desde, hasta = (res.a.marcas[x][0] for x in ("viejo", "mas-viejo"))
        cambios = [desde] + [v.t for v in res.a.vistas if desde < v.t < hasta] + [hasta]
        self.assertLess(max(y - x for x, y in zip(cambios, cambios[1:])), 2.5, "la antigüedad se queda parada.\n" + res.ver())

    def test_f12_lo_ultimo_que_supo_atenuado(self):
        """Sigue a la vista con otro estilo, y al volver los datos recupera el suyo."""
        res = self.caso(CALLADO)
        fresco, viejo = self.foto(res, "fresco"), self.foto(res, "viejo")
        self.marcada(viejo, "wan2", TITULO, res)
        self.atenuado(fresco, viejo)
        vuelto = self.foto(res, "vuelto")
        self.dice(vuelto, "CRITICA", res)
        self.assertEqual(vuelto.estilos("RED", "wan2"), self.foto(self.caso(REINICIO), "vuelto").estilos("RED", "wan2"),
                         "sigue atenuado con datos nuevos.\n%s" % vuelto)
        self.assertNotIn(TITULO, vuelto.texto)

    def test_f13_vuelve_a_conectar_con_quien_calla(self):
        res = self.caso(CALLADO)
        self.assertGreaterEqual(len(res.conexiones), 2, "no se reconecta.\n" + res.ver())
        primera = res.conexiones[1]["t"] - res.enviado(VIEJO)
        self.assertTrue(A.VIGENCIA_S - 0.2 <= primera <= A.VIGENCIA_S + A.SEPARACION_S[1], "se reconecta a los %.1f s.\n%s" % (primera, res.ver()))
        t = [c["t"] for c in res.conexiones[1:]]
        self.assertTrue(all(A.SEPARACION_S[0] <= b - a <= A.SEPARACION_MUDO_S for a, b in zip(t, t[1:])), res.ver())
        self.de_una_en_una(res)

    def test_f14_un_mensaje_cada_8_s_no_es_viejo(self):
        res = self.caso(LENTO)
        malas = [v for v in res.a.vistas if v.t > res.enviado(VIEJO) + A.PRONTO_S and v.completa() and v.estados() != ["DEGRADADA"]]
        self.assertEqual([str(x) for x in malas[:1]], [], "SIN DATOS antes de los 10 s.\n" + res.ver())
        self.assertEqual(len(res.conexiones), 1, "corta una conexión que va bien.\n" + res.ver())

    def test_f15_arranca_sin_vanaheimd_y_se_recupera(self):
        res = self.caso(TARDE)
        f = self.foto(res, "nada")
        self.dice(f, "SIN_DATOS", res)
        self.assertEqual(f.estados(), ["SIN DATOS"])
        self.dice(self.foto(res, "vuelto"), "DEGRADADA", res)
        aparece = res.a.primera(A.con_estado("DEGRADADA"))
        self.assertLess(aparece - res.conexiones[0]["t"], A.PRONTO_S, res.ver())
        # Cuándo se abrió el socket: justo después de la foto.
        self.assertLess(aparece - f.t, A.REINTENTO_S + A.PRONTO_S + 0.5, "tarda en darse cuenta de que ha vuelto.\n" + res.ver())

    def test_f16_un_reinicio_corto_no_se_nota(self):
        """El último mensaje sigue siendo de hace menos de 10 s: ni SIN DATOS ni pantalla vacía."""
        for ident in (REINICIO, A_MEDIAS):
            with self.subTest(ident):
                res = self.caso(ident)
                t0, t1 = res.enviado(VIEJO), res.enviado(NUEVO)
                self.assertIsNotNone(t1, "no se reconecta.\n" + res.ver())
                self.assertLess(t1 - t0, 9, "tarda en reconectarse.\n" + res.ver())
                for v in res.a.vistas:
                    if v.t > t0 + A.PRONTO_S and v.completa():
                        self.assertIn(v.estados(), (["DEGRADADA"], ["CRITICA"]), "en %.1f s.\n%s\n%s" % (v.t, v, res.ver()))
                self.dice(self.foto(res, "vuelto"), "CRITICA", res)
        self.marcada(self.foto(self.caso(A_MEDIAS), "cortado"), "wan2", TITULO, self.caso(A_MEDIAS))

    def test_f17_un_reintento_cada_5_s(self):
        """Aunque el servidor cierre según llega, o conteste y cierre: sin espera, cada Vör serían miles de conexiones."""
        for ident, estado in ((ECHADO, "SIN_DATOS"), (FUGAZ, "DEGRADADA")):
            with self.subTest(ident):
                res = self.caso(ident)
                self.separadas(res)
                self.assertGreaterEqual(len(res.conexiones), 3, res.ver())
                self.dice(self.foto(res, "f"), estado, res)

    def test_f18_un_impostor_no_recibe_ni_ensena_nada(self):
        """THR-027: el socket es de otro usuario, aunque sea root."""
        for ident in (IMPOSTOR, IMPOSTOR_ROOT, SIN_CUENTA):
            with self.subTest(ident):
                res = self.caso(ident)
                falsas = [c for c in res.conexiones if ident == SIN_CUENTA or c["t"] <= res.a.marcas["falso"][0]]
                self.assertTrue(falsas or ident == SIN_CUENTA, res.ver())
                self.assertEqual({c["recibido"] for c in falsas} - {b""}, set(), "envía algo a quien no es vanaheimd.\n" + res.ver())
                self.assertFalse(any("NORMAL" in v.texto for v in res.a.vistas), "enseña lo que manda un impostor.\n" + res.ver())
                self.dice(self.foto(res, "falso"), "SIN_DATOS", res)
        res = self.caso(IMPOSTOR)
        self.dice(self.foto(res, "vuelto"), "DEGRADADA", res)

    def test_f19_lo_ilegible_no_cuenta_como_dato(self):
        """Decisión del evaluador: con 10 s de mensajes que no se pueden leer, lo último que se entendió ya es viejo."""
        res = self.caso(SOLO_BASURA)
        self.dice(self.foto(res, "bien"), "NORMAL", res)
        cambio = res.a.primera(A.con_estado("SIN DATOS"), res.enviado(NORMAL) + A.PRONTO_S)
        self.assertIsNotNone(cambio, "sigue diciendo NORMAL.\n" + res.ver())
        self.assertLessEqual(cambio - res.enviado(NORMAL), A.VIGENCIA_S + 2.5, res.ver())
        self.dice(self.foto(res, "f"), "SIN_DATOS", res)

    def test_f20_el_reloj_de_pared_no_cuenta(self):
        res = self.caso(RELOJ)
        for nombre in ("adelante", "atras"):
            self.dice(self.foto(res, nombre), "DEGRADADA", res)
        self.edad(res, self.foto(res, "viejo"), VIEJO)
        self.dice(self.foto(res, "vuelto"), "CRITICA", res)

    def test_f21_dos_a_la_vez(self):
        """AC-153."""
        res = self.caso(DOS)
        a, b = res.vors["a"], res.vors["b"]
        self.assertEqual(b.rc, 0, res.ver())
        self.dice(self.foto(res, "suya", en="b"), "DEGRADADA", res)
        self.assertLess(b.fin, a.marcas["f"][0])
        self.dice(self.foto(res, "f"), "CRITICA", res)
        self.assertEqual(len(res.conexiones), 2, res.ver())

    def test_f22_las_teclas_no_rejuvenecen_el_dato(self):
        """Reglas 3 y 7: con teclas cada 0,4 s, SIN DATOS llega igual a los 10 s, no se va y la antigüedad es la del mensaje."""
        res = self.caso(TECLEANDO)
        t0 = res.enviado(VIEJO)
        cambio = res.a.primera(A.con_estado("SIN DATOS"), t0 + A.PRONTO_S)
        self.assertIsNotNone(cambio, "con teclas, un dato viejo pasa por actual.\n" + res.ver())
        self.assertTrue(A.VIGENCIA_S - 0.2 <= cambio - t0 <= A.VIGENCIA_S + 2.5, "SIN DATOS a los %.1f s.\n%s" % (cambio - t0, res.ver()))
        for v in res.a.vistas:
            if v.t > cambio and v.completa():
                self.edad(res, v, VIEJO)
        self.assertGreater(self.edad(res, self.foto(res, "mas-viejo"), VIEJO), self.edad(res, self.foto(res, "viejo"), VIEJO))

    def test_f23_un_resumen_viejo_tambien_va_atenuado(self):
        """ADR-0002, punto 5: vanaheimd contesta, la cabecera es SIN DATOS y el resumen es de hace más de 60 s."""
        res = self.caso(CADUCA)
        fresco, viejo, vuelto = (self.foto(res, x) for x in ("fresco", "caducado", "vuelto"))
        self.dice(viejo, "SIN_DATOS", res)
        self.marcada(viejo, "wan2", TITULO, res)
        self.atenuado(fresco, viejo)
        for texto in ("wan1", "wan2", TITULO):
            self.assertEqual(vuelto.estilos("RED", texto), fresco.estilos("RED", texto), "sigue atenuado con datos nuevos.\n%s" % vuelto)


if __name__ == "__main__":
    unittest.main()

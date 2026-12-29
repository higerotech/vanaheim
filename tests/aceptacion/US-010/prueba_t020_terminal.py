"""T-020 (HIG-291) · teclas, señales, fallos y tamaños: qué hace Vör y cómo deja la terminal.

Oráculo: X1 de T-020, reglas 1, 7 y 8; AC-107 y AC-114; ADR-0003, punto 2 (`vor` es una shell de login).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t020 as A  # noqa: E402
from apoyo_t020 import (ARRANCA, CONSOLA, esperar, fijo, foto, inc, lanzar, mensaje, orden, paso, servidor, tam, teclas, ver)  # noqa: E402

TITULO = "WAN 02 degradada"
VISTO = mensaje("DEGRADADA", inc("wan2", "warning", TITULO))
NUEVO = mensaje("CRITICA", inc("wan1", "critical", "WAN 01 caída"))
MANDA = servidor(fijo(VISTO, cada=4))
FIN = paso("fin", plazo=6)
CTRL_C = b"\x03"


def senal(nombre, en="a"):
    return paso("senal", nombre=nombre, en=en)


# --- t11: salir, en cada situación
SITUACIONES = {
    "con-datos": ([ARRANCA], [ver(TITULO)], MANDA), "sin-servidor": ([], [ver("SENSORES"), esperar(0.5)], None),
    "saturado": ([ARRANCA], [ver("SENSORES"), esperar(0.7)], servidor(cola_llena=True)),
    "a-medias": ([ARRANCA], [ver("SENSORES"), esperar(1)], servidor([["leer"], ["medio", VISTO]])),
}
SALIDAS = {"q": teclas(b"q"), "ctrl-c": teclas(CTRL_C), "TERM": senal("TERM"), "HUP": senal("HUP"), "INT": senal("INT")}
for _s, (_antes, _luego, _servidor) in SITUACIONES.items():
    for _n, _p in SALIDAS.items():
        A.caso("salir-%s-%s" % (_s, _n), _antes + [lanzar((100, 30), env=CONSOLA)] + _luego + [foto("antes", calma=0.1), _p, FIN],
               *([_servidor] if _servidor else []))

# --- t13: una señal mientras arranca
MOMENTOS = [{"al": "termios"}] * 6 + [{"al": "salida"}] + [{"al": "ms", "ms": x} for x in (0, 1, 2, 3, 5, 8, 12, 20, 40, 80)]
ARRANCANDO = [A.caso("arrancando-" + s, [ARRANCA] + [lanzar((100, 30), en="v%d" % i, matar=dict(m, senal=s)) for i, m in enumerate(MOMENTOS)] +
                     [paso("fin", plazo=4, en="v%d" % i) for i in range(len(MOMENTOS))], MANDA) for s in ("TERM", "HUP")]

# --- t14: se corta la sesión
CORTADA = A.caso("cortada", [ARRANCA, lanzar(uid=A.UID_JALCALA, argv0="vor"), ver(TITULO), paso("colgar"), FIN], MANDA)
CORTADA_SIN_DATOS = A.caso("cortada-sin-datos", [lanzar(), ver("SENSORES"), paso("colgar"), FIN])
CORTADA_ATASCADA = A.caso("cortada-atascada", [ARRANCA, lanzar((240, 67)), ver(TITULO), paso("leer", si=False)] +
                          [p for i in range(25) for p in (tam(200 + i, 60), esperar(0.12))] + [paso("colgar"), FIN], MANDA)

# --- t15: falla el propio programa
FALLOS = {"pantalla": mensaje("DEGRADADA", inc("wan2", "warning", "Se rompe " + A.FALLO_PANTALLA)),
          "red": mensaje("DEGRADADA", inc("wan2", "warning", A.FALLO_RED))}
for _n, _m in FALLOS.items():
    A.caso("fallo-" + _n, [ARRANCA, lanzar((100, 30), programa="vor-fallo"), ver(TITULO), foto("antes"), orden("rompe"), FIN],
           servidor([["leer"], ["mandar", VISTO], ["orden", "rompe"], ["mandar", _m]]))

# --- t16: las demás teclas
TODAS = [bytes([x]) for x in range(256) if x not in (0x03, 0x1B, ord("q"))]
SECUENCIAS = [b"\x1b[A", b"\x1b[B", b"\x1b[C", b"\x1b[D", b"\x1bOP", b"\x1b[15~", b"\x1b[24~", b"\x1b[5~", b"\x1b[3~", b"\x1b[Z", b"\x1b[1;5C",
              b"\x1b[200~pegado\x1b[201~", b"\x1b[M !!", b"\x1b[<0;10;5M", b"\x1b[I", "ñÑ€🌳".encode(), b"\x1bx", b"\r\n\t"]
NO_SALEN = [b"Q", b"\x11", b"\x1bq", b"\x1a", b"\x1c", b"\x04", b"\x13", b"c", b"C"]  # Ctrl+Q, Alt+Q, Ctrl+Z, Ctrl+\, Ctrl+D, Ctrl+S…
TECLAS = A.caso("teclas", [ARRANCA, lanzar(), ver(TITULO), foto("antes"), teclas(*NO_SALEN, pausa=0.1), foto("no-salen"),
                           teclas(*SECUENCIAS), foto("secuencias"), teclas(*TODAS, pausa=0.004), teclas(b" "), foto("todas"),
                           orden("sigue"), ver("CRITICA"), foto("despues")],
                servidor([["leer"], ["mandar", VISTO], ["orden", "sigue"], ["mandar", NUEVO]]))
#: Principios de secuencias que no acaban de llegar: Alt+[ en muchas terminales, o un carácter partido.
A_MEDIAS = {"csi": b"\x1b[", "esc": b"\x1b", "utf8": b"\xc3", "raton": b"\x1b[M"}
for _n, _x in A_MEDIAS.items():
    A.caso("tecla-a-medias-" + _n, [ARRANCA, lanzar(), ver(TITULO), teclas(_x), orden("sigue"), ver("CRITICA", 4), foto("f"), tam(80, 24),
                                    foto("otro", calma=1), senal("TERM"), FIN],
           servidor([["leer"], ["mandar", VISTO], ["orden", "sigue"], ["mandar", NUEVO]]))

# --- t17: cambios de tamaño
RARAS = [(1, 1), (300, 1), (1, 200), (2, 2), (500, 200), (0, 0), (3, 50), (80, 3), (10, 10), (120, 30), (119, 29), (40, 0), (0, 40), (5, 1)]
TAMANOS = A.caso("tamanos", [ARRANCA, lanzar(), ver(TITULO)] + [p for c, f in RARAS for p in (tam(c, f), esperar(0.15))] +
                 [tam(20 + 7 * i % 230, 1 + 11 * i % 70) for i in range(60)] + [tam(110, 34), foto("final", calma=1.2)], MANDA)
FRESCA = A.caso("fresca", [ARRANCA, lanzar((110, 34)), ver(TITULO), foto("f")], MANDA)
for _c, _f in ((1, 1), (0, 0), (20, 5)):
    A.caso("nace-%dx%d" % (_c, _f), [ARRANCA, lanzar((_c, _f)), esperar(1.5), tam(110, 34), ver(TITULO), foto("final", calma=0.8)], MANDA)
CHICA = A.caso("muere-chica", [ARRANCA, lanzar(), ver(TITULO), tam(1, 1), esperar(0.5)], MANDA)

# Cambia y vuelve al mismo tamaño antes de que nadie pueda mirar: la terminal ya ha perdido lo que tenía.
IDAS = [(109, 34), (110, 33), (1, 1), (240, 67)]
IDA_Y_VUELTA = A.caso("ida-y-vuelta", [ARRANCA, lanzar((110, 34)), ver(TITULO), esperar(0.3)] +
                      [p for i, (c, f) in enumerate(IDAS * 2) for p in (tam(c, f), tam(110, 34), foto("f%d" % i, calma=1))], MANDA)

# --- t18: una terminal que no lee durante un rato, como un ssh atascado
CAMBIOS = [mensaje("DEGRADADA", inc("wan2", "warning", ("Cambio %d " % i) * 20)) for i in range(40)] + [NUEVO]
ATASCADA = A.caso("atascada", [ARRANCA, lanzar((240, 67)), ver(TITULO), paso("leer", si=False), orden("sigue")] +
                  [p for i in range(25) for p in (tam(240 - i % 2, 67), esperar(0.12))] + [esperar(1), paso("leer", si=True), ver("CRITICA", 5),
                                                                                           foto("f", calma=1)],
                  servidor([["leer"], ["mandar", VISTO], ["orden", "sigue"], ["todos", CAMBIOS, 0.08]]))

# --- t22, t23: la terminal llena de verdad, y nadie que lea ni que cuelgue. Con algo nuevo que pintar y en reposo; y detenida, como la
# consola con Bloq Despl, que ni tirando lo pendiente deja escribir.
LLENA, DETENIDA = paso("llenar", detener=False), paso("llenar", detener=True)
for _n, _p in SALIDAS.items():
    for _k, _l in (("llena", LLENA), ("detenida", DETENIDA)):
        A.caso("%s-%s" % (_k, _n), [ARRANCA, lanzar((100, 30)), ver(TITULO), foto("antes"), _l, orden("sigue"), esperar(1),
                                    paso("marca", nombre="sale"), _p, FIN],
               servidor([["leer"], ["mandar", VISTO], ["orden", "sigue"], ["mandar", NUEVO]]))
    A.caso("quieta-" + _n, [ARRANCA, lanzar((100, 30)), ver(TITULO), foto("antes"), LLENA, paso("marca", nombre="sale"), _p, FIN], MANDA)
for _n, _m in FALLOS.items():
    for _k, _l in (("llena", LLENA), ("detenida", DETENIDA)):
        A.caso("%s-fallo-%s" % (_k, _n), [ARRANCA, lanzar((100, 30), programa="vor-fallo"), ver(TITULO), foto("antes"), _l, orden("rompe"), FIN],
               servidor([["leer"], ["mandar", VISTO], ["orden", "rompe"], ["mandar", _m]]))

# --- t24: muere la shell que lanzó a Vör, y la de fuera recupera la terminal. No le llega ninguna señal.
HUERFANO = A.caso("huerfano", [ARRANCA, lanzar(uid=A.UID_JALCALA, argv0="vor", capas=True), ver(TITULO), foto("antes"), paso("huerfano"),
                               esperar(0.7), paso("medir", nombre="despues"), paso("fin", plazo=4)], MANDA)
HUERFANO_SIN_DATOS = A.caso("huerfano-sin-datos", [lanzar(uid=A.UID_JALCALA, argv0="vor", capas=True), ver("SENSORES"), foto("antes"),
                                                   paso("huerfano"), esperar(0.7), paso("medir", nombre="despues"), paso("fin", plazo=4)])

# --- t25: lo paran (kill -STOP) y sigue más tarde; mientras, la shell vuelve a sus modos y escribe
PARADO = A.caso("parado", [ARRANCA, lanzar(), ver(TITULO), foto("antes"), senal("STOP"), esperar(0.2),
                           paso("ensuciar", texto=A.b64(b"\r\n[1]+  Stopped   vor\r\n$ fg\r\nvor\r\n")), esperar(0.3), senal("CONT"),
                           foto("sigue", calma=1.2), teclas(b"x"), foto("tecla")], MANDA)

# --- t19: sin terminal
SIN_TERMINAL = {
    "sin-entrada": {"entrada": "nada"}, "entrada-cerrada": {"entrada": "cerrada"}, "sin-salida": {"salida": "tuberia"},
    "sin-nada": {"entrada": "nada", "salida": "tuberia", "errores": "tuberia", "sin_tty": True},
}
for _n, _d in SIN_TERMINAL.items():
    A.caso("no-tty-" + _n, [ARRANCA, lanzar(argv0="vor", despedir=False, **dict({"errores": "tuberia"}, **_d)), paso("fin", plazo=4)], MANDA)

# --- t20: argumentos
ARGUMENTOS = {"orden": ("-c", "touch intruso"), "otra": ("--otra",), "suelta": ("algo",), "version-y-mas": ("--version", "algo")}
for _n, _a in ARGUMENTOS.items():
    A.caso("args-" + _n, [ARRANCA, lanzar(args=_a, errores="tuberia", despedir=False), paso("fin", plazo=4)], MANDA)


class T_Terminal(A.ConVor):

    def test_t11_salir_deja_la_terminal_como_estaba(self):
        """`q`, Ctrl+C, SIGTERM, SIGHUP y SIGINT, con datos, sin servidor, con uno saturado y a mitad de un mensaje."""
        for s in SITUACIONES:
            for n in SALIDAS:
                with self.subTest("%s, %s" % (s, n)):
                    res = self.caso("salir-%s-%s" % (s, n))
                    v = res.a
                    self.assertIn("antes", v.fotos)
                    self.assertTrue(v.fotos["antes"].alternativa, "no usa la pantalla alternativa: pisaría lo que hubiera.\n" + res.ver())
                    self.assertIsNone(v.pidio_salir, "no termina con %s.\n%s" % (n, res.ver()))
                    self.assertLess(v.fin - v.marcas["antes"][0], A.SALIR_S, "tarda en terminar con %s.\n%s" % (n, res.ver()))
                    if n in ("q", "ctrl-c"):
                        self.assertEqual(v.rc, 0, "salir a propósito no es un fallo.\n" + res.ver())

    def test_t13_una_senal_mientras_arranca(self):
        """Justo al cambiar el modo de la terminal, con el primer byte y a los pocos milisegundos."""
        for ident in ARRANCANDO:
            res = self.caso(ident)  # la terminal la mira `_sano` en cada uno
            for i, m in enumerate(MOMENTOS):
                with self.subTest("%s, %s" % (ident, m)):
                    v = res.vors["v%d" % i]
                    self.assertIsNone(v.pidio_salir, "no hace caso de la señal.\n" + v.ver())
                    self.assertLess(v.fin - (v.senal or v.fin), A.SALIR_S, v.ver())

    def test_t14_se_corta_la_sesion(self):
        """La terminal desaparece: el proceso termina, y no se queda dando vueltas."""
        for ident in (CORTADA, CORTADA_SIN_DATOS, CORTADA_ATASCADA):
            with self.subTest(ident):
                v = self.caso(ident).a
                self.assertLess(v.fin - v.marcas["colgar"][0], A.SALIR_S + 1, "sigue vivo sin terminal.\n" + v.ver())

    def test_t15_un_fallo_del_programa(self):
        """Con un pánico en el hilo que dibuja o en el que lee el socket: termina, la terminal queda bien y la causa se puede leer."""
        for n, m in FALLOS.items():
            with self.subTest(n):
                res = self.caso("fallo-" + n, terminales=False)
                v = res.a
                self.assertIsNotNone(res.enviado(m), res.ver())
                self.assertFalse(v.a_la_fuerza or v.pidio_salir, "sigue en marcha con una parte rota.\n" + res.ver())
                self.assertLess(v.fin - res.enviado(m), A.SALIR_S, res.ver())
                self.assertNotEqual(v.rc, 0, "un fallo no es una salida normal.\n" + res.ver())
                self.restaurada(res, v, anade=True)
                self.assertIn("fallo a proposito", "".join(v.final[1]), "la causa no queda a la vista.\n" + res.ver())
                self.assertEqual(v.errores, [], res.ver())

    def test_t16_las_demas_teclas_no_hacen_nada(self):
        res = self.caso(TECLAS)
        antes = self.foto(res, "antes")
        for nombre in ("no-salen", "secuencias", "todas"):
            with self.subTest(nombre):
                self.assertEqual(self.foto(res, nombre).quieta(), antes.quieta(), "una tecla cambia la pantalla.\n" + res.ver())
        self.dice(self.foto(res, "despues"), "CRITICA", res)
        self.assertEqual(len(res.conexiones), 1, res.ver())

    def test_t17_una_secuencia_a_medias_no_congela_la_pantalla(self):
        """Tras Alt+[ o medio carácter siguen llegando los datos, los cambios de tamaño y las señales."""
        for n in A_MEDIAS:
            with self.subTest(n):
                res = self.caso("tecla-a-medias-" + n)
                self.dice(self.foto(res, "f"), "CRITICA", res)
                f = self.foto(res, "otro")
                self.assertNotIn(A.RESIDUO, f.texto, "no se entera del cambio de tamaño.\n%s" % f)
                self.assertIsNone(res.a.pidio_salir, "no hace caso de SIGTERM.\n" + res.ver())

    def test_t18_cualquier_tamano(self):
        """Raros, en ráfaga y de partida. Al volver a uno normal, la pantalla es la misma que si hubiera nacido así."""
        esperada = self.foto(self.caso(FRESCA), "f")
        for ident in (TAMANOS, "nace-1x1", "nace-0x0", "nace-20x5"):
            with self.subTest(ident):
                res = self.caso(ident)
                f = self.foto(res, "final")
                self.assertEqual((f.columnas, f.filas), (110, 34))
                self.assertEqual(f.quieta(), esperada.quieta(), "quedan restos o algo descolocado.\n%s\n%s" % (f, res.ver()))
        self.assertEqual(self.caso(CHICA).a.rc, 0)

    def test_t22_salir_con_la_terminal_llena(self):
        """Regla 8: no puede escribir ni un byte, y aun así termina en su plazo y deja los modos (termios) como estaban."""
        for n in SALIDAS:
            for ident in ("llena-" + n, "detenida-" + n, "quieta-" + n):
                with self.subTest(ident):
                    v = self.llena(ident)
                    self.assertLess(v.fin - v.marcas["sale"][0], A.SALIR_S, "tarda en terminar.\n" + v.ver())

    def test_t23_un_fallo_con_la_terminal_llena(self):
        for n, m in FALLOS.items():
            for k in ("llena", "detenida"):
                with self.subTest("%s, %s" % (n, k)):
                    v = self.llena("%s-fallo-%s" % (k, n))
                    self.assertLess(v.fin - v.caso.enviado(m), A.SALIR_S, "tarda en terminar.\n" + v.ver())
                    self.assertNotEqual(v.rc, 0, v.ver())

    def llena(self, ident):
        """La pantalla se queda a medias, porque nadie la lee; todo lo demás se exige igual."""
        res = self.caso(ident, terminales=False)
        v = res.a
        self.assertIn("antes", v.fotos, res.ver())
        self.assertEqual(v.llena[:1], [True], "entorno: la terminal no estaba llena.\n" + res.ver())
        self.assertFalse(v.a_la_fuerza or v.pidio_salir, "no termina con la terminal llena.\n" + res.ver())
        self.assertEqual(v.despues, v.antes, "los modos de la terminal (termios) no quedan como estaban.\n" + res.ver())
        return v

    def test_t24_se_queda_sin_su_terminal(self):
        """Muere la shell que lo lanzó: nadie le avisa. Termina solo, sin gastar un núcleo, y deja la terminal bien a la de fuera."""
        for ident in (HUERFANO, HUERFANO_SIN_DATOS):
            with self.subTest(ident):
                res = self.caso(ident, terminales=False)
                v = res.a
                self.assertIn("antes", v.fotos, res.ver())
                m = v.muestras["despues"]
                if "error" not in m and m["estado"] != "Z":
                    self.assertLess(m["cpu"] - v.muestras["antes"]["cpu"], 0.2, "da vueltas sin parar.\n" + res.ver())
                self.assertFalse(v.a_la_fuerza or v.pidio_salir, "sigue vivo sin terminal.\n" + res.ver())
                self.assertLess(v.fin - v.marcas["huerfano"][0], A.SALIR_S + 1, "sigue vivo sin terminal.\n" + res.ver())
                self.assertEqual(v.errores, [], res.ver())
                self.restaurada(res, v, anade=True)

    def test_t25_lo_paran_y_sigue(self):
        """Tras SIGSTOP y SIGCONT recupera sus modos y repinta, aunque la shell haya escrito encima; `q` la sigue cerrando (`_sano`)."""
        res = self.caso(PARADO)
        antes = self.foto(res, "antes")
        self.assertEqual(res.a.modos_antes_de_parar, res.a.muestras["antes"]["modos"])
        self.assertNotEqual(res.a.modos_antes_de_parar, res.a.antes, "no estaba en modo raw")
        for nombre in ("sigue", "tecla"):
            f = self.foto(res, nombre)
            self.assertEqual(res.a.muestras[nombre]["modos"], res.a.modos_antes_de_parar, "no recupera los modos.\n" + res.ver())
            self.assertEqual(f.quieta(), antes.quieta(), "no repinta.\n%s\n%s" % (f, res.ver()))
            self.assertEqual(f.cursor, antes.cursor, res.ver())

    def test_t26_ida_y_vuelta_al_mismo_tamano(self):
        """Dos cambios seguidos que acaban en el tamaño de partida: hay que repintar igual."""
        res = self.caso(IDA_Y_VUELTA)
        esperada = self.foto(self.caso(FRESCA), "f")
        for i in range(len(IDAS) * 2):
            with self.subTest("%d, %dx%d" % ((i,) + IDAS[i % len(IDAS)])):
                f = self.foto(res, "f%d" % i)
                self.assertEqual(f.quieta(), esperada.quieta(), "queda sin pintar lo que la terminal perdió.\n%s" % f)

    def test_t19_una_terminal_que_no_lee(self):
        res = self.caso(ATASCADA)
        f = self.foto(res, "f")
        self.dice(f, "CRITICA", res)
        self.assertNotIn(A.RESIDUO, f.texto, "%s" % f)

    def test_t20_sin_terminal_lo_dice_y_termina(self):
        """Decisión del evaluador: si la entrada o la salida no es una terminal, un error en stderr, código distinto de 0 y nada en
        la salida."""
        for n, d in SIN_TERMINAL.items():
            with self.subTest(n):
                res = self.caso("no-tty-" + n, terminales=False)
                v = res.a
                self.assertFalse(v.a_la_fuerza, "se queda esperando.\n" + res.ver())
                self.assertLess(v.fin - v.t, A.SALIR_S, res.ver())
                self.assertGreater(v.rc, 0, res.ver())
                self.assertNotEqual(v.salidas["errores"].strip(), b"", "no dice por qué.\n" + res.ver())
                self.assertNotIn(b"panicked", v.salidas["errores"], res.ver())
                self.assertEqual(v.salidas.get("salida", b""), b"", res.ver())
                self.assertEqual((v.vistas, v.errores), ([], []), res.ver())
                self.restaurada(res, v)

    def test_t21_otros_argumentos(self):
        """`vor` es la shell de una cuenta: `vor -c orden` no ejecuta nada."""
        for n in ARGUMENTOS:
            with self.subTest(n):
                res = self.caso("args-" + n, terminales=False)
                v = res.a
                self.assertFalse(v.a_la_fuerza, "hace como si no los hubiera.\n" + res.ver())
                self.assertGreater(v.rc, 0, res.ver())
                self.assertEqual((v.deja, res.conexiones, len(v.sucesos)), ([], [], 1), "hace algo más que quejarse.\n" + res.ver())
                self.assertNotEqual(v.salidas["errores"].strip(), b"", res.ver())
                self.restaurada(res, v)


if __name__ == "__main__":
    unittest.main()

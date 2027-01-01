"""T-022 (HIG-296) · las horas: la antigüedad de cada incidente, lo que le queda a un silencio y los bloques con datos viejos.

Oráculo: X1 de T-022, reglas 5 y 7; AC-111; ADR-0002, punto 5; decisiones 19 y 23 de T-021.
"""

import calendar
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t022 as C  # noqa: E402
from apoyo_t022 import (ALERTAS, DIA, GRANDE, HORA, NODOS, PEQUENO, RED, SENSORES, VERDE, contador, critico,  # noqa: E402
                        incidente, iso, resumen, silenciada)

A, B = C.A, C.B
serie, marca = B.serie, B.marca
MIN = 60

# --- h11: formas de escribir una hora. (nombre, hace, cómo llega)
FORMAS = [("con-milesimas", 2 * HORA + 5, dict()), ("sin-fraccion", 3 * HORA + 5, dict(fraccion="")), ("con-decimas", 4 * HORA + 5, dict(fraccion=".5")),
          ("nanosegundos", 5 * HORA + 5, dict(fraccion=".123456789")), ("zona-menos", 6 * HORA + 5, dict(zona=-240)), ("zona-mas", 7 * HORA + 5, dict(zona=120, fraccion="")),
          ("media-hora", 8 * HORA + 5, dict(zona=330)), ("cambia-el-dia", 9 * HORA + 5, dict(zona=840)), ("zona-cero", 10 * HORA + 5, dict(zona=0)),
          ("segundos", 12, dict()), ("minutos", 17 * MIN + 5, dict()), ("dias", 6 * DIA + 5, dict())]
HORAS = [incidente(n, "Una hora escrita así", hace=s, desde=iso(s, **f)) for n, s, f in FORMAS]


def epoca(*x):
    return calendar.timegm(x + (0,) * (6 - len(x)))


#: (la hora del resumen, la del incidente): fin de mes, de año, y los febreros de 28 y de 29 días.
FECHAS = [((2027, 3, 1, 1), (2027, 2, 28, 22)), ((2028, 3, 1, 1), (2028, 2, 28, 22)), ((2027, 1, 1, 2), (2026, 12, 31, 21)), ((2026, 11, 1, 4), (2026, 10, 31, 22)),
          ((2027, 5, 1, 6), (2027, 4, 30, 23)), ((2029, 1, 10, 0), (2028, 1, 10, 0)), ((2030, 7, 15, 12), (2030, 7, 14, 4))]
CALENDARIO = []
for _i, (_a, _b) in enumerate(FECHAS):
    _g, _s = epoca(*_a), epoca(*_a) - epoca(*_b)
    CALENDARIO.append((_g, [incidente("fecha", "Cruza el calendario", hace=_s, desde=iso(_s, base=_g)),
                            silenciada("final", "Vence en otra fecha", queda=_s, hasta=iso(-_s, base=_g))]))
FORMATOS = serie("h-formatos", [resumen(HORAS)] + [resumen(c, generado=g) for g, c in CALENDARIO])

# --- h12: horas que no se pueden leer. Van detrás de las que sí, dentro de su gravedad (decisión).
ILEGIBLES = [None, "", "ayer", "2026-13-06T19:16:00.000Z", "2026-12-06T99:99:99Z", "1796585100", "回線回線回線回線回線", "2026-12-06T19:16:0é.000Z", "２０２６-12-06T19:16:00Z",
             "2026-12-06", "-2026-12-06T19:16:00Z", "T", "9" * 200 + "-12-06T19:16:00Z"]
SIN_HORA = [critico("rara-%s" % "abcdefghijklmnop"[i], "No se sabe cuándo", hace=None, desde=x) for i, x in enumerate(ILEGIBLES)]
MALAS_HORAS = serie("h-ilegibles", [resumen(SIN_HORA[i:i + 5] + [critico("legible", "Esta sí se sabe", hace=4 * MIN), incidente("leve", "Tampoco se sabe", hace=None, desde=None),
                                                                 incidente("leve-si", "Hace mucho", hace=30 * DIA)]) for i in range(0, len(SIN_HORA), 5)], libre=True)

# --- h13: empieza después de la hora del resumen
FUTUROS = [critico("casi-ahora", "Un segundo después", hace=-1), critico("pronto", "Minuto y medio después", hace=-90), critico("lejos", "Tres días después", hace=-3 * DIA),
           critico("pasado", "Hace un minuto largo", hace=100)]
FUTURO = serie("h-futuro", [resumen(FUTUROS)])

# --- h14: un resumen sin su hora, o con una imposible
RELOJES = [critico("primero", "El más antiguo", hace=None, desde=iso(5 * HORA)), critico("segundo", "El más nuevo", hace=None, desde=iso(HORA)),
           silenciada("callado", "Con su silencio", queda=None, hasta=iso(-HORA))]
_SIN = resumen(RELOJES[::-1])
del _SIN["generado"]
RAROS = [0, -5, 10 ** 18, 2 ** 64 - 1, -2 ** 63]  # vanaheimd deja pasar cualquier entero de 64 bits
SIN_GENERADO = serie("h-sin-generado", [resumen(RELOJES[::-1], generado=None), _SIN] + [resumen(RELOJES, generado=x) for x in RAROS], libre=True)

# --- h15: el mismo resumen, cada vez más viejo. La edad la dice vanaheimd. (edad_s, si es viejo)
RECIENTES = [incidente("reciente", "Empezó hace nada", hace=30), incidente("de-antes", "Empezó hace rato", hace=50 * MIN),
             silenciada("vence-pronto", "Le queda media hora", queda=30 * MIN), silenciada("vence-tarde", "Le quedan tres horas", queda=3 * HORA)]
EDADES = [(0, False), (25, False), (59, False), (60, False), (61, True), (75, True), (15 * MIN, True), (HORA, True), (5 * HORA, True), (3 * DIA, True)]


def con_edad(r, s):
    """Como lo manda vanaheimd: con más de 60 s, la cabecera es SIN DATOS."""
    return (r, {"edad_s": s, "estado": "DEGRADADA"} if s <= C.RESUMEN_S else
            {"edad_s": s, "estado": "SIN_DATOS", "fallo": "sin_respuesta", "motivo": "Nornas no responde"})


SIN_NADA = resumen([contador("midgard")])
ENVEJECE = [serie("h-envejece-%dx%d" % t, [con_edad(resumen(RECIENTES), s) for s, _v in EDADES] + [con_edad(SIN_NADA, s) for s in (0, 90)] + [con_edad(resumen(RECIENTES), 0)], t)
            for t in (GRANDE, PEQUENO)]
SIN_EDAD = serie("h-sin-edad", [resumen(RECIENTES), (resumen(RECIENTES), {"edad_s": None, "estado": "SIN_DATOS"})], libre=True)


# --- h16 y h17: pasa el tiempo sin que llegue nada, y con el reloj de pared saltando
def callado(ident, mensajes, pasos, **mas):
    pares = [x for i, m in enumerate(mensajes) for x in (["orden", "o%d" % i], ["mandar", A.linea(A.objeto(**dict({"version": marca(i)}, **m)))])]
    # Tras más de 10 s callado, Vör vuelve a conectarse: lo que viene después del primer mensaje le llega también así.
    return A.caso(ident, [A.ARRANCA, A.lanzar(GRANDE, **mas), A.orden("o0"), A.ver(marca(0))] + pasos, A.servidor([["leer"]] + pares, [["leer"]] + pares[2:]), pulso=True)


AL_VUELO = [incidente("reciente", "Empezó hace nada", hace=20), critico("minuto", "Va a hacer un minuto", hace=55), silenciada("vence", "Está a punto", queda=5),
            silenciada("vence-luego", "Aún le queda", queda=40)]
CORRE = callado("h-corre", [{"res": resumen(AL_VUELO), "edad_s": 0}], [A.esperar(8), A.foto("fin")])
CORRE_S = (0.5, 3.5, 7.6)  # los instantes que se miran, desde que se mandó
SALTA = callado("h-salta", [{"res": resumen(AL_VUELO), "edad_s": 0}],
                [A.paso("reloj", s=7200), A.foto("t0", calma=1.3), A.paso("reloj", s=-3 * DIA), A.foto("t1", calma=1.3), A.paso("reloj", s=90 * DIA), A.foto("t2", calma=1.3),
                 A.esperar(8), A.foto("viejo", calma=0.1)], reloj=True)
#: 53 s al llegar, y vanaheimd se retrasa: a los 8 s el resumen ya tiene más de 60, y aún no han pasado los 10 sin mensajes.
LLEGA_CON = 53
SE_PASA = callado("h-se-pasa", [{"res": resumen(RECIENTES), "edad_s": LLEGA_CON}, {"res": resumen(RECIENTES), "edad_s": 0}],
                  [A.esperar(9.6), A.orden("o1"), A.ver(marca(1)), A.foto("vuelto")])
#: 11 s sin mensajes, y el último ya traía un resumen de hace 40.
CALLA = [callado("h-calla-%d" % s, [{"res": resumen(RECIENTES), "edad_s": s}], [A.foto("c0"), A.esperar(11.5), A.foto("viejo", calma=0.1), A.esperar(2), A.foto("mas-viejo", calma=0.1)])
         for s in (0, 40)]
#: Con sitio de menos, y atenuado.
MUCHOS = [critico("srv-%s%s" % (a, b), "Fallo sin más", hace=HORA + i * MIN) for i, (a, b) in enumerate((a, b) for a in "abcd" for b in "abcdefghij")]
APRETADO = serie("h-apretado", [con_edad(resumen(MUCHOS), 0), con_edad(resumen(MUCHOS), 90)], PEQUENO)


class H_Tiempo(C.ConVor):

    def lista(self, ident):
        """Las fotos de una serie en la que cambia la cabecera."""
        res = self.caso(ident)
        return res, [self.foto(res, str(i)) for i in range(sum(1 for m in res.a.marcas if m.isdigit()))]

    def test_h11_la_antiguedad(self):
        """Regla 5: con otra zona horaria, con fracciones o sin ellas, y a caballo de dos meses o de dos años."""
        fotos, res = self.fotos(FORMATOS), self.caso(FORMATOS)
        for i, (f, cosas) in enumerate(zip(fotos, [HORAS] + [c for _g, c in CALENDARIO])):
            lee = self.leer(f, cosas)
            self.ordenadas(lee)
            for c in cosas:
                with self.subTest(c.id, i=i):
                    self.entrada(lee, c, C.pasado(res, i, f))

    def test_h12_una_hora_ilegible(self):
        """Regla 5: «—». Y ni se lleva el mensaje ni pasa delante de otro del que sí se sabe (decisión)."""
        for i, f in enumerate(self.fotos(MALAS_HORAS)):
            cosas = SIN_HORA[5 * i:5 * i + 5] + [critico("legible", "Esta sí se sabe", hace=4 * MIN), incidente("leve", "Tampoco se sabe", hace=None, desde=None),
                                                 incidente("leve-si", "Hace mucho", hace=30 * DIA)]
            lee = self.leer(f, cosas)
            self.assertEqual([c.id for c in lee.vistas if c.hace is not None], ["legible", "leve-si"], "%s" % f)
            self.assertEqual([c.nivel for c in lee.vistas], sorted(c.nivel for c in cosas), "%s" % f)
            self.assertEqual((lee.vistas[0].id, lee.vistas[-1].id), ("legible", "leve"), "la que no se sabe, detrás de las de su gravedad.\n%s" % f)
            for c in cosas:
                with self.subTest(desde=ascii(c.json["desde"])[:40]):
                    self.entrada(lee, c)

    def test_h13_una_hora_futura(self):
        """Decisión: Gjallarhorn va un poco por delante de Nornas. Acaba de empezar: 0 s, y es la más nueva."""
        f, = self.fotos(FUTURO)
        lee = self.leer(f, FUTUROS)
        self.assertEqual(lee.vistas[0].id, "pasado", "%s" % f)
        for c in FUTUROS:
            with self.subTest(c.id):
                self.entrada(lee, c, C.pasado(self.caso(FUTURO), 0, f))
                self.assertNotRegex(lee.textos[c].texto, r"-\s?\d", "%s" % f)

    def test_h14_un_resumen_sin_hora(self):
        """Regla 5: sin la hora del resumen no hay antigüedad ni lo que le queda, y no vale la del Pi. El orden sí se sabe."""
        fotos = self.fotos(SIN_GENERADO)
        for f in fotos[:2]:
            lee = self.leer(f, RELOJES)
            self.assertEqual([c.id for c in lee.vistas], ["primero", "segundo", "callado"], "%s" % f)
            for c in RELOJES:
                self.entrada(lee, c)
        for f in fotos[2:]:  # una hora imposible: ni se cae ni descoloca nada
            self.assertEqual([c.id for c in self.leer(f, RELOJES).vistas], ["primero", "segundo", "callado"], "%s" % f)
            self.sensores(f)

    def test_h15_mensajes_nuevos_con_el_resumen_viejo(self):
        """Regla 5: a la hora del resumen se le suma lo que ha pasado desde entonces, que lo dice `edad_s`."""
        for ident in ENVEJECE:
            res, fotos = self.lista(ident)
            for i, (s, viejo) in enumerate(EDADES):
                with self.subTest(ident, edad_s=s):
                    f = fotos[i]
                    lee = self.leer(f, RECIENTES)
                    a, b = C.pasado(res, i, f)
                    for c in RECIENTES:
                        t = lee.textos[c]
                        self.hora(t, c, (s + a, s + b), t.texto.index(c.id) + len(c.id), "«%s»\n%s" % (t, f))

    def antiguedad_del_titulo(self, f, desde, hasta):
        """Regla 7: «hace N» en los tres; en SENSORES, no. Con `desde` a None, en ninguno."""
        for b in (RED, NODOS, ALERTAS):
            titulo = C.cabecera_de(f, b)
            m = C.RE_HACE.search(titulo)
            if desde is None:
                self.assertIsNone(m, "el resumen es reciente, y %s dice que no: «%s»\n%s" % (b, titulo, f))
            else:
                self.assertIsNotNone(m, "%s no dice de cuándo es: «%s»\n%s" % (b, titulo, f))
                self.assertIsNotNone(C.entre(m.group(), desde, hasta), "%s: el resumen es de hace entre %d y %d s: «%s»\n%s" % (b, desde, hasta, titulo, f))
        self.assertIsNone(C.RE_HACE.search(C.cabecera_de(f, SENSORES)), "SENSORES no sale del resumen.\n%s" % f)
        self.sensores(f)

    @staticmethod
    def dice_de_cuando(f):
        return C.RE_HACE.search(C.cabecera_de(f, RED)) is not None

    def atenuado(self, f, fresca, viejo):
        """Regla 7 y decisión 19 de T-021: con otro estilo y sin ningún color de nivel; o, si es reciente, igual."""
        for b, textos in ((RED, ("wan1", "wan2", "PIA")), (NODOS, B.CASA), (ALERTAS, ("reciente", "de-antes", "Empezó"))):
            if viejo:
                self.assertEqual(C.tonos_de(f, b), set(), "datos viejos, y %s con color.\n%s" % (b, f))
            for x in textos:
                antes, ahora = fresca.estilos(b, x), f.estilos(b, x)
                self.assertTrue(antes and ahora, "«%s» no está en %s.\n%s" % (x, b, f))
                iguales = [p == q for p, q in zip(antes, ahora)]
                self.assertFalse(any(iguales) if viejo else not all(iguales), "«%s» se ve %s si fuera actual.\n%s" % (x, "igual que" if viejo else "distinto que", f))

    def test_h18_un_resumen_viejo(self):
        """Regla 7: con más de 60 s, aunque sigan llegando mensajes. Y al volver, como antes."""
        for ident in ENVEJECE:
            res, fotos = self.lista(ident)
            for i, (s, viejo) in enumerate(EDADES):
                vistas = C.fotogramas(res, i)
                self.assertTrue(vistas, res.ver())
                for v in vistas:
                    with self.subTest(ident, edad_s=s, t=v.t):
                        contado = C.como_mucho(res, i, v)
                        ya = C.ya_viejo(s, v, contado, self.dice_de_cuando)
                        self.assertTrue(ya or not viejo)
                        self.antiguedad_del_titulo(v, *((s, s + contado) if ya else (None, None)))
                        self.atenuado(v, fotos[0], ya)
            n = len(EDADES)
            sin_nada, sin_nada_viejo, vuelto = fotos[n:]
            self.assertEqual(C.frase(sin_nada, ALERTAS, C.SIN_INCIDENTES), {VERDE}, "%s" % sin_nada)
            self.assertEqual(C.frase(sin_nada_viejo, ALERTAS, C.SIN_INCIDENTES), set(), "lo que se supo hace rato no va en verde.\n%s" % sin_nada_viejo)
            self.antiguedad_del_titulo(vuelto, None, None)
            self.atenuado(vuelto, fotos[0], False)

    def test_h18b_sin_saber_la_edad(self):
        """Decisión: un resumen del que no se sabe la edad se da por viejo, y no se inventa cuánto."""
        _res, (fresca, f) = self.lista(SIN_EDAD)
        self.atenuado(f, fresca, True)
        for b in (RED, NODOS, ALERTAS):
            self.assertIsNone(C.RE_HACE.search(C.cabecera_de(f, b)), "se inventa la edad de %s.\n%s" % (b, f))

    def test_h18c_se_hace_viejo_entre_dos_mensajes(self):
        """Regla 7: la edad del resumen sigue corriendo aunque no llegue otro mensaje."""
        res = self.caso(SE_PASA)
        _empieza, mandado = C.mandado(res, 0)
        vistas = C.fotogramas(res)
        self.assertTrue(vistas, res.ver())
        for v in vistas:
            with self.subTest(t=v.t):
                contado = C.como_mucho(res, 0, v)
                ya = C.ya_viejo(LLEGA_CON, v, contado, self.dice_de_cuando)
                self.antiguedad_del_titulo(v, *((LLEGA_CON, LLEGA_CON + contado) if ya else (None, None)))
                self.atenuado(v, vistas[0], ya)
        cambio = next((v.t for v in vistas if self.dice_de_cuando(v)), None)
        self.assertIsNotNone(cambio, "nunca se hace viejo.\n" + res.ver())
        # Antes de los 10 s sin mensajes, que es otra regla. Si el equipo se paró justo entonces, ese rato no cuenta.
        plazo = C.RESUMEN_S + 1 - LLEGA_CON
        self.assertLess(cambio - mandado, plazo + 0.7 + C.frenado(res, mandado + plazo - 0.1, cambio), "tarda en hacerse viejo.\n" + res.ver())
        vuelto = self.foto(res, "vuelto")
        self.antiguedad_del_titulo(vuelto, None, None)

    def test_h19_mas_de_10_s_sin_mensajes(self):
        """Regla 7: y lo que dice el título es la edad de los datos, no la del último mensaje (decisión)."""
        for ident, s in zip(CALLA, (0, 40)):
            with self.subTest(ident):
                res = self.caso(ident)
                fresca = self.foto(res, "c0")
                self.antiguedad_del_titulo(fresca, None, None)
                for nombre in ("viejo", "mas-viejo"):
                    f = self.foto(res, nombre)
                    self.dice(f, "SIN_DATOS", res)
                    a, b = C.lapso_en(res, 0, f.t)
                    self.antiguedad_del_titulo(f, s + a, s + b)
                    self.atenuado(f, fresca, True)

    def test_h16_el_tiempo_corre(self):
        """Regla 5: sin mensajes nuevos la antigüedad crece y al silencio le queda menos, hasta que vence."""
        res = self.caso(CORRE)
        self.foto(res, "fin")
        self.corre(res, [C.mandado(res, 0)[1] + s for s in CORRE_S])

    def test_h17_el_reloj_del_pi_no_cuenta(self):
        """Regla 5: salta dos horas adelante, tres días atrás y tres meses adelante."""
        res = self.caso(SALTA)
        # A los 10 s sin mensajes ya no hay colores: es otra regla.
        self.corre(res, [min(self.foto(res, x).t, C.mandado(res, 0)[0] + A.VIGENCIA_S - 0.5) for x in ("t0", "t1", "t2")])
        f = self.foto(res, "viejo")
        self.antiguedad_del_titulo(f, *C.lapso_en(res, 0, f.t))

    def corre(self, res, instantes):
        """En esos instantes la cuenta no puede ir atrasada; y en ningún fotograma, adelantada."""
        vistas = [(v, (0, C.como_mucho(res, 0, v))) for v in C.fotogramas(res)]
        for f, lapso in [(C.pantalla(res, t), C.lapso_en(res, 0, t)) for t in instantes] + [x for x in vistas if x[1][1] < A.VIGENCIA_S]:
            with self.subTest(t=f.t):
                lee = self.leer(f, AL_VUELO)
                for c in AL_VUELO:
                    self.entrada(lee, c, lapso)

    def test_h20_lo_que_no_cabe_tambien_se_atenua(self):
        """Reglas 7 y 9, y decisión 23 de T-021: atenuado, `+N` no lleva color, y cuenta lo mismo."""
        _res, (fresca, vieja) = self.lista(APRETADO)
        a, _fuera = self.repartido(fresca, MUCHOS)
        b, _fuera = self.repartido(vieja, MUCHOS, atenuado=True)
        self.assertEqual((a.color_resto, a.resto, C.tonos_de(vieja, ALERTAS)), (C.ROJO, b.resto, set()), "%s\n%s" % (fresca, vieja))


if __name__ == "__main__":
    unittest.main()

"""T-022 (HIG-296) · el bloque ALERTAS: qué se lee de cada cosa, en qué orden, y qué se dice cuando no hay nada o no se sabe.

Oráculo: X1 de T-022, reglas 1 a 4, 6 y 8; AC-104; hlidskjalf-v2-contratos.md, secciones 3 a 5.
"""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t022 as C  # noqa: E402
from apoyo_t022 import (ALERTAS, DIA, GRANDE, HORA, NODOS, NORMAL, PEQUENO, RAYA, RED, ROJO, VERDE, aviso, contador, critico,  # noqa: E402
                        incidente, resumen, silenciada)

A, B = C.A, C.B
serie = B.serie
MIN = 60

# --- a11: lo del boceto, y una de cada clase, en cinco tamaños
BOCETO = [incidente("midgard", "Baldr con pendientes", hace=3 * HORA, tipo="host"),
          incidente("hive", "SLO de hive-webhook agotado", hace=2 * HORA, mas=1), contador("midgard")]
DE_TODO = [critico("motor", "Contenedor caído", hace=25 * MIN, host="nidavellir", mas=2, impactos=1),
           incidente("wan2", "WAN 02 degradada", hace=9 * MIN, tipo="wan"), incidente("medios", "Redundancia insuficiente", hace=4 * DIA, tipo="coleccion"),
           aviso("heimdall", "Pago del proveedor", hace=31 * HORA), silenciada("correo", "Cola atascada", queda=7 * HORA, host="midgard"),
           contador("almacen", "HDD sdb requiere revisión")]
TAMANOS = [PEQUENO, (119, 40), NORMAL, GRANDE]
VARIAS = [serie("a-varias-%dx%d" % t, [resumen(BOCETO), resumen(DE_TODO)] if t != PEQUENO else [resumen(BOCETO)], t,
                env=A.CONSOLA if t == PEQUENO else None) for t in TAMANOS]

# --- a12: el orden de llegada no es el debido. Como texto, las horas de los críticos se ordenarían mal.
DESORDEN = [
    aviso("aviso-viejo", "Recuerda una cosa", hace=40 * DIA), incidente("nuevo", "Empieza ahora", hace=5 * MIN),
    critico("de-oeste", "Tercero", hace=85 * MIN, desde=C.iso(85 * MIN, zona=-240)), incidente("antiguo", "Lleva mucho", hace=20 * DIA),
    critico("de-este", "Primero", hace=225 * MIN, desde=C.iso(225 * MIN, zona=330)), aviso("aviso-nuevo", "Recuerda otra", sev="critical", hace=2 * HORA),
    critico("de-aqui", "Segundo", hace=145 * MIN, desde=C.iso(145 * MIN, fraccion=".123456789")), critico("ultimo", "Cuarto", hace=3 * MIN),
    aviso("aviso-medio", "Recuerda algo más", sev="info", hace=9 * DIA, motivo="info"), incidente("mediano", "Lleva un rato", hace=7 * HORA)]
ORDEN = serie("a-orden", [resumen(DESORDEN), resumen(DESORDEN[::-1]), resumen(C.en_orden(DESORDEN))])

# --- a13: la gravedad
GRAVEDADES = [critico("grave", "Mismo texto"), incidente("leve", "Mismo texto"), aviso("nota", "Mismo texto")]
RARAS = [critico("grave", "Conocida", hace=MIN), incidente("a-pagina", "Una nueva", sev="page", hace=5 * HORA), incidente("a-nula", "Sin ella", sev=None, hace=4 * HORA),
         incidente("conocida", "La de siempre", hace=3 * HORA), incidente("a-vacia", "En blanco", sev="", hace=2 * HORA),
         incidente("a-info", "Rebajada", sev="info", hace=HORA)]
GRAVEDAD = serie("a-gravedad", [resumen(GRAVEDADES), resumen(RARAS)], libre=True)

# --- a14: cuántas alertas agrupa
GRUPOS = [critico("uno", "Una sola", hace=9 * HORA), critico("dos", "Dos juntas", hace=8 * HORA, mas=1),
          critico("cuatro", "Cuatro juntas", hace=7 * HORA, mas=3), critico("doce", "Doce juntas", hace=6 * HORA, mas=11),
          critico("impactos", "Una y sus impactos", hace=5 * HORA, impactos=3), critico("ambos", "Dos y sus impactos", hace=4 * HORA, mas=1, impactos=2)]
GRUPOS_ROTOS = [critico("vacia", "Lista vacía", hace=3 * HORA), critico("nula", "Lista a null", hace=2 * HORA)]
GRUPOS_ROTOS[0].json["alertas"], GRUPOS_ROTOS[1].json["alertas"], GRUPOS_ROTOS[1].json["impactos"] = [], None, None
GRUPO = serie("a-grupo", [resumen(GRUPOS + GRUPOS_ROTOS)], libre=True)

# --- a15: los avisos, solos
SOLO_AVISOS = [aviso("pago-uno", "Vence el pago", hace=2 * DIA), aviso("pago-dos", "Vence el otro", sev="critical", hace=3 * HORA)]
AVISOS = serie("a-avisos", [resumen(SOLO_AVISOS), resumen([])])

# --- a16: a qué afecta
AFECTA = [incidente("wan1", "De una línea", tipo="wan", hace=9 * HORA), incidente("nidavellir", "De un equipo", tipo="host", hace=8 * HORA),
          incidente("traefik", "De un servicio de aquí", host="midgard", hace=7 * HORA), incidente("medios", "De una colección", tipo="coleccion", hace=6 * HORA),
          incidente("loki", "De un servicio sin equipo", hace=5 * HORA)]
MELLIZO = incidente("traefik", "De un servicio de allí", host="nidavellir", hace=4 * HORA)
AFECTADO = serie("a-afecta", [resumen(AFECTA), resumen([MELLIZO])])


def con(cosa, **cambios):
    """La misma, con campos cambiados; `...` los quita."""
    for k, v in cambios.items():
        x = cosa.json if k in cosa.json else cosa.json["entidad"]
        if v is ...:
            del x[k]
        else:
            x[k] = v
    return cosa


#: Lo que vanaheimd deja a null, y lo que no debería faltar. Cada una con su título, que es por lo que se encuentran.
ROTAS = [con(critico("x", "Quebranto primero"), entidad=None), con(critico("x", "Quebranto segundo"), id=None), con(critico("x", "Quebranto tercero"), entidad=...),
         con(critico("x", "Quebranto cuarto", tipo=None))]
ROTAS[1].json["entidad"].update(id=None, tipo=None)
ROTAS[3].json["entidad"].update(id="  ")
SIN_TITULO = [con(critico("t-nulo", "", hace=3 * HORA), titulo=None), critico("t-vacio", "", hace=2 * HORA), critico("t-blanco", "   ", hace=HORA)]
SANA = incidente("sana", "Esta viene bien", hace=30 * MIN)
SIN_ALERTA = aviso("sin-alerta", "", hace=None)
SIN_ALERTA.json["alerta"] = None
ROTO = serie("a-roto", [resumen(ROTAS + [SANA]), resumen(SIN_TITULO + [SANA, SIN_ALERTA])], libre=True)

# --- a18: las silenciadas y los contadores
SECRETO = "Comentario-que-no-se-ve"
APARTE = [silenciada("s-dias", "Callada unos días", queda=3 * DIA + HORA, comentario=SECRETO, sev="critical"), silenciada("s-horas", "Callada unas horas", queda=5 * HORA + 600),
          silenciada("s-minutos", "Callada un rato", queda=20 * MIN + 20), silenciada("s-equipo", "Callada allí", queda=11 * HORA, host="nidavellir"), contador("midgard")]
VENCIDAS = [silenciada("v-ahora", "Venció justo ahora", queda=0), silenciada("v-hace-poco", "Venció antes", queda=-50 * MIN),
            silenciada("v-hace-dias", "Venció hace mucho", queda=-3 * DIA)]
SIN_HASTA = [silenciada("h-nula", "Sin su final", queda=None), silenciada("h-rara", "Con un final raro", queda=None, hasta="mañana"),
             silenciada("h-sin-nada", "Sin el silencio", queda=None)]
SIN_HASTA[2].json["silencio"] = None
DESCONOCIDOS = [contador("o-nuevo", "De un origen nuevo"), contador("o-nulo", "De un origen a null")]
DESCONOCIDOS[0].json["origen"], DESCONOCIDOS[1].json["origen"] = "satelite", None
SILENCIOS = serie("a-silencios", [resumen(DE_TODO[:4] + APARTE), resumen(VENCIDAS), resumen(SIN_HASTA + DESCONOCIDOS), resumen(APARTE[-1:]), resumen(APARTE[:1])], libre=True)

# --- a19: no hay incidentes, o no se sabe. (fuentes, cambios del resumen, qué dice)
HAY, CALLA, NO_CONSTA = "no hay", "calla Gjallarhorn", "no consta"
OTRAS = [aviso("pago-uno", "Vence el pago"), silenciada("s-dias", "Callada unos días"), contador("midgard")]
VACIOS = [("nada de nada", (), {}, HAY), ("con avisos y silenciadas", OTRAS, {}, HAY), ("sin Mimir", (), {"fuentes": {"mimir": False, "gjallarhorn": True}}, HAY),
          ("Gjallarhorn caído", (), {"fuentes": {"mimir": True, "gjallarhorn": False}}, CALLA),
          ("los dos caídos", (), {"fuentes": {"mimir": False, "gjallarhorn": False}}, CALLA),
          ("Gjallarhorn a null", (), {"fuentes": {"mimir": True, "gjallarhorn": None}}, NO_CONSTA), ("fuentes a null", (), {"fuentes": None}, NO_CONSTA),
          ("incidentes a null", (), {"incidentes": None}, NO_CONSTA), ("incidentes a null, con avisos", OTRAS[:1], {"incidentes": None}, NO_CONSTA),
          ("avisos y hallazgos a null", (), {"avisos": None, "hallazgos": None}, HAY)]
NINGUNO = [serie("a-ninguno-%dx%d" % t, [dict(resumen(c), **x) for _q, c, x, _d in VACIOS], t, libre=True) for t in (PEQUENO, GRANDE)]
SIN_RESUMEN = A.caso("a-sin-resumen", [A.ARRANCA, A.lanzar(GRANDE)] + [p for i in range(3) for p in (A.orden("o%d" % i), A.ver(B.marca(i)), A.foto("s%d" % i))],
                     A.servidor([["leer"]] + [x for i, m in enumerate((dict(estado="NORMAL", res=None, resumen_omitido=True), dict(estado=None, res=None, fallo="sin_autorizacion"),
                                                                       dict(estado="NORMAL", res=resumen([]))))
                                              for x in (["orden", "o%d" % i], ["mandar", A.linea(A.objeto(version=B.marca(i), **m))])]))
SIN_SERVIDOR = A.caso("a-sin-servidor", [A.lanzar(GRANDE), A.ver("SENSORES"), A.foto("f")])

# --- a20: los de una WAN, en los dos bloques
DE_WAN = [critico("wan1", "Línea primera caída", tipo="wan"), incidente("wan2", "Línea segunda lenta", tipo="wan", mas=1), incidente("loki", "Registro parado"),
          aviso("wan2", "Pago de la segunda", tipo="wan"), silenciada("wan1", "Ruido en la primera", tipo="wan")]
LAS_WAN = [serie("a-wan-%dx%d" % t, [resumen(DE_WAN)], t) for t in (NORMAL, GRANDE)]

# --- a21: Mimir caído
CON_MIMIR = [resumen(BOCETO, fuentes={"mimir": x, "gjallarhorn": True}) for x in (True, False, None)]
SIN_MIMIR = dict(resumen(BOCETO, wans=(), pia={"tunel_up": None, "desvio_activo": None, "equipos": None}, midgard=B.NULOS, quitar=B.CASA[1:]),
                 fuentes={"mimir": False, "gjallarhorn": True})
MIMIR = [serie("a-mimir-%dx%d" % t, CON_MIMIR + [SIN_MIMIR], t, libre=True) for t in (PEQUENO, NORMAL, GRANDE)]

# --- a22: textos con órdenes, invisibles, larguísimos o de doble ancho, en cada campo que es texto
RAROS = {"orden": "antes\x1b[2J\x1b[H\x1b]0;x\x07despues", "control": "antes\r\n\t\b\x7f\x9b2Jdespues",
         "direccion": "antes\u202e\u2066\u200bdespues", "invisible": "antes\u3164\u00ad\ufeff\U000e0041despues"}
ANCHOS = {"largo": "x" * 300, "largo-con-espacios": "nombre muy largo " * 17, "ancho": "全角の回線障害" * 40, "acentos": "a" + "\u0301" * 200}
TEXTOS = {**RAROS, **ANCHOS}


def con_texto(x):
    """El mismo texto como identificador, host, título, gravedad, hora y comentario."""
    return [critico("t-titulo", x, hace=9 * HORA), critico(x, "Quebranto en su sitio", hace=8 * HORA), critico("t-host", "Otro quebranto", host=x, hace=7 * HORA),
            incidente("t-gravedad", "Con otra gravedad", sev=x), incidente("t-hora", "Con otra hora", hace=None, desde=x), SANA, aviso(x, x),
            silenciada("t-silencio", x, comentario=x), silenciada("t-hasta", "Con otro final", queda=None, hasta=x), contador(x, x)]


HOSTILES = [serie("a-textos-%dx%d" % t, [resumen(con_texto(x)) for x in TEXTOS.values()], t, libre=True) for t in (PEQUENO, NORMAL, GRANDE)]

# --- a23: con el vanaheimd del árbol, de Nornas a la pantalla
T11 = A.T11
REAL = A.caso("a-real", [A.lanzar(NORMAL), A.ver("SENSORES"), A.paso("nucleo"), A.ver("wan2", 14), A.foto("f", calma=0.6)],
              nucleo={"programa": A.PROGRAMAS + "vanaheimd", "pi": T11.PI, "nornas": T11.MIDGARD, "puerto": T11.PUERTO, "conf": T11.texto_conf(),
                      "token": A.T10.nuevo_token() + "\n", "resumen": A.b64(json.dumps(B.conforme(resumen(DE_TODO))))})


class A_Alertas(C.ConVor):

    def todas(self, f, cosas, i, res):
        """Todas a la vista, enteras y en su orden."""
        lee = self.leer(f, cosas)
        self.ordenadas(lee)
        for c in cosas:
            with self.subTest(c.id):
                self.entrada(lee, c, C.pasado(res, i, f))
        return lee

    def test_a11_lo_que_se_lee_de_cada_cosa(self):
        """Reglas 1 a 3: marca, color, a qué afecta, título, cuántas más y desde hace cuánto; las silenciadas, con lo que les queda."""
        for ident in VARIAS:
            for i, (f, cosas) in enumerate(zip(self.fotos(ident), (BOCETO, DE_TODO))):
                with self.subTest(ident, i=i):
                    self.todas(f, cosas, i, self.caso(ident))
                    self.assertIsNone(C.frase(f, ALERTAS, C.SIN_INCIDENTES), "los hay.\n%s" % f)
                    self.assertIsNone(C.frase(f, ALERTAS, C.NO_SE_SABE), "sí se sabe.\n%s" % f)
                    self.sensores(f)

    def test_a12_el_orden(self):
        """Regla 2 y AC-104, llegue como llegue. Las horas se comparan como horas, no como texto."""
        fotos = self.fotos(ORDEN)
        for i, f in enumerate(fotos):
            with self.subTest(i=i):
                self.todas(f, DESORDEN, i, self.caso(ORDEN))
        self.assertEqual(len({f.bloque(ALERTAS) for f in fotos}), 1, "el orden de llegada cambia lo que se ve.\n%s\n%s" % tuple(fotos[:2]))

    def test_a13_la_gravedad(self):
        """Regla 1, y la 5 de T-020: también se lee sin color. Una que no se conoce, o que falta, va en ámbar y con los avisos de incidente."""
        iguales, raras = self.fotos(GRAVEDAD)
        lee = self.todas(iguales, GRAVEDADES, 0, self.caso(GRAVEDAD))
        self.distintas({c.id: B.forma(lee.textos[c], [c.id]) for c in GRAVEDADES}, "la gravedad")
        self.todas(raras, RARAS, 1, self.caso(GRAVEDAD))

    def test_a14_cuantas_alertas_agrupa(self):
        """Regla 1: las que hay además de la del título. Los impactos no cuentan, y una lista vacía o a null no es una cuenta negativa."""
        f, = self.fotos(GRUPO)
        self.todas(f, GRUPOS + GRUPOS_ROTOS, 0, self.caso(GRUPO))

    def test_a15_solo_avisos(self):
        """Reglas 2 y 4: un aviso no es un incidente, así que lo dice, en verde, y los avisos siguen ahí sin color."""
        con_avisos, nada = self.fotos(AVISOS)
        self.todas(con_avisos, SOLO_AVISOS, 0, self.caso(AVISOS))
        for f in (con_avisos, nada):
            self.assertEqual(C.frase(f, ALERTAS, C.SIN_INCIDENTES), {VERDE}, "%s" % f)

    def test_a16_a_que_afecta(self):
        """Regla 1. Un servicio dice también en qué equipo está: el mismo puede estar en dos (decisión)."""
        aqui, alli = self.fotos(AFECTADO)
        self.todas(aqui, AFECTA, 0, self.caso(AFECTADO))
        self.todas(alli, [MELLIZO], 1, self.caso(AFECTADO))

    def test_a17_lo_que_llega_roto(self):
        """Partes a null o ausentes: ni se pierde ese incidente ni los demás."""
        rotas, sin_titulo = self.fotos(ROTO)
        for c in ROTAS:
            self.assertEqual(C.frase(rotas, ALERTAS, c.titulo) is not None, True, "se pierde «%s».\n%s" % (c.titulo, rotas))
        for fila in B.renglones(rotas, ALERTAS):
            if "Quebranto" in B._llano(fila):
                self.assertEqual(B.Texto([fila]).tonos(), {ROJO}, "un incidente crítico, aunque no se sepa de qué.\n%s" % rotas)
        lee = self.leer(rotas, [SANA])
        self.entrada(lee, SANA)
        lee = self.leer(sin_titulo, SIN_TITULO + [SANA, SIN_ALERTA])
        self.ordenadas(lee)
        for c in SIN_TITULO + [SANA]:
            self.entrada(lee, c)
        self.assertEqual(lee.textos[SIN_ALERTA].tonos(), set(), "%s" % sin_titulo)

    def test_a18_las_silenciadas(self):
        """Regla 3 y la decisión de los contadores: detrás de todo y de su rótulo, sin color y con lo que les queda."""
        todas, vencidas, sin_hasta, un_contador, una = self.fotos(SILENCIOS)
        for i, (f, cosas) in enumerate(((todas, DE_TODO[:4] + APARTE), (vencidas, VENCIDAS), (sin_hasta, SIN_HASTA + DESCONOCIDOS), (un_contador, APARTE[-1:]),
                                        (una, APARTE[:1]))):
            with self.subTest(i=i):
                self.todas(f, cosas, i, self.caso(SILENCIOS))
                self.assertNotIn(SECRETO, f.texto, "el comentario es de T-024.\n%s" % f)
                self.assertEqual(C.frase(f, ALERTAS, C.SIN_INCIDENTES), None if i == 0 else {VERDE}, "una silenciada no es un incidente (regla 4).\n%s" % f)

    def test_a19_sin_incidentes_o_sin_saberlo(self):
        """Regla 4: en verde solo si Gjallarhorn respondió. Que la lista venga vacía no es que no los haya."""
        for ident in NINGUNO:
            for f, (que, cosas, _x, dice) in zip(self.fotos(ident), VACIOS):
                with self.subTest(ident, que=que):
                    hay, no_se = C.frase(f, ALERTAS, C.SIN_INCIDENTES), C.frase(f, ALERTAS, C.NO_SE_SABE)
                    if dice == HAY:
                        self.assertEqual((hay, no_se), ({VERDE}, None), "%s" % f)
                    else:
                        self.assertIsNone(hay, "da por bueno lo que no sabe.\n%s" % f)
                        self.assertIsNotNone(no_se, "no dice «%s».\n%s" % (C.NO_SE_SABE, f))
                        self.assertNotIn(VERDE, C.tonos_de(f, ALERTAS), "%s" % f)
                    calla = C.frase(f, ALERTAS, C.CALLA_GJALLARHORN) is not None
                    self.assertEqual(calla, dice == CALLA, "que Gjallarhorn no responde, solo si se sabe.\n%s" % f)
                    self.assertEqual([c.id for c in self.leer(f, cosas).vistas], [c.id for c in cosas], "%s" % f)
                    self.assertIsNone(C.RE_HACE.search(C.cabecera_de(f, ALERTAS)), "el resumen es de ahora.\n%s" % f)

    def test_a19b_sin_resumen(self):
        """Sin resumen, sin autorización o sin vanaheimd no se dice que no haya incidentes."""
        res = self.caso(SIN_RESUMEN)
        for f in (self.foto(res, "s0"), self.foto(res, "s1"), self.foto(self.caso(SIN_SERVIDOR), "f")):
            self.assertIsNone(C.frase(f, ALERTAS, C.SIN_INCIDENTES), "da por bueno lo que no sabe.\n%s" % f)
            self.assertEqual(C.tonos_de(f, ALERTAS), set(), "%s" % f)
            self.sensores(f)
        self.assertEqual(C.frase(self.foto(res, "s2"), ALERTAS, C.SIN_INCIDENTES), {VERDE})

    def test_a20_los_de_una_wan_en_los_dos_bloques(self):
        """Regla 6. Un aviso o una silenciada de una WAN no son incidentes, y no van en RED."""
        for ident in LAS_WAN:
            with self.subTest(ident):
                f, = self.fotos(ident)
                # La WAN de una silenciada es la de un incidente: se leen en el orden en el que salen.
                self.todas(f, C.en_orden(DE_WAN), 0, self.caso(ident))
                for c in DE_WAN[:2]:
                    self.marcada(f, c.id, c.titulo, self.caso(ident))
                for c in DE_WAN[2:]:
                    self.assertNotIn(c.titulo, f.bloque(RED), "%s" % f)

    def test_a21_mimir_caido(self):
        """Regla 8: lo dicen RED y NODOS. Los incidentes vienen de Gjallarhorn, así que ALERTAS no cambia."""
        for ident in MIMIR:
            bien, *resto = self.fotos(ident)
            for f, caido in zip([bien] + resto, (False, True, False, True)):
                with self.subTest(ident, caido=caido):
                    for b in (RED, NODOS):
                        self.assertEqual(C.CALLA_MIMIR in C.todo_el_bloque(f, b), caido, "«%s» en %s.\n%s" % (C.CALLA_MIMIR, b, f))
                    self.assertNotIn(C.CALLA_MIMIR, C.todo_el_bloque(f, ALERTAS), "%s" % f)
                    lee = self.leer(f, BOCETO)
                    for c in BOCETO:
                        self.entrada(lee, c)
                        self.assertEqual(f.estilos(ALERTAS, c.titulo.split()[0]), bien.estilos(ALERTAS, c.titulo.split()[0]), "ALERTAS sigue normal.\n%s" % f)

    def test_a22_textos_raros(self):
        """AC-114. Que no sale ninguna orden para la terminal lo comprueba `_sano`. Aquí: nada se descoloca, ni se pierde, ni tapa lo demás."""
        for ident in HOSTILES:
            cabe = ident == HOSTILES[-1]
            for f, (que, x) in zip(self.fotos(ident), TEXTOS.items()):
                with self.subTest(ident, texto=que):
                    self.sensores(f)
                    texto = f.bloque(ALERTAS)
                    self.assertIn(A.plano(x)[:5], texto, "no se ve ni el principio.\n%s" % f)
                    for b in (RED, NODOS):
                        self.assertNotIn(A.plano(x)[:5], f.bloque(b), "se sale de su bloque.\n%s" % f)
                    if que in RAROS:
                        self.assertIn("despues", texto, "se pierde lo que va detrás.\n%s" % f)
                    if que in ("direccion", "invisible"):
                        self.assertIn("antesdespues", texto, "queda algo en su sitio.\n%s" % f)
                    if cabe:
                        lee = self.leer(f, [c for c in con_texto(x) if c.id != x], todas=False)
                        self.entrada(lee, SANA)
                        for resto in ("Quebranto", "Otro", "Con otra gravedad", "Con otra hora", "Con otro final"):
                            self.assertIn(resto, texto, "un texto %s esconde «%s».\n%s" % (que, resto, f))
                        fila = next(i for i, r in enumerate(B.renglones(f, ALERTAS)) if "Quebranto" in B._llano(r))
                        cerca = B.Texto(B.renglones(f, ALERTAS)[max(0, fila - 1):fila + 2]).texto
                        self.assertIsNotNone(C.entre(cerca, 8 * HORA, 8 * HORA + 2), "un nombre %s tapa la antigüedad de su fila.\n%s" % (que, f))

    def test_a23_con_el_vanaheimd_de_verdad(self):
        """De Nornas a la pantalla. Las antigüedades cuentan desde la hora del resumen, que es de otro día que la del reloj."""
        f = self.foto(self.caso(REAL), "f")
        lee = self.leer(f, DE_TODO)
        self.ordenadas(lee)
        for c in DE_TODO:
            self.entrada(lee, c, (0, 15))
        self.assertIsNone(re.search(RAYA, f.bloque(ALERTAS)), "%s" % f)


if __name__ == "__main__":
    unittest.main()

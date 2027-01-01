"""Apoyo común de las pruebas de aceptación protegidas de T-022 (HIG-296): los bloques ALERTAS y SENSORES de Vör.

Usa el banco y la terminal de T-020 (`apoyo_t020`), y la casa, las series y la lectura de colores y cifras de T-021
(`apoyo_t021`). Aquí solo está lo que añade T-022:

- el ORÁCULO: las palabras, el orden y los plazos, con el origen de cada valor;
- `Cosa`: un incidente, un aviso, una silenciada o un contador, con lo que se tiene que leer de ella;
- `Lectura`: el bloque ALERTAS partido en entradas, el rótulo de las silenciadas y el `+N` de lo que no cabe;
- las comprobaciones de una entrada y las del reparto del sitio, que valen para cualquier tamaño.

El oráculo sale de:

- la X1 de T-022, diez reglas y dos decisiones (Jeremi, 2026-12-29; plan-construccion.yaml);
- AC-104, AC-105 y AC-111 (vanaheim.yaml), y las reglas y decisiones de T-020 y T-021, que siguen vigentes;
- el resumen v2 (yggdrasil, hlidskjalf-resumen-v2.schema.json y hlidskjalf-v2-contratos.md, secciones 3 a 6).

Nunca de una implementación: cuando se escribió no existía ninguna. Lo que decidió el evaluador está en el README.
"""

import copy
import datetime
import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import apoyo_t021 as B  # noqa: E402

A = B.A
RED, NODOS, ALERTAS, SENSORES = A.BLOQUES
ROJO, AMBAR, VERDE, RAYA, HORA, DIA = B.ROJO, B.AMBAR, B.VERDE, B.RAYA, B.HORA, B.DIA
PEQUENO, NORMAL, GRANDE = B.PEQUENO, B.NORMAL, B.GRANDE

# --------------------------------------------------------------------------------------------- oráculo

GENERADO = B.casa()["generado"]  # la hora de los resúmenes: 2026-12-06T19:25:00Z
RESUMEN_S = 60  # regla 7: con más, el resumen es viejo

#: Las frases de las reglas 4 y 8, y la de AC-105. En minúsculas o mayúsculas.
SIN_INCIDENTES = "sin incidentes"
NO_SE_SABE = "no se sabe"
CALLA_GJALLARHORN = "gjallarhorn no responde"
CALLA_MIMIR = "mimir no responde"
SIN_SENSORES = A.SIN_SENSORES
LETRAS_MINIMAS = 3  # de una palabra partida o de un equipo acortado, sin contar «…» (decisión 29)

#: Interfaz que fija el evaluador (README).
RE_APARTE = re.compile(r"silenciad|observaci", re.I)  # el rótulo de la regla 3
RE_RESTO = re.compile(r"\s*\+(\d+)(?!\d)")  # la última línea del bloque, si no cabe todo
RE_GRUPO = re.compile(r"(?<![\w+])\+(\d+)(?!\d)")  # las alertas de más de un incidente
RE_CORTE = re.compile(r"…|\.\.\.")
RE_CUANDO = re.compile(r"(?:(?:hace|quedan?)\s+)?(?<![\w.,/])\d+ ?(?:min|días?|s|h|d)(?!\w)")
RE_HACE = re.compile(r"hace\s+(\d+) ?(min|días?|s|h|d)(?!\w)")

# --------------------------------------------------------------------------------------------- lo que llega


def iso(hace, base=GENERADO, zona=None, fraccion=".000"):
    """La hora de hace tantos segundos. `zona`: minutos de diferencia con UTC; sin ella, `Z`, como la manda Gjallarhorn."""
    z = datetime.timezone(datetime.timedelta(minutes=zona or 0))
    d = datetime.datetime.fromtimestamp(base - hace, z)
    fin = "Z" if zona is None else "%s%02d:%02d" % ("-" if zona < 0 else "+", abs(zona) // 60, abs(zona) % 60)
    return d.strftime("%Y-%m-%dT%H:%M:%S") + fraccion + fin


class Cosa:
    """Una entrada del bloque ALERTAS: lo que manda Nornas y lo que se tiene que leer.

    `hace` y `queda` van en segundos desde la hora del resumen. Si no se pueden leer, `None`, y en `desde` y `hasta` va lo que llega.
    """

    def __init__(self, clase, ident, titulo, sev="warning", hace=3 * HORA, tipo="servicio", host=None, mas=0, impactos=0, queda=None,
                 motivo="recordatorio", comentario="Un comentario", **textos):
        self.clase, self.id, self.titulo, self.sev, self.hace, self.host, self.mas, self.queda = clase, ident, titulo, sev, hace, host, mas, queda
        desde = textos["desde"] if "desde" in textos else None if hace is None else iso(hace)
        hasta = textos["hasta"] if "hasta" in textos else None if queda is None else iso(-queda)
        alerta = {"nombre": "Alerta", "severidad": sev, "titulo": titulo, "resumen": "Un resumen", "desde": desde}
        entidad = {"tipo": tipo, "id": ident, "host": host}
        if clase == "incidente":
            self.json = {"id": "%s:%s:%s" % (tipo, host or "", ident), "entidad": entidad, "severidad": sev, "desde": desde, "titulo": titulo,
                         "alertas": [dict(alerta, nombre="Alerta%d" % i) for i in range(mas + 1)],
                         "impactos": [dict(alerta, nombre="Impacto%d" % i, severidad="info", titulo="Un impacto") for i in range(impactos)]}
        elif clase == "aviso":
            self.json = {"entidad": entidad, "motivo": motivo, "alerta": alerta}
        elif clase == "silencio":
            self.json = {"origen": "silencio", "entidad": entidad, "titulo": titulo, "desde": desde,
                         "silencio": {"alerta": alerta, "comentario": comentario, "hasta": hasta}, "contador": None}
        else:
            self.json = {"origen": "contador", "entidad": dict(entidad, tipo="host"), "titulo": titulo, "desde": None, "silencio": None,
                         "contador": {"disco": "sda", "atributos": {"pendientes": 16}}}

    @property
    def aparte(self):
        return self.clase in ("silencio", "contador")

    @property
    def color(self):
        """Reglas 1 a 3. Una gravedad que no se conoce también cambia la cabecera: ámbar (decisión)."""
        return None if self.clase != "incidente" else ROJO if self.sev == "critical" else AMBAR

    @property
    def nivel(self):
        """De lo primero que se ve a lo último: críticos, los demás incidentes, avisos y silenciadas."""
        return 3 if self.aparte else 2 if self.clase == "aviso" else 0 if self.color == ROJO else 1

    @property
    def turno(self):
        """Regla 2. Entre las silenciadas y los contadores, el orden no se fija."""
        return (self.nivel,) + ((0, 0) if self.aparte else (self.hace is None, -(self.hace or 0)))


def incidente(ident, titulo, sev="warning", hace=3 * HORA, **mas):
    return Cosa("incidente", ident, titulo, sev, hace, **mas)


def critico(ident, titulo, hace=3 * HORA, **mas):
    return Cosa("incidente", ident, titulo, "critical", hace, **mas)


def aviso(ident, titulo, sev="warning", hace=3 * HORA, **mas):
    return Cosa("aviso", ident, titulo, sev, hace, **mas)


def silenciada(ident, titulo, queda=5 * HORA, sev="warning", hace=9 * DIA, **mas):
    return Cosa("silencio", ident, titulo, sev, hace, queda=queda, **mas)


def contador(ident, titulo="HDD sda requiere revisión", **mas):
    return Cosa("contador", ident, titulo, hace=None, **mas)


def resumen(cosas=(), fuentes=None, generado=GENERADO, **casa):
    """Una casa en la que todo va bien, con esas entradas en ese orden de llegada."""
    listas = {"incidentes": [c.json for c in cosas if c.clase == "incidente"], "avisos": [c.json for c in cosas if c.clase == "aviso"],
              "hallazgos": [c.json for c in cosas if c.aparte]}
    return dict(B.casa(**casa), generado=generado, fuentes=fuentes or {"mimir": True, "gjallarhorn": True},
                contadores={k: len(v) for k, v in listas.items()}, **listas)


def en_orden(cosas):
    return sorted(cosas, key=lambda c: c.turno)


# --------------------------------------------------------------------------------------------- lo que se ve


def crudas(f, bloque):
    """Las líneas de un bloque sin las que son solo borde."""
    return [x for x in f.filas_de(bloque) if not re.search("[─━═]{3}", x)]


def en_blanco(f, bloque):
    """Cuántas líneas del bloque no llevan nada."""
    return sum(1 for x in crudas(f, bloque) if not re.sub(r"[─-╿│|]", " ", x).strip())


def cabecera_de(f, bloque):
    """La línea del título de un bloque."""
    fila, _f1, c0, c1 = f.rectangulo(bloque)
    return A.plano("".join(x[0] for x in f.celdas[fila - 1][c0:c1]))


def todo_el_bloque(f, bloque):
    return (cabecera_de(f, bloque) + " " + f.bloque(bloque)).lower()


def tonos_de(f, bloque):
    return set().union(*(B.Texto([x]).tonos() for x in B.renglones(f, bloque)), set())


def frase(f, bloque, texto):
    """Los colores de una frase del bloque; None si no está. Puede ir en dos líneas."""
    t = B.Texto(B.renglones(f, bloque))
    m = re.search(r"\s+".join(map(re.escape, texto.split())), t.texto, re.I)
    return None if m is None else t.tonos(*m.span())


class Lectura:
    """El bloque ALERTAS, partido con la interfaz del README:

    - una entrada empieza en la línea que empieza por a qué afecta, con una marca delante o sin ella, y sigue hasta la siguiente;
    - el rótulo es una línea con «silenciad…» u «observación»; lo que va debajo son las silenciadas y los contadores;
    - `+N`, si no cabe todo, abre la última línea.
    """

    def __init__(self, f, cosas):
        self.f, filas = f, B.renglones(f, ALERTAS)
        llanas = [B._llano(x) for x in filas]
        while llanas and not llanas[-1].strip():
            llanas.pop()
        self.resto = self.color_resto = self.rotulo = None
        m = RE_RESTO.match(llanas[-1]) if llanas else None
        if m:
            llanas.pop()
            self.resto, t = int(m.group(1)), B.Texto([filas[len(llanas)]])
            self.color_resto = next((c for c in (ROJO, AMBAR, VERDE) if c in t.tonos()), None)
        donde = {}
        for c in cosas:
            for i in range(len(llanas)):
                if i not in donde.values() and self._empieza(filas[i], c):
                    donde[c] = i
                    break
        for i, x in enumerate(llanas):
            if i not in donde.values() and RE_APARTE.search(x):
                self.rotulo = i
                break
        cortes = sorted(list(donde.values()) + [len(llanas)] + ([] if self.rotulo is None else [self.rotulo]))
        self.donde = donde
        self.lineas = {c: next(x for x in cortes if x > i) - i for c, i in donde.items()}
        self.textos = {c: B.Texto(filas[i:i + self.lineas[c]]) for c, i in donde.items()}
        self.vistas = sorted(donde, key=donde.get)

    def cabria(self, c, desde):
        """Lo que cabe en una entrada cuyo título empieza en esa posición de su texto, sin mirar cómo se ha repartido el sitio: el equipo acortado al
        mínimo con la primera palabra entera, el equipo con las dos al mínimo, y la primera palabra entera sin el equipo."""
        if self.lineas[c] > 1:
            return True, True, True  # en la segunda línea hay sitio de sobra
        # El sitio del título llega hasta la antigüedad más larga de las que se ven: van en una columna.
        horas = [RE_CUANDO.search(self.textos[x].texto) for x in self.vistas]
        fin = min((m.start() for m in horas if m), default=len(self.textos[c].texto))
        palabra, sigue = c.titulo.split()[0], len(c.titulo.split()) > 1
        grupo = RE_GRUPO.search(self.textos[c].texto)
        grupo = len(next(x for x in self.textos[c].texto.split() if grupo.group() in x)) + 1 if grupo else 0
        entera = len(palabra) + sigue
        corto = lambda n: min(n, LETRAS_MINIMAS + 1)  # noqa: E731 - con su «…»
        sitio = fin - 1 - desde - grupo
        con = sitio - len(" en ") - corto(len(c.host))
        return entera <= con, corto(entera) <= con, entera <= sitio

    @staticmethod
    def _empieza(fila, c):
        """Por su identificador o, si tiene host, por el host con el identificador detrás, en la misma línea."""
        if B.empieza(fila, c.id):
            return True
        return bool(c.host) and B.empieza(fila, c.host) and re.search(r"(?<![\w.-])%s(?![\w.-])" % re.escape(c.id), B._llano(fila)) is not None


def palabras_a_la_vista(t, titulo, desde=0):
    """Cuántas palabras del título se leen enteras y en su orden, y qué hay justo detrás de la última. En medio puede ir otra cosa, como
    la antigüedad al final de la primera línea."""
    lista = titulo.split()
    for n, x in enumerate(lista):
        m = re.compile(r"(?<!\S)%s(?=\s|…|\.\.\.|$)" % re.escape(x)).search(t.texto, desde)
        if m is None:
            return n, t.texto[desde:].split()
        desde = m.end()
    return len(lista), t.texto[desde:].split()


def a_la_vista(texto, palabra, desde=0):
    """(principio, final, cuántas letras) de una palabra entera, o de su principio con «…» detrás. None si no está."""
    m = re.compile(r"(?<![\w.-])%s(?![\w.-])" % re.escape(palabra)).search(texto, desde)
    if m:
        return m.span() + (len(palabra),)
    for n in range(len(palabra), 0, -1):
        m = re.compile(r"(?<![\w.-])%s(?:…|\.\.\.)" % re.escape(palabra[:n])).search(texto, desde)
        if m:
            return m.span() + (n,)
    return None


def entre(texto, desde, hasta, minimo=0):
    """(principio, final) de la primera duración que está entre esos dos segundos, en la unidad que sea y redondeada como sea."""
    for m in B.RE_EDAD.finditer(texto, minimo):
        unidad = B.UNIDADES[m.group(2)]
        if desde - unidad < int(m.group(1)) * unidad < hasta + unidad:
            return m.span()
    return None


# --------------------------------------------------------------------------------------------- casos


class _Entorno(B._Entorno):
    """El de T-021, con el reloj de pared falso de T-020."""

    def _compilar(self):
        self.exigir("entorno: no compila reloj_t020.c", "cc -shared -fPIC -O1 -o /banco/reloj_t020.so /banco/reloj_t020.c")
        super()._compilar()


def tiempos():
    return (A.tiempos() or "").replace("T-020", "T-022")


def pasado(res, i, f, en="a"):
    """Los segundos que han pasado, como poco y como mucho, desde que se mandó el mensaje `i` hasta lo que se ve en la foto."""
    hora = min(t for c in res.conexiones for t, x in c["enviados"] if x == "d%d" % i)
    return max(0, f.t - hora - 1.4), f.t - hora + 0.1


# --- la grabación. Con el PC cargado, una foto puede llegar tarde o antes de que Vör haya podido repintar. Lo que escribió Vör está grabado con
# su hora, así que lo que depende de un segundo justo se mira en su instante, y no cuando se pudo hacer la foto (README, decisión 32).


def mandado(res, i):
    """Cuándo empezó y cuándo acabó de mandarse el mensaje `i`. Vör no puede haberlo leído antes de lo primero."""
    return tuple(min(t for c in res.conexiones for t, x in c[k] if x == "d%d" % i) for k in ("empezados", "enviados"))


def fotogramas(res, i=0):
    """Los fotogramas enteros que enseñan el mensaje `i` de una serie. El pie es lo último que se pinta."""
    return [v for v in res.a.vistas if v.completa() and B.marca(i) in v.pie]


def como_mucho(res, i, v):
    """Los segundos que Vör puede haber contado como mucho en un fotograma: ninguna carga hace que cuente más."""
    return v.t - mandado(res, i)[0] + 0.01


def ya_viejo(edad_s, v, contado, dice):
    """Regla 7: si un fotograma tiene que dar por viejo el resumen que llegó con esa edad. Cuando puede haber cumplido los 61 s o no, vale lo que
    diga la pantalla, y lo demás tiene que ir con ello."""
    return True if edad_s > RESUMEN_S else False if edad_s + contado < RESUMEN_S + 1 else dice(v)


def frenado(res, desde, hasta):
    """Lo que duraron los parones que tocan ese rato. Sin carga, 0. Solo en los casos con `pulso`."""
    return sum(b - a for a, b in res.parones if a < hasta and b > desde)


def pantalla(res, t):
    """Lo que se veía en ese instante."""
    v = copy.copy([v for v in res.a.vistas if v.t <= t][-1])
    v.t = t
    return v


def lapso_en(res, i, t):
    """Como `pasado`, para cualquier instante. Lo que Vör tarda en repintar es lo mismo que allí, más lo que el equipo estuvo parado."""
    empieza, acaba = mandado(res, i)
    return max(0, t - acaba - 1.4 - frenado(res, t - 3, t)), t - empieza + 0.01


class ConVor(B.ConVor):

    def setUp(self):
        if A._ENTORNO is None:
            A._ENTORNO = _Entorno()
            A._ENTORNO.preparar()
        super().setUp()

    def leer(self, f, cosas, todas=True):
        lee = Lectura(f, cosas)
        if todas:
            self.assertEqual([c.id for c in cosas if c not in lee.donde], [], "faltan en ALERTAS.\n%s" % f)
            self.assertIsNone(lee.resto, "caben todas, y dice que falta algo.\n%s" % f)
        return lee

    def ordenadas(self, lee):
        """Regla 2: en su orden, y las silenciadas detrás de su rótulo."""
        esperado = en_orden(lee.vistas)
        self.assertEqual([c.id for c in lee.vistas if not c.aparte], [c.id for c in esperado if not c.aparte], "el orden (regla 2).\n%s" % lee.f)
        for c in lee.vistas:
            detras = lee.rotulo is not None and lee.donde[c] > lee.rotulo
            self.assertEqual(detras, c.aparte, "«%s» %s ir aparte, detrás del rótulo (regla 3).\n%s" % (
                c.id, "tiene que" if c.aparte else "no puede", lee.f))

    def entrada(self, lee, c, lapso=(0, 1.5), con_hora=True, entero=True):
        """Reglas 1, 3 y 5: color, a qué afecta, título, cuántas alertas más y desde hace cuánto, o cuánto le queda. `lapso`: lo que ha
        pasado desde la hora del resumen. Devuelve si el título se ve entero."""
        t, que = lee.textos[c], "«%s»\n%s" % (lee.textos[c], lee.f)
        self.assertEqual(t.tonos(), {c.color} - {None}, "%s tiene que ir en %s: %s" % (c.id, c.color or "ningún color", que))
        if c.host and entero:
            self.assertRegex(t.texto, r"(?<![\w.-])%s(?![\w.-])" % re.escape(c.host), "no dice de qué host es %s: %s" % (c.id, que))
        grupo = RE_GRUPO.search(t.texto)
        self.assertEqual(int(grupo.group(1)) if grupo else 0, c.mas, "las alertas que hay además de la del título (regla 1): " + que)
        principio = t.texto.index(c.id) + len(c.id)
        if con_hora:
            self.hora(t, c, lapso, principio, que)
        if c.host and not entero:
            return self.con_equipo(lee, c, principio, que)
        vistas, detras = palabras_a_la_vista(t, c.titulo, principio)
        lista = c.titulo.split()
        if vistas < len(lista) and not entero:
            self.assertGreater(vistas, 0, "del título no se ve ni una palabra: " + que)
            self.assertRegex(t.texto, RE_CORTE, "un título cortado termina en «…» (decisión): " + que)
            resto = RE_CORTE.sub("", detras[0]) if detras else ""
            self.assertFalse(resto and lista[vistas].startswith(resto), "corta por la mitad «%s» (regla 10): %s" % (lista[vistas], que))
            return False
        self.assertEqual(vistas, len(lista), "del título falta «%s», o está partida (regla 10): %s" % (" ".join(lista[vistas:]), que))
        self.assertNotRegex(t.texto, RE_CORTE, "el título está entero y parece cortado: " + que)
        return True

    def con_equipo(self, lee, c, principio, que):
        """Decisiones 18 y 28 a 31, si puede faltar sitio y la entrada tiene equipo: el equipo se ve, aunque sea acortado. La primera palabra del título
        solo se parte si con ella entera el equipo no cabe ni acortado. Devuelve si el título se ve entero."""
        t, lista = lee.textos[c], c.titulo.split()
        equipo = a_la_vista(t.texto, c.host)
        self.assertTrue(equipo is None or equipo[2] >= min(LETRAS_MINIMAS, len(c.host)), "del equipo no quedan ni %d letras (decisión): %s" % (LETRAS_MINIMAS, que))
        if equipo and equipo[0] >= principio:
            # Sin el equipo, y sin el «en» que lleva delante: el título también puede tener uno.
            desde = re.search(r"(?:(?<!\S)en\s+)?$", t.texto[:equipo[0]]).start()
            t = copy.copy(t)
            t.texto = t.texto[:desde] + " " * (equipo[1] - desde) + t.texto[equipo[1]:]
        vistas, detras = palabras_a_la_vista(t, c.titulo, principio)
        cortado = vistas < len(lista)
        primera = a_la_vista(t.texto, lista[0], principio)
        self.assertIsNotNone(primera, "del título no se ve nada: " + que)
        self.assertGreaterEqual(primera[2], min(LETRAS_MINIMAS, len(lista[0])), "de la primera palabra no quedan ni %d letras (decisión): %s" % (LETRAS_MINIMAS, que))
        if vistas and cortado:
            self.assertRegex(" ".join(detras), r"^(…|\.\.\.)", "después de una palabra entera solo se corta por palabras enteras, y con «…» (decisión): " + que)
        cabe_entera, cabe_partida, cabe_sola = lee.cabria(c, primera[0])
        if equipo is None:
            self.assertFalse(cabe_partida, "el equipo cabe, aunque sea acortado, y no se ve (decisión): " + que)
        if not vistas:
            self.assertFalse(cabe_entera if equipo else cabe_sola, "parte «%s» sin que haga falta (decisión): %s" % (lista[0], que))
        return not cortado

    def hora(self, t, c, lapso, principio, que):
        """La antigüedad o lo que le queda al silencio. A un contador no se le pide ninguna, porque no se sabe desde cuándo."""
        duraciones = [int(m.group(1)) * B.UNIDADES[m.group(2)] for m in B.RE_EDAD.finditer(t.texto, principio)]
        if c.clase == "contador":
            self.assertEqual(duraciones, [], "un contador no tiene hora: " + que)
        elif c.clase == "silencio":
            self.silencio(t, c, lapso, principio, que, duraciones)
        elif c.hace is None:
            self.assertIn(RAYA, t.texto[principio:], "sin una hora que se pueda leer, «—» (regla 5): " + que)
            self.assertEqual(duraciones, [], "se inventa una antigüedad (regla 5): " + que)
        else:
            # Uno que empieza después de la hora del resumen acaba de empezar (decisión).
            a, b = (max(0, c.hace + x) for x in lapso)
            self.assertIsNotNone(entre(t.texto, a, b, principio), "tiene que decir que empezó hace entre %d y %d s (regla 5): %s" % (a, b, que))

    def silencio(self, t, c, lapso, principio, que, duraciones):
        """Regla 3. Puede llevar además su antigüedad, con «hace» delante; lo que le queda, no."""
        sueltas = B.RE_EDAD.sub(lambda m: m.group() if not re.search(r"hace\s*$", t.texto[:m.start()]) else " " * len(m.group()), t.texto)
        if c.queda is None:
            self.assertIn(RAYA, t.texto[principio:], "no se sabe cuánto le queda: «—» (regla 5): " + que)
            self.assertIsNone(entre(sueltas, 0, 1e12, principio), "se inventa lo que le queda (regla 5): " + que)
            return
        a, b = c.queda - lapso[1], c.queda - lapso[0]
        if a <= 0 < b and entre(sueltas, 0, b, principio) is None:
            b = 0  # puede haber vencido ya: vale que lo diga, y si no lo dice, lo que le quede (decisión)
        if b > 0:
            self.assertIsNotNone(entre(sueltas, max(a, 0), b, principio), "le quedan entre %d y %d s (regla 3): %s" % (a, b, que))
        else:
            self.assertNotRegex(t.texto[principio:], r"-\s?\d", "un silencio vencido no tiene un tiempo negativo (decisión): " + que)
            otras = [int(m.group(1)) for m in B.RE_EDAD.finditer(sueltas, principio)]
            self.assertEqual([x for x in otras if x], [], "el silencio ya venció, y dice que le queda (decisión): " + que)

    # --- el sitio

    def sensores(self, f):
        """AC-105, y la regla 9 en 80x24: el título y el texto, justo encima del pie."""
        self.assertIsNotNone(frase(f, SENSORES, SIN_SENSORES), "SENSORES tiene que decir «%s».\n%s" % (SIN_SENSORES, f))
        self.assertEqual(tonos_de(f, SENSORES), set(), "que no haya sensores no es ni bueno ni malo.\n%s" % f)
        if (f.columnas, f.filas) == PEQUENO:
            fila = f.titulos()[SENSORES][0][0]
            self.assertGreaterEqual(fila, f.filas - 2 - A.FILAS_PIE, "en 80x24, SENSORES ocupa dos líneas (regla 9).\n%s" % f)
            self.assertIn(SIN_SENSORES, f.lineas[fila + 1].lower(), "%s" % f)
            self.assertTrue(all(x.strip() for x in f.lineas[fila + 1:]), "deja una línea sin usar.\n%s" % f)

    def repartido(self, f, cosas, lapso=(0, 1.5), atenuado=False):
        """Reglas 9 y 10 con cualquier tamaño: qué se queda, qué cuenta el `+N`, de qué color va y cuándo se corta un título."""
        lee = self.leer(f, cosas, todas=False)
        fuera = [c for c in cosas if c not in lee.donde]
        self.assertTrue(lee.vistas, "no enseña ni lo más grave (regla 9).\n%s" % f)
        self.ordenadas(lee)
        peor = min(fuera, key=lambda c: c.turno) if fuera else None
        for c in lee.vistas if fuera else ():
            self.assertLessEqual(c.turno, peor.turno, "enseña %s y esconde %s, que va antes (regla 9).\n%s" % (c.id, peor.id, f))
        self.assertEqual(lee.resto, len(fuera) or None, "«+N» cuenta lo que no se ve: %d de %d (regla 9).\n%s" % (len(fuera), len(cosas), f))
        self.assertEqual(lee.color_resto, None if atenuado or not fuera else peor.color, "el color de lo peor que esconde (regla 9).\n%s" % f)
        cortados = [] if atenuado else [c for c in lee.vistas if not self.entrada(lee, c, lapso, entero=False)]
        if [c for c in fuera if c.clase == "incidente"]:
            altos = {c.id: n for c, n in lee.lineas.items()}
            self.assertEqual(len(set(altos.values())), 1, "un título en varias líneas esconde un incidente (decisión): %s\n%s" % (altos, f))
        elif [c for c in cortados if c.clase == "incidente"]:
            self.assertEqual([c.id for c in lee.vistas if c.clase != "incidente"], [], "corta el título de un incidente para enseñar algo que "
                                                                                     "no lo es (decisión).\n%s" % f)
        if fuera or cortados:
            # El rótulo de las silenciadas no va solo: por él puede quedar una línea libre.
            libre = 1 if fuera and all(c.aparte for c in fuera) else 0
            self.assertLessEqual(en_blanco(f, ALERTAS), libre, "falta sitio, y deja líneas sin usar (reglas 9 y 10).\n%s" % f)
            for b in (SENSORES,) if f.dos_columnas() else (RED, NODOS, SENSORES):
                self.assertEqual(en_blanco(f, b), 0, "ALERTAS esconde algo, y %s tiene líneas sin usar (decisión).\n%s" % (b, f))
        self.sensores(f)
        return lee, fuera

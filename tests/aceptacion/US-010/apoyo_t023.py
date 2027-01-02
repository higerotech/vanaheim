"""Apoyo común de las pruebas de aceptación protegidas de T-023 (HIG-297): la cabecera de Vör con el sondeo local.

Usa el banco y la terminal de T-020 (`apoyo_t020`), la casa de T-021 (`apoyo_t021`) y los ejemplos, los fotogramas y las horas de T-022
(`apoyo_t022`). Aquí solo está lo que añade T-023:

- el ORÁCULO: qué manda en la cabecera (`manda`, `Espera`), las frases, los avisos y los colores, con el origen de cada valor;
- `mensaje` y `sondeo`: lo que envía `vanaheimd`, con el sondeo que haga falta;
- `serie`: muchos mensajes seguidos a un mismo Vör, y todos los fotogramas de cada uno;
- la lectura de la cabecera: el estado, el último contacto, la antigüedad, la causa y los avisos.

El oráculo sale de:

- la X1 de T-023, diez reglas (Jeremi, 2027-01-01; plan-construccion.yaml);
- AC-110, AC-112, AC-121 y AC-122 (vanaheim.yaml), y las reglas y decisiones de T-020 a T-022, que siguen vigentes;
- contratos/ipc-v1.schema.json y ADR-0006, punto 6.

Nunca de una implementación: cuando se escribió no existía ninguna. Lo que decidió el evaluador está en el README.
"""

import contextlib
import datetime
import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import apoyo_t022 as C  # noqa: E402

A, B = C.A, C.B
T10, T11 = A.T10, A.T11
ROJO, AMBAR, VERDE, MIN, HORA, DIA = C.ROJO, C.AMBAR, C.VERDE, 60, C.HORA, C.DIA
PEQUENO, NORMAL, GRANDE = C.PEQUENO, C.NORMAL, C.GRANDE
marca = B.marca

# --------------------------------------------------------------------------------------------- oráculo

ESTADOS = ("arriba", "caido", "desconocido", "sin_configurar")  # los cuatro del contrato
DESTINOS = T11.DESTINOS
RESUMEN_S = C.RESUMEN_S  # regla 7: a los 60 s justos aún vale

#: Los textos entre comillas de la X1 son literales.
CAIDO = "midgard no responde (sondeo local)"  # regla 2
VIVO = "midgard vivo, Yggdrasil sin responder"  # regla 3
SIN_CONTACTO = "sin contacto desde que arrancó vanaheimd"  # regla 4
RED_DEL_PI = "puede ser la red del Pi"  # regla 6
RE_CONTACTO = re.compile(r"último contacto ((?:\d\d/\d\d )?\d\d:\d\d), (hace \d+ ?(?:min|días?|s|h|d))(?!\w)")  # regla 4 y decisión 4
#: Regla 6: cómo se nombra cada uno, en la segunda línea.
AVISOS = {"nidavellir": re.compile(r"\bnidavellir\b", re.I), "dns": re.compile(r"\bDNS\b", re.I), "internet": re.compile(r"\binternet\b", re.I)}
RE_NO_RESPONDE = re.compile(r"respond|ca[ií]d", re.I)
#: Decisión 10: si lo decide Vör, la causa sale de `fallo` y nombra lo que hay que mirar.
CAUSAS = {"sin_respuesta": r"Nornas", "http": r"Nornas", "ilegible": r"Nornas", None: r"Nornas", "token_invalido": r"token",
          "sin_configurar": r"Nornas|direcci|configur|vanaheimd\.conf"}
VISIBLE_MINIMO = 20  # de una causa que no cabe, antes de «…» (decisión 11)
ANCHO_ENTERO = 120  # desde aquí, cualquier causa de las de vanaheimd se ve entera

#: La zona del contenedor. Ni es la de la casa ni va en horas justas: una hora en UTC no se le parece, y su día cambia a otra hora.
ZONA = "Asia/Kolkata"
LOCAL = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
EPOCA = datetime.datetime.fromtimestamp(0, LOCAL)  # `fromtimestamp` no admite en Windows una hora anterior


def manda(ping, dns, nornas, bien):
    """Reglas 1 a 3, 5 y 10: «caido», «vivo» o None, si manda el resumen. `bien`: la última petición a Nornas salió bien."""
    if nornas != "caido" or bien:
        return None
    if "arriba" in (ping, dns):
        return "vivo"
    # Con uno caído basta si el otro no está configurado; si está sin medir, se espera (decisión 1).
    return "caido" if "caido" in (ping, dns) and "desconocido" not in (ping, dns) else None


class Espera:
    """Lo que tiene que decir la cabecera con un mensaje. `viejo`: si el resumen tiene más de 60 s, contando lo que ha pasado."""

    def __init__(self, d):
        h = d["hlidskjalf"]
        s = {x["destino"]: x for x in d["sondeo"]}
        est = {k: v["estado"] for k, v in s.items()}
        self.h, self.edad, self.fallo = h, h["edad_s"], h["fallo"]
        # Regla 5. Un resumen que no cabe en el mensaje también llegó bien: trae su edad (decisión 3).
        self.bien = self.fallo is None and (h["resumen"] is not None or self.edad is not None)
        self.que = manda(est["midgard"], est["dns_midgard"], est["nornas"], self.bien)
        # Decisión 2: con midgard caído, lo último que contestó cualquiera de los tres; si solo ha caído Nornas, lo suyo.
        de = {"caido": ("midgard", "dns_midgard", "nornas"), "vivo": ("nornas",)}.get(self.que, ())
        self.contacto = min((s[x]["ultimo_contacto_s"] for x in de if s[x]["ultimo_contacto_s"] is not None), default=None)
        self.avisos = {"nidavellir"} if est["nidavellir"] == "caido" else set()
        self.red_del_pi = self.que == "caido" and bool(self.avisos)
        if self.que != "caido":
            self.avisos |= {"dns"} if est["dns_midgard"] == "caido" else set()
            self.avisos |= {"internet"} if est["internet_1"] == est["internet_2"] == "caido" else set()


# --------------------------------------------------------------------------------------------- lo que llega

#: Lo que tarda cada uno desde su último contacto, si no se dice otra cosa. En su unidad mayor no se parecen.
MOTIVO = "Motivo de antes"  # el del estado del resumen
CAUSA = "no se pudo conectar con Nornas, o la conexión se cortó"  # las de vanaheimd (peticion.rs y configuracion.rs)
CAUSA_401 = "Nornas no acepta el token"
COSAS = [C.critico("motor", "Contenedor caído", hace=2 * HORA, host="midgard"), C.incidente("hive", "Objetivo agotado"), C.aviso("pago", "Vence pronto")]
RESUMEN = C.resumen(COSAS, wans=(B.wan("wan1", up=0), B.wan("wan2", perdida_pct=8)))

SITUACIONES = {
    "bueno": dict(estado="NORMAL", edad_s=5, motivo=MOTIVO),
    "fallando": dict(estado="DEGRADADA", edad_s=30, fallo="sin_respuesta", motivo=MOTIVO),
    "viejo": dict(estado="SIN_DATOS", edad_s=75, fallo="sin_respuesta", motivo=CAUSA),
    "ausente": dict(estado="SIN_DATOS", res=None, fallo="sin_respuesta", motivo=CAUSA),
    "401": dict(estado=None, res=None, fallo="sin_autorizacion", motivo=CAUSA_401),
    "repite": dict(estado="SIN_DATOS", edad_s=75, motivo="Nornas repite un resumen de hace más de 60 s"),
    "arranque": dict(estado="SIN_DATOS", res=None),
    "omitido": dict(estado="NORMAL", res=None, motivo=MOTIVO, resumen_omitido=True),
}


def sondeo(**destinos):
    """Los seis destinos. Cada uno, su estado o (estado, segundos desde el último contacto). Lo que no se dice está arriba."""
    res = []
    for x in DESTINOS:
        v = destinos.pop(x, "arriba")
        estado, contacto = v if isinstance(v, tuple) else (v, {"arriba": 3, "caido": 12 * MIN + 5}.get(v))
        res.append({"destino": x, "estado": estado, "latencia_ms": 1.5 if estado == "arriba" else None, "ultimo_contacto_s": contacto})
    assert not destinos, destinos
    return res


CAIDA = dict(midgard="caido", dns_midgard="caido", nornas="caido")  # midgard apagado
SOLO_NORNAS = dict(nornas="caido")


def mensaje(situacion="bueno", lista=None, **cambios):
    """El mensaje `estado` como objeto. `lista`: el sondeo, o los destinos que no están arriba."""
    s = dict(SITUACIONES[situacion], **cambios)
    d = A.objeto(**dict({"res": RESUMEN, "sondeo": sondeo(**(lista or {})) if lista is None or isinstance(lista, dict) else lista}, **s))
    if s.get("resumen_omitido"):
        d["hlidskjalf"]["edad_s"] = s.get("edad_s", 5)
    return d


# --------------------------------------------------------------------------------------------- casos

SERIES = {}
CUMPLEN = []  # los que tienen que cumplir el contrato: lo comprueba e42


def local(*x):
    """La hora local del contenedor, en segundos desde 1970."""
    return int(datetime.datetime(*x, tzinfo=LOCAL).timestamp())


def serie(ident, mensajes, tam=PEQUENO, antes=(), entre=None, calma=0.06, libre=False, **mas):
    """Un Vör que recibe esos mensajes uno tras otro. `entre`: pasos que van antes de mandar el mensaje i. `libre`: no cumplen el contrato."""
    guion, pasos, lista = [["leer"]], [], []
    for i, d in enumerate(mensajes):
        d = dict(d, version=marca(i))
        lista.append(d)
        if not libre:
            CUMPLEN.append(d)
        guion += [["orden", "o%d" % i], ["mandar", A.linea(d)]]
        pasos += list((entre or {}).get(i, ())) + [A.orden("o%d" % i), A.ver(marca(i), 6), A.foto(str(i), calma=calma)]
    env = A.CONSOLA if tam == PEQUENO else None
    SERIES[ident] = lista
    reloj = {"reloj": True} if antes else {}
    return A.caso(ident, list(antes) + [A.ARRANCA, A.lanzar(tam, env=env, **reloj)] + pasos, A.servidor(guion), pulso=True, **mas)


class _Entorno(C._Entorno):
    """El de T-022, con una zona horaria que no es UTC."""

    def _compilar(self):
        self.exigir("entorno: no hay zonas horarias en la imagen", "test -s /usr/share/zoneinfo/%s && ln -sf /usr/share/zoneinfo/%s /etc/localtime && "
                    "echo %s > /etc/timezone && test \"$(date +%%z)\" = +0530" % (ZONA, ZONA, ZONA))
        super()._compilar()


def tiempos():
    return (A.tiempos() or "").replace("T-020", "T-023")


# --------------------------------------------------------------------------------------------- lo que se ve


def por_mensaje(res):
    """{i: los fotogramas enteros que enseñan el mensaje i de una serie}. El pie es lo último que se pinta."""
    if not hasattr(res, "por_mensaje"):
        res.por_mensaje = {}
        for v in res.a.vistas:
            m = re.search(r"\b0\.0\.(\d+)-t\b", v.pie)
            if m and v.completa():
                res.por_mensaje.setdefault(int(m.group(1)), []).append(v)
    return res.por_mensaje


def pared(res, t):
    """La hora de pared que veía Vör en ese instante del caso."""
    salto = [s for cuando, s in res.saltos if cuando <= t]
    return res.pared + t + (salto[-1] if salto else 0)


def horas(desde, hasta, ahora):
    """Las maneras de escribir la hora de un contacto que fue entre esos dos instantes: sin el día, si es hoy (decisión 4). `ahora`: los dos extremos
    de la hora que puede ser al pintar."""
    res = set()
    for x in {desde, hasta} | {desde + i for i in range(int(hasta - desde) + 1)}:
        a = EPOCA + datetime.timedelta(seconds=x)
        for y in ahora:
            hoy = (EPOCA + datetime.timedelta(seconds=y)).date() == a.date()
            res.add(a.strftime("%H:%M" if hoy else "%d/%m %H:%M"))
    return res


def arriba(f):
    """La cabecera, con sus estilos."""
    return B.Texto(f.celdas[:f.titulos()[C.RED][0][0]])


def cuerpo(f):
    """Lo que hay entre la cabecera y el pie, con sus estilos."""
    return [tuple(x) for x in f.celdas[f.titulos()[C.RED][0][0]:-1]]


class ConVor(C.ConVor):

    def setUp(self):
        if A._ENTORNO is None:
            A._ENTORNO = _Entorno()
            A._ENTORNO.preparar()
        super().setUp()
        self.fallos = []

    @contextlib.contextmanager
    def subTest(self, msg="", **que):
        """Una serie puede fallar en cientos de fotogramas: se cuentan todos y se enseñan tres, de mensajes distintos."""
        try:
            yield
        except AssertionError as e:
            que.pop("t", None)
            self.fallos.append((" ".join([str(msg)] + ["%s=%s" % x for x in que.items()]), str(e)))

    def tearDown(self):
        super().tearDown()
        distintos = dict(reversed(self.fallos))
        if distintos:
            tres = ["[%s]\n%s" % x for x in reversed(list(distintos.items()))][:3]
            self.fail("%d comprobaciones no pasan, en %d casos. Los primeros:\n\n%s" % (len(self.fallos), len(distintos), "\n\n".join(tres)))

    # --- una serie

    def todos(self, ident, cuales=None):
        """(i, mensaje, fotograma, los segundos que pueden haber pasado como mucho) de todos los fotogramas de una serie."""
        res = self.caso(ident)
        vistas = por_mensaje(res)
        for i, d in enumerate(SERIES[ident]):
            if cuales is None or i in cuales:
                self.assertTrue(vistas.get(i), "no llegó a verse el mensaje %d.\n%s" % (i, res.ver()))
                for v in vistas[i]:
                    yield i, d, v, C.como_mucho(res, i, v)

    def serie(self, ident):
        """Cada fotograma de la serie dice lo que toca según `Espera`."""
        res = self.caso(ident)
        for i, d, v, contado in self.todos(ident):
            with self.subTest(ident, i=i, t=v.t, estado=d["hlidskjalf"]["cabecera"]["estado"], fallo=d["hlidskjalf"]["fallo"], edad=d["hlidskjalf"]["edad_s"],
                              sondeo=" ".join("%s=%s/%s" % (x["destino"], x["estado"], x["ultimo_contacto_s"]) for x in d["sondeo"])):
                # La hora del contacto se fija cuando Vör lee el mensaje: entre que se empieza a mandar y que se ve.
                self.cabecera(v, d, contado, (pared(res, v.t) - contado, pared(res, v.t)))
        return res

    # --- la cabecera

    def cabecera(self, f, d, contado=0.0, ahora=(0, 0)):
        """Todo lo que la X1 dice de la cabecera, para un mensaje que se puede leer. `contado`: los segundos que han pasado, como mucho. `ahora`: la
        hora de pared, como poco y como mucho, cuando Vör leyó el mensaje."""
        e, que = Espera(d), "\n%s" % f
        self.assertNotIn(A.ILEGIBLE, f.texto.lower(), "da por ilegible un mensaje que se puede leer." + que)
        self.assertEqual(f.titulos()[C.RED][0][0], 2, "la cabecera son dos líneas, diga lo que diga (regla 9)." + que)
        self.avisos(f, e.avisos, e.red_del_pi)
        texto = f.cabecera
        if e.que:
            frase, otra, color = (CAIDO, VIVO, ROJO) if e.que == "caido" else (VIVO, CAIDO, AMBAR)
            self.assertIn(frase, texto, "tiene que decir «%s» (reglas 1 a 3)." % frase + que)
            self.assertNotIn(otra, texto, "dice las dos cosas." + que)
            t = arriba(f)
            i = re.search(r"\s+".join(map(re.escape, frase.split())), t.texto)
            self.assertEqual(t.tonos(*i.span()), {color}, "«%s» va en %s (reglas 2 y 3)." % (frase, color) + que)
            self.assertEqual(f.estados(), [], "en lugar de un estado del resumen, no además (AC-121)." + que)
            self.assertNotRegex(f.texto, r"(?<!\w)NORMAL(?!\w)", "dice NORMAL." + que)
            self.assertNotIn(MOTIVO, texto, "el motivo es de un estado que no se enseña (decisión 7)." + que)
            return self.contacto(f, e.contacto, contado, ahora)
        for x in (CAIDO, VIVO, "último contacto", SIN_CONTACTO):
            self.assertNotIn(x, texto, "no viene a cuento: manda el resumen (reglas 1, 5 y 10)." + que)
        if d["hlidskjalf"]["cabecera"]["estado"] is None:
            self.estado(f, None)
            return self.causa(f, e.h["cabecera"]["motivo"])
        # Si puede haber cumplido ya los 61 s o no, vale lo que diga la pantalla, pero entero. En SIN DATOS por otra cosa no hay ninguna edad.
        viejo = e.edad is not None and C.ya_viejo(e.edad, f, contado, lambda v: v.estados() == ["SIN DATOS"] and (
            e.h["cabecera"]["estado"] != "SIN_DATOS" or C.RE_HACE.search(v.cabecera) is not None))
        if viejo:
            return self.viejo(f, e, contado)
        self.estado(f, e.h["cabecera"]["estado"])
        if e.h["cabecera"]["estado"] == "SIN_DATOS" and e.h["cabecera"]["motivo"]:
            self.causa(f, e.h["cabecera"]["motivo"])

    def estado(self, f, estado):
        texto = A.TEXTOS[estado]
        self.assertEqual(f.estados(), [texto], "la cabecera tiene que decir «%s» y nada más; dice «%s».\n%s" % (texto, f.cabecera, f))
        if estado != "NORMAL":
            self.assertNotRegex(f.texto, r"(?<!\w)NORMAL(?!\w)", "dice NORMAL sin que lo sea.\n%s" % f)

    def viejo(self, f, e, contado):
        """Regla 7: SIN DATOS, la edad del resumen y la causa, lo decida vanaheimd o lo decida Vör."""
        self.estado(f, "SIN_DATOS")
        edades = list(C.RE_HACE.finditer(f.cabecera))
        self.assertTrue(edades, "no dice de cuándo es el resumen (regla 7).\n%s" % f)
        for m in edades:
            self.assertIsNotNone(C.entre(m.group(), e.edad, e.edad + contado), "«%s» no es la edad del resumen, que llegó con %d s.\n%s" % (m.group(), e.edad, f))
        self.assertNotRegex(f.cabecera.lower(), r"(último|ningún) mensaje|vanaheimd no responde", "los mensajes de vanaheimd siguen llegando.\n%s" % f)
        motivo = e.h["cabecera"]["motivo"]
        if e.edad > RESUMEN_S and e.h["cabecera"]["estado"] == "SIN_DATOS":  # lo decidió vanaheimd, y el motivo es la causa
            return self.causa(f, motivo)
        if motivo:
            self.assertNotIn(motivo, f.cabecera, "el motivo es el del estado anterior, no la causa (decisión 25 de T-022).\n%s" % f)
        self.assertRegex(f.cabecera, CAUSAS[e.fallo], "no dice por qué es viejo (regla 7): fallo=%s.\n%s" % (e.fallo, f))

    def causa(self, f, motivo):
        """Entera o, si no cabe, su principio y «…» (decisión 11)."""
        motivo = " ".join(motivo.split())
        texto = f.cabecera
        n = next((n for n in range(len(motivo), 0, -1) if motivo[:n] in texto), 0)
        if n == len(motivo):
            return
        self.assertLess(f.columnas, ANCHO_ENTERO if len(motivo) < 70 else 10 ** 6, "la causa cabe entera: «%s».\n%s" % (motivo, f))
        self.assertGreaterEqual(n, VISIBLE_MINIMO, "de la causa no se lee casi nada: «%s».\n%s" % (motivo, f))
        self.assertRegex(texto[texto.index(motivo[:n]) + len(motivo[:n].rstrip()):], r"^\s?(…|\.\.\.)", "la causa está cortada y no lo parece (decisión 11): «%s».\n%s"
                         % (motivo, f))

    def dicho(self, f):
        """El último contacto que se lee: la hora y cuánto hace."""
        visto = RE_CONTACTO.search(f.cabecera)
        self.assertIsNotNone(visto, "no dice «último contacto HH:MM, hace N» (regla 4).\n%s" % f)
        return visto

    def contacto(self, f, segundos, contado, ahora):
        """Regla 4. `segundos`: los del mensaje; None, si no hubo ninguno."""
        texto, vistos = f.cabecera, RE_CONTACTO.findall(f.cabecera)
        if segundos is None:
            self.assertIn(SIN_CONTACTO, texto, "no hubo ningún contacto (regla 4).\n%s" % f)
            self.assertNotRegex(texto, r"último contacto|\bhace \d", "se inventa un contacto.\n%s" % f)
            return
        self.assertNotIn(SIN_CONTACTO, texto, "sí hubo contacto (regla 4).\n%s" % f)
        self.assertEqual(len(vistos), 1, "tiene que decir «último contacto HH:MM, hace N», una vez (regla 4).\n%s" % f)
        hora, hace = vistos[0]
        self.assertIsNotNone(C.entre(hace, segundos, segundos + contado), "el último contacto fue hace %d s al llegar el mensaje, y han pasado %.1f como mucho.\n%s"
                             % (segundos, contado, f))
        buenas = horas(ahora[0] - segundos - 1, ahora[1] - segundos, ahora)
        self.assertIn(hora, buenas, "la hora del último contacto, en la del Pi (regla 4 y decisiones 4 y 5).\n%s" % f)

    def avisos(self, f, esperados, red_del_pi):
        """Regla 6: en la segunda línea, los otros caídos; y ninguno más."""
        for x, patron in AVISOS.items():
            if x in esperados:
                self.assertRegex(f.lineas[1], patron, "no avisa en la segunda línea de que no responde %s (regla 6).\n%s" % (x, f))
                self.assertRegex(f.lineas[1], RE_NO_RESPONDE, "no dice qué le pasa.\n%s" % f)
            self.assertNotRegex(f.lineas[0] if x in esperados else f.cabecera, patron, "avisa de %s sin que toque (regla 6).\n%s" % (x, f))
        self.assertEqual(RED_DEL_PI in f.cabecera, red_del_pi, "«%s», solo si tampoco responde nidavellir (regla 6 y decisión 6).\n%s" % (RED_DEL_PI, f))

    def nada_del_sondeo(self, f):
        """La cabecera no dice nada que salga del sondeo."""
        self.avisos(f, set(), False)
        for x in (CAIDO, VIVO, "último contacto", SIN_CONTACTO):
            self.assertNotIn(x, f.cabecera, "enseña el sondeo, y ya no es de ahora.\n%s" % f)

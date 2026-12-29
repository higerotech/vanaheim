"""Apoyo común de las pruebas de aceptación protegidas de T-021 (HIG-295): los bloques RED y NODOS Y SERVICIOS de Vör.

Usa el banco, la terminal y el oráculo común de T-020 (`apoyo_t020`). Aquí solo está lo que añade T-021:

- el ORÁCULO: umbrales, palabras y colores, con el origen de cada valor;
- `casa`: un resumen v2 con los campos nuevos, en el que todo va bien salvo lo que se le cambie;
- `serie`: muchos mensajes seguidos a un mismo Vör, con una foto de cada uno;
- la lectura de los dos bloques: la fila de una WAN, el tramo de un nodo, cada cifra en su orden y su color.

El oráculo sale de:

- la X1 de T-021, once reglas (Jeremi, 2026-12-28; plan-construccion.yaml);
- AC-102 y AC-103 (vanaheim.yaml);
- los niveles de la tablet, a los que remiten las reglas 2, 6 y 8 (yggdrasil, deploy/nornas/hlidskjalf/tablero.js: `nivelWan`,
  `enMedicion`, `nivelFs`, `nivelCpu`, `nivelRespaldo` y `estadoHost`);
- el resumen v2 (yggdrasil, hlidskjalf-resumen-v2.schema.json; copia en ../US-011/ejemplos).

Nunca de una implementación: cuando se escribió no existía ninguna. Lo que decidió el evaluador está en el README.
"""

import json
import os
import re
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import apoyo_t020 as A  # noqa: E402

T10, T11 = A.T10, A.T11

# --------------------------------------------------------------------------------------------- oráculo

RAYA = "—"  # regla 10
RED, NODOS = A.BLOQUES[:2]
VACIOS = A.BLOQUES[2:]  # los que no llevan ningún dato de T-021; en `casa`, sin incidentes ni sensores
CASA = ("midgard", "nidavellir", "vanaheim")  # regla 5, en su orden

PERDIDA_PCT, LATENCIA_MS = 1, 200  # regla 2: desde ahí, ámbar
TRAS_MEDIR_S = 330  # regla 2
CPU_C = (80, 90)  # regla 6: ámbar y rojo, desde ahí
LIBRE = (0.10, 0.03)  # regla 6: ámbar y rojo, por debajo
RESPALDO_H = 26  # regla 8: ámbar desde ahí
HORA, DIA = 3600, 86400
ACTUALIZACION_S = 15 * DIA  # regla 9: ámbar si pasan más
THOR_S = 300  # regla 10: con más, el dato es viejo

ROJO, AMBAR, VERDE = "rojo", "ámbar", "verde"
NO_RESPONDE, SIN_MONTAR, SIN_RESPALDO = "no responde", "sin montar", "sin respaldo"  # reglas 6, 8 y 10

PEQUENO, NORMAL, GRANDE = (80, 24), (120, 30), (200, 60)

# --------------------------------------------------------------------------------------------- resúmenes


def wan(nombre="wan1", **cambios):
    """Una WAN sana, con cada cifra distinta de las demás."""
    return dict({"wan": nombre, "up": 1, "en_ruta": 1, "perdida_pct": 0, "latencia_p95_ms": 47, "disponibilidad_30d": 0.99, "bajada_mbps": 871,
                 "subida_mbps": 652, "slo_bajada_mbps": 540, "slo_subida_mbps": 540, "medicion_hace_s": 2 * HORA, "sleipnir_midiendo": 0},
                **cambios)


def fs(punto="/", libre=0.55, tamano=1e12, **cambios):
    """`libre`: qué parte del tamaño está libre."""
    return dict({"punto": punto, "montado": 1, "tamano_bytes": tamano, "libre_bytes": None if libre is None else tamano * libre}, **cambios)


def respaldo(nombre="yggdrasil", hace_h=5):
    return {"nombre": nombre, "ultimo_exito": None if hace_h is None else 1796585100 - hace_h * HORA, "hace_h": hace_h}


def actualizacion(hace_s=3 * DIA, resultado=1):
    return {"ultimo_exito": None if hace_s is None else 1796585100 - hace_s, "hace_s": hace_s, "resultado": resultado}


def servicios(n, *caidos, nulos=()):
    """`n` servicios en total; los nombrados están caídos, o sin dato."""
    malos = [(x, 0) for x in caidos] + [(x, None) for x in nulos]
    return [{"tipo": "contenedor", "nombre": "sano-%d" % i, "ok": 1} for i in range(n - len(malos))] + [
        {"tipo": "unidad", "nombre": x, "ok": ok} for x, ok in malos]


def nodo(**cambios):
    return dict({"thor_hace_s": 20, "arranque_hace_s": 5 * DIA, "cpu_temperatura_c": 44, "discos": [], "fs": [fs()], "respaldos": [respaldo()],
                 "cpu_pct": 12, "memoria_pct": 34, "actualizacion": actualizacion(), "servicios": servicios(7)}, **cambios)


NULOS = {"thor_hace_s": None, "arranque_hace_s": None, "cpu_temperatura_c": None, "fs": [], "respaldos": [], "cpu_pct": None, "memoria_pct": None,
         "actualizacion": {"ultimo_exito": None, "hace_s": None, "resultado": None}, "servicios": []}
#: Los tres de la casa, sanos. Vanaheim no tiene respaldo hasta T-064.
SANOS = {
    "midgard": {"cpu_pct": 46, "memoria_pct": 37, "cpu_temperatura_c": 58, "fs": [fs("/", 0.7), fs("/mnt/nas/respaldos", 0.16)],
                "servicios": servicios(23), "respaldos": [respaldo("yggdrasil", 9), respaldo("bifrost", 4)], "actualizacion": actualizacion(3 * DIA)},
    "nidavellir": {"cpu_pct": 11, "memoria_pct": 27, "cpu_temperatura_c": 42, "fs": [fs("/srv/medios/nvme", 0.28), fs("/", 0.6)],
                   "servicios": servicios(50), "respaldos": [respaldo("hive", 6)], "actualizacion": actualizacion(2 * DIA)},
    "vanaheim": {"cpu_pct": 3, "memoria_pct": 24, "cpu_temperatura_c": 51, "fs": [fs("/", 0.82)], "servicios": servicios(4), "respaldos": [],
                 "actualizacion": actualizacion(5 * DIA)},
}
SANAS = (wan("wan1", latencia_p95_ms=41, bajada_mbps=942, subida_mbps=931, slo_bajada_mbps=900, slo_subida_mbps=900, medicion_hace_s=62 * 60),
         wan("wan2", latencia_p95_ms=57, bajada_mbps=388, subida_mbps=379, slo_bajada_mbps=360, slo_subida_mbps=360, medicion_hace_s=3 * HORA))
PIA = {"tunel_up": 1, "desvio_activo": 1, "equipos": 6}


def casa(wans=SANAS, pia=PIA, mas=(), quitar=(), orden=("nidavellir", "vanaheim"), incidentes=(), **nodos):
    """El resumen de una casa en la que todo va bien. `midgard`, `nidavellir` y `vanaheim`: lo que cambia en cada uno.
    `mas`: otros hosts, como (nombre, cambios). `quitar`: hosts que no vienen. `orden`: en el que llegan."""
    d = {n: nodo(**dict(SANOS[n], **nodos.pop(n, {}))) for n in CASA}
    assert not nodos, nodos
    m = d["midgard"]
    todos = [(n, d[n]) for n in orden if n not in quitar] + [(n, nodo(**c)) for n, c in mas]
    return T10.ejemplo("critica", **{
        "wan": [dict(w) for w in wans], "pia": pia, "servicios": m.pop("servicios"),
        "host": dict(m, respaldo={"ultimo_exito": None, "hace_h": None}),
        "hosts": [dict({"nombre": n, "up": 1}, **c) for n, c in todos], "frescura": [], "alertas": [], "avisos": [], "hallazgos": [],
        "incidentes": list(incidentes), "contadores": {"incidentes": len(incidentes), "avisos": 0, "hallazgos": 0},
        "estado_global": {"estado": "NORMAL", "motivo": None}})


def sin_los_nuevos(r):
    """El mismo resumen, de un Nornas anterior a T-021."""
    r = {k: v for k, v in A.copiar(r).items() if k != "pia"}
    for h in [r["host"]] + r["hosts"]:
        for k in ("cpu_pct", "memoria_pct", "actualizacion") + (("respaldos",) if h is not r["host"] else ()):
            del h[k]
    return r


CONFORMES = []  # los que tienen que cumplir el esquema v2: lo comprueba c11


def conforme(r):
    CONFORMES.append(r)
    return r


# --------------------------------------------------------------------------------------------- casos

ARRANCA, lanzar, ver, foto, orden, servidor = A.ARRANCA, A.lanzar, A.ver, A.foto, A.orden, A.servidor


def marca(i):
    """La versión de vanaheimd que lleva el mensaje `i` de una serie. Vör la enseña en el pie (T-020): así se sabe cuál se ve."""
    return "0.0.%d-t" % i


def serie(ident, resumenes, tam=GRANDE, env=None, libre=False, **mas):
    """Un Vör que recibe esos resúmenes uno tras otro, con la foto `0`, `1`… de cada uno. `libre`: no cumplen el esquema a propósito.
    Un elemento puede ser también (resumen, cambios del mensaje)."""
    guion, pasos = [["leer"]], []
    for i, r in enumerate(resumenes):
        r, cambios = r if isinstance(r, tuple) else (r, {})
        if r is not None and not libre:
            conforme(r)
        m = A.linea(A.objeto(**dict({"estado": "NORMAL", "res": r, "version": marca(i)}, **cambios)))
        guion += [["orden", "o%d" % i], ["mandar", m]]
        # Con menos de 80 columnas la versión no cabe en el pie: se da tiempo de sobra.
        pasos += [orden("o%d" % i)] + ([ver(marca(i), 6), foto(str(i), calma=0.06)] if tam[0] >= 80 else [foto(str(i), calma=1)])
    return A.caso(ident, [ARRANCA, lanzar(tam, env=env)] + pasos, servidor(guion), **mas)


class _Entorno(A._Entorno):
    """El de T-020, con lo único que hace falta aquí: `vor` y `vanaheimd`."""

    def _compilar(self):
        poner = " && mkdir -p %s && install -m 0755 $CARGO_TARGET_DIR/release/%s %s"
        self.exigir("entorno: no se pudo preparar el árbol",
                    "[ -d /cache ] && mkdir -p /cache/registry && ln -s /cache/registry /usr/local/cargo/registry; "
                    "chown -R 0:0 /src && find /src -type f -exec touch {} +")
        for p in ("vor", "vanaheimd"):
            self.exigir("no compila " + p, "cd /src && cargo build --release --locked -p %s --bin %s" % (p, p) + poner % (A.PROGRAMAS, p, A.PROGRAMAS))
        T11._Entorno._cortar_red(self.nombre)


def tiempos():
    return (A.tiempos() or "").replace("T-020", "T-021")


# --------------------------------------------------------------------------------------------- lo que se ve

_CUBO = (0, 95, 135, 175, 215, 255)
_DIECISEIS = ((0, 0, 0), (170, 0, 0), (0, 170, 0), (170, 120, 0), (0, 0, 170), (170, 0, 170), (0, 170, 170), (170, 170, 170),
              (85, 85, 85), (255, 85, 85), (85, 255, 85), (255, 230, 85), (85, 85, 255), (255, 85, 255), (85, 255, 255), (255, 255, 255))


def _rgb(color):
    if color is None:
        return None
    if isinstance(color, int):  # 30-37, 40-47, 90-97 y 100-107
        return _DIECISEIS[color % 10 + (8 if color >= 90 else 0)]
    if color[0] == 2:
        return tuple(color[1:])
    n = color[1]
    if n < 16:
        return _DIECISEIS[n]
    if n < 232:
        n -= 16
        return _CUBO[n // 36], _CUBO[n // 6 % 6], _CUBO[n % 6]
    return (8 + 10 * (n - 232),) * 3


def tono(estilo):
    """Rojo, ámbar o verde, si la tinta o el fondo lo son. Los demás colores no significan nada."""
    for color in estilo[1:]:
        rgb = _rgb(color)
        if rgb is None or max(rgb) - min(rgb) < 50:
            continue
        r, g, b = (x / 255 for x in rgb)
        alto, bajo = max(r, g, b), min(r, g, b)
        matiz = 60 * {r: lambda: ((g - b) / (alto - bajo)) % 6, g: lambda: (b - r) / (alto - bajo) + 2,
                      b: lambda: (r - g) / (alto - bajo) + 4}[alto]()
        if matiz < 20 or matiz > 335:
            return ROJO
        if matiz < 70:
            return AMBAR
        if matiz < 165:
            return VERDE
    return None


SIN_ESTILO = (frozenset(), None, None)


class Texto:
    """Un trozo de pantalla en una línea: los caracteres, cada uno con su estilo. Los bordes de los bloques son espacios."""

    def __init__(self, filas):
        self.texto, self.estilos, self.cortes = "", [], []
        for fila in filas:
            self.cortes.append(len(self.texto))
            for x, e in fila + [(" ", SIN_ESTILO)]:
                x = re.sub(r"[─-╿│|]", " ", x)
                self.texto += x
                self.estilos += [e] * len(x)

    def renglon(self, i):
        return sum(1 for c in self.cortes if c <= i) - 1

    def tonos(self, a=0, b=None):
        """Los colores con significado que hay en un tramo, sin contar los espacios."""
        b = len(self.texto) if b is None else b
        return {tono(e) for x, e in zip(self.texto[a:b], self.estilos[a:b]) if not x.isspace()} - {None}

    def __str__(self):
        return " / ".join(self.texto[a:b].rstrip() for a, b in zip(self.cortes, self.cortes[1:] + [len(self.texto)]))


def renglones(f, bloque):
    f0, f1, c0, c1 = f.rectangulo(bloque)
    return [f.celdas[i][c0:c1] for i in range(f0, f1)]


def _llano(fila):
    return re.sub(r"[─-╿│|]", " ", "".join(x[0] for x in fila))


def empieza(fila, nombre):
    """El nombre es lo primero que hay en la línea, quitando una marca."""
    return re.match(r"\W*%s(?![\w.-])" % re.escape(nombre), _llano(fila)) is not None


def fila_wan(f, nombre):
    """La fila de una WAN, o de PIA; None si no está."""
    return next((Texto([x]) for x in renglones(f, RED) if empieza(x, nombre)), None)


def tramo(f, nombre, otros=CASA):
    """Lo de un nodo: desde la línea que empieza por su nombre hasta la del nodo siguiente. None si no está."""
    filas = renglones(f, NODOS)
    donde = {n: next((i for i, x in enumerate(filas) if empieza(x, n)), None) for n in set(otros) | {nombre}}
    i = donde[nombre]
    if i is None:
        return None
    return Texto(filas[i:min([x for x in donde.values() if x is not None and x > i] + [len(filas)])])


def nodos_a_la_vista(f, nombres=CASA):
    """Los nombres, en el orden en el que se ven."""
    filas = renglones(f, NODOS)
    return [n for x in filas for n in nombres if empieza(x, n)]


def cabeza(t, nombre):
    """El color de una WAN, de PIA o de un nodo: el de lo que va desde el principio de su línea hasta el final de su nombre."""
    return t.tonos(0, t.texto.index(nombre) + len(nombre))


RE_CIFRA = re.compile(r"(?<![\w.,])-?\d+(?:[.,]\d+)?")
RE_EDAD = re.compile(r"(?<![\w.,/])(\d+) ?(min|días?|s|h|d)(?!\w)")
UNIDADES = {"s": 1, "min": 60, "h": HORA, "d": DIA, "día": DIA, "días": DIA}


def _vale(escrito, valor):
    """Lo escrito es el valor, redondeado a los decimales que lleve. Truncado también vale."""
    decimales = len(re.split("[.,]", escrito)[1]) if re.search("[.,]", escrito) else 0
    return abs(float(escrito.replace(",", ".")) - valor) < 10 ** -decimales


def cifra(t, valor, desde=0):
    """(principio, final) de la primera cifra que es ese valor. None si no está."""
    return next(((m.start(), m.end()) for m in RE_CIFRA.finditer(t.texto, desde) if _vale(m.group(), valor)), None)


def edad(t, segundos, desde=0):
    """(principio, final) de la primera antigüedad que es esa, en la unidad que sea y redondeada como sea."""
    return next(((m.start(), m.end()) for m in RE_EDAD.finditer(t.texto, desde)
                 if abs(int(m.group(1)) * UNIDADES[m.group(2)] - segundos) < UNIDADES[m.group(2)]), None)


RE_MENOS_DE_UNA = re.compile(r"(?:(?:menos de|<) ?1|(?<![\w.,/])0) ?h(?!\w)")


def edad_en_horas(t, horas, desde=0):
    """La de un respaldo, que llega en horas enteras: no se sabe de minutos ni de segundos. Con 0, «0 h», «<1 h» o «menos de 1 h»."""
    if horas == 0:
        m = RE_MENOS_DE_UNA.search(t.texto, desde)
        return m and m.span()
    return next(((m.start(), m.end()) for m in RE_EDAD.finditer(t.texto, desde) if UNIDADES[m.group(2)] >= HORA
                 and abs(int(m.group(1)) * UNIDADES[m.group(2)] - horas * HORA) < UNIDADES[m.group(2)]), None)


def forma(t, sin=()):
    """Lo que se lee sin color y sin las cifras: si dos niveles tienen la misma forma, solo los distingue el color."""
    texto = t.texto if isinstance(t, Texto) else t
    for x in sin:
        texto = texto.replace(x, "")
    return " ".join(re.sub(r"\d+(?:[.,]\d+)?", "#", texto).split())


# --------------------------------------------------------------------------------------------- comprobaciones


class ConVor(A.ConVor):

    def setUp(self):
        if A._ENTORNO is None:
            A._ENTORNO = _Entorno()
            A._ENTORNO.preparar()
        super().setUp()

    def fotos(self, ident, n=None):
        """El resultado de una serie y sus fotos. En todas, la cabecera es la misma (regla 11): ningún dato de los bloques la cambia."""
        res = self.caso(ident)
        lista = [self.foto(res, str(i)) for i in range(n if n is not None else sum(1 for m in res.a.marcas if m.isdigit()))]
        for i, f in enumerate(lista):
            if f.columnas >= 80:
                self.assertIn(marca(i), f.pie, "no llegó a verse el mensaje %d.\n%s" % (i, res.ver()))
            self.assertNotIn(A.ILEGIBLE, f.texto.lower(), "da por ilegible el mensaje %d.\n%s" % (i, f))
        self.assertEqual({f.cabecera for f in lista}, {lista[0].cabecera}, "un dato de los bloques cambia la cabecera (regla 11)")
        return lista

    # --- RED

    def wan(self, f, nombre):
        t = fila_wan(f, nombre)
        self.assertIsNotNone(t, "%s no tiene su fila en el bloque RED.\n%s" % (nombre, f))
        return t

    def cifras_de_wan(self, f, w):
        """Regla 1: en la misma línea y en su orden, pérdida, latencia, bajada, subida, mínimo y antigüedad. Devuelve dónde está cada una."""
        t, res, desde = self.wan(f, w["wan"]), {}, 0
        desde = t.texto.index(w["wan"]) + len(w["wan"])
        for que in ("perdida_pct", "latencia_p95_ms", "bajada_mbps", "subida_mbps", "slo_bajada_mbps", "medicion_hace_s"):
            res[que] = (edad if que == "medicion_hace_s" else cifra)(t, w[que], desde)
            self.assertIsNotNone(res[que], "en la fila de %s falta %s=%s, o no está en el orden de la regla 1: «%s»\n%s"
                                 % (w["wan"], que, w[que], t, f))
            desde = res[que][1]
        return t, res

    def nivel(self, t, nombre, esperado, f, que=""):
        """El color de una WAN o de PIA. Sin nivel, puede ir en verde o sin color; con `esperado` a None, tampoco en verde."""
        visto = cabeza(t, nombre)
        bien = visto <= {VERDE} if esperado == VERDE else visto == ({esperado} if esperado else set())
        self.assertTrue(bien, "%s %s: se esperaba %s, se ve %s: «%s»\n%s" % (nombre, que, esperado or "sin color", visto or "sin color", t, f))

    # --- NODOS

    def nodo(self, f, nombre, otros=CASA):
        t = tramo(f, nombre, otros)
        self.assertIsNotNone(t, "%s no tiene su línea en el bloque NODOS Y SERVICIOS.\n%s" % (nombre, f))
        return t

    def cifras_de_nodo(self, f, nombre, d, otros=CASA):
        """AC-103, en este orden: CPU, RAM, temperatura, disco, servicios, respaldo y actualización; lo que falta, «—» (regla 10).
        Devuelve dónde está cada una."""
        t = self.nodo(f, nombre, otros)
        desde, res = t.texto.index(nombre) + len(nombre), {}
        for que, buscar in self._pasos(t, nombre, d):
            res[que] = buscar(desde)
            self.assertIsNotNone(res[que], "en %s falta %s, o no está en el orden de AC-103: «%s»\n%s" % (nombre, que, t, f))
            desde = max(desde, res[que][1])
        return t, res

    @staticmethod
    def _pasos(t, nombre, d):
        texto = lambda x: lambda i: (lambda j: (j, j + len(x)) if j >= 0 else None)(t.texto.find(x, i))  # noqa: E731
        numero = lambda v: texto(RAYA) if v is None else lambda i: cifra(t, v, i)  # noqa: E731
        hace = lambda s: texto(RAYA) if s is None else lambda i: edad(t, s, i)  # noqa: E731
        pasos = [("cpu", numero(d["cpu_pct"])), ("ram", numero(d["memoria_pct"])), ("temperatura", numero(d["cpu_temperatura_c"]))]
        fuera = [x for x in d["fs"] if x["montado"] == 0]
        con = [x for x in d["fs"] if x["tamano_bytes"] and x["libre_bytes"] is not None]
        if fuera or con:
            disco = fuera[0] if fuera else min(con, key=lambda x: x["libre_bytes"] / x["tamano_bytes"])
            dato = texto(SIN_MONTAR) if fuera else numero(100 - 100 * disco["libre_bytes"] / disco["tamano_bytes"])
            i = lambda desde: next((m.start() for m in re.finditer(
                r"(?<![\w/.-])%s(?![\w/.-])" % re.escape(disco["punto"]), t.texto)  # noqa: E731
                                    if m.start() >= desde), None)
            # El punto de montaje puede ir delante o detrás de su dato.
            pasos.append(("disco", lambda desde: dato(desde) if i(desde) is not None else None))
            punto = lambda desde: (lambda p: None if p is None else (p, p + len(disco["punto"])))(i(t.texto.index(nombre)))  # noqa: E731
            pasos.append(("punto", punto))
        else:
            pasos.append(("disco", texto(RAYA)))
        lista = d["servicios"]
        cuenta = r"(?<!\w)%d de %d(?!\w)" % (sum(1 for x in lista if x["ok"] == 1), len(lista))
        pasos.append(("servicios", (lambda i: (lambda m: m and m.span())(re.compile(cuenta).search(t.texto, i))) if lista else texto(RAYA)))
        horas = [x["hace_h"] for x in d["respaldos"]]
        if horas:
            pasos.append(("respaldo", texto(RAYA) if None in horas else lambda i: edad_en_horas(t, max(horas), i)))
        else:
            pasos.append(("respaldo", texto(SIN_RESPALDO if nombre == "vanaheim" else RAYA)))
        return pasos + [("actualizacion", hace(d["actualizacion"]["hace_s"]))]

    def sana(self, f, resumen, otros=CASA):
        """Una casa en la que todo va bien se ve entera."""
        for w in resumen["wan"]:
            self.cifras_de_wan(f, w)
        for n, d in datos_de_nodos(resumen).items():
            self.cifras_de_nodo(f, n, d, otros)

    def color(self, t, donde, esperado, f, que):
        """El color de una cifra. `esperado`: rojo, ámbar o None, que admite el verde salvo donde se compruebe aparte."""
        visto = t.tonos(*donde)
        self.assertEqual(visto - {VERDE} if esperado is None else visto, {esperado} - {None}, "%s: «%s» tiene que ir en %s: «%s»\n%s" % (
            que, t.texto[donde[0]:donde[1]], esperado or "ningún color de aviso", t, f))

    def distintas(self, formas, que):
        """Cada nivel se lee sin color."""
        for i, (a, x) in enumerate(formas.items()):
            for b, y in list(formas.items())[i + 1:]:
                self.assertNotEqual(x, y, "%s: sin color, «%s» y «%s» se leen igual" % (que, a, b))

    def sin_avisar(self, f):
        """Todo cabe: ningún «+N» en los dos bloques."""
        for b in (RED, NODOS):
            self.assertIsNone(A.RE_MAS.search(f.bloque(b)), "dice que falta algo en %s, y tiene que caber todo (regla 11).\n%s" % (b, f))

    def lo_que_falta(self, f, bloque, esperado):
        """El «+N» lleva el color de lo peor que esconde: rojo, ámbar o, con None, ninguno de aviso."""
        vistos = set()
        for x in map(lambda x: Texto([x]), renglones(f, bloque)):
            for m in A.RE_MAS.finditer(x.texto):
                vistos |= x.tonos(*m.span())
        self.assertRegex(f.bloque(bloque), A.RE_MAS, "no cabe todo en %s y no lo dice.\n%s" % (bloque, f))
        peor = next((c for c in (ROJO, AMBAR) if c in vistos), None)
        self.assertEqual(peor, esperado, "el «+N» de %s tiene que ir en %s.\n%s" % (bloque, esperado or "ningún color de aviso", f))

    def otros_bloques(self, f):
        for b, texto in zip(VACIOS, ("sin incidentes", A.SIN_SENSORES)):  # X1 de T-022
            self.assertIn(texto, f.bloque(b).lower(), "%s no tiene nada que enseñar, y lo dice.\n%s" % (b, f))


def datos_de_nodos(r):
    res = {"midgard": dict(r["host"], servicios=r["servicios"])}
    res.update({h["nombre"]: h for h in r["hosts"]})
    return res


def errores_del_resumen(r):
    """Contra la copia del esquema de yggdrasil, con el validador de T-012, que no conoce `pattern` ni otras tres palabras."""
    def podar(s):
        if isinstance(s, dict):
            return {k: podar(v) for k, v in s.items() if k not in ("pattern", "minLength", "anyOf", "exclusiveMinimum", "minProperties")}
        return [podar(x) for x in s] if isinstance(s, list) else s
    esquema = podar(T10.ESQUEMA)
    return A.T12.validar(json.loads(json.dumps(r)), esquema, esquema, "resumen")

"""Una terminal mínima para las pruebas de T-020 (HIG-291): lo que hay en la pantalla después de cada byte.

Entiende las secuencias que emite crossterm. **Cualquier otra es un error**, que se apunta en `errores` y no para nada:
una orden que nadie esperaba es justo lo que no puede salir de Vör. También son errores los caracteres de control, los
C1 y los que cambian la dirección del texto.

Lo usan el banco, dentro del contenedor, para esperar a que algo aparezca, y las pruebas, fuera, para volver a pasar lo
grabado y mirar la pantalla en cualquier instante. Sin dependencias.
"""

import codecs
import re
import unicodedata

#: Lo que se ve en una celda que nadie ha vuelto a pintar tras un cambio de tamaño.
RESIDUO = "▒"
#: Cambian la dirección del texto que los sigue: el texto se lee como no es.
DIRECCION = frozenset([0x061C, 0x200E, 0x200F] + list(range(0x202A, 0x202F)) + list(range(0x2066, 0x206A)))
#: No se ven o no ocupan sitio, y se quitan antes de dibujar (ADR-0002, punto 5): los Default_Ignorable_Code_Point de Unicode.
INVISIBLES = frozenset([0x00AD, 0x034F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x3164, 0xFEFF, 0xFFA0] + list(range(0x180B, 0x1810)) +
                       list(range(0x200B, 0x200E)) + list(range(0x2060, 0x2066)) + list(range(0x206A, 0x2070)) +
                       list(range(0xFE00, 0xFE10)) + list(range(0xFFF0, 0xFFFC)) + list(range(0xE0000, 0xE1000)))
#: Modos privados que una pantalla de texto puede tocar, con su valor de partida. Al salir tienen que volver a él.
MODOS = {1: False, 7: True, 12: False, 25: True, 1000: False, 1002: False, 1003: False, 1004: False, 1006: False, 1015: False,
         2004: False, 2026: False}
ALTERNATIVAS = (47, 1047, 1049)
NADA = (frozenset(), None, None)
_CSI = re.compile(r"([<=>?]?)([0-9;:]*)([ !\"#$%&'()*+,\-./]*)([@-~])")


def ancho(c):
    if unicodedata.category(c) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1


class Terminal:
    def __init__(self, columnas, filas, responder=None):
        self.columnas, self.filas = max(columnas, 1), max(filas, 1)
        self.responder = responder or (lambda _datos: None)
        self.celdas = {False: self._vacia(), True: self._vacia()}  # la normal y la alternativa
        self.alternativa = False
        self.f = self.c = 0
        self.salto = False  # el cursor espera detrás de la última columna
        self.guardado = {}
        self.estilo = NADA
        self.modos = dict(MODOS)
        self.otros = {}  # forma del cursor y teclado ampliado
        self.errores = []
        self.borrados = 0  # veces que se borra la pantalla entera
        self._texto = codecs.getincrementaldecoder("utf-8")("replace")
        self._resto = ""
        self._cadena = None

    # --- lo que se mira

    @property
    def pantalla(self):
        return self.celdas[self.alternativa]

    def lineas(self, alternativa=None):
        """El texto de cada fila. Un carácter ancho cuenta como dos columnas: el segundo hueco es una cadena vacía."""
        p = self.pantalla if alternativa is None else self.celdas[alternativa]
        return ["".join(x[0] for x in fila).rstrip() for fila in p]

    def texto(self):
        return "\n".join(self.lineas())

    def reposo(self):
        """Lo que tiene que quedar como estaba al salir. La posición y lo escrito se comparan aparte."""
        return {"alternativa": self.alternativa, "modos": {k: v for k, v in self.modos.items() if v != MODOS[k]},
                "estilo": self.estilo == NADA, "otros": {k: v for k, v in self.otros.items() if v}}

    # --- cambios de tamaño

    def _vacia(self):
        return [[(" ", NADA)] * self.columnas for _ in range(self.filas)]

    def redimensionar(self, columnas, filas):
        """Lo que hubiera en la pantalla alternativa deja de valer: se llena de RESIDUO, que Vör tiene que tapar."""
        self.columnas, self.filas = max(columnas, 1), max(filas, 1)
        vieja = self.celdas[False]
        nueva = self._vacia()
        for f, fila in enumerate(vieja[:self.filas]):
            nueva[f][:len(fila)] = fila[:self.columnas]
        self.celdas = {False: nueva, True: [[(RESIDUO, NADA)] * self.columnas for _ in range(self.filas)]}
        self._mover(self.f, self.c)

    # --- lo que llega

    def error(self, que):
        if len(self.errores) < 50:
            self.errores.append(que)

    def escribir(self, datos):
        texto = self._resto + self._texto.decode(datos)
        self._resto, i = "", 0
        while i < len(texto):
            c = texto[i]
            if self._cadena is not None:  # dentro de una OSC, DCS…, hasta BEL o ST
                if c in "\x07\x9c" or texto.startswith("\x1b\\", i):
                    i += 2 if c == "\x1b" else 1
                    self._cadena = None
                elif c == "\x1b" and i + 1 == len(texto):
                    break
                else:
                    i += 1
                continue
            if c == "\x1b":
                n = self._escape(texto, i)
                if n is None:
                    break
                i = n
                continue
            self._caracter(c)
            i += 1
        self._resto = texto[i:]
        if len(self._resto) > 200:
            self.error("secuencia que no acaba: %r" % self._resto[:40])
            self._resto = ""

    def _escape(self, t, i):
        """Una secuencia que empieza en `i`: dónde acaba, o None si aún no ha llegado entera."""
        if i + 1 >= len(t):
            return None
        c = t[i + 1]
        if c == "[":
            m = _CSI.match(t, i + 2)
            if m:
                self._csi(*m.groups())
                return m.end()
            if re.fullmatch(r"[<=>?]?[0-9;:]*[ -/]*", t[i + 2:]):
                return None
            self.error("CSI mal formada: %r" % t[i:i + 20])
            return i + 2
        if c == "7":
            self.guardado["esc"] = (self.f, self.c, self.estilo)
        elif c == "8":
            self.f, self.c, self.estilo = self.guardado.get("esc", (0, 0, NADA))
        elif c in "]PX^_":
            self.error("cadena de órdenes: %r" % t[i:i + 30])
            self._cadena = c
        else:
            self.error("secuencia desconocida: %r" % t[i:i + 10])
        return i + 2

    def _caracter(self, c):
        n = ord(c)
        if c == "\r":
            self.c, self.salto = 0, False
        elif c == "\n":
            self._bajar()
        elif c == "\b":
            self._mover(self.f, self.c - 1)
        elif n < 32 or 127 <= n < 160 or n in DIRECCION or n in (0x2028, 0x2029):
            self.error("carácter de control U+%04X" % n)
        elif n in INVISIBLES:
            self.error("carácter invisible U+%04X" % n)
        elif c == "�":
            self.error("salida que no es UTF-8 o que lleva U+FFFD")
        else:
            self._poner(c)

    def _poner(self, c):
        w = ancho(c)
        if w == 0:  # se añade a lo último escrito
            c0 = self.c if self.salto else self.c - 1
            while c0 > 0 and self.pantalla[self.f][c0][0] == "":
                c0 -= 1
            if c0 >= 0:
                antes, estilo = self.pantalla[self.f][c0]
                self.pantalla[self.f][c0] = (antes + c, estilo)
            return
        if self.salto or self.c + w > self.columnas:
            if self.modos[7] and self.columnas >= w:
                self.c = 0
                self._bajar()
            else:
                self.c = max(self.columnas - w, 0)
            self.salto = False
        fila = self.pantalla[self.f]
        # Pisar la mitad de un carácter ancho lo borra entero.
        if fila[self.c][0] == "" and self.c > 0:
            fila[self.c - 1] = (" ", fila[self.c - 1][1])
        fin = self.c + w
        if fin < self.columnas and fila[fin][0] == "":
            fila[fin] = (" ", fila[fin][1])
        fila[self.c] = (c, self.estilo)
        if w == 2 and self.c + 1 < self.columnas:
            fila[self.c + 1] = ("", self.estilo)
        self.c = fin
        if self.c >= self.columnas:
            self.c, self.salto = self.columnas - 1, True

    def _bajar(self):
        self.salto = False
        if self.f + 1 < self.filas:
            self.f += 1
        else:
            self.pantalla.pop(0)
            self.pantalla.append([(" ", NADA)] * self.columnas)

    def _mover(self, f, c):
        self.f, self.c, self.salto = min(max(f, 0), self.filas - 1), min(max(c, 0), self.columnas - 1), False

    def _borrar(self, f, c0, c1):
        vacio = (" ", (frozenset(), None, self.estilo[2]))
        for c in range(c0, c1):
            self.pantalla[f][c] = vacio

    def _csi(self, prefijo, parametros, intermedio, final):
        entera = "CSI %s%s%s%s" % (prefijo, parametros, intermedio, final)
        if prefijo == "?" and final in "hl" and not intermedio:
            for x in parametros.split(";"):
                self._modo(x, final == "h", entera)
            return
        if final == "u" and prefijo in ("<", ">", "="):
            self.otros["teclado"] = self.otros.get("teclado", 0) + (-1 if prefijo == "<" else 1)
            return
        if prefijo or (intermedio and (intermedio, final) != (" ", "q")):
            return self.error("secuencia desconocida: " + entera)
        if final == "m":
            return self._sgr(parametros, entera)
        if ":" in parametros:
            return self.error("secuencia desconocida: " + entera)
        n = [int(x) if x else 0 for x in parametros.split(";")]
        uno = max(n[0], 1)
        if final == "q":
            self.otros["cursor"] = n[0]
        elif final in "Hf" and len(n) <= 2:
            self._mover(uno - 1, max(n[1] if len(n) > 1 else 1, 1) - 1)
        elif len(n) > 1:
            self.error("secuencia desconocida: " + entera)
        elif final in "ABCD":
            self._mover(self.f + {"A": -uno, "B": uno}.get(final, 0), self.c + {"D": -uno, "C": uno}.get(final, 0))
        elif final in "EF":
            self._mover(self.f + (uno if final == "E" else -uno), 0)
        elif final == "G":
            self._mover(self.f, uno - 1)
        elif final == "d":
            self._mover(uno - 1, self.c)
        elif final == "J" and n[0] in (0, 1, 2, 3):
            self.borrados += n[0] == 2
            if n[0] == 0:
                self._borrar(self.f, self.c, self.columnas)
            elif n[0] == 1:
                self._borrar(self.f, 0, self.c + 1)
            if n[0] == 3 and not self.alternativa:
                self.error("borra el historial de la terminal")
            for f in {0: range(self.f + 1, self.filas), 1: range(self.f), 2: range(self.filas), 3: ()}[n[0]]:
                self._borrar(f, 0, self.columnas)
        elif final == "K" and n[0] in (0, 1, 2):
            self._borrar(self.f, 0 if n[0] else self.c, self.c + 1 if n[0] == 1 else self.columnas)
        elif final == "n" and n[0] == 6:
            self.responder(b"\x1b[%d;%dR" % (self.f + 1, self.c + 1))
        elif final == "c" and n[0] == 0:
            self.responder(b"\x1b[?62c")
        else:
            self.error("secuencia desconocida: " + entera)

    def _modo(self, x, valor, entera):
        n = int(x) if x.isdigit() else -1
        if n in ALTERNATIVAS:
            if valor and not self.alternativa:
                self.guardado["alt"] = (self.f, self.c, self.estilo)
                self.celdas[True] = self._vacia()
            if not valor and not self.alternativa:  # una terminal de verdad mueve el cursor a donde estuviera guardado
                self.error("sale de la pantalla alternativa sin estar en ella")
            self.alternativa = valor
            if not valor and n == 1049 and "alt" in self.guardado:
                f, c, self.estilo = self.guardado.pop("alt")
                self._mover(f, c)
        elif n in self.modos:
            self.modos[n] = valor
        else:
            self.error("modo desconocido: " + entera)

    def _sgr(self, parametros, entera):
        if ":" in parametros:
            return self.error("secuencia desconocida: " + entera)
        n = [int(x) if x else 0 for x in parametros.split(";")]
        atributos, tinta, fondo = self.estilo
        while n:
            x = n.pop(0)
            if x == 0:
                atributos, tinta, fondo = NADA
            elif 1 <= x <= 9:
                atributos |= {x}
            elif x == 22:
                atributos -= {1, 2}
            elif x in (23, 24, 25, 27, 28, 29):
                atributos -= {x - 20} | ({6} if x == 25 else set())
            elif 30 <= x <= 37 or 90 <= x <= 97:
                tinta = x
            elif 40 <= x <= 47 or 100 <= x <= 107:
                fondo = x
            elif x == 39:
                tinta = None
            elif x == 49:
                fondo = None
            elif x in (38, 48, 58) and n and n[0] in (2, 5):
                cuantos = 4 if n[0] == 2 else 2
                color, n = tuple(n[:cuantos]), n[cuantos:]
                if len(color) != cuantos or any(y > 255 for y in color):
                    return self.error("color mal formado: " + entera)
                if x != 58:
                    tinta, fondo = (color, fondo) if x == 38 else (tinta, color)
            elif x != 59:
                return self.error("estilo desconocido: " + entera)
        self.estilo = (frozenset(atributos), tinta, fondo)

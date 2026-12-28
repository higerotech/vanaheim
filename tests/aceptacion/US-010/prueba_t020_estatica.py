"""T-020 (HIG-291) · nivel 1 (estático): el crate, sin `unsafe` ni red ni procesos, sin datos reales; y el propio oráculo.

Oráculo: AGENTS.md; X1 de T-020, regla 1 y ratatui 0.30.2; ADR-0002, punto 5 (Vör no abre conexiones de red).
"""

import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t020 as A  # noqa: E402
import prueba_t020_frescura  # noqa: E402,F401  (registran sus mensajes, que mira e14)
import prueba_t020_mensajes  # noqa: E402,F401
import prueba_t020_pantalla  # noqa: E402,F401
import prueba_t020_terminal  # noqa: E402,F401

T1, T11 = A.T1, A.T11
AQUI = os.path.dirname(os.path.abspath(__file__))
PROPIOS = [f for f in os.listdir(AQUI) if "t020" in f or f == "README.md"]
DE_DOCUMENTACION = ("192.0.2.", "198.51.100.", "203.0.113.", "127.", "0.0.0.0")
#: Un `vor` que no abre red ni lanza procesos no los necesita.
CRATES_DE_RED = {"tokio", "async-std", "smol", "hyper", "reqwest", "ureq", "socket2", "curl", "openssl", "rustls"}
PROHIBIDO = r"\bstd\s*::\s*net\b|\bTcp(?:Stream|Listener)\b|\bUdpSocket\b|\bprocess\s*::\s*Command\b|\bCommand\s*::\s*new\b"


class E_Estatica(unittest.TestCase):

    def fuentes(self):
        p = A.ruta(*A.CRATE)
        if not os.path.exists(os.path.join(p, "Cargo.toml")):
            self.fail(A.falta(os.path.join(p, "Cargo.toml")))
        res = [os.path.join(d, f) for d, _s, fs in os.walk(p) for f in fs if f.endswith(".rs")]
        self.assertTrue(res, "crates/vor no tiene código")
        return res

    def test_e11_el_crate(self):
        fuentes = self.fuentes()
        m = T1.cargar_toml(*A.CRATE, "Cargo.toml")
        self.assertIn("crates/vor", T1.Workspace().miembros() + ["crates/vor"] * ("crates/*" in T1.Workspace().miembros()))
        self.assertIs(m.get("lints", {}).get("workspace"), True, "no hereda los lints del workspace (AGENTS.md)")
        self.assertIn("ipc", m.get("dependencies", {}), "la conexión con vanaheimd es la de `ipc`, que comprueba quién es (THR-027)")
        for p in fuentes:
            self.assertIsNone(re.search(r"\bunsafe\b(?!_code)", T1.limpiar_rust(A.leer(p))), "%s usa unsafe" % A.rel(p))
        ratatui = [p["version"] for p in T1.cargar_toml("Cargo.lock")["package"] if p["name"] == "ratatui"]
        self.assertEqual(ratatui, [A.RATATUI], "ratatui en Cargo.lock")

    def test_e12_ni_red_ni_procesos_ni_otros_sockets(self):
        fuentes = self.fuentes()
        tablas = T1.tablas_de_dependencias(T1.cargar_toml(*A.CRATE, "Cargo.toml"))
        usa = {T1.nombre_real(c, e) for _t, d in tablas for c, e in d.items()}
        self.assertEqual(usa & CRATES_DE_RED, set(), "Vör no abre conexiones de red (ADR-0002, punto 5)")
        for p in fuentes:
            if os.path.basename(p) == "build.rs":  # puede llamar a git
                continue
            texto = T1.limpiar_rust(A.leer(p))
            self.assertIsNone(re.search(PROHIBIDO, texto), "%s abre red o lanza procesos" % A.rel(p))
            self.assertNotRegex(A.leer(p), r"(?:acciones|energia)\.sock", "%s: solo estado.sock (regla 1)" % A.rel(p))

    def test_e13_sin_direcciones_reales(self):
        for p in self.fuentes() + [os.path.join(AQUI, f) for f in PROPIOS]:
            texto = A.leer(p)
            self.assertEqual([x for x in T11.RE_IPV4.findall(texto) if not x.startswith(DE_DOCUMENTACION)], [],
                             "%s: solo direcciones RFC 5737 o loopback" % A.rel(p))
            self.assertEqual(T1.RE_MAC.findall(texto), [], "%s lleva una MAC" % A.rel(p))


class E_Oraculo(unittest.TestCase):

    def test_e14_los_mensajes_cumplen_el_contrato(self):
        self.assertGreater(len(A.BUENOS), 200)
        for d in A.BUENOS:
            self.assertEqual(A.T12.errores_de_contrato(d), [], json.dumps(d)[:200])
            self.assertLessEqual(len(A.linea(d)), A.T12.MENSAJE_MAXIMO)
        self.assertEqual(A.T12.errores_de_contrato(A.SUSCRIBIR, "suscribir"), [])

    def test_e15_la_terminal_de_prueba(self):
        t = A.Terminal(10, 3)
        for trozo in (b"\x1b[?1049h\x1b[2J\x1b[2;3H\x1b[1;38;5;9mhol", b"a\x1b[0m \xe5", b"\x85\xa8\x1b[", b"3;1H\xc3\xb1e\xcc\x81"):
            t.escribir(trozo)
        self.assertEqual((t.lineas(), t.errores), (["", "  hola 全", "ñe\u0301"], []))
        self.assertEqual(t.pantalla[1][2], ("h", (frozenset([1]), (5, 9), None)))
        self.assertEqual((t.pantalla[1][7][0], t.pantalla[1][8][0]), ("全", ""))
        t.escribir(b"\x1b[1;1Hlarga y mas")  # sigue en la línea siguiente, y pisa
        self.assertEqual(t.lineas()[:2], ["larga y ma", "s hola 全"])
        t.escribir(b"\x1b[2;9Hx")  # media 全
        self.assertEqual(t.lineas()[1], "s hola  x")
        self.assertEqual(t.reposo()["alternativa"], True)
        t.redimensionar(4, 2)
        self.assertEqual(t.lineas(), [A.RESIDUO * 4] * 2)
        t.escribir(b"\x1b[?25l\x1b[?1049l")
        self.assertEqual((t.reposo()["alternativa"], t.reposo()["modos"], t.lineas()), (False, {25: False}, ["", ""]))
        for malo in (b"\x07", b"\x1b]0;x\x07", b"\x1bc", b"\x1b[5i", b"\x1b[?9999h", b"\xc2\x9b2J", "\u202e".encode(), b"\x7f", b"\xff", b"\x1b[3;4r",
                     b"\x1b[77m", b"\x1bPq\x1b\\", b"\x1b[3J", b"\x1b(0", b"\x1b[?1049l", "\u200b".encode(), "\ufe0f".encode()):
            t = A.Terminal(10, 3)
            t.escribir(malo + b"a")
            self.assertTrue(t.errores, malo)

    def test_e16_los_bloques(self):
        """`Vista` encuentra los bloques en las dos distribuciones, con bordes o sin ellos."""
        t = A.Terminal(60, 9)
        for f, x in enumerate(("DEGRADADA hace 12 s", "┌RED" + "─" * 25 + "┐┌ALERTAS" + "─" * 21 + "┐", "│ wan1", "└", "┌NODOS Y SERVICIOS", "│ z", "└")):
            t.escribir(("\x1b[%d;1H%s" % (f + 1, x)).encode())
        t.escribir("\x1b[3;31H│ y\x1b[5;31H┌SENSORES\x1b[6;31H│ s\x1b[9;1Hq vor".encode())
        v = A.Vista(t, 0)
        self.assertTrue(v.completa() and v.dos_columnas())
        self.assertEqual([v.bloque(b) for b in A.BLOQUES], ["wan1", "z", "y", "s"])
        self.assertEqual((v.estados(), v.pie), (["DEGRADADA"], "q vor"))
        t = A.Terminal(30, 9)
        for f, x in enumerate(("SIN DATOS", " RED", "  wan1", " NODOS Y SERVICIOS", "  a", " ALERTAS", "  b", " SENSORES", "pie")):
            t.escribir(("\x1b[%d;1H%s" % (f + 1, x)).encode())
        v = A.Vista(t, 0)
        self.assertFalse(v.dos_columnas())
        self.assertEqual([v.bloque(b) for b in A.BLOQUES], ["wan1", "a", "b", ""])


if __name__ == "__main__":
    unittest.main()

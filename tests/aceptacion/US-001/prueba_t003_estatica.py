"""Nivel 1 (estático, sin Docker) de las pruebas de aceptación protegidas de T-003 (HIG-275).

Comprueba el crate `crates/instalar` sin compilarlo: que es miembro del workspace, que produce el binario
`vanaheim-instalar`, que hereda los lints del workspace y prohíbe `unsafe`, que está en Cargo.lock, que la clave
pública es la ruta fija /etc/vanaheim/minisign.pub sin forma de cambiarla, que no descarga nada y que no verifica con
programas externos. El oráculo y su origen están en apoyo_t003.py; el contrato, en la sección T-003 del README.

Si falta el crate, cada prueba falla con «falta ...».
"""

import os
import re
import unittest

import apoyo_t001 as T1
import apoyo_t003 as A


class _ConCrate(unittest.TestCase):
    """Carga crates/instalar/Cargo.toml una vez por clase; cada prueba falla con «falta ...» si no existe."""

    @classmethod
    def setUpClass(cls):
        cls.error = None
        try:
            cls.m = A.manifiesto()
        except AssertionError as e:
            cls.m, cls.error = None, str(e)
            return
        except ValueError as e:
            cls.m, cls.error = None, "crates/instalar/Cargo.toml no es TOML válido: %s" % e
            return
        cls.fuentes = {p: A.leer(p) for p in T1.ficheros_rust(*(A.CRATE + ("src",)))}
        cls.limpias = {p: T1.limpiar_rust(t) for p, t in cls.fuentes.items()}

    def setUp(self):
        if self.error:
            self.fail(self.error)


class E_Crate(_ConCrate):
    """X1 punto 1: crate del workspace que produce vanaheim-instalar."""

    def test_e01_miembro_del_workspace(self):
        ws = T1.cargar_toml(*T1.CARGO_TOML).get("workspace") or {}
        miembros = [str(m).strip().rstrip("/").replace("\\", "/") for m in ws.get("members") or []]
        excl = [str(m).strip().rstrip("/") for m in ws.get("exclude") or []]
        import fnmatch
        dentro = any(m == A.MIEMBRO or fnmatch.fnmatchcase(A.MIEMBRO, m) for m in miembros) and A.MIEMBRO not in excl
        self.assertTrue(dentro, "falta %s en [workspace].members de Cargo.toml (X1 punto 1); members = %r"
                        % (A.MIEMBRO, miembros))

    def test_e02_binario_vanaheim_instalar(self):
        paquete = self.m.get("package") or {}
        bins = [b for b in self.m.get("bin") or [] if b.get("name") == A.BINARIO]
        self.assertTrue(bins or paquete.get("name") == A.BINARIO,
                        "falta el binario %s: crates/instalar/Cargo.toml tiene que declarar [[bin]] name = \"%s\" o "
                        "llamar así al paquete (X1 punto 1)" % (A.BINARIO, A.BINARIO))
        raices = [p for p in A.raices_de_binario() if not p.endswith("lib.rs")]
        self.assertTrue(raices and all(os.path.isfile(p) for p in raices),
                        "falta %s, la raíz del binario %s" % (", ".join(A.rel(p) for p in raices) or "src/main.rs",
                                                              A.BINARIO))

    def test_e03_lints_del_workspace(self):
        self.assertIs((self.m.get("lints") or {}).get("workspace"), True,
                      "crates/instalar/Cargo.toml tiene que declarar [lints] workspace = true: sin eso no se aplican "
                      "unsafe_code = forbid ni los lints de clippy del workspace (AGENTS.md)")

    def test_e04_forbid_unsafe_en_cada_raiz(self):
        malos = []
        for p in A.raices_de_binario():
            if not os.path.isfile(p):
                malos.append("%s (no existe)" % A.rel(p))
                continue
            attrs = [re.sub(r"\s+", "", a) for a in T1.atributos_internos_iniciales(T1.limpiar_rust(A.leer(p)))]
            if not any(re.fullmatch(r"#!\[forbid\((?:[\w:]+,)*unsafe_code(?:,[\w:]+)*\)\]", a) for a in attrs):
                malos.append(A.rel(p))
        self.assertEqual(malos, [], "cada raíz del crate empieza con #![forbid(unsafe_code)] (AGENTS.md, dod_base): %s"
                         % malos)

    def test_e05_sin_unsafe(self):
        malos = ["%s:%d" % (A.rel(p), t[:m.start()].count("\n") + 1)
                 for p, t in self.limpias.items() for m in re.finditer(r"\bunsafe\b", t)]
        self.assertEqual(malos, [], "sin unsafe en crates/instalar (AGENTS.md): %s" % malos)

    def test_e06_en_cargo_lock(self):
        nombre = (self.m.get("package") or {}).get("name")
        p = A.ruta("Cargo.lock")
        if not os.path.isfile(p):
            self.fail(A.falta(p))
        lock = T1.cargar_toml("Cargo.lock")
        nombres = {x.get("name") for x in lock.get("package") or []}
        self.assertIn(nombre, nombres, "falta el paquete %r en Cargo.lock: el CI compila con --locked (RNF-105)" % nombre)

    def test_e07_sin_datos_reales(self):
        malos = []
        base = A.ruta(*A.CRATE)
        for d, subdirs, fs in os.walk(base):
            subdirs[:] = [s for s in subdirs if s not in ("target", ".git")]
            for f in fs:
                p = os.path.join(d, f)
                try:
                    t = A.leer(p)
                except (UnicodeDecodeError, OSError):
                    continue
                for rx in (A.RE_IP_PRIVADA, A.RE_MAC):
                    malos += ["%s: %s" % (A.rel(p), m.group(0)) for m in rx.finditer(t)]
        self.assertEqual(malos, [], "repo público: ni IP privadas ni MAC en crates/instalar (AGENTS.md); usa RFC 5737: %s"
                         % malos)


class K_Clave(_ConCrate):
    """X1 punto 3: la clave pública es fija, /etc/vanaheim/minisign.pub, sin opción para cambiarla."""

    def test_k01_ruta_fija_en_el_codigo(self):
        literal = '"%s"' % A.CLAVE_PUBLICA
        donde = [A.rel(p) for p, t in self.fuentes.items() if literal in t]
        self.assertTrue(donde, "falta el literal %s en crates/instalar/src: la clave pública es una ruta fija (X1 punto 3, "
                               "ADR-0001)" % literal)

    def test_k02_sin_variables_de_entorno(self):
        malos = ["%s:%d" % (A.rel(p), t[:m.start()].count("\n") + 1)
                 for p, t in self.limpias.items()
                 for m in re.finditer(r"\benv\s*::\s*(?:var|var_os|vars|vars_os)\b|\benv!\s*\(|\boption_env!\s*\(", t)]
        self.assertEqual(malos, [], "crates/instalar no lee variables de entorno: una variable sería una forma de cambiar "
                                    "la clave o las rutas de un programa que corre como root (X1 punto 3; decisión del "
                                    "evaluador, CP-2.1): %s" % malos)

    def test_k03_sin_opcion_de_clave(self):
        rx = re.compile(r'"(-{1,2}[A-Za-z0-9-]*(?:clave|key|pub|minisign)[A-Za-z0-9-]*)"', re.I)
        malos = ["%s: %s" % (A.rel(p), m.group(1)) for p, t in self.fuentes.items() for m in rx.finditer(t)]
        largos = []
        for p, t in self.fuentes.items():
            for m in re.finditer(r"\blong\s*=\s*\"([^\"]*)\"", t):
                if re.search(r"clave|key|pub|minisign", m.group(1), re.I):
                    largos.append("%s: long = %s" % (A.rel(p), m.group(1)))
            for m in re.finditer(r"#\[arg\([^\]]*\)\]\s*(?:pub\s+)?(\w+)\s*:", t):
                if re.search(r"clave|key|pub|minisign", m.group(1), re.I):
                    largos.append("%s: campo %s" % (A.rel(p), m.group(1)))
        self.assertEqual(malos + largos, [], "no puede haber una opción para cambiar la clave pública (X1 punto 3): %s"
                         % (malos + largos))


class R_SinRed(_ConCrate):
    """X1 punto 2: instala sin red; la descarga queda fuera de T-003. Verifica por sí mismo, sin programas externos."""

    def test_s01_sin_clientes_http(self):
        directas = set()
        for _nombre_tabla, tabla in T1.tablas_de_dependencias(self.m):
            for crate, espec in tabla.items():
                directas.add(T1.nombre_real(crate, espec))
        malas = sorted(directas & A.CLIENTES_HTTP)
        nombre = (self.m.get("package") or {}).get("name")
        cierre = set()
        if os.path.isfile(A.ruta("Cargo.lock")):
            cierre = T1.cierre_en_lock(T1.cargar_toml("Cargo.lock"), nombre)
        malas_cierre = sorted(cierre & A.CLIENTES_HTTP)
        self.assertEqual((malas, malas_cierre), ([], []), "crates/instalar no descarga nada (X1 punto 2): clientes HTTP "
                                                          "en dependencias directas %r o en su cierre de Cargo.lock %r"
                         % (malas, malas_cierre))

    def test_s02_sin_sockets(self):
        rx = re.compile(r"\bstd\s*::\s*net\b|\bTcpStream\b|\bUdpSocket\b|\bTcpListener\b")
        malos = ["%s:%d" % (A.rel(p), t[:m.start()].count("\n") + 1)
                 for p, t in self.limpias.items() for m in rx.finditer(t)]
        self.assertEqual(malos, [], "crates/instalar no abre conexiones de red (X1 punto 2): %s" % malos)

    def test_s03_sin_programas_de_verificacion(self):
        rx = re.compile(r'Command\s*::\s*new\s*\(\s*"(?:[^"]*/)?(%s)"' % "|".join(map(re.escape, A.PROGRAMAS_VERIFICACION)))
        malos = ["%s: %s" % (A.rel(p), m.group(1)) for p, t in self.fuentes.items() for m in rx.finditer(t)]
        self.assertEqual(malos, [], "la firma y la suma se verifican en el propio binario, no con programas externos "
                                    "(decisión del evaluador, CP-2.1: el Pi no tiene por qué tenerlos): %s" % malos)


if __name__ == "__main__":
    unittest.main()

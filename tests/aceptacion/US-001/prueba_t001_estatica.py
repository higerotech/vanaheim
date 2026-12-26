"""Nivel 1 (estático, sin Docker) de las pruebas de aceptación protegidas de T-001 (HIG-271).

Comprueba los entregables de la reformulación X1: workspace de Cargo con crates/dominio, Cargo.lock versionado,
`dominio` sin E/S ni unsafe, el CI (.github/workflows/ci.yml), deny.toml y AGENTS.md. El oráculo y su origen están en
apoyo_t001.py.
"""

import os
import re
import unittest

import apoyo_t001 as A


# --------------------------------------------------------------------------------------------- workspace


class W_Workspace(unittest.TestCase):
    """X1 punto 1: workspace con crates/dominio, edición 2024 y rust-version fijada."""

    def test_w01_workspace_con_dominio(self):
        ws = A.Workspace()
        self.assertTrue(ws.incluye_dominio(),
                        "[workspace].members de Cargo.toml debe incluir '%s' (X1) y no excluirlo; members = %r"
                        % (A.MIEMBRO_DOMINIO, ws.miembros()))
        self.assertEqual(ws.paquete.get("name"), "dominio",
                         "crates/dominio/Cargo.toml debe declarar el paquete 'dominio' (X1, architecture.md)")

    def test_w02_edicion_2024(self):
        ws = A.Workspace()
        self.assertEqual(str(ws.efectivo("edition")), A.EDICION,
                         "la edición efectiva de dominio debe ser %s (X1); es %r" % (A.EDICION, ws.efectivo("edition")))

    def test_w03_rust_version_fijada(self):
        ws = A.Workspace()
        rv = ws.efectivo("rust-version")
        self.assertIsNotNone(rv, "dominio debe tener rust-version (directa o heredada de [workspace.package]); X1")
        t = A.version_tupla(rv)
        self.assertIsNotNone(t, "rust-version debe ser una versión numérica como 1.85 o 1.85.0; es %r" % rv)
        self.assertGreaterEqual(t[:2], A.RUST_MINIMA_EDICION_2024,
                                "rust-version %s es incoherente con la edición 2024, que exige Rust 1.85 o posterior"
                                % rv)

    def test_w04_dominio_es_libreria(self):
        A.Workspace()
        lib = A.ruta(*(A.DOMINIO + ("src", "lib.rs")))
        self.assertTrue(os.path.isfile(lib), A.falta(lib) + "; dominio es una librería (X1)")
        manif = A.cargar_toml(*(A.DOMINIO + ("Cargo.toml",)))
        self.assertFalse(manif.get("bin"), "dominio no puede declarar [[bin]]: es una librería sin E/S (X1)")
        for p in (A.ruta(*(A.DOMINIO + ("src", "main.rs"))), A.ruta(*(A.DOMINIO + ("src", "bin")))):
            self.assertFalse(os.path.exists(p), "%s convierte dominio en un binario; es una librería (X1)" % A.rel(p))

    def test_w05_licencia_del_repo(self):
        ws = A.Workspace()
        lic = ws.efectivo("license")
        self.assertIsNotNone(lic, "dominio debe declarar license (la del repo, GPL-3.0: LICENSE); sin ella cargo deny "
                                  "rechaza el crate como sin licencia")
        ids = set(re.split(r"\s+(?:OR|AND)\s+", str(lic).strip("() ")))
        self.assertTrue(ids <= A.LICENCIAS_DEL_REPO,
                        "license de dominio debe ser la del repositorio (GPL-3.0-only o GPL-3.0-or-later); es %r" % lic)


# --------------------------------------------------------------------------------------------- Cargo.lock


class L_CargoLock(unittest.TestCase):
    """RNF-105 y ADR-0001: Cargo.lock versionado."""

    def test_l01_lock_existe_y_contiene_dominio(self):
        lock = A.cargar_toml(*A.CARGO_LOCK)
        nombres = {p.get("name") for p in lock.get("package") or []}
        self.assertIn("dominio", nombres, "Cargo.lock no contiene el paquete dominio: no corresponde al workspace")

    def test_l02_lock_versionado_en_git(self):
        p = A.exigir(*A.CARGO_LOCK)
        rc, out = A.git("rev-parse", "--is-inside-work-tree")
        self.assertEqual(rc, 0, "entorno: %s no es un repositorio git (%s)" % (A.raiz(), out.strip()))
        rc, out = A.git("ls-files", "--error-unmatch", "--", "Cargo.lock")
        self.assertEqual(rc, 0, "Cargo.lock existe pero no está en git (git ls-files no lo lista); RNF-105 exige "
                                "versionarlo: %s" % out.strip())
        rc, _ = A.git("check-ignore", "-q", "--no-index", "--", "Cargo.lock")
        self.assertNotEqual(rc, 0, "Cargo.lock está ignorado por .gitignore; RNF-105 exige versionarlo (%s)" % A.rel(p))


# --------------------------------------------------------------------------------------------- dominio


class D_Dominio(unittest.TestCase):
    """architecture.md principio 2: dominio sin E/S; X1: #![forbid(unsafe_code)]; dod_base: sin supresiones."""

    def fuentes(self):
        fs = A.ficheros_rust(*A.DOMINIO)
        if not fs:
            raise AssertionError(A.falta(A.ruta(*(A.DOMINIO + ("src", "lib.rs")))))
        return [(f, A.limpiar_rust(A.leer(f))) for f in fs]

    def test_d01_forbid_unsafe_code(self):
        lib = A.exigir(*(A.DOMINIO + ("src", "lib.rs")))
        iniciales = A.atributos_internos_iniciales(A.limpiar_rust(A.leer(lib)))
        ok = False
        for a in iniciales:
            m = re.fullmatch(r"#!\s*\[\s*forbid\s*\(([^()]*)\)\s*\]", a)
            if m and "unsafe_code" in [x.strip() for x in m.group(1).split(",")]:
                ok = True
        self.assertTrue(ok, "crates/dominio/src/lib.rs debe empezar con #![forbid(unsafe_code)] (X1; incondicional, en "
                            "la raíz del crate); atributos internos iniciales: %r" % iniciales)

    def test_d02_sin_unsafe(self):
        hallados = []
        for f, limpio in self.fuentes():
            for n, l in enumerate(limpio.splitlines(), 1):
                if re.search(r"\bunsafe\b", l):
                    hallados.append("%s:%d" % (A.rel(f), n))
        self.assertEqual(hallados, [], "dominio no puede tener código unsafe (X1): %s" % hallados)

    def test_d03_sin_modulos_std_de_e_s(self):
        hallados = []
        for f, limpio in self.fuentes():
            mods = A.usos_std_de_e_s(limpio)
            if mods:
                hallados.append("%s: std::%s" % (A.rel(f), ", std::".join(sorted(mods))))
        self.assertEqual(hallados, [], "dominio es puro, sin E/S (architecture.md, principio 2): no puede usar los "
                                       "módulos %s de std; encontrado: %s" % (", ".join(A.MODULOS_STD_DE_E_S), hallados))

    def test_d04_sin_dependencias_de_e_s(self):
        manif = A.cargar_toml(*(A.DOMINIO + ("Cargo.toml",)))
        malas = []
        for tabla, deps in A.tablas_de_dependencias(manif):
            for crate, espec in deps.items():
                if A.nombre_real(crate, espec) in A.CRATES_DE_E_S:
                    malas.append("%s.%s" % (tabla, crate))
        self.assertEqual(malas, [], "dominio no puede depender de crates de E/S (architecture.md, principio 2): %s"
                         % malas)

    def test_d05_cierre_de_dependencias_sin_e_s(self):
        lock = A.cargar_toml(*A.CARGO_LOCK)
        cierre = A.cierre_en_lock(lock, "dominio")
        self.assertIn("dominio", cierre, "Cargo.lock no contiene el paquete dominio")
        malas = sorted(cierre & A.CRATES_DE_E_S)
        self.assertEqual(malas, [], "el cierre de dependencias de dominio en Cargo.lock incluye crates de E/S "
                                    "(architecture.md, principio 2): %s" % malas)

    def test_d06_supresiones_de_lint_justificadas(self):
        sin_razon = []
        for f, limpio in self.fuentes():
            for pos, attr in A.atributos(limpio):
                for m in re.finditer(r"\b(allow|expect)\s*\(", attr):
                    fin = A.tramo_equilibrado(attr, m.end() - 1, "(", ")")
                    if not re.search(r"\breason\s*=", attr[m.start():fin]):
                        sin_razon.append("%s:%d %s" % (A.rel(f), limpio.count("\n", 0, pos) + 1,
                                                       " ".join(attr.split())))
        for partes in (A.CARGO_TOML, A.DOMINIO + ("Cargo.toml",)):
            p = A.ruta(*partes)
            if not os.path.isfile(p):
                continue
            lineas, seccion = A.leer(p).splitlines(), ""
            for n, l in enumerate(lineas):
                s = l.strip()
                if s.startswith("["):
                    seccion = s
                    continue
                if "lints" in seccion and re.search(r"""["']allow["']""", s.split("#", 1)[0]):
                    previa = lineas[n - 1].strip() if n else ""
                    if "#" not in l and not previa.startswith("#"):
                        sin_razon.append("%s:%d %s" % (A.rel(p), n + 1, s))
        self.assertEqual(sin_razon, [], "dod_base: sin supresiones de lint sin justificar. Cada allow/expect necesita "
                                        "reason = \"...\" (o, en Cargo.toml, un comentario): %s" % sin_razon)


# --------------------------------------------------------------------------------------------- CI


class C_CI(unittest.TestCase):
    """X1 punto 4, dod_base, RNF-105, THR-016, ADR-0001 y AC-006 (suite de T-004)."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.w = A.Workflow()
            cls.error = None
        except AssertionError as e:
            cls.w, cls.error = None, str(e)

    def setUp(self):
        if self.error:
            self.fail(self.error)

    def test_c01_disparadores(self):
        on = A.disparadores(self.w.wf)
        self.assertNotIn("pull_request_target", on, "pull_request_target ejecuta código de forks con token de "
                                                    "escritura; el CI usa pull_request")
        self.assertIn("pull_request", on, "el CI debe correr en pull requests (X1); on = %r" % list(on))
        self.assertIn("push", on, "el CI debe correr en push a develop y main (X1); on = %r" % list(on))
        for evento in ("pull_request", "push"):
            cfg = on.get(evento) or {}
            if not isinstance(cfg, dict):
                continue
            for clave in ("paths", "paths-ignore"):
                self.assertNotIn(clave, cfg, "%s.%s hace que el CI no corra en algunos cambios; el CI exigido debe "
                                             "correr siempre (X1, dod_base)" % (evento, clave))
            if "branches" in cfg:
                for rama in A.RAMAS_PUSH:
                    self.assertTrue(A.coincide_rama(rama, cfg["branches"]),
                                    "%s.branches no incluye '%s' (X1); branches = %r" % (evento, rama, cfg["branches"]))
            for rama in A.RAMAS_PUSH:
                self.assertFalse(A.coincide_rama(rama, cfg.get("branches-ignore")),
                                 "%s.branches-ignore excluye '%s' (X1)" % (evento, rama))
            if evento == "push" and ("tags" in cfg or "tags-ignore" in cfg):
                self.assertTrue("branches" in cfg or "branches-ignore" in cfg,
                                "push con solo tags no corre en push a ramas; X1 exige develop y main")

    def test_c02_permisos_de_solo_lectura(self):
        wf = self.w.wf
        self.assertIn("permissions", wf, "ci.yml debe fijar permissions en la raíz (X1: solo lectura); sin ella el "
                                         "token puede tener escritura")
        bloques = [("raíz", wf.get("permissions"))]
        bloques += [("trabajo '%s'" % j, job.get("permissions")) for j, job in A.trabajos(wf).items()
                    if isinstance(job, dict) and "permissions" in job]
        for donde, p in bloques:
            if isinstance(p, str):
                self.assertIn(p, ("read-all", "none"), "permissions de %s es %r; X1 exige solo lectura" % (donde, p))
            elif isinstance(p, dict):
                for alcance, nivel in p.items():
                    self.assertIn(str(nivel), ("read", "none"),
                                  "permissions de %s da '%s: %s'; X1 exige solo lectura" % (donde, alcance, nivel))
            elif p is not None:
                self.fail("permissions de %s no se entiende: %r" % (donde, p))

    def test_c03_acciones_fijadas_por_sha(self):
        malas = []
        for donde, uses in self.w.usos():
            if uses.startswith("./"):
                continue
            if uses.startswith("docker://"):
                if not re.search(r"@sha256:[0-9a-f]{64}$", uses):
                    malas.append("%s: %s" % (donde, uses))
                continue
            if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[^@\s]+)?@[0-9a-f]{40}", uses):
                malas.append("%s: %s" % (donde, uses))
        self.assertEqual(malas, [], "THR-016 y X1: cada acción de terceros va fijada por el SHA completo de un commit "
                                    "(40 hex), no por etiqueta ni rama: %s" % malas)

    def test_c04_cargo_fmt_check(self):
        segs = self.w.segmentos_de("fmt")
        self.assertTrue(segs, "falta 'cargo fmt --check' en el CI (X1, dod_base)")
        self.assertTrue(any(re.search(r"(?:^|\s)--check\b", s) for _o, s in segs),
                        "cargo fmt debe ir con --check (X1, dod_base): %r" % [s for _o, s in segs])

    def test_c05_cargo_clippy_deny_warnings(self):
        segs = self.w.segmentos_de("clippy")
        self.assertTrue(segs, "falta 'cargo clippy' en el CI (X1, dod_base)")
        rx = r"(?:^|\s)(?:-D\s*warnings|--deny[=\s]+warnings|-D\s*=\s*warnings)\b"
        con = [s for o, s in segs if re.search(rx, s) or re.search(rx, o.env.get("RUSTFLAGS", ""))]
        self.assertTrue(con, "cargo clippy debe ir con -D warnings (dod_base); segmentos: %r" % [s for _o, s in segs])
        self.assertTrue(any(re.search(r"(?:^|\s)--all-targets\b", s) for s in con),
                        "cargo clippy -D warnings debe ir con --all-targets, como el nivel 2 de estas pruebas: sin él "
                        "el CI no revisa el código de las pruebas y puede quedar verde con el nivel 2 en rojo; "
                        "segmentos: %r" % con)
        for _o, s in segs:
            self.assertIsNone(re.search(r"(?:^|\s)(?:-A\s*\S|--allow[=\s]|--cap-lints\b)", s),
                              "cargo clippy no puede suprimir lints con -A, --allow o --cap-lints (dod_base: sin "
                              "supresiones sin justificar): %r" % s)

    def test_c06_cargo_test(self):
        segs = [s for _o, s in self.w.segmentos_de("test") if "--no-run" not in s]
        self.assertTrue(segs, "falta 'cargo test' (que ejecute las pruebas, sin --no-run) en el CI (X1, dod_base)")

    def test_c07_cargo_deny_check(self):
        segs = [s for _o, s in self.w.segmentos_de("deny") if re.search(r"\bcheck\b", s)]
        self.assertTrue(segs, "falta 'cargo deny check' en el CI (RNF-105, ADR-0001, X1)")
        todas = {"advisories", "bans", "licenses", "sources"}
        cubiertas = set()
        for s in segs:
            tras = s.split("check", 1)[1].split()
            nombradas = todas & set(tras)
            cubiertas |= nombradas or todas
        self.assertEqual(cubiertas, todas, "cargo deny check debe cubrir advisories, bans, licenses y sources; "
                                           "faltan %s" % sorted(todas - cubiertas))

    def test_c08_cargo_audit(self):
        segs = self.w.segmentos_de("audit")
        self.assertTrue(segs, "falta 'cargo audit' en el CI (RNF-105, ADR-0001, dod_base)")
        for _o, s in segs:
            self.assertNotIn("--ignore", s, "cargo audit con --ignore suprime avisos sin justificar (dod_base); las "
                                            "excepciones van en deny.toml con reason: %r" % s)
        rx = r"(?:^|\s)(?:-D\s*warnings|--deny[=\s]+warnings)\b"
        self.assertTrue(any(re.search(rx, s) for _o, s in segs),
                        "cargo audit debe ir con --deny warnings (dod_base: 'cargo audit sin avisos abiertos'; sin él "
                        "los avisos unmaintained, unsound y yanked no fallan): %r" % [s for _o, s in segs])

    def test_c09_zigbuild_targets(self):
        self.assertTrue(self.w.segmentos_de("zigbuild"), "falta la compilación con cargo-zigbuild (ADR-0001, X1)")
        targets = A.targets_zigbuild(self.w)
        for t in A.TARGETS:
            self.assertIn(t, targets, "cargo zigbuild debe compilar para %s (ADR-0001, X1); targets vistos: %s"
                          % (t, sorted(targets)))

    def test_c10_gitleaks_como_binario(self):
        for donde, uses in self.w.usos():
            self.assertNotIn(A.ACCION_GITLEAKS_PROHIBIDA, uses.lower(),
                             "%s usa %s, que pide licencia a las organizaciones; X1 exige el binario" % (donde, uses))
        segs = self.w.segmentos_de("gitleaks")
        self.assertTrue(segs, "falta gitleaks ejecutado como binario (p. ej. 'gitleaks git' o 'gitleaks detect'); "
                              "dod_base y X1")
        # CP-2.1, Jeremi, 2026-12-25: gitleaks revisa el historial, así que su trabajo hace el checkout completo.
        for jid in sorted({o.id_trabajo for o, _s in segs}):
            job = A.trabajos(self.w.wf)[jid]
            completo = any(str(p.get("uses") or "").lower().startswith("actions/checkout@")
                           and isinstance(p.get("with"), dict) and str(p["with"].get("fetch-depth")) == "0"
                           for p in A.pasos(job))
            self.assertTrue(completo, "el trabajo '%s' de gitleaks debe hacer el checkout con fetch-depth: 0; con un "
                                      "solo commit no revisa el historial (CP-2.1, Jeremi, 2026-12-25)" % jid)

    def test_c11_descargas_verificadas(self):
        for o in self.w.ordenes:
            if re.search(r"\b(?:curl|wget)\b", o.linea):
                self.assertIsNone(re.search(r"\b(?:curl|wget)\b[^|]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b|"
                                            r"\b(?:curl|wget)\b[^|]*\|\s*(?:sudo\s+)?(?:tar|python3?|bash|sh)\b",
                                            o.linea),
                                  "%s canaliza una descarga directamente a un intérprete o a tar, sin verificar su "
                                  "SHA-256 (THR-016): %r" % (o.donde(), o.linea))
        trabajos_con_descarga = {o.id_trabajo for o in self.w.ordenes if re.search(r"\b(?:curl|wget)\b", o.linea)}
        for jid in sorted(trabajos_con_descarga):
            texto = A.texto_de_trabajo(self.w.wf, A.trabajos(self.w.wf)[jid])
            verifica = re.search(r"\b(?:sha256sum|shasum\s+-a\s*256)\b[^\n|;&]*(?:\s-c\b|\s--check\b)", texto)
            self.assertTrue(verifica, "el trabajo '%s' descarga con curl o wget y no verifica el SHA-256 con "
                                      "'sha256sum -c' (THR-016, X1)" % jid)
            self.assertTrue(re.search(r"(?<![0-9a-fA-F])[0-9a-f]{64}(?![0-9a-fA-F])", texto),
                            "el trabajo '%s' descarga binarios pero no fija ninguna suma SHA-256 (64 hex) en el propio "
                            "workflow: verificar contra una suma descargada del mismo sitio no protege (THR-016)" % jid)

    def test_c12_suite_t004_con_docker(self):
        ordenes = [o for o, _s in self.w.segmentos_de("t004")]
        self.assertTrue(ordenes, "falta la suite protegida de T-004 en el CI: 'python %s' (AC-006, X1)" % A.SUITE_T004)
        for o in ordenes:
            job = o.trabajo
            # El paso de T-004 no puede ver VANAHEIM_SIN_DOCKER: ni en su entorno efectivo (workflow, trabajo, paso),
            # ni en su bloque run, ni escrita en $GITHUB_ENV por otro paso del trabajo. Otro paso del mismo trabajo sí
            # puede llevarla en su propio env (el nivel estático de T-001, prueba c16).
            self.assertNotIn("VANAHEIM_SIN_DOCKER", o.env,
                             "el paso de la suite de T-004 (%s) tiene VANAHEIM_SIN_DOCKER en su entorno: la suite "
                             "tiene que correr con Docker (AC-006, X1)" % o.donde())
            self.assertNotIn("VANAHEIM_SIN_DOCKER", o.run,
                             "el bloque run de la suite de T-004 (%s) fija VANAHEIM_SIN_DOCKER: la suite tiene que "
                             "correr con Docker (AC-006, X1)" % o.donde())
            for p in A.pasos(job):
                run = str(p.get("run") or "")
                self.assertFalse("VANAHEIM_SIN_DOCKER" in run and "GITHUB_ENV" in run,
                                 "el trabajo '%s' escribe VANAHEIM_SIN_DOCKER en $GITHUB_ENV: la suite de T-004 tiene "
                                 "que correr con Docker (AC-006, X1)" % o.id_trabajo)
            ro = job.get("runs-on")
            self.assertTrue(isinstance(ro, str) and ro.startswith("ubuntu-"),
                            "el trabajo '%s' debe correr en un runner ubuntu-* de GitHub (Docker privilegiado y "
                            "cgroup v2); runs-on = %r" % (o.id_trabajo, ro))
            self.assertNotIn("container", job, "el trabajo '%s' de la suite de T-004 no puede correr dentro de un "
                                               "container: necesita el Docker del runner" % o.id_trabajo)

    def test_c13_sin_fallos_silenciados(self):
        wf = self.w.wf
        for jid, job in A.trabajos(wf).items():
            if not isinstance(job, dict):
                continue
            for donde, bloque in [("trabajo '%s'" % jid, job)] + [
                    ("trabajo '%s', paso '%s'" % (jid, p.get("name") or p.get("uses") or "?"), p) for p in A.pasos(job)]:
                self.assertFalse(A.verdadero(bloque.get("continue-on-error")),
                                 "%s tiene continue-on-error: el CI tiene que fallar si falla una comprobación "
                                 "(dod_base)" % donde)
                cond = bloque.get("if")
                self.assertFalse(cond is False or str(cond).strip().lower() in ("false", "${{ false }}"),
                                 "%s está desactivado con if: false" % donde)
        for clave in ("fmt", "clippy", "test", "deny", "audit", "zigbuild", "gitleaks", "t004", "t001"):
            for o, _s in self.w.segmentos_de(clave):
                if o.sintetica:
                    continue
                self.assertNotIn("||", o.linea, "%s silencia el fallo de una comprobación con '||': %r"
                                 % (o.donde(), o.linea))
                self.assertIsNone(re.search(r"(?m)^\s*set\s+\+e\b", o.run),
                                  "%s desactiva set -e en el bloque de una comprobación" % o.donde())

    def test_c14_toolchain_fijada_y_coherente(self):
        rv = A.Workspace().efectivo("rust-version")
        t_rv = A.version_tupla(rv)
        self.assertIsNotNone(t_rv, "rust-version no está fijada en el workspace (X1)")
        tcs = A.toolchains(self.w)
        self.assertTrue(tcs, "el CI no fija ninguna toolchain de Rust: con la que traiga el runner el CI no es "
                             "determinista (dod_base) ni prueba la rust-version %s declarada" % rv)
        malas = []
        for donde, v in tcs:
            t = A.version_tupla(v)
            if t is None or t[:2] != t_rv[:2]:
                malas.append("%s: %r" % (donde, v))
        self.assertEqual(malas, [], "toda toolchain del CI debe ser numérica y coincidir con rust-version = %s en "
                                    "mayor.menor (coherencia X1; stable, beta o nightly no son deterministas, "
                                    "dod_base): %s" % (rv, malas))

    def test_c15_instalaciones_fijadas(self):
        malas = []
        for o in self.w.ordenes:
            for s in o.segmentos:
                if re.search(r"\bcargo\s+install\b", s):
                    if "--locked" not in s.split():
                        malas.append("%s: %r (sin --locked)" % (o.donde(), s))
                    if not re.search(r"(?:--version|--vers)[=\s]+\S|\S@\d", s):
                        malas.append("%s: %r (sin versión fijada)" % (o.donde(), s))
                m = re.search(r"\b(?:pip3?|pipx|uv\s+pip)\s+install\b(.*)", s)
                if m:
                    args = m.group(1).split()
                    paquetes, k = [], 0
                    while k < len(args):
                        a = args[k]
                        if a in ("-r", "--requirement", "-c", "--constraint", "-i", "--index-url"):
                            k += 2
                            continue
                        if not a.startswith("-"):
                            paquetes.append(a)
                        k += 1
                    for pq in paquetes:
                        if "==" not in pq:
                            malas.append("%s: %r (paquete %s sin ==versión)" % (o.donde(), s, pq))
        self.assertEqual(malas, [], "THR-016: las herramientas que instala el CI van con versión fijada (y cargo "
                                    "install con --locked): %s" % malas)

    def test_c16_nivel_estatico_de_t001_en_el_ci(self):
        # CP-2.1, Jeremi, 2026-12-25: el CI ejecuta el nivel estático de esta suite.
        segs = self.w.segmentos_de("t001")
        self.assertTrue(segs, "falta en el CI 'python %s' con VANAHEIM_SIN_DOCKER=1 (CP-2.1, Jeremi, 2026-12-25)"
                        % A.SUITE_T001)
        validas = []
        for o, s in segs:
            en_env = o.env.get("VANAHEIM_SIN_DOCKER") == "1"
            en_linea = re.search(r"(?:^|\s)VANAHEIM_SIN_DOCKER=[\"']?1[\"']?\s+(?:\S+=\S*\s+)*python3?\b", s)
            exportada = re.search(r"(?m)^\s*export\s+VANAHEIM_SIN_DOCKER=[\"']?1[\"']?\s*$", o.run)
            silenciada = (A.verdadero(o.trabajo.get("continue-on-error"))
                          or A.verdadero(o.paso.get("continue-on-error")) or "||" in o.linea)
            if (en_env or en_linea or exportada) and not silenciada:
                validas.append(o)
        self.assertTrue(validas, "el CI ejecuta %s, pero no con VANAHEIM_SIN_DOCKER=1, o con el fallo silenciado "
                                 "(continue-on-error o ||). CP-2.1, Jeremi, 2026-12-25: %r"
                        % (A.SUITE_T001, [o.donde() for o, _s in segs]))


# --------------------------------------------------------------------------------------------- deny.toml


class G_Deny(unittest.TestCase):
    """X1 punto 5 y RNF-105: solo crates.io, avisos como error; licencias permisivas en las dependencias y GPL-3.0
    solo en los crates propios (CP-2.1, Jeremi, 2026-12-25)."""

    def test_g01_solo_crates_io(self):
        d = A.cargar_toml(*A.DENY)
        s = d.get("sources")
        self.assertIsInstance(s, dict, "deny.toml debe tener [sources] (X1: solo crates.io)")
        self.assertEqual(s.get("unknown-registry"), "deny", "[sources] unknown-registry debe ser \"deny\" (X1)")
        self.assertEqual(s.get("unknown-git"), "deny", "[sources] unknown-git debe ser \"deny\" (X1)")
        regs = set(s.get("allow-registry") or [])
        self.assertTrue(regs <= A.REGISTROS_CRATES_IO,
                        "[sources] allow-registry solo puede contener crates.io (X1): %s" % sorted(regs - A.REGISTROS_CRATES_IO))
        self.assertFalse(s.get("allow-git"), "[sources] allow-git debe estar vacío (X1: git denegado): %r"
                         % s.get("allow-git"))
        orgs = s.get("allow-org") or {}
        self.assertFalse(any(orgs.values()) if isinstance(orgs, dict) else orgs,
                         "[sources.allow-org] admite repositorios git de organizaciones (X1: git denegado): %r" % orgs)

    def test_g02_licencias_permisivas(self):
        # CP-2.1, Jeremi, 2026-12-25: las dependencias solo con licencias permisivas; la GPL-3.0 solo para los
        # crates propios del workspace, sin abrir la lista a las dependencias.
        d = A.cargar_toml(*A.DENY)
        lic = d.get("licenses")
        self.assertIsInstance(lic, dict, "deny.toml debe tener [licenses] (X1)")
        allow = lic.get("allow")
        self.assertTrue(isinstance(allow, list) and allow, "[licenses] allow debe ser una lista no vacía (X1)")
        fuera = sorted(set(map(str, allow)) - A.LICENCIAS_PERMITIDAS_DEPENDENCIAS)
        self.assertEqual(fuera, [], "[licenses] allow admite licencias que no son permisivas (CP-2.1, Jeremi, "
                                    "2026-12-25; lista en apoyo_t001.LICENCIAS_PERMITIDAS_DEPENDENCIAS). La GPL-3.0 de "
                                    "los crates propios va con [licenses.private] o con una excepción por crate "
                                    "propio, no en allow: %s" % fuera)
        propios = A.crates_propios()
        excepciones = lic.get("exceptions") or []
        for exc in excepciones:
            extra = set(map(str, (exc or {}).get("allow") or [])) - A.LICENCIAS_PERMITIDAS_DEPENDENCIAS
            if not extra:
                continue
            nombre = A.nombre_de_excepcion(exc)
            self.assertIn(nombre, propios, "[[licenses.exceptions]] admite %s a '%s', que no es un crate propio del "
                                           "workspace (%s): las dependencias solo pueden tener licencias permisivas "
                                           "(CP-2.1, Jeremi, 2026-12-25)" % (sorted(extra), nombre, sorted(propios)))
            self.assertTrue(extra <= A.LICENCIAS_DEL_REPO,
                            "la excepción de '%s' admite %s; a un crate propio solo se le admite la GPL-3.0 del repo"
                            % (nombre, sorted(extra - A.LICENCIAS_DEL_REPO)))
        privado = (lic.get("private") or {}).get("ignore") is True
        for nombre, publish in propios.items():
            por_excepcion = any(A.nombre_de_excepcion(e) == nombre and set(map(str, (e or {}).get("allow") or []))
                                & A.LICENCIAS_DEL_REPO for e in excepciones)
            por_privado = privado and publish in (False, [])
            self.assertTrue(por_excepcion or por_privado,
                            "deny.toml no admite la GPL-3.0 del crate propio '%s'. Usa [licenses.private] ignore = "
                            "true con publish = false en el crate (publish efectivo: %r), o una "
                            "[[licenses.exceptions]] con crate = \"%s\" (CP-2.1, Jeremi, 2026-12-25)"
                            % (nombre, publish, nombre))
        for clave, prohibidos in (("allow-osi-fsf-free", ("both", "either", "osi", "fsf")),
                                  ("copyleft", ("allow", "warn")), ("default", ("allow", "warn")),
                                  ("unlicensed", ("allow", "warn"))):
            self.assertNotIn(str(lic.get(clave)), prohibidos,
                             "[licenses] %s = %r abre la puerta a licencias fuera de la lista (X1)" % (clave, lic.get(clave)))
        if "confidence-threshold" in lic:
            self.assertGreaterEqual(float(lic["confidence-threshold"]), 0.8,
                                    "[licenses] confidence-threshold por debajo del 0.8 por defecto acepta "
                                    "detecciones dudosas")

    def test_g03_avisos_como_error(self):
        d = A.cargar_toml(*A.DENY)
        adv = d.get("advisories") or {}
        self.assertIsInstance(adv, dict, "[advisories] no se entiende")
        for clave in ("vulnerability", "unsound", "notice"):
            if clave in adv:
                self.assertEqual(adv[clave], "deny", "[advisories] %s = %r: X1 exige los avisos como error"
                                 % (clave, adv[clave]))
        if "unmaintained" in adv:
            self.assertNotIn(adv["unmaintained"], ("warn", "allow", "none"),
                             "[advisories] unmaintained = %r: X1 exige los avisos como error" % adv["unmaintained"])
        self.assertNotIn("severity-threshold", adv, "[advisories] severity-threshold deja pasar vulnerabilidades por "
                                                    "debajo del umbral (X1: avisos como error)")
        for urls in (adv.get("db-urls") or []):
            self.assertIn(str(urls).rstrip("/"), A.BASES_DE_AVISOS,
                          "[advisories] db-urls solo puede apuntar a la base de RustSec: %r" % urls)
        for ign in adv.get("ignore") or []:
            self.assertTrue(isinstance(ign, dict) and str(ign.get("reason") or "").strip(),
                            "[advisories] ignore = %r sin reason: dod_base prohíbe supresiones sin justificar" % ign)


# --------------------------------------------------------------------------------------------- AGENTS.md


class A_Agents(unittest.TestCase):
    """X1 punto 3: reglas para agentes."""

    @classmethod
    def setUpClass(cls):
        p = A.ruta(*A.AGENTS)
        cls.texto = A.leer(p) if os.path.isfile(p) else None
        cls.norm = A.normalizar_texto(cls.texto) if cls.texto is not None else None

    def setUp(self):
        if self.texto is None:
            self.fail(A.falta(A.ruta(*A.AGENTS)))

    def contiene(self, *frases, motivo):
        for f in frases:
            self.assertIn(A.normalizar_texto(f), self.norm, "AGENTS.md debe mencionar %r: %s" % (f, motivo))

    def test_a01_pruebas_protegidas(self):
        self.contiene("tests/aceptacion", "protegid", motivo="las pruebas protegidas de tests/aceptacion (X1)")
        self.assertTrue(re.search(r"\b(?:no|nunca|sin|jamas)\b[^.\n]{0,60}\b(?:toca|tocar|tocarlas|modifica|modificar|"
                                  r"modificarlas|edita|editar|editarlas|cambia|cambiar)\b", self.norm),
                        "AGENTS.md debe decir que quien implementa no toca las pruebas protegidas (X1)")

    def test_a02_alcance_cerrado(self):
        self.contiene("alcance", motivo="el alcance cerrado de cada tarea (X1)")
        self.assertTrue(re.search(r"alcance[^.\n]{0,40}\b(?:cerrado|permitido)|(?:cerrado|permitido)[^.\n]{0,40}alcance",
                                  self.norm),
                        "AGENTS.md debe establecer el alcance cerrado o permitido de cada tarea (X1)")

    def test_a03_trailers_de_commit(self):
        for t in ("Refs:", "Spec:", "Assisted-by:"):
            self.contiene(t, motivo="trailer de commit obligatorio (X1)")

    def test_a04_commits_en_espanol_sin_acentos(self):
        self.contiene("espanol", motivo="los commits van en español (X1)")
        self.assertTrue(re.search(r"sin (?:acentos|tildes)", self.norm),
                        "AGENTS.md debe decir que los commits van sin acentos (X1)")

    def test_a05_sin_datos_reales(self):
        self.contiene("RFC 5737", motivo="los ejemplos usan direcciones de documentación (X1, dod_base)")
        self.contiene(A.PREFIJO_PRIVADO, motivo="X1: nunca direcciones de la red real")
        self.contiene("numero de serie", "mega", motivo="X1: nunca el número de serie del Mega")

    def test_a06_comandos_de_verificacion(self):
        for orden in ("cargo fmt", "--check", "cargo clippy", "-D warnings", "cargo test", "cargo deny",
                      "cargo audit"):
            self.contiene(orden, motivo="comando de verificación (X1, dod_base)")
        self.assertTrue(re.search(r"\bpython3?\s+\S*tests/aceptacion/", self.norm),
                        "AGENTS.md debe dar el comando que ejecuta las pruebas protegidas (python tests/aceptacion/...)")


# --------------------------------------------------------------------------------------------- datos reales


class R_DatosReales(unittest.TestCase):
    """dod_base y X1: sin datos reales de la casa en lo que entrega T-001 (ejemplos RFC 5737)."""

    def test_r01_sin_ips_privadas_ni_macs(self):
        ficheros = [A.ruta(*p) for p in (A.CARGO_TOML, A.AGENTS, A.CI, A.DENY)]
        base = A.ruta(*A.DOMINIO)
        for d, subdirs, fs in os.walk(base):
            subdirs[:] = [s for s in subdirs if s not in ("target",)]
            ficheros += [os.path.join(d, f) for f in fs]
        existentes = [f for f in ficheros if os.path.isfile(f)]
        self.assertTrue(existentes, A.falta(A.ruta(*A.CARGO_TOML)))
        hallados = []
        for f in existentes:
            try:
                texto = A.leer(f)
            except UnicodeDecodeError:
                continue
            for n, l in enumerate(texto.splitlines(), 1):
                if A.RE_IP_PRIVADA.search(l) or A.RE_MAC.search(l):
                    hallados.append("%s:%d" % (A.rel(f), n))
        self.assertEqual(hallados, [], "hay direcciones privadas o MAC (posibles datos reales); usa RFC 5737: %s"
                         % hallados)


if __name__ == "__main__":
    unittest.main()

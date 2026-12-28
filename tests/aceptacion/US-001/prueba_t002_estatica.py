"""Nivel 1 (estático, sin Docker) de las pruebas de aceptación protegidas de T-002 (HIG-272).

Comprueba los entregables de la reformulación X1: `.github/workflows/release.yml` (disparadores, permisos, cadena de
suministro, secreto, compilación, empaquetado, firma, publicación y ensayo en los PR), `deploy/minisign.pub` y el
runbook `docs/05-deployment/release.md`. Desde la X1 del 2026-12-28, también la lista BINARIOS_AARCH64 contra los
programas del código (b01 a b03, w01 a w05). El oráculo y su origen están en apoyo_t002.py.

Qué corre en cada evento se decide evaluando los `if:` de trabajos y pasos, y los `needs`, en tres contextos
simulados: push a main, push del tag vX.Y.Z (con la versión de Cargo.toml) y pull_request. Si una condición no se
puede evaluar sin ejecutar el workflow (p. ej. depende de la salida de un paso), las pruebas que necesitan saberlo
FALLAN y lo dicen: las condiciones de release.yml tienen que poder leerse con github.event_name, github.ref,
github.ref_type, github.ref_name y needs.
"""

import os
import re
import shutil
import tempfile
import unittest

import apoyo_t001 as T1
import apoyo_t002 as A


class _ConRelease(unittest.TestCase):
    """Carga release.yml una vez por clase; cada prueba falla con «falta ...» si no existe."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.r = A.Release()
            cls.error = None
        except AssertionError as e:
            cls.r, cls.error = None, str(e)

    def setUp(self):
        if self.error:
            self.fail(self.error)

    def estado(self, o, c):
        return self.r.estado_orden(o, c)

    def corren(self, rx, c):
        """[(Orden, segmento)] que corren seguro en el contexto; falla si alguno no se sabe."""
        res, dudosos = [], []
        for o, s, e in self.r.con_estado(self.r.segmentos(rx), c):
            if e is True:
                res.append((o, s))
            elif e is None:
                dudosos.append(o.donde())
        if dudosos and not res:
            self.fail("no se puede saber si corren en %s (condiciones que la prueba no sabe evaluar): %s"
                      % (A.NOMBRE_CONTEXTO[c], sorted(set(dudosos))))
        return res

    def no_corren(self, rx, c, motivo, filtro=None):
        malos = []
        for o, s, e in self.r.con_estado(self.r.segmentos(rx), c):
            if filtro is not None and not filtro(o, s):
                continue
            if e is not False:
                malos.append("%s%s: %r" % (o.donde(), "" if e else " (no se puede descartar)", s))
        self.assertEqual(malos, [], "%s: en %s no puede correr: %s" % (motivo, A.NOMBRE_CONTEXTO[c], malos))


# --------------------------------------------------------------------------------------------- disparadores


class T_Disparadores(_ConRelease):
    """X1 punto 1: push a main, tag vX.Y.Z y pull_request."""

    def test_t01_tres_disparadores(self):
        on = T1.disparadores(self.r.wf)
        self.assertNotIn("pull_request_target", on, "pull_request_target ejecuta código de forks con token de escritura y "
                                                    "secretos; el ensayo usa pull_request (X1, THR-016)")
        self.assertTrue(self.r.dispara("main"), "release.yml debe correr en push a main (X1, AC-001); on = %r" % on)
        for v in (self.r.version, "10.20.30"):
            self.r.version, previa = v, self.r.version
            try:
                self.assertTrue(self.r.dispara("tag"), "release.yml debe correr en el push del tag v%s (on.push.tags, X1); "
                                                       "on = %r" % (v, on))
            finally:
                self.r.version = previa
        self.assertTrue(self.r.dispara("pr"), "release.yml debe correr en los pull_request a develop (X1: ensayo de la "
                                              "firma); on = %r" % on)
        self.assertTrue(self.r.dispara("pr-main"), "release.yml debe correr en los pull_request a main (X1); on = %r" % on)
        for evento in ("push", "pull_request"):
            cfg = on.get(evento)
            if isinstance(cfg, dict):
                for clave in ("paths", "paths-ignore"):
                    self.assertNotIn(clave, cfg, "on.%s.%s hace que la release no se construya con algunos cambios "
                                                 "(X1, AC-001)" % (evento, clave))


# --------------------------------------------------------------------------------------------- permisos


class P_Permisos(_ConRelease):
    """X1: contents: read en la raíz; contents: write solo en el trabajo que publica."""

    def test_p01_raiz_solo_lectura(self):
        p = self.r.wf.get("permissions")
        self.assertIsInstance(p, dict, "release.yml debe fijar en la raíz permissions: {contents: read} (X1); es %r" % (p,))
        self.assertEqual(str(p.get("contents")), "read", "permissions.contents de la raíz debe ser read (X1); es %r" % p)
        for alcance, nivel in p.items():
            self.assertIn(str(nivel), ("read", "none"), "permissions de la raíz da '%s: %s' (X1: solo lectura)"
                          % (alcance, nivel))

    def test_p02_escritura_solo_al_publicar(self):
        publican = self.r.trabajos_que_publican()
        self.assertTrue(publican, "falta 'gh release create' en release.yml (X1)")
        for jid, job in self.r.jobs.items():
            p = job.get("permissions")
            if p is None:
                self.assertNotIn(jid, publican, "el trabajo '%s' publica con gh release create y necesita "
                                                "permissions: {contents: write} propio (X1)" % jid)
                continue
            if isinstance(p, str):
                self.assertIn(p, ("read-all", "none"), "permissions del trabajo '%s' es %r (X1: escritura solo "
                                                       "contents: write al publicar)" % (jid, p))
                self.assertNotIn(jid, publican, "el trabajo '%s' publica y necesita contents: write (X1)" % jid)
                continue
            self.assertIsInstance(p, dict, "permissions del trabajo '%s' no se entiende: %r" % (jid, p))
            for alcance, nivel in p.items():
                if str(nivel) == "write":
                    self.assertEqual(str(alcance), "contents",
                                     "el trabajo '%s' pide '%s: write'; X1 solo admite contents: write, y solo en el "
                                     "trabajo que publica (decisión del evaluador: ningún otro permiso de escritura)"
                                     % (jid, alcance))
                    self.assertIn(jid, publican, "el trabajo '%s' tiene contents: write sin publicar la release (X1)"
                                  % jid)
                else:
                    self.assertIn(str(nivel), ("read", "none"), "permissions del trabajo '%s': %s = %r"
                                  % (jid, alcance, nivel))
            if jid in publican:
                self.assertEqual(str(p.get("contents")), "write", "el trabajo '%s' publica y necesita contents: "
                                                                  "write (X1)" % jid)


# --------------------------------------------------------------------------------------------- cadena de suministro


class S_Suministro(_ConRelease):
    """THR-016 y X1: las reglas de ci.yml también en release.yml."""

    def test_s01_acciones_fijadas_por_sha(self):
        malas = []
        for donde, uses in self.r.usos():
            if uses.startswith("./"):
                malas.append("%s: %s (acción local: no se puede fijar)" % (donde, uses))
                continue
            if uses.startswith("docker://"):
                if not re.search(r"@sha256:[0-9a-f]{64}$", uses):
                    malas.append("%s: %s" % (donde, uses))
                continue
            if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[^@\s]+)?@[0-9a-f]{40}", uses):
                malas.append("%s: %s" % (donde, uses))
        self.assertEqual(malas, [], "THR-016 y X1: cada acción va fijada por el SHA completo de un commit (40 hex): %s"
                         % malas)

    def test_s02_sin_fallos_silenciados(self):
        for jid, job in self.r.jobs.items():
            bloques = [("trabajo '%s'" % jid, job)] + [("trabajo '%s', paso '%s'" % (jid, p.get("name") or p.get("uses")
                                                                                     or "?"), p) for p in T1.pasos(job)]
            for donde, b in bloques:
                self.assertFalse(T1.verdadero(b.get("continue-on-error")),
                                 "%s tiene continue-on-error: la release tiene que fallar si falla un paso (X1)" % donde)
                cond = b.get("if")
                self.assertFalse(cond is False or str(cond).strip().lower() in ("false", "${{ false }}"),
                                 "%s está desactivado con if: false" % donde)
        shells = []
        for d in (self.r.wf.get("defaults"),) + tuple(j.get("defaults") for j in self.r.jobs.values()):
            if isinstance(d, dict) and isinstance(d.get("run"), dict) and d["run"].get("shell"):
                shells.append(("defaults", str(d["run"]["shell"])))
        shells += [(p.donde(), str(p.paso.get("shell"))) for p in self.r.pasos if p.paso.get("shell")]
        for donde, sh in shells:
            if "{0}" in sh:
                self.assertTrue(re.search(r"(?:^|\s)-[A-Za-z]*e", sh),
                                "%s usa shell: %r sin -e: un fallo intermedio no pararía el paso (X1)" % (donde, sh))
        rx_tool = re.compile(A.RX_HERRAMIENTAS)
        for o in self.r.ordenes:
            self.assertIsNone(re.search(r"(?m)^\s*set\s+(?:\+e\b|\+o\s+(?:errexit|pipefail)\b)", o.run),
                              "%s desactiva set -e o pipefail (X1)" % o.donde())
            self.assertIsNone(re.search(r"\|\|\s*(?:true|:|exit\s+0|return\s+0)\s*(?:$|[;)}&|])", o.linea),
                              "%s silencia un fallo con '|| true' o similar (X1): %r" % (o.donde(), o.linea))
            if "||" in o.linea and any(rx_tool.search(s) for s in A.T1.segmentos(o.linea.split("||")[0])):
                tras = o.linea.split("||", 1)[1].strip()
                self.assertTrue(re.match(r"(?:\{[^}]*\bexit\s+[1-9]|exit\s+[1-9]|false\b)", tras),
                                "%s: '||' tras una orden de comprobación solo puede terminar con exit 1 (X1: sin || en "
                                "las órdenes de comprobación): %r" % (o.donde(), o.linea))

    def test_s03_descargas_verificadas(self):
        for o in self.r.ordenes:
            if re.search(r"\b(?:curl|wget)\b", o.linea):
                self.assertIsNone(re.search(r"\b(?:curl|wget)\b[^|]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b|"
                                            r"\b(?:curl|wget)\b[^|]*\|\s*(?:sudo\s+)?(?:tar|python3?|bash|sh)\b",
                                            o.linea),
                                  "%s canaliza una descarga a un intérprete o a tar sin verificar su SHA-256 (THR-016): "
                                  "%r" % (o.donde(), o.linea))
        con_descarga = sorted({o.jid for o in self.r.ordenes if re.search(r"\b(?:curl|wget)\b", o.linea)})
        for jid in con_descarga:
            texto = T1.texto_de_trabajo(self.r.wf, self.r.jobs[jid])
            self.assertTrue(re.search(r"\b(?:sha256sum|shasum\s+-a\s*256)\b[^\n|;&]*(?:\s-c\b|\s--check\b)", texto),
                            "el trabajo '%s' descarga con curl o wget y no verifica el SHA-256 con 'sha256sum -c' "
                            "(THR-016, X1)" % jid)
            self.assertTrue(re.search(r"(?<![0-9a-fA-F])[0-9a-f]{64}(?![0-9a-fA-F])", texto),
                            "el trabajo '%s' descarga pero no fija ninguna suma SHA-256 (64 hex) en el propio workflow "
                            "(X1: toda descarga verificada por SHA-256 fijado en el workflow)" % jid)

    def test_s04_instalaciones_fijadas(self):
        malas = []
        for o in self.r.ordenes:
            for s in o.segmentos:
                if re.search(r"\bcargo\s+install\b", s):
                    if "--locked" not in s.split():
                        malas.append("%s: %r (cargo install sin --locked)" % (o.donde(), s))
                    if not re.search(r"(?:--version|--vers)[=\s]+\S|\S@\d", s):
                        malas.append("%s: %r (cargo install sin versión)" % (o.donde(), s))
                if re.search(r"\b(?:pip3?|python3?\s+-m\s+pip|uv\s+pip)\s+install\b", s):
                    if "--require-hashes" not in s and "--hash=" not in s:
                        malas.append("%s: %r (pip sin --require-hashes: X1 exige pip con hashes)" % (o.donde(), s))
                    elif not re.search(r"--hash=sha256:[0-9a-f]{64}", T1.texto_de_trabajo(self.r.wf, o.trabajo)):
                        malas.append("%s: %r (pip con --require-hashes pero el trabajo no fija ningún "
                                     "--hash=sha256:...)" % (o.donde(), s))
                m = re.search(r"\b(?:apt-get|apt)\s+(?:-\S+\s+)*install\b(.*)", s)
                if m:
                    for pq in [t for t in m.group(1).split() if not t.startswith("-")]:
                        if "=" not in pq:
                            malas.append("%s: %r (paquete %s sin =versión; decisión del evaluador)" % (o.donde(), s, pq))
                if re.search(r"\b(?:npm|npx|yarn|pnpm|gem|brew|snap|pipx|go)\s+(?:install|i|add|exec|run)\b", s):
                    malas.append("%s: %r (instalador sin verificación por hash; decisión del evaluador)" % (o.donde(), s))
        self.assertEqual(malas, [], "THR-016 y X1: cargo install --locked con versión, pip con hashes, apt con versión: %s"
                         % malas)

    def test_s05_toolchain_fijada_y_coherente(self):
        # Decisión del evaluador (CP-2.1): la release se compila con la misma toolchain que fija ci.yml (rust-version
        # de Cargo.toml), no con la que traiga el runner ese día.
        rv = T1.Workspace().efectivo("rust-version")
        t_rv = T1.version_tupla(rv)
        self.assertIsNotNone(t_rv, "rust-version no está fijada en el workspace")
        tcs = T1.toolchains(self.r)
        self.assertTrue(tcs, "release.yml no fija ninguna toolchain de Rust: la release no sería reproducible ni "
                             "compilaría con la rust-version %s que prueba el CI" % rv)
        malas = ["%s: %r" % (d, v) for d, v in tcs if not T1.version_tupla(v) or T1.version_tupla(v)[:2] != t_rv[:2]]
        self.assertEqual(malas, [], "toda toolchain de release.yml debe ser numérica e igual a rust-version = %s en "
                                    "mayor.menor: %s" % (rv, malas))

    def test_s07_checkout_sin_credenciales_persistidas(self):
        # CP-2.1, Jeremi, 2026-12-26: ningún checkout deja el token en .git/config, donde lo leería cualquier paso
        # posterior (y el trabajo que publica tiene contents: write).
        malos = []
        for jid, job in self.r.jobs.items():
            for k, p in enumerate(T1.pasos(job)):
                if str(p.get("uses") or "").split("@", 1)[0].lower() != "actions/checkout":
                    continue
                con = p.get("with") if isinstance(p.get("with"), dict) else {}
                v = con.get("persist-credentials")
                if not (v is False or str(v).strip().lower() == "false"):
                    malos.append("trabajo '%s', paso %d (persist-credentials: %r)" % (jid, k + 1, v))
        self.assertEqual(malos, [], "cada actions/checkout de release.yml debe llevar with: persist-credentials: false "
                                    "(CP-2.1, Jeremi, 2026-12-26): %s" % malos)

    def test_s06_sin_acciones_de_publicacion(self):
        for donde, uses in self.r.usos():
            accion = uses.split("@", 1)[0].lower()
            self.assertFalse(any(accion == p.lower() for p in A.ACCIONES_PUBLICACION_PROHIBIDAS),
                             "%s usa %s: X1 exige publicar con 'gh release create', sin acciones de terceros" % (donde, uses))
        for jid in self.r.trabajos_que_publican():
            for k, p in enumerate(T1.pasos(self.r.jobs[jid])):
                if p.get("uses"):
                    accion = str(p["uses"]).split("@", 1)[0].lower()
                    self.assertIn(accion, A.ACCIONES_EN_PUBLICACION,
                                  "el trabajo '%s' publica y usa la acción %s (paso %d): solo se admiten %s (X1: sin "
                                  "acciones de terceros para publicar)" % (jid, p["uses"], k + 1,
                                                                           ", ".join(A.ACCIONES_EN_PUBLICACION)))


# --------------------------------------------------------------------------------------------- secreto


class K_Secreto(_ConRelease):
    """X1 y THR-008: MINISIGN_SECRET_KEY solo en el environment release, solo en tags, nunca impreso ni subido."""

    RE_REF_SECRETO = re.compile(r"\$\{\{\s*secrets\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")

    def test_k01_secreto_solo_por_env_en_el_environment(self):
        hallados, malos = 0, []
        for camino, texto in self._nodos_con_secretos(self.r.wf):
            donde = "/".join(str(x) for x in camino)
            if camino[-1] == "secrets":
                malos.append("%s: 'secrets:' pasa secretos a otro workflow" % donde)
                continue
            m = self.RE_REF_SECRETO.fullmatch(texto.strip())
            nombre = m.group(1).upper() if m else None
            if nombre not in A.SECRETOS_PERMITIDOS:
                malos.append("%s: %r (release.yml solo puede leer %s y GITHUB_TOKEN, cada uno como valor completo; "
                             "decisión del evaluador)" % (donde, texto, A.SECRETO))
                continue
            en_env = (len(camino) == 4 and camino[0] == "jobs" and camino[2] == "env") or \
                     (len(camino) == 6 and camino[0] == "jobs" and camino[2] == "steps" and camino[4] == "env")
            en_with = len(camino) == 6 and camino[0] == "jobs" and camino[2] == "steps" and camino[4] == "with"
            if nombre == A.SECRETO:
                hallados += 1
                if not en_env:
                    malos.append("%s: %s solo puede entrar como valor de un env: de trabajo o de paso, nunca dentro de "
                                 "un run, un with, un if ni el env del workflow (X1: la clave no se imprime)"
                                 % (donde, A.SECRETO))
                    continue
                jid = str(camino[1])
                if (self.r.entorno_de(jid) or "").lower() != A.ENTORNO_RELEASE:
                    malos.append("%s: el trabajo '%s' lee %s sin environment: release (X1: el secreto solo existe "
                                 "en ese environment)" % (donde, jid, A.SECRETO))
            elif not (en_env or en_with):
                malos.append("%s: GITHUB_TOKEN solo puede entrar por env: o with:, no interpolado en un run" % donde)
        self.assertEqual(malos, [], "uso indebido de secretos en release.yml: %s" % malos)
        self.assertGreater(hallados, 0, "falta ${{ secrets.%s }} en release.yml: el tag tiene que firmar con la clave "
                                        "del environment release (X1)" % A.SECRETO)

    def _nodos_con_secretos(self, wf):
        res = []

        def rec(n, camino):
            if isinstance(n, dict):
                for k, v in n.items():
                    if str(k) == "secrets":
                        res.append((camino + (str(k),), str(v)))
                    rec(v, camino + (str(k),))
            elif isinstance(n, list):
                for i, v in enumerate(n):
                    rec(v, camino + (i,))
            elif isinstance(n, str) and re.search(r"\bsecrets\s*[.\[)]", n):
                res.append((camino, n))
        rec(wf, ())
        return res

    def test_k02_secreto_solo_en_tags(self):
        secretos = self.r.trabajos_secretos()
        self.assertTrue(secretos, "ningún trabajo tiene environment: release ni lee %s (X1)" % A.SECRETO)
        for jid in secretos:
            self.assertEqual((self.r.entorno_de(jid) or "").lower(), A.ENTORNO_RELEASE,
                             "el trabajo '%s' lee el secreto sin environment: release (X1)" % jid)
            self.assertTrue(self.r.estado_trabajo(jid, "tag"),
                            "el trabajo '%s' (environment release) debe correr en el push del tag (X1)" % jid)
            for c in ("main", "pr", "pr-main"):
                e = self.r.estado_trabajo(jid, c)
                self.assertIs(e, False, "el trabajo '%s' tiene environment release o el secreto y %s en %s (X1: el "
                                        "secreto solo en tags; el ensayo de los PR no lo toca)"
                              % (jid, "corre" if e else "no se puede descartar que corra", A.NOMBRE_CONTEXTO[c]))

    def test_k03_secreto_no_se_imprime_ni_se_propaga(self):
        for jid in self.r.trabajos_secretos():
            job = self.r.jobs[jid]
            nombres = set()
            for bloque in [job] + T1.pasos(job):
                for k, v in (bloque.get("env") or {}).items() if isinstance(bloque.get("env"), dict) else []:
                    if A.RE_SECRETO.search(str(v)):
                        nombres.add(str(k))
            for p in [x for x in self.r.pasos if x.jid == jid]:
                sh = str(p.paso.get("shell") or "")
                self.assertIsNone(re.search(r"(?:^|\s)-[A-Za-z]*x", sh), "%s usa shell con -x: imprimiría la clave "
                                                                         "(X1)" % p.donde())
                for linea in T1.lineas_logicas(p.run_crudo):
                    for seg in T1.segmentos(linea):
                        self.assertIsNone(re.search(r"^set\s+(?:-[A-Za-z]*x|-o\s+xtrace)\b|^(?:env|printenv|set|export\s+-p|"
                                                    r"declare\s+-p)\s*$", seg),
                                          "%s: %r imprimiría la clave (X1: la clave secreta no se imprime)"
                                          % (p.donde(), seg))
                    for n in nombres:
                        if not re.search(r"\$(?:\{%s\b|%s\b)|\benv\.%s\b" % (n, n, n), linea):
                            continue
                        self.assertIsNone(re.search(r"\bGITHUB_(?:ENV|OUTPUT|STEP_SUMMARY|PATH)\b|\btee\b", linea),
                                          "%s: %r propaga la clave a otros pasos o la imprime (X1)" % (p.donde(), linea))
                        self.assertIsNone(re.search(r"\benv\.%s\b" % n, linea),
                                          "%s: %r interpola la clave en el guion con ${{ env.%s }}; léela como "
                                          "variable de entorno (X1)" % (p.donde(), linea, n))
                        redirigida = re.search(r"(?<![<>&0-9])>(?!&)\s*\S", linea) or "<(" in linea or \
                            re.search(r"\|\s*(?!tee\b)\S", linea)
                        self.assertTrue(redirigida, "%s: %r usa la clave sin redirigirla a un fichero, a una "
                                                    "sustitución de proceso o a una tubería: la imprimiría (X1)"
                                        % (p.donde(), linea))

    def test_k04_clave_fuera_del_workspace_y_nunca_subida(self):
        firmas = 0
        for o, s in self.r.segmentos(A.RX_MINISIGN):
            if o.jid not in self.r.trabajos_secretos():
                continue
            m = A.minisign_de_segmento(s)
            if m is None or not m.tiene("S"):
                continue
            firmas += 1
            clave = m["s"]
            self.assertTrue(clave, "%s firma sin -s: minisign buscaría la clave en ~/.minisign (X1: la clave sale del "
                                   "secreto): %r" % (o.donde(), s))
            if A.es_sustitucion_de_proceso(clave):
                continue
            k = A.normalizar_ruta(clave, o.paso.variables, o.env)
            self.assertTrue(k.startswith(A.FUERA_DEL_WORKSPACE),
                            "%s: la clave secreta se escribe en %r, dentro del espacio de trabajo de donde salen "
                            "artefactos y assets; usa $RUNNER_TEMP o una sustitución de proceso (decisión del "
                            "evaluador, X1)" % (o.donde(), clave))
            for p in [x for x in self.r.pasos if x.jid == o.jid]:
                for e in p.rutas_subidas():
                    self.assertFalse(A.cubre(e, k), "%s sube %r, que incluye la clave secreta %r (X1)" % (p.donde(), e, k))
            for o2, s2 in self.r.segmentos(A.RX_GH_RELEASE):
                for t in A.tokens_shell(s2):
                    t2 = A.normalizar_ruta(t, o2.paso.variables, o2.env)
                    self.assertFalse(t2 and (t2 == k or A.cubre(t2, k)),
                                     "%s publica %r, que es la clave secreta (X1)" % (o2.donde(), t))
        self.assertGreater(firmas, 0, "ningún trabajo con environment release firma con 'minisign -S' (X1)")


# --------------------------------------------------------------------------------------------- firma


class F_Firma(_ConRelease):
    """X1: el tag firma SHA256SUMS con la clave del environment; push a main sin firma."""

    def test_f01_tag_firma_sha256sums_con_el_secreto(self):
        ok = []
        for o, s in self.corren(A.RX_MINISIGN, "tag"):
            m = A.minisign_de_segmento(s)
            if m and m.tiene("S") and o.jid in self.r.trabajos_secretos() and str(m["m"] or "").endswith(A.SUMAS):
                ok.append(o.donde())
        self.assertTrue(ok, "en el push del tag, un trabajo con environment release debe firmar %s con "
                            "'minisign -S -s <clave> -m %s' (X1)" % (A.SUMAS, A.SUMAS))

    def test_f02_tag_solo_firma_la_clave_real(self):
        # Decisión del evaluador (CP-2.1): en un tag no se genera ninguna clave y solo firma el trabajo del environment.
        secretos = self.r.trabajos_secretos()
        self.no_corren(A.RX_MINISIGN, "tag", "minisign -G o -S fuera del environment release",
                       filtro=lambda o, s: (A.minisign_de_segmento(s) or A.Minisign(set(), {})).tiene("G") or
                       ((A.minisign_de_segmento(s) or A.Minisign(set(), {})).tiene("S") and o.jid not in secretos))

    def test_f03_main_sin_firma(self):
        self.no_corren(A.RX_MINISIGN, "main", "X1: push a main sube los artefactos sin firma",
                       filtro=lambda o, s: any((A.minisign_de_segmento(s) or A.Minisign(set(), {})).tiene(b) for b in "GS"))
        self.no_corren(A.RX_GH_RELEASE, "main", "X1: push a main no publica release")


# --------------------------------------------------------------------------------------------- versión


class V_Version(_ConRelease):
    """X1: en el tag, el tag tiene que coincidir con [workspace.package].version de Cargo.toml antes de publicar."""

    def test_v01_comprueba_tag_contra_cargo_antes_de_publicar(self):
        publican = self.r.trabajos_que_publican()
        self.assertTrue(publican, "falta 'gh release create' en release.yml (X1)")
        pasos = [p for p in self.r.pasos if A.compara_tag_y_cargo(p.run_crudo) and self.r.estado_paso(p, "tag") is True]
        self.assertTrue(pasos, "falta, en el push del tag, un paso que compare el tag (GITHUB_REF_NAME o github.ref_name) "
                               "con la versión de Cargo.toml (X1)")
        for jid in publican:
            previos = self.r.ancestros(jid) | {jid}
            self.assertTrue(any(p.jid in previos for p in pasos),
                            "la comprobación del tag (%s) no está en '%s' ni en un trabajo del que dependa por needs: se "
                            "podría publicar una versión que no coincide (X1)" % ([p.donde() for p in pasos], jid))


# --------------------------------------------------------------------------------------------- compilación


class C_Compilacion(_ConRelease):
    """ADR-0001 y X1: cargo-zigbuild para los dos targets y GLIBC 2.36 como máximo en aarch64."""

    def test_c01_zigbuild_en_los_tres_eventos(self):
        for c in ("main", "tag", "pr"):
            segs = [s for _o, s in self.corren(A.RX_ZIGBUILD, c)]
            for t in A.TARGETS:
                con = [s for s in segs if re.search(r"--target(?:=|\s+)[\"']?%s[\"']?(?:\s|$)" % re.escape(t), s)]
                self.assertTrue(con, "en %s falta 'cargo zigbuild --target %s' (ADR-0001, X1); órdenes: %r"
                                % (A.NOMBRE_CONTEXTO[c], t, segs))
                # Decisión del evaluador (CP-2.1): --locked (RNF-105, Cargo.lock) y --release.
                self.assertTrue(any(re.search(r"(?:^|\s)--locked\b", s) for s in con),
                                "cargo zigbuild --target %s debe ir con --locked (RNF-105): %r" % (t, con))
                self.assertTrue(any(re.search(r"(?:^|\s)(?:--release|-r)\b", s) for s in con),
                                "cargo zigbuild --target %s debe ir con --release: %r" % (t, con))

    def test_c02_comprobacion_de_glibc(self):
        for c in ("main", "tag", "pr"):
            pasos = [p for p in self.r.pasos if "GLIBC" in p.run_crudo and A.GLIBC_MAXIMA in p.run_crudo
                     and re.search(r"\b(?:readelf|objdump)\b", p.run_crudo)]
            corren = [p for p in pasos if self.r.estado_paso(p, c) is True]
            self.assertTrue(corren, "en %s falta el paso que comprueba con readelf u objdump que los binarios aarch64 no "
                                    "piden GLIBC posterior a %s (X1)" % (A.NOMBRE_CONTEXTO[c], A.GLIBC_MAXIMA))


# --------------------------------------------------------------------------------------------- empaquetado


class E_Empaquetado(_ConRelease):
    """X1 y ADR-0001: nombres, contenido, SHA256SUMS y artefactos del push a main."""

    RX_NOMBRE = r"vanaheim-(?:\$\{\{[^}]*\}\}|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|\d+\.\d+\.\d+)-aarch64"
    RX_NOMBRE_ORDEN = r"vanaheim-orden-(?:\$\{\{[^}]*\}\}|\$\{?[A-Za-z_][A-Za-z0-9_]*\}?|\d+\.\d+\.\d+)-x86_64"

    def test_e01_nombres_de_los_paquetes(self):
        self.assertRegex(self.r.texto, self.RX_NOMBRE, "release.yml no construye vanaheim-X.Y.Z-aarch64.tar.gz "
                                                       "(ADR-0001, X1)")
        self.assertRegex(self.r.texto, self.RX_NOMBRE_ORDEN, "release.yml no construye vanaheim-orden-X.Y.Z-x86_64.tar.gz "
                                                             "cuando exista el binario (ADR-0001, X1)")
        self.assertIn(".tar.gz", self.r.texto, "los paquetes son .tar.gz (ADR-0001)")

    def test_e02_paquete_con_deploy(self):
        for c in ("main", "tag", "pr"):
            tars = [o for o, s in self.corren(A.RX_TAR, c) if A.es_tar_que_crea(s)]
            self.assertTrue(tars, "en %s no se crea ningún .tar.gz (X1)" % A.NOMBRE_CONTEXTO[c])
            textos = {o.jid: T1.texto_de_trabajo(self.r.wf, o.trabajo) for o in tars}
            ok = [j for j, t in textos.items()
                  if all(re.search(r"\bdeploy/%s\b" % re.escape(d), t) for d in A.DIRS_DEPLOY)
                  or re.search(r"(?:^|[\s\"'=])(?:\./)?deploy/?(?=[\"'\s]|$|/\*|/\.)", t, re.M)]
            self.assertTrue(ok, "en %s, el trabajo que empaqueta (%s) no copia deploy/systemd, deploy/sysusers.d y "
                                "deploy/tmpfiles.d (X1)" % (A.NOMBRE_CONTEXTO[c], sorted(textos)))

    def _generaciones(self, c):
        res = []
        for o, _s in self.corren(A.RX_SHA256, c):
            for args, destino in A.generaciones_de_sumas(o):
                res.append((o, args, destino))
        return res

    def test_e03_sha256sums_con_nombres_desnudos(self):
        for c in ("main", "tag", "pr"):
            gens = self._generaciones(c)
            self.assertTrue(gens, "en %s falta 'sha256sum ... > SHA256SUMS' (AC-001, X1)" % A.NOMBRE_CONTEXTO[c])
            for o, args, destino in gens:
                self.assertTrue(destino.endswith("/" + A.SUMAS) or destino == A.SUMAS,
                                "%s escribe las sumas en %r; el fichero se llama %s (X1)" % (o.donde(), destino, A.SUMAS))
                self.assertTrue(args, "%s: sha256sum sin ficheros" % o.donde())
                for a in args:
                    # Decisión del evaluador (CP-2.1): nombres sin directorio, para que 'sha256sum -c SHA256SUMS'
                    # funcione en la carpeta de descarga, como dice el runbook.
                    self.assertNotIn("/", a, "%s: sha256sum %s deja la ruta en SHA256SUMS; tiene que correr en la carpeta "
                                             "de los paquetes, con nombres desnudos (runbook: sha256sum -c)" % (o.donde(), a))
                    self.assertFalse(a.startswith(A.SUMAS) or a.endswith(".minisig"),
                                     "%s: SHA256SUMS no puede listarse a sí mismo ni la firma: %r" % (o.donde(), a))

    def test_e04_main_sube_paquetes_y_sumas(self):
        gens = self._generaciones("main")
        self.assertTrue(gens, "en push a main falta 'sha256sum ... > SHA256SUMS' (AC-001)")
        destinos = [A.unir(A.directorio_de_orden(o), A.normalizar_ruta(d, o.paso.variables, o.env)) for o, _a, d in gens]
        subidas = []
        for p in self.r.pasos:
            if p.accion == A.ACCION_SUBIR and self.r.estado_paso(p, "main") is True:
                subidas += [(p, e) for e in p.rutas_subidas()]
        self.assertTrue(subidas, "en push a main ningún paso sube artefactos con %s (AC-001, X1)" % A.ACCION_SUBIR)
        for d in destinos:
            carpeta = d.rsplit("/", 1)[0] if "/" in d else ""
            sumas = [p.donde() for p, e in subidas if A.cubre(e, d)]
            self.assertTrue(sumas, "en push a main ningún artefacto incluye %r (AC-001: el artefacto con su suma "
                                   "SHA-256); subidas: %r" % (d, [e for _p, e in subidas]))
            paquetes = [p.donde() for p, e in subidas
                        if A.cubre(e, (carpeta + "/" if carpeta else "") + A.PAQUETE_AARCH64.format(v="0.0.0"))
                        or e.endswith(".tar.gz")]
            self.assertTrue(paquetes, "en push a main ningún artefacto incluye los .tar.gz de %r (AC-001); subidas: %r"
                            % (carpeta or ".", [e for _p, e in subidas]))

    def test_e05_ni_pr_ni_main_publican(self):
        for c in ("pr", "pr-main", "main"):
            self.no_corren(A.RX_GH_RELEASE, c, "X1: solo el tag publica la release")


# --------------------------------------------------------------------------------------------- guarda de binarios


class B_Binarios(_ConRelease):
    """X1 del 2026-12-28: la lista BINARIOS_AARCH64, comparada con el código en cada PR (reglas 1, 6 y 7), y la
    comprobación del paquete en `compilar` (reglas 2 a 4; su comportamiento lo prueba el nivel 2, n10 a n18)."""

    def test_b01_la_lista_es_la_del_codigo(self):
        lista = A.leer_lista_binarios(self.r.wf)
        self.assertEqual(len(lista), len(set(lista)), "%s repite nombres: %r" % (A.LISTA_BINARIOS, lista))
        for n in A.FUERA_DEL_PAQUETE_DEL_PI:
            self.assertNotIn(n, lista, "%s no va en el paquete del Pi (X1 2026-12-28, regla 7)" % n)
        programas = A.programas_del_workspace()
        olvidados, sobrantes = A.comparar_lista(lista, programas)
        self.assertEqual((olvidados, sobrantes), ([], []),
                         "%s de release.yml no coincide con los programas del código (X1 2026-12-28, regla 6). En el código y "
                         "no en la lista: %r. En la lista y no en el código: %r" % (A.LISTA_BINARIOS, olvidados, sobrantes))

    def test_b02_la_lista_solo_se_define_una_vez(self):
        # Una redefinición en un trabajo, un paso o GITHUB_ENV dejaría sin efecto la que compara b01.
        A.leer_lista_binarios(self.r.wf)
        malos = []
        for jid, job in self.r.jobs.items():
            for donde, b in [("trabajo '%s'" % jid, job)] + [("trabajo '%s', paso %d" % (jid, k + 1), p)
                                                             for k, p in enumerate(T1.pasos(job))]:
                if A.LISTA_BINARIOS in (b.get("env") if isinstance(b.get("env"), dict) else {}):
                    malos.append(donde + " (env)")
                if re.search(r"\b%s\+?=" % A.LISTA_BINARIOS, str(b.get("run") or "")):
                    malos.append(donde + " (run)")
        self.assertEqual(malos, [], "%s se define solo en el env de nivel workflow (X1 2026-12-28, regla 1): %s"
                         % (A.LISTA_BINARIOS, malos))

    def test_b03_compilar_usa_la_lista_antes_de_firmar(self):
        # El CI solo ejecuta el nivel estático: esto avisa en el PR si alguien quita la guarda.
        A.leer_lista_binarios(self.r.wf)
        self.assertIn(A.TRABAJO_COMPILAR, self.r.jobs, "falta el trabajo '%s' (X1 2026-12-28, regla 4)" % A.TRABAJO_COMPILAR)
        empaqueta = [o.paso.indice for o, s in self.corren(A.RX_TAR, "tag")
                     if o.jid == A.TRABAJO_COMPILAR and A.es_tar_que_crea(s)]
        self.assertTrue(empaqueta, "en el tag, '%s' no crea el paquete" % A.TRABAJO_COMPILAR)
        guarda = [p for p in self.r.pasos if p.jid == A.TRABAJO_COMPILAR and p.run_crudo
                  and A.LISTA_BINARIOS in T1.volcado([p.run_crudo, p.paso.get("env")])
                  and p.indice >= min(empaqueta) and self.r.estado_paso(p, "tag") is True]
        self.assertTrue(guarda, "en el tag, ningún paso de '%s' usa %s después de empaquetar: falta la comprobación del "
                                "paquete (X1 2026-12-28, reglas 2 a 4)" % (A.TRABAJO_COMPILAR, A.LISTA_BINARIOS))
        for jid in sorted(set(self.r.trabajos_secretos()) | set(self.r.trabajos_que_publican())):
            self.assertIn(A.TRABAJO_COMPILAR, self.r.ancestros(jid), "'%s' no depende (needs) de '%s': podría firmar o "
                          "publicar un paquete incompleto (X1 2026-12-28, regla 4)" % (jid, A.TRABAJO_COMPILAR))


class W_ProgramasDelWorkspace(unittest.TestCase):
    """El lector de b01, probado con el árbol real y con árboles sintéticos: sin cargo, con las reglas de Cargo."""

    def arbol(self, ficheros):
        d = tempfile.mkdtemp(prefix="vanaheim-t002-ws-")
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        for nombre, texto in ficheros.items():
            p = os.path.join(d, *nombre.split("/"))
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="") as h:
                h.write(texto)
        return d

    @staticmethod
    def paquete(nombre, resto=""):
        return '[package]\nname = "%s"\nversion = "0.0.0"\nedition = "2024"\n%s' % (nombre, resto)

    def completo(self):
        """Un workspace con todas las formas de declarar un programa."""
        return {
            "Cargo.toml": '[workspace]\nresolver = "3"\nmembers = ["crates/*", "extra"]\nexclude = ["crates/fuera"]\n',
            # [[bin]] con otro nombre sobre src/main.rs: el implícito no cuenta.
            "crates/uno/Cargo.toml": self.paquete("uno", '[[bin]]\nname = "prog-uno"\npath = "src/main.rs"\n'),
            "crates/uno/src/main.rs": "fn main() {}\n",
            # src/main.rs implícito, src/bin/*.rs y src/bin/*/main.rs; src/bin/datos no lleva main.rs.
            "crates/dos/Cargo.toml": self.paquete("dos"),
            "crates/dos/src/main.rs": "fn main() {}\n",
            "crates/dos/src/bin/dos-a.rs": "fn main() {}\n",
            "crates/dos/src/bin/dos-b/main.rs": "fn main() {}\n",
            "crates/dos/src/bin/datos/nota.txt": "",
            # [[bin]] sin path, junto a los implícitos.
            "crates/tres/Cargo.toml": self.paquete("tres", '[[bin]]\nname = "tres-a"\n'),
            "crates/tres/src/lib.rs": "",
            "crates/tres/src/bin/tres-a.rs": "fn main() {}\n",
            "crates/tres/src/bin/tres-b.rs": "fn main() {}\n",
            # autobins = false: solo los declarados.
            "crates/cuatro/Cargo.toml": self.paquete("cuatro", 'autobins = false\n[[bin]]\nname = "cuatro-a"\n'
                                                               'path = "otro/a.rs"\n'),
            "crates/cuatro/otro/a.rs": "fn main() {}\n",
            "crates/cuatro/src/bin/cuatro-b.rs": "fn main() {}\n",
            # Una librería no aporta nada; su dependencia por ruta entra en el workspace sin estar en members.
            "crates/lib/Cargo.toml": self.paquete("lib", '[dependencies]\noculto = { path = "../../oculto" }\n'),
            "crates/lib/src/lib.rs": "",
            "oculto/Cargo.toml": self.paquete("oculto"),
            "oculto/src/lib.rs": "",
            "oculto/src/main.rs": "fn main() {}\n",
            # Excluido del workspace.
            "crates/fuera/Cargo.toml": self.paquete("fuera"),
            "crates/fuera/src/main.rs": "fn main() {}\n",
            # El de los servidores no va en el paquete del Pi (regla 7).
            "extra/Cargo.toml": self.paquete(A.BINARIO_ORDEN),
            "extra/src/main.rs": "fn main() {}\n",
        }

    ESPERADOS = ["cuatro-a", "dos", "dos-a", "dos-b", "oculto", "prog-uno", "tres-a", "tres-b"]

    def test_w01_arbol_real(self):
        programas = A.programas_del_workspace()
        for n in A.PROGRAMAS_X1:
            self.assertIn(n, programas, "el lector no encuentra %s en el código (X1 2026-12-28, regla 1): %r"
                          % (n, programas))
        self.assertNotIn(A.BINARIO_ORDEN, programas)

    def test_w02_todas_las_formas_de_declarar_un_programa(self):
        self.assertEqual(A.programas_del_workspace(self.arbol(self.completo())), self.ESPERADOS)

    def test_w03_detecta_un_programa_olvidado(self):
        nuevos = {
            "src/main.rs": ({"crates/vor/Cargo.toml": self.paquete("vor"), "crates/vor/src/main.rs": "fn main() {}\n"}, "vor"),
            "[[bin]]": ({"crates/vor/Cargo.toml": self.paquete("pantalla", '[[bin]]\nname = "vor"\npath = "src/x.rs"\n'),
                         "crates/vor/src/x.rs": "fn main() {}\n"}, "vor"),
            "src/bin": ({"crates/lib/src/bin/vor.rs": "fn main() {}\n"}, "vor"),
        }
        for forma, (ficheros, nombre) in nuevos.items():
            with self.subTest(forma):
                d = self.arbol(dict(self.completo(), **ficheros))
                self.assertEqual(A.comparar_lista(self.ESPERADOS, A.programas_del_workspace(d)), ([nombre], []))

    def test_w04_detecta_un_programa_que_ya_no_existe(self):
        arbol = self.completo()
        del arbol["crates/dos/src/bin/dos-a.rs"]
        d = self.arbol(arbol)
        self.assertEqual(A.comparar_lista(self.ESPERADOS, A.programas_del_workspace(d)), ([], ["dos-a"]))
        # Y uno que cambia de nombre sale en los dos lados.
        arbol["crates/dos/src/bin/dos-c.rs"] = "fn main() {}\n"
        d = self.arbol(arbol)
        self.assertEqual(A.comparar_lista(self.ESPERADOS, A.programas_del_workspace(d)), (["dos-c"], ["dos-a"]))

    def test_w05_formato_de_la_lista(self):
        self.assertEqual(A.leer_lista_binarios({"env": {A.LISTA_BINARIOS: "vanaheim-instalar vanaheimd"}}),
                         ["vanaheim-instalar", "vanaheimd"])
        for mala in (None, "", "a,b", "a, b", "${{ vars.LISTA }}", ["a", "b"], "a\nb"):
            with self.subTest(repr(mala)):
                with self.assertRaises(AssertionError):
                    A.leer_lista_binarios({"env": {A.LISTA_BINARIOS: mala}})
        with self.assertRaises(AssertionError):
            A.leer_lista_binarios({"jobs": {"compilar": {"env": {A.LISTA_BINARIOS: "vanaheimd"}}}})


# --------------------------------------------------------------------------------------------- publicación


class G_Publicacion(_ConRelease):
    """X1: gh release create en el tag, tras la firma, con los cuatro assets nombrados."""

    def test_g01_gh_release_create_tras_firmar(self):
        crea = self.r.segmentos(A.RX_GH_CREATE)
        self.assertTrue(crea, "falta 'gh release create' (X1)")
        secretos = set(self.r.trabajos_secretos())
        for o, s in crea:
            self.assertTrue(self.estado(o, "tag"), "%s: gh release create debe correr en el push del tag (X1)" % o.donde())
            previos = self.r.ancestros(o.jid) | {o.jid}
            self.assertTrue(previos & secretos, "%s publica sin depender (needs) del trabajo que firma con el environment "
                                                "release (X1)" % o.donde())
            texto = o.paso.run
            for necesario in (A.FIRMA, A.SUMAS, "aarch64", "x86_64", ".tar.gz"):
                self.assertIn(necesario, texto, "%s: el paso que publica debe nombrar los assets (falta %r): %s, %s, %s y %s "
                                                "(X1)" % (o.donde(), necesario, A.PAQUETE_AARCH64, A.PAQUETE_ORDEN,
                                                          A.SUMAS, A.FIRMA))
            for t in A.tokens_shell(s):
                self.assertIsNone(re.search(r"(?:^|/)\*{1,2}$|^\.?/?$", t),
                                  "%s: gh release create con %r publicaría cualquier fichero de la carpeta; nombra los "
                                  "assets (decisión del evaluador, X1)" % (o.donde(), t))

    def test_g02_verifica_con_la_clave_del_repo_antes_de_publicar(self):
        # CP-2.1, Jeremi, 2026-12-26: antes de publicar, la firma se verifica con deploy/minisign.pub. Así un secreto
        # vacío o que no corresponde a la clave pública del repo para la release.
        crea = self.r.segmentos(A.RX_GH_CREATE)
        self.assertTrue(crea, "falta 'gh release create' (X1)")
        verif = []
        for o, s in self.corren(A.RX_MINISIGN, "tag"):
            m = A.minisign_de_segmento(s)
            if not m or not m.tiene("V") or not str(m["m"] or "").endswith(A.SUMAS):
                continue
            if A.normalizar_ruta(m["p"] or "", o.paso.variables, o.env).endswith("/".join(A.CLAVE_PUBLICA)):
                verif.append(o)
        self.assertTrue(verif, "en el push del tag falta 'minisign -V -m SHA256SUMS -p deploy/minisign.pub' antes de "
                               "publicar (CP-2.1, Jeremi, 2026-12-26)")
        for oc, _sc in crea:
            previos = self.r.ancestros(oc.jid)
            antes = [o for o in verif if o.jid in previos
                     or (o.jid == oc.jid and o.paso.fila == oc.paso.fila and o.paso.indice < oc.paso.indice)]
            self.assertTrue(antes, "%s publica sin que antes, en su trabajo o en uno del que dependa por needs, se haya "
                                   "verificado la firma con deploy/minisign.pub (verificaciones: %s; CP-2.1)"
                            % (oc.donde(), [o.donde() for o in verif]))

    def test_g03_gh_release_create_con_verify_tag(self):
        # CP-2.1, Jeremi, 2026-12-26: --verify-tag hace que gh no cree el tag si no existe ya en el remoto.
        crea = self.r.segmentos(A.RX_GH_CREATE)
        self.assertTrue(crea, "falta 'gh release create' (X1)")
        for o, s in crea:
            self.assertIn("--verify-tag", A.tokens_shell(s), "%s: gh release create debe llevar --verify-tag (CP-2.1, "
                                                             "Jeremi, 2026-12-26): %r" % (o.donde(), s))


# --------------------------------------------------------------------------------------------- ensayo en los PR


class R_EnsayoPR(_ConRelease):
    """X1: en pull_request, empaqueta, firma con una clave efímera generada en el run y verifica con minisign -V."""

    def test_r01_firma_y_verifica_con_clave_efimera(self):
        cmds = [(o, A.minisign_de_segmento(s)) for o, s in self.corren(A.RX_MINISIGN, "pr")]
        cmds = [(o, m) for o, m in cmds if m is not None]
        gen = [(o, m) for o, m in cmds if m.tiene("G")]
        self.assertTrue(gen, "en los PR falta generar una clave efímera con 'minisign -G -W' (X1)")
        sin_w = [o.donde() for o, m in gen if not m.tiene("W")]
        self.assertEqual(sin_w, [], "minisign -G sin -W pide contraseña y el run se queda esperando (X1: clave sin "
                                    "contraseña): %s" % sin_w)
        ok = False
        for og, mg in gen:
            if og.jid in self.r.trabajos_secretos():
                self.fail("%s genera la clave efímera en un trabajo con el environment release (X1)" % og.donde())
            pub = A.normalizar_ruta(mg["p"] or "minisign.pub", og.paso.variables, og.env)
            sec = A.normalizar_ruta(mg["s"] or "~/.minisign/minisign.key", og.paso.variables, og.env)
            self.assertFalse(pub.endswith("deploy/minisign.pub"), "%s sobrescribe deploy/minisign.pub con la clave "
                                                                  "efímera (X1)" % og.donde())
            firma = [o for o, m in cmds if m.tiene("S") and o.jid == og.jid and str(m["m"] or "").endswith(A.SUMAS)
                     and A.normalizar_ruta(m["s"] or "~/.minisign/minisign.key", o.paso.variables, o.env) == sec]
            verifica = [o for o, m in cmds if m.tiene("V") and str(m["m"] or "").endswith(A.SUMAS)
                        and (m["P"] or A.normalizar_ruta(m["p"] or "minisign.pub", o.paso.variables, o.env) == pub)]
            if firma and verifica:
                ok = True
        self.assertTrue(ok, "en los PR, la clave efímera (minisign -G -W -p P -s S) debe firmar %s (minisign -S -s S -m "
                            "%s, en el mismo trabajo) y verificarlo (minisign -V -p P -m %s) (X1)"
                        % (A.SUMAS, A.SUMAS, A.SUMAS))

    def test_r02_clave_efimera_no_se_sube(self):
        for o, s in self.r.segmentos(A.RX_MINISIGN):
            m = A.minisign_de_segmento(s)
            if not m or not m.tiene("G"):
                continue
            sec = A.normalizar_ruta(m["s"] or "~/.minisign/minisign.key", o.paso.variables, o.env)
            for p in self.r.pasos:
                if p.jid != o.jid:
                    continue
                for e in p.rutas_subidas():
                    self.assertFalse(A.cubre(e, sec), "%s sube %r, que incluye la clave secreta efímera %r (X1, AGENTS.md: "
                                                      "ninguna clave privada fuera del run)" % (p.donde(), e, sec))

    def test_r03_nivel_estatico_de_t002_en_los_pr(self):
        # Propuesta del evaluador, pendiente de CP-2.1: ci.yml está fuera del alcance de T-002, así que el trabajo
        # de pull_request de release.yml ejecuta el nivel estático de esta suite.
        rx = r"\bpython3?\s+(?:\./)?" + re.escape(A.SUITE_T002) + r"\b"
        segs = self.corren(rx, "pr")
        self.assertTrue(segs, "falta en los PR 'python %s' con VANAHEIM_SIN_DOCKER=1 (propuesta del evaluador, CP-2.1)"
                        % A.SUITE_T002)
        validas = []
        for o, s in segs:
            en_env = o.env.get("VANAHEIM_SIN_DOCKER") == "1"
            en_linea = re.search(r"(?:^|\s)VANAHEIM_SIN_DOCKER=[\"']?1[\"']?\s+(?:\S+=\S*\s+)*python3?\b", s)
            exportada = re.search(r"(?m)^\s*export\s+VANAHEIM_SIN_DOCKER=[\"']?1[\"']?\s*$", o.run)
            if (en_env or en_linea or exportada) and "||" not in o.linea:
                validas.append(o)
        self.assertTrue(validas, "release.yml ejecuta %s, pero no con VANAHEIM_SIN_DOCKER=1 o con el fallo silenciado"
                        % A.SUITE_T002)


# --------------------------------------------------------------------------------------------- clave pública


class M_ClavePublica(unittest.TestCase):
    """X1 punto 2: deploy/minisign.pub, la clave pública que genera Jeremi."""

    def test_m01_formato(self):
        p = A.exigir(*A.CLAVE_PUBLICA)
        with open(p, "rb") as h:
            datos = h.read()
        self.assertEqual(datos.count(b"\r"), 0, "deploy/minisign.pub tiene CR: debe ir con saltos LF")
        try:
            texto = datos.decode("ascii")
        except UnicodeDecodeError:
            self.fail("deploy/minisign.pub no es ASCII")
        lineas = texto.split("\n")
        if lineas and lineas[-1] == "":
            lineas = lineas[:-1]
        self.assertEqual(len(lineas), 2, "deploy/minisign.pub debe tener exactamente dos líneas (X1); tiene %d" % len(lineas))
        self.assertTrue(lineas[0].startswith(A.COMENTARIO_NO_FIABLE + " "),
                        "la primera línea de deploy/minisign.pub debe empezar por 'untrusted comment: ' (X1)")
        self.assertNotIn("secret", lineas[0].lower(), "deploy/minisign.pub parece una clave SECRETA: nunca en el repo")
        b = A.decodificar_clave(lineas[1])
        self.assertIsNotNone(b, "la segunda línea de deploy/minisign.pub no es base64 válido (X1)")
        self.assertEqual(len(b), A.LONGITUD_CLAVE_PUBLICA,
                         "la clave de deploy/minisign.pub decodifica a %d bytes; una clave pública minisign Ed25519 tiene "
                         "42 (X1)%s" % (len(b), "; 158 bytes es una clave SECRETA" if len(b) == A.LONGITUD_CLAVE_SECRETA else ""))
        self.assertEqual(b[:2], A.PREFIJO_ED25519, "la clave de deploy/minisign.pub debe empezar por 'Ed' (Ed25519, X1); "
                                                   "minisign 2 genera SLH-DSA por defecto si no se le pasa -E")


# --------------------------------------------------------------------------------------------- runbook


class D_Runbook(unittest.TestCase):
    """X1 punto 3: docs/05-deployment/release.md."""

    @classmethod
    def setUpClass(cls):
        p = A.ruta(*A.RUNBOOK)
        cls.texto = A.leer(p) if os.path.isfile(p) else None
        cls.norm = A.normalizar_texto(cls.texto) if cls.texto is not None else None

    def setUp(self):
        if self.texto is None:
            self.fail(A.falta(A.ruta(*A.RUNBOOK)))

    def banderas_minisign(self):
        """[set de banderas] de cada línea del runbook que lanza minisign."""
        res = []
        for linea in self.texto.splitlines():
            if re.search(r"(?:^|[\s`/])minisign\s", linea):
                trozo = linea[re.search(r"minisign\s", linea).start():]
                m = A.minisign_de_segmento(trozo.strip("` "))
                if m is not None:
                    res.append(m)
        return res

    def test_d01_crear_la_clave_sin_que_la_vea_nadie(self):
        self.assertTrue(any(m.tiene("G") and m.tiene("W") for m in self.banderas_minisign()),
                        "el runbook debe dar la orden para crear la clave sin contraseña: minisign -G -W (X1)")
        self.assertIn(A.SECRETO, self.texto, "el runbook debe nombrar el secreto %s (X1)" % A.SECRETO)
        gh = re.search(r"gh\s+secret\s+set\s+%s\b[^\n]*(?:--env|-e)[ =]%s\b" % (A.SECRETO, A.ENTORNO_RELEASE), self.texto)
        ui = "environment" in self.norm and "secret" in self.norm
        self.assertTrue(gh or ui, "el runbook debe explicar cómo guardar la clave en el environment release (X1), con "
                                  "'gh secret set %s --env release' o desde la configuración del environment" % A.SECRETO)
        self.assertTrue(re.search(r"\b(?:shred|rm|srm)\b[^\n]*(?:\.key|clave|secret|\.sec)", self.texto),
                        "el runbook debe borrar la clave secreta local tras guardarla (X1: sin contraseña y sin copia)")

    def test_d02_environment_limitado_a_tags(self):
        self.assertIn(A.ENTORNO_RELEASE, self.norm, "el runbook debe configurar el environment release (X1)")
        self.assertTrue("environment" in self.norm or "entorno" in self.norm, "el runbook debe hablar del environment (X1)")
        self.assertIn("v*", self.texto, "el runbook debe limitar el environment a los tags v* (X1)")
        self.assertIn("tag", self.norm, "el runbook debe limitar el environment a los tags (X1)")

    def test_d03_publicar_una_version(self):
        for f in ("git tag", "git push", "Cargo.toml"):
            self.assertIn(f, self.texto, "el runbook debe explicar cómo publicar una versión: falta %r (X1)" % f)

    def test_d04_verificar_a_mano(self):
        self.assertRegex(self.texto, r"minisign\s+-Vm\s+SHA256SUMS\s+-p\s+\S*minisign\.pub",
                         "el runbook debe dar 'minisign -Vm SHA256SUMS -p minisign.pub' (X1)")
        self.assertRegex(self.texto, r"sha256sum\s+(?:-c|--check)\b", "el runbook debe dar 'sha256sum -c' (X1)")

    def test_d05_rotar_la_clave(self):
        self.assertTrue(re.search(r"\brot(?:a|ar|acion|o|amos)\b", self.norm), "el runbook debe explicar cómo rotar la "
                                                                              "clave (X1)")
        for f in ("deploy/minisign.pub", "/etc/vanaheim/minisign.pub"):
            self.assertIn(f, self.texto, "la rotación debe tocar %s (X1, ADR-0001: la clave pública se fija en el Pi y en "
                                         "los hosts)" % f)

    def test_d06_no_imprime_la_clave(self):
        for n, linea in enumerate(self.texto.splitlines(), 1):
            if re.search(r"\bcat\s+\S*(?:\.key|\.sec|secret)\S*", linea):
                self.assertIn("|", linea, "release.md:%d imprime la clave secreta con cat; pásala por tubería o con < "
                                          "(X1: la clave no la ve nadie más)" % n)
            self.assertIsNone(re.search(r"\b(?:echo|printf)\b[^\n|>]*\$\{?%s\b" % A.SECRETO, linea),
                              "release.md:%d imprime %s (X1)" % (n, A.SECRETO))


# --------------------------------------------------------------------------------------------- datos


class X_Datos(unittest.TestCase):
    """AGENTS.md y dod_base: sin datos reales; ninguna clave privada en el repo, ni siquiera efímera."""

    def test_x01_sin_ips_privadas_ni_macs(self):
        ficheros = A.ficheros_entregados()
        if not ficheros:
            self.fail(A.falta(A.ruta(*A.RELEASE), A.ruta(*A.CLAVE_PUBLICA), A.ruta(*A.RUNBOOK)))
        hallados = []
        for f in ficheros:
            try:
                texto = A.leer(f)
            except UnicodeDecodeError:
                continue
            for n, l in enumerate(texto.splitlines(), 1):
                if A.RE_IP_PRIVADA.search(l) or A.RE_MAC.search(l):
                    hallados.append("%s:%d" % (A.rel(f), n))
        self.assertEqual(hallados, [], "direcciones privadas o MAC en lo que entrega T-002; usa RFC 5737: %s" % hallados)

    def test_x02_ninguna_clave_secreta_en_el_arbol(self):
        faltan = [A.ruta(*p) for p in (A.RELEASE, A.CLAVE_PUBLICA) if not os.path.isfile(A.ruta(*p))]
        if faltan:
            self.fail(A.falta(*faltan))
        hallados = []
        for f in A.ficheros_del_arbol():
            try:
                if os.path.getsize(f) > 2 * 1024 * 1024:
                    continue
                with open(f, "rb") as h:
                    contenido = h.read().decode("utf-8", errors="replace")
            except OSError:
                continue
            motivo = A.parece_clave_secreta(contenido)
            if motivo:
                hallados.append("%s (%s)" % (A.rel(f), motivo))
        self.assertEqual(hallados, [], "hay claves secretas minisign en el árbol (AGENTS.md: ninguna clave privada en el "
                                       "repo, ni siquiera efímera): %s" % hallados)


if __name__ == "__main__":
    unittest.main()

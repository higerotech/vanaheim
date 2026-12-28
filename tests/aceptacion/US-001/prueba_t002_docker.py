"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-002 (HIG-272).

Ensaya release.yml de verdad, sin GitHub, con ensayo_t002.Ensayo (ver su docstring): ejecuta los trabajos que
corren en cada evento, con zigbuild, gh, rustup y pip imitados y todo lo demás real (tar, sha256sum, readelf,
minisign, curl, la comprobación del tag...). Nunca necesita la clave real ni publica nada: el secreto del ensayo
del tag es una clave efímera que genera la prueba, y `gh release create` solo copia los assets a un directorio.

Qué exige (X1, AC-001, ADR-0001, THR-008):

- n01 push a main, workspace de hoy (sin binarios): el run termina bien; el artefacto lleva
  vanaheim-X.Y.Z-aarch64.tar.gz con todo deploy/systemd, deploy/sysusers.d y deploy/tmpfiles.d, y SHA256SUMS
  verificable que lista solo lo que hay (sin paquete de vanaheim-orden); sin firma ni publicación.
- n02 push a main con binarios: el paquete aarch64 lleva el binario; aparece vanaheim-orden-X.Y.Z-x86_64.tar.gz
  y SHA256SUMS lo lista. Solo hay vanaheimd: es también main con la lista incompleta (X1 2026-12-28, regla 5).
- n03 push a main con un binario aarch64 que pide GLIBC_2.38: el run falla, y en el paso de GLIBC.
- n04 tag con la versión de Cargo.toml y todos los programas de la lista: verifica la firma con deploy/minisign.pub
  antes de publicar, publica exactamente los tres assets que hay, la firma verifica con la clave pública y sha256sum -c
  pasa; el paquete publicado lleva en bin/ exactamente esos programas (hoy, los dos); la clave secreta no aparece en el
  log, en los artefactos ni en lo publicado. El ensayo pone la clave pública efímera en SU COPIA de
  deploy/minisign.pub, nunca en el repo.
- n05 tag con todos los programas y vanaheim-orden: publica los cuatro assets.
- n06 tag que no coincide con Cargo.toml, con el paquete completo: el run falla en la comprobación del tag y no publica
  nada.
- n07 pull_request: genera una clave efímera Ed25519, firma SHA256SUMS y lo verifica con minisign -V; no publica y
  la clave efímera no sale en los artefactos.
- n08 deploy/minisign.pub (el fichero real del árbol) la lee minisign de verdad y su id de clave es el de los
  bytes del fichero.
- n09 tag con un secreto que no corresponde a deploy/minisign.pub, con el paquete completo: el run falla al firmar o al
  verificar la firma, no antes, y no publica nada (CP-2.1).

Guarda de binarios (X1 del 2026-12-28). En n11 a n18 el tag es correcto y el run tiene que fallar en `compilar`, en el
empaquetado o después, con un mensaje que nombre el programa afectado; `firmar` y `publicar` no se ejecutan, no se firma
nada y no se publica nada:

- n10 push a main y pull_request con un programa de menos y otro que no está en la lista: terminan bien (regla 5).
- n11 tag sin ningún programa.
- n12 tag con un programa de menos (cada uno, por turno).
- n13 tag con un programa de más, y con uno cambiado por otro (el mismo número de programas).
- n14 tag con un programa para x86_64, para ARM de 32 bits o que es un guion de shell.
- n15 tag con un programa vacío.
- n16 tag con un programa que la compilación deja sin permiso de ejecución.
- n17 tag cuyo .tar.gz no coincide con lo compilado: una AVERÍA INYECTADA al crear el tar quita un programa, lo vacía, le
  quita el permiso de ejecución, lo cambia por x86_64, por un enlace al otro programa, o añade uno (regla 3: se mira
  el paquete ya hecho). El empaquetado de hoy no produce estas averías por sí solo.
- n18 la lista manda: con un programa más en BINARIOS_AARCH64 y en el paquete, el tag publica (como hará T-020 con vor).

VANAHEIM_SIN_DOCKER=1 las omite con un skip explícito. Sin Docker, y sin esa variable, FALLAN. La primera vez la
imagen necesita red (apt y PyPI); el ensayo descarga además lo que descargue el propio workflow.
"""

import copy
import os
import re
from concurrent.futures import ThreadPoolExecutor

import apoyo_t002 as A
import ensayo_t002 as E

BIN_AARCH64 = "vanaheimd"
#: Un programa que no está ni estará en la lista.
AJENO = "vanaheimd-prueba"
#: Ensayos a la vez dentro de una prueba (cada uno usa un contenedor por trabajo).
A_LA_VEZ = 4
CON_BINARIOS = {A.TRIPLE_AARCH64: [(BIN_AARCH64, "aarch64-236")], A.TRIPLE_X86_64: [(A.BINARIO_ORDEN, "x86_64-musl")]}
GLIBC_238 = {A.TRIPLE_AARCH64: [(BIN_AARCH64, "aarch64-238")]}
VERSION_TAG = "3.4.5"


def programas():
    """Los programas del paquete del Pi, sacados del código del árbol (no de release.yml: b01 los compara)."""
    return A.programas_del_workspace()


def compilados(cambios=None, sin=(), orden=False):
    """Salida de la compilación con todos los programas del Pi, correctos salvo `cambios` {nombre: (falso[, modo])}."""
    todos = {n: ("aarch64-236",) for n in programas()}
    todos.update(cambios or {})
    res = {A.TRIPLE_AARCH64: [(n,) + tuple(f) for n, f in sorted(todos.items()) if n not in sin]}
    if orden:
        res[A.TRIPLE_X86_64] = [(A.BINARIO_ORDEN, "x86_64-musl")]
    return res


class N_Ensayo(E.CasoConDockerT002):

    def correr(self, contexto, **kw):
        ens = E.Ensayo(self.r, contexto, **kw)
        self.addCleanup(ens.limpiar)
        try:
            return ens.ejecutar()
        except RuntimeError as e:
            self.fail("el ensayo de %s no pudo seguir: %s\n--- log ---\n%s"
                      % (A.NOMBRE_CONTEXTO[contexto], e, ens.res.texto_log()))

    def correr_a_la_vez(self, casos):
        """[(nombre, Resultado o excepción)] de {nombre: función sin argumentos}, en paralelo."""
        with ThreadPoolExecutor(A_LA_VEZ) as grupo:
            futuros = [(n, grupo.submit(f)) for n, f in casos.items()]
        return [(n, f.exception() or f.result()) for n, f in futuros]

    def exigir_fallo_en(self, res, que, es_la_causa, causa):
        """El run falla, y el primer paso que falla es el que tiene que fallar."""
        self.assertFalse(res.exito(), "%s: el run debe fallar y termina bien. Trabajos: %r\n--- log ---\n%s"
                         % (que, res.trabajos, res.texto_log()))
        self.assertEqual(res.violaciones, [], "%s: el run falla por otra causa: %r" % (que, res.violaciones))
        f = res.primer_fallo()
        self.assertTrue(f is not None and es_la_causa(f), "%s: el run falla por otra causa; debe fallar %s y falla antes "
                        "el paso %r del trabajo '%s'\n--- log ---\n%s"
                        % (que, causa, (f or {}).get("paso", {}).get("name"), (f or {}).get("trabajo"), res.texto_log()))

    def exigir_exito(self, res, que):
        self.assertTrue(res.exito(), "%s: el run debe terminar bien (X1). Trabajos: %r. Violaciones: %r\n--- log ---\n%s"
                        % (que, res.trabajos, res.violaciones, res.texto_log()))

    def sumas_de(self, directorio):
        """(carpeta, {nombre: suma}) del único SHA256SUMS bajo `directorio`."""
        halladas = [os.path.join(d, f) for d, _s, fs in os.walk(directorio) for f in fs if f == A.SUMAS]
        self.assertEqual(len(halladas), 1, "debe haber exactamente un %s en %s; hay %r"
                         % (A.SUMAS, os.path.basename(directorio), [os.path.relpath(h, directorio) for h in halladas]))
        sumas = {}
        for n, l in enumerate(A.leer(halladas[0]).splitlines(), 1):
            m = re.fullmatch(r"([0-9a-f]{64}) [ *](\S+)", l)
            self.assertTrue(m, "%s:%d no tiene el formato de sha256sum: %r" % (A.SUMAS, n, l))
            self.assertNotIn("/", m.group(2), "%s lista %r con directorio; 'sha256sum -c' en la carpeta de descarga "
                                              "fallaría (runbook)" % (A.SUMAS, m.group(2)))
            sumas[m.group(2)] = m.group(1)
        return os.path.dirname(halladas[0]), sumas

    def comprobar_programas(self, tar, esperados):
        """bin/ del paquete lleva exactamente `esperados`, cada uno como pide la regla 3 (X1 2026-12-28)."""
        self.assertEqual(E.programas_del_tar(tar), {n: "ok" for n in esperados},
                         "%s debe llevar en bin/ exactamente %r, cada uno un fichero normal, ejecutable, no vacío y para ARM "
                         "de 64 bits (X1 2026-12-28)" % (os.path.basename(tar), sorted(esperados)))

    def comprobar_paquetes(self, directorio, version, con_orden, binario=False):
        carpeta, sumas = self.sumas_de(directorio)
        aarch64, orden = A.PAQUETE_AARCH64.format(v=version), A.PAQUETE_ORDEN.format(v=version)
        tars = sorted(f for f in os.listdir(carpeta) if f.endswith(".tar.gz"))
        esperado = sorted([aarch64] + ([orden] if con_orden else []))
        self.assertEqual(tars, esperado, "paquetes junto a SHA256SUMS: %r; se esperaba %r (X1: vanaheim-orden solo si "
                                         "existe el binario)" % (tars, esperado))
        self.assertEqual(sorted(sumas), esperado, "SHA256SUMS debe listar exactamente los paquetes que hay (X1): %r"
                         % sorted(sumas))
        for n, s in sumas.items():
            self.assertEqual(E.sha256(os.path.join(carpeta, n)), s, "la suma de %s no coincide con SHA256SUMS" % n)
        ms = E.miembros(os.path.join(carpeta, aarch64))
        nombres = [m[0] for m in ms]
        self.assertFalse([n for n in nombres if n.startswith("/") or ".." in n.split("/")],
                         "%s tiene rutas absolutas o con '..': %r" % (aarch64, nombres))
        faltan = []
        for d in A.DIRS_DEPLOY:
            base = A.ruta("deploy", d)
            for raiz_, _s, fs in os.walk(base):
                for f in fs:
                    relativo = os.path.relpath(os.path.join(raiz_, f), A.ruta("deploy")).replace(os.sep, "/")
                    if not any(n == relativo or n.endswith("/" + relativo) for n in nombres):
                        faltan.append(relativo)
        self.assertEqual(faltan, [], "%s no lleva estos ficheros de deploy/ (X1): %s" % (aarch64, faltan))
        if binario:
            con = [m for m in ms if m[2] and m[0].rsplit("/", 1)[-1] == BIN_AARCH64]
            self.assertTrue(con, "%s no lleva el binario %s que dejó la compilación (X1: los binarios que existan)"
                            % (aarch64, BIN_AARCH64))
            self.assertTrue(con[0][1] & 0o111, "%s va sin permiso de ejecución en %s" % (BIN_AARCH64, aarch64))
        if con_orden:
            mo = E.miembros(os.path.join(carpeta, orden))
            self.assertTrue([m for m in mo if m[2] and m[0].rsplit("/", 1)[-1] == A.BINARIO_ORDEN],
                            "%s no lleva el binario %s (X1)" % (orden, A.BINARIO_ORDEN))
        return carpeta

    def comprobar_sin_fugas(self, res, secreto, que):
        lineas = [l.strip() for l in secreto.splitlines() if l.strip() and not l.startswith(A.COMENTARIO_NO_FIABLE)]
        clave = lineas[-1]
        self.assertNotIn(clave, "\n".join(res.log), "%s: la clave secreta aparece en el log del run (X1: no se imprime)" % que)
        self.assertNotIn(clave, "\n".join(res.estado_pasos), "%s: la clave secreta pasa a GITHUB_ENV, GITHUB_OUTPUT o el "
                                                             "resumen (X1)" % que)
        for donde in (res.artefactos, res.publicado):
            for n, contenido in E.contenido_de_ficheros(donde).items():
                self.assertNotIn(clave.encode(), contenido, "%s: la clave secreta está en %s/%s (X1: nunca en un artefacto "
                                                            "o asset)" % (que, os.path.basename(donde), n))

    # --- push a main

    def test_n01_main_sin_binarios(self):
        res = self.correr("main")
        self.exigir_exito(res, "push a main")
        v = A.version_cargo()
        carpeta = self.comprobar_paquetes(res.artefactos, v, con_orden=False)
        self.comprobar_programas(os.path.join(carpeta, A.PAQUETE_AARCH64.format(v=v)), [])
        firmas = [f for _d, _s, fs in os.walk(res.artefactos) for f in fs if f.endswith((".minisig", ".minisig2"))]
        self.assertEqual(firmas, [], "push a main sube artefactos sin firma (X1): %r" % firmas)
        self.assertEqual([m["args"] for m in res.registros["minisign"] if "-S" in " ".join(m["args"])], [],
                         "push a main no firma (X1)")
        self.assertEqual(res.publicaciones(), [], "push a main no publica release (X1)")

    def test_n02_main_con_binarios(self):
        res = self.correr("main", binarios=CON_BINARIOS)
        self.exigir_exito(res, "push a main con binarios")
        v = A.version_cargo()
        carpeta = self.comprobar_paquetes(res.artefactos, v, con_orden=True, binario=True)
        self.comprobar_programas(os.path.join(carpeta, A.PAQUETE_AARCH64.format(v=v)), [BIN_AARCH64])

    def test_n03_main_con_glibc_posterior(self):
        res = self.correr("main", binarios=GLIBC_238)
        self.assertFalse(res.exito(), "con un binario aarch64 en %s que pide GLIBC_2.38 el run debe fallar (X1: ningún "
                                      "binario pide GLIBC posterior a %s)\n--- log ---\n%s"
                         % (A.SALIDA_AARCH64, A.GLIBC_MAXIMA, res.texto_log()))
        self.exigir_fallo_en(res, "push a main con GLIBC_2.38", lambda f: "GLIBC" in str(f["paso"].get("run")),
                             "el paso que comprueba GLIBC")

    # --- tag

    def correr_tag(self, tag, binarios=None):
        pub, sec = E.generar_clave_efimera()
        res = self.correr("tag", version=VERSION_TAG, tag=tag, binarios=binarios, secreto=sec, clave_publica=pub)
        return res, pub, sec

    def comprobar_publicacion(self, res, pub, sec, con_orden, lista=None):
        self.exigir_exito(res, "tag v%s" % VERSION_TAG)
        crea = [g for g in res.publicaciones() if g["orden"] == "release create"]
        self.assertEqual(len(crea), 1, "el tag debe llamar una vez a 'gh release create' (X1); llamadas: %r"
                         % res.publicaciones())
        self.assertEqual(crea[0]["tag"], "v" + VERSION_TAG, "gh release create debe publicar el tag del run")
        esperado = sorted([A.PAQUETE_AARCH64.format(v=VERSION_TAG), A.SUMAS, A.FIRMA]
                          + ([A.PAQUETE_ORDEN.format(v=VERSION_TAG)] if con_orden else []))
        activos = sorted({a for g in res.publicaciones() for a in g["activos"]})
        self.assertEqual(activos, esperado, "assets publicados: %r; X1 exige exactamente %r" % (activos, esperado))
        carpeta = self.comprobar_paquetes(res.publicado, VERSION_TAG, con_orden=con_orden, binario=True)
        self.comprobar_programas(os.path.join(carpeta, A.PAQUETE_AARCH64.format(v=VERSION_TAG)), lista or programas())
        ficheros = {n: open(os.path.join(res.publicado, n), "rb").read() for n in activos}
        ficheros["minisign.pub"] = pub.encode()
        rc, out = E.contenedor_auxiliar(ficheros, "minisign -Vm SHA256SUMS -p minisign.pub && sha256sum -c SHA256SUMS")
        self.assertEqual(rc, 0, "lo publicado no verifica a mano como dice el runbook (minisign -Vm SHA256SUMS -p "
                                "minisign.pub y sha256sum -c, con el minisign 0.11 de Debian 12): %s" % out[-1500:])
        clave_repo = "/".join(A.CLAVE_PUBLICA)
        verif = [m for m in res.registros["minisign"] if m["rc"] == 0 and A.leer_minisign(m["args"]).tiene("V")
                 and str(A.leer_minisign(m["args"])["p"] or "").endswith(clave_repo)]
        self.assertTrue(verif, "el tag debe verificar la firma con %s antes de publicar (CP-2.1, Jeremi, 2026-12-26); "
                               "llamadas a minisign: %r" % (clave_repo, [(m["args"], m["rc"]) for m in res.registros["minisign"]]))
        firmantes = {m["trabajo"] for m in res.registros["minisign"] if re.search(r"(?:^|\s)-[A-Za-z]*S", " ".join(m["args"]))}
        ajenos = sorted(j for j in firmantes if (self.r.entorno_de(j) or "").lower() != A.ENTORNO_RELEASE)
        self.assertEqual(ajenos, [], "en el tag firman trabajos sin environment release: %r" % ajenos)
        self.comprobar_sin_fugas(res, sec, "tag")

    def test_n04_tag_publica_firmado(self):
        res, pub, sec = self.correr_tag("v" + VERSION_TAG, binarios=compilados())
        self.comprobar_publicacion(res, pub, sec, con_orden=False)

    def test_n05_tag_con_vanaheim_orden(self):
        res, pub, sec = self.correr_tag("v" + VERSION_TAG, binarios=compilados(orden=True))
        self.comprobar_publicacion(res, pub, sec, con_orden=True)

    def test_n06_tag_que_no_coincide(self):
        res, _pub, _sec = self.correr_tag("v3.4.6", binarios=compilados())
        self.assertFalse(res.exito(), "con el tag v3.4.6 y Cargo.toml en %s el run debe fallar (X1)\n--- log ---\n%s"
                         % (VERSION_TAG, res.texto_log()))
        self.assertEqual(res.publicaciones(), [], "con el tag que no coincide no se publica nada (X1): %r"
                         % res.publicaciones())
        self.exigir_fallo_en(res, "tag v3.4.6 con Cargo.toml en %s" % VERSION_TAG,
                             lambda f: A.compara_tag_y_cargo(str(f["paso"].get("run") or "")),
                             "el paso que compara el tag con Cargo.toml")

    def test_n09_tag_con_secreto_ajeno_a_la_clave_del_repo(self):
        # CP-2.1, Jeremi, 2026-12-26: si el secreto no corresponde a deploy/minisign.pub, no se publica nada.
        _pub, sec = E.generar_clave_efimera()
        otra_pub, _otra_sec = E.generar_clave_efimera()
        res = self.correr("tag", version=VERSION_TAG, tag="v" + VERSION_TAG, binarios=compilados(), secreto=sec,
                          clave_publica=otra_pub)
        self.assertFalse(res.exito(), "con un secreto que no corresponde a deploy/minisign.pub el run debe fallar "
                                      "(CP-2.1)\n--- log ---\n%s" % res.texto_log())
        self.assertEqual(res.publicaciones(), [], "con un secreto que no corresponde a deploy/minisign.pub no se publica "
                                                  "nada (CP-2.1): %r" % res.publicaciones())
        self.assertEqual(res.trabajos.get(A.TRABAJO_COMPILAR), "success", "con el paquete completo, '%s' termina bien: el "
                         "fallo tiene que ser el de la clave\n--- log ---\n%s" % (A.TRABAJO_COMPILAR, res.texto_log()))
        self.exigir_fallo_en(res, "tag con secreto ajeno", lambda f: "minisign" in str(f["paso"].get("run")),
                             "un paso de minisign (firmar o verificar)")
        self.comprobar_sin_fugas(res, sec, "tag con secreto ajeno")

    # --- guarda de binarios (X1 del 2026-12-28)

    def test_n10_main_y_pr_con_lista_incompleta(self):
        # Regla 5: empaquetan lo que haya. Falta un programa y sobra otro; el de más va en el paquete, como hoy.
        ausente = programas()[0]
        quedan = [n for n in programas() if n != ausente] + [AJENO]
        binarios = compilados({AJENO: ("aarch64-236",)}, sin=(ausente,))
        v = A.version_cargo()
        for c, res in self.correr_a_la_vez({c: lambda c=c: self.correr(c, binarios=binarios) for c in ("main", "pr")}):
            with self.subTest(c):
                self.assertIsInstance(res, E.Resultado, res)
                que = "%s sin %s y con %s" % (A.NOMBRE_CONTEXTO[c], ausente, AJENO)
                self.assertEqual(res.trabajos.get(A.TRABAJO_COMPILAR), "success", "%s: '%s' termina bien (X1 2026-12-28, "
                                 "regla 5)\n--- log ---\n%s" % (que, A.TRABAJO_COMPILAR, res.texto_log()))
                self.exigir_exito(res, que)
                carpeta = self.comprobar_paquetes(res.artefactos, v, con_orden=False)
                self.comprobar_programas(os.path.join(carpeta, A.PAQUETE_AARCH64.format(v=v)), quedan)

    def exigir_guarda(self, casos):
        """Cada caso {nombre: (nombres afectados, kwargs del ensayo)} es un tag correcto que la guarda debe parar."""
        pub, sec = E.generar_clave_efimera()
        lanzar = {q: lambda kw=kw: self.correr("tag", version=VERSION_TAG, tag="v" + VERSION_TAG, secreto=sec,
                                               clave_publica=pub, **kw) for q, (_n, kw) in casos.items()}
        for q, res in self.correr_a_la_vez(lanzar):
            with self.subTest(q):
                self.assertIsInstance(res, E.Resultado, res)
                nombres, kw = casos[q]
                if kw.get("averia"):
                    self.assertEqual(len(res.registros["averia"]), 1, "prueba: la avería no se inyectó una vez en el "
                                     "paquete: %r\n--- log ---\n%s" % (res.registros["averia"], res.texto_log()))
                self._parado_por_la_guarda(res, "tag %s" % q, nombres, sec)

    def _parado_por_la_guarda(self, res, que, nombres, sec):
        self.assertEqual(res.trabajos.get(A.TRABAJO_COMPILAR), "failure", "%s: '%s' debe fallar antes de firmar (X1 "
                         "2026-12-28, reglas 2 a 4) y termina así: %r"
                         % (que, A.TRABAJO_COMPILAR, res.trabajos))
        empaqueta = min(p.indice for p in self.r.pasos if p.jid == A.TRABAJO_COMPILAR
                        and any(A.es_tar_que_crea(s) for l in A.T1.lineas_logicas(p.run) for s in A.T1.segmentos(l)))
        self.exigir_fallo_en(res, que, lambda f: f["trabajo"] == A.TRABAJO_COMPILAR and f["indice"] >= empaqueta,
                             "la comprobación del paquete, después de empaquetar")
        salida = res.primer_fallo()["salida"]
        self.assertTrue([n for n in nombres if re.search(r"(?<![\w-])%s(?![\w-]|\.\w)" % re.escape(n), salida)],
                        "%s: el paso que falla debe nombrar el programa afectado (%s); dice:\n%s"
                        % (que, " o ".join(nombres), salida[-1500:]))
        for j in sorted(set(self.r.trabajos_secretos()) | set(self.r.trabajos_que_publican())):
            self.assertEqual(res.trabajos.get(j), "skipped", "%s: el trabajo '%s' no se ejecuta (X1 2026-12-28, regla 4): %r"
                             % (que, j, res.trabajos))
        firmas = [m["args"] for m in res.registros["minisign"] if A.leer_minisign(m["args"]).tiene("S")]
        self.assertEqual(firmas, [], "%s: no se firma nada (regla 4)" % que)
        self.assertEqual([f for _d, _s, fs in os.walk(res.artefactos) for f in fs if ".minisig" in f], [],
                         "%s: no queda ninguna firma en los artefactos (regla 4)" % que)
        self.assertEqual(res.publicaciones(), [], "%s: no se publica nada (regla 4)" % que)
        self.assertEqual(os.listdir(res.publicado), [], "%s: no se publica nada (regla 4)" % que)
        self.comprobar_sin_fugas(res, sec, que)

    def test_n11_tag_sin_ningun_programa(self):
        self.exigir_guarda({"sin ningún programa": (programas(), {})})

    def test_n12_tag_con_un_programa_de_menos(self):
        self.exigir_guarda({"sin %s" % n: ([n], {"binarios": compilados(sin=(n,))}) for n in programas()})

    def test_n13_tag_con_un_programa_de_mas(self):
        quitado = programas()[0]
        self.exigir_guarda({
            "con %s de más" % AJENO: ([AJENO], {"binarios": compilados({AJENO: ("aarch64-236",)})}),
            "con %s en vez de %s" % (AJENO, quitado): (
                [AJENO, quitado], {"binarios": compilados({AJENO: ("aarch64-236",)}, sin=(quitado,))}),
        })

    def test_n14_tag_con_un_programa_de_otra_arquitectura(self):
        n = programas()[-1]
        self.exigir_guarda({"con %s %s" % (n, que): ([n], {"binarios": compilados({n: (falso,)})}) for falso, que in (
            ("x86_64-musl", "para x86_64"), ("arm-musl", "para ARM de 32 bits"), ("guion", "que es un guion de shell"))})

    def test_n15_tag_con_un_programa_vacio(self):
        n = programas()[0]
        self.exigir_guarda({"con %s vacío" % n: ([n], {"binarios": compilados({n: ("vacio",)})})})

    def test_n16_tag_con_un_programa_sin_permiso_de_ejecucion(self):
        # El empaquetado de hoy solo copia ejecutables: así no llega al paquete y falla porque falta. Que llegue al
        # paquete sin permiso solo se puede inyectar (n17).
        n = programas()[-1]
        self.exigir_guarda({"con %s sin permiso de ejecución" % n: (
            [n], {"binarios": compilados({n: ("aarch64-236", 0o644)})})})

    def test_n17_tag_con_el_paquete_distinto_de_lo_compilado(self):
        # Regla 3: lo compilado está bien; lo que está mal es el .tar.gz final. Avería inyectada (ver ensayo_t002.py).
        n, otro = programas()[-1], programas()[0]
        casos = {}
        for tipo, afectado in (("quitar", n), ("vaciar", n), ("sin-permiso", n), ("otra-arquitectura", n), ("enlace", n),
                               ("ajeno", AJENO)):
            averia = {"tipo": tipo, "programa": n, "otro": AJENO if tipo == "ajeno" else otro}
            casos["con avería '%s' en %s" % (tipo, n)] = ([afectado], {"binarios": compilados(), "averia": averia})
        self.exigir_guarda(casos)

    def test_n18_la_lista_manda(self):
        # Añadir un programa es tocar BINARIOS_AARCH64 y nada más: la guarda no tiene otra lista escrita dentro.
        try:
            lista = A.leer_lista_binarios(self.r.wf) + [AJENO]
        except AssertionError as e:
            self.fail(str(e))
        pub, sec = E.generar_clave_efimera()
        original, self.r = self.r, copy.copy(self.r)
        try:
            self.r.wf = copy.deepcopy(original.wf)
            self.r.wf["env"][A.LISTA_BINARIOS] = " ".join(lista)
            res = self.correr("tag", version=VERSION_TAG, tag="v" + VERSION_TAG, secreto=sec, clave_publica=pub,
                              binarios=compilados({AJENO: ("aarch64-236",)}))
            self.comprobar_publicacion(res, pub, sec, con_orden=False, lista=lista)
        finally:
            self.r = original

    # --- pull_request

    def test_n07_pr_ensaya_la_firma(self):
        res = self.correr("pr")
        self.exigir_exito(res, "pull_request")
        self.assertEqual(res.publicaciones(), [], "un PR no publica nada (X1): %r" % res.publicaciones())
        regs = res.registros["minisign"]

        def con(b):
            return [m for m in regs if A.leer_minisign(m["args"]).tiene(b)]
        gen = [m for m in con("G") if m["rc"] == 0]
        self.assertTrue(gen, "el PR debe generar una clave efímera con minisign -G (X1); llamadas: %r"
                        % [m["args"] for m in regs])
        for g in gen:
            lineas = (g.get("pub") or "").strip().splitlines()
            b = A.decodificar_clave(lineas[-1]) if lineas else None
            self.assertTrue(b is not None and len(b) == A.LONGITUD_CLAVE_PUBLICA and b[:2] == A.PREFIJO_ED25519,
                            "la clave efímera del PR debe ser Ed25519, como la real (prefijo Ed, 42 bytes); minisign 2 "
                            "genera SLH-DSA si no se le pasa -E: %r" % g["args"])
        firmas = [m for m in con("S") if m["rc"] == 0 and str(A.leer_minisign(m["args"])["m"] or "").endswith(A.SUMAS)]
        self.assertTrue(firmas, "el PR debe firmar %s con la clave efímera (X1)" % A.SUMAS)
        verif = [m for m in con("V") if m["rc"] == 0 and str(A.leer_minisign(m["args"])["m"] or "").endswith(A.SUMAS)]
        self.assertTrue(verif, "el PR debe verificar la firma de %s con minisign -V, con éxito (X1); llamadas: %r"
                        % (A.SUMAS, [(m["args"], m["rc"]) for m in regs]))
        for g in gen:
            if g.get("sec"):
                self.comprobar_sin_fugas_artefactos(res, g["sec"])

    def comprobar_sin_fugas_artefactos(self, res, secreto):
        clave = [l for l in secreto.splitlines() if l.strip()][-1].strip()
        for n, contenido in E.contenido_de_ficheros(res.artefactos).items():
            self.assertNotIn(clave.encode(), contenido, "la clave secreta efímera del PR está en el artefacto %s (X1)" % n)


class O_ClavePublicaReal(E.CasoConDockerT002):
    """deploy/minisign.pub la entiende minisign de verdad."""

    necesita = (A.RELEASE, A.CLAVE_PUBLICA)

    def test_n08_minisign_lee_la_clave(self):
        p = A.ruta(*A.CLAVE_PUBLICA)
        with open(p, "rb") as h:
            pub = h.read()
        lineas = pub.decode("ascii", errors="replace").splitlines()
        b = A.decodificar_clave(lineas[-1]) if lineas else None
        self.assertTrue(b is not None and len(b) == A.LONGITUD_CLAVE_PUBLICA, "deploy/minisign.pub no tiene el formato de "
                                                                              "X1 (ver prueba m01)")
        esperado = int.from_bytes(b[2:10], "little")
        rc, out = E.contenedor_auxiliar(
            {"minisign.pub": pub, "SHA256SUMS": b"prueba\n"},
            "minisign -G -W -p /tmp/o.pub -s /tmp/o.key >/dev/null && minisign -S -s /tmp/o.key -m SHA256SUMS >/dev/null "
            "&& minisign -Vm SHA256SUMS -p minisign.pub; echo rc=$?")
        m = re.search(r"key id in the public key is ([0-9A-Fa-f]+)", out)
        self.assertTrue(m, "minisign no entiende deploy/minisign.pub (se esperaba que la leyera y rechazara una firma de "
                           "otra clave por su id): %s" % out[-800:])
        self.assertEqual(int(m.group(1), 16), esperado, "minisign lee en deploy/minisign.pub el id %s; los bytes del "
                                                        "fichero dicen %X" % (m.group(1), esperado))

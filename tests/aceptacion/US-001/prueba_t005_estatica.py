"""Nivel 1 (estático, sin Docker) de las pruebas de aceptación protegidas de T-005 (HIG-280).

Comprueba sin compilar: que el código de --preparar vive en `crates/instalar/src/preparar/` y está declarado, las
opciones nuevas y ninguna más, que el crate sigue sin leer variables de entorno, que no hay `flush ruleset` ni en el
código ni en deploy/, que los programas del sistema se llaman por ruta absoluta, que no hay datos de la red real, que
las configuraciones de `deploy/{nftables,sshd,journald,sysctl,watchdog}/` existen, dicen lo que fija el contrato y van
dentro del binario con include_str!, y que la regla de mDNS (UDP 5353, CP-2.1) solo acepta desde la LAN. El oráculo y
su origen están en apoyo_t005.py; el contrato, en la sección T-005 del README.

Mientras no exista la implementación, cada prueba falla con «falta ...».
"""

import os
import re
import unittest

import apoyo_t001 as T1
import apoyo_t005 as A


class _ConPreparar(unittest.TestCase):
    """Carga las fuentes del crate una vez por clase; cada prueba falla con «falta ...» si no existe el módulo."""

    @classmethod
    def setUpClass(cls):
        cls.error = None
        faltan = A.ficheros_obligatorios()
        if faltan:
            cls.error = A.falta(*faltan)
            return
        cls.fuentes = {p: A.leer(p) for p in T1.ficheros_rust(*(A.CRATE + ("src",)))}
        cls.sin_com = {p: A.sin_comentarios_rust(t) for p, t in cls.fuentes.items()}
        cls.limpias = {p: T1.limpiar_rust(t) for p, t in cls.fuentes.items()}
        base = A.ruta(*A.DIR_PREPARAR)
        cls.de_preparar = [p for p in cls.fuentes if os.path.abspath(p).startswith(os.path.abspath(base) + os.sep)]

    def setUp(self):
        if self.error:
            self.fail(self.error)


def linea(t, i):
    return t[:i].count("\n") + 1


class E_Codigo(_ConPreparar):
    """El código de --preparar: dónde vive, opciones, entorno, flush ruleset, programas y datos reales."""

    def test_e01_vive_en_preparar(self):
        self.assertTrue(self.de_preparar, "falta código Rust en %s/ (alcance permitido de la X1)"
                        % "/".join(A.DIR_PREPARAR))

    def test_e02_modulo_declarado(self):
        raices = [A.ruta(*(A.CRATE + ("src", f))) for f in ("main.rs", "lib.rs")]
        declarado = any(re.search(r"\bmod\s+preparar\s*[;{]", self.limpias.get(p, "")) for p in raices)
        self.assertTrue(declarado, "falta «mod preparar;» en crates/instalar/src/main.rs (o lib.rs): sin eso el módulo "
                                   "no se compila")

    def test_e03_opciones(self):
        todos = set()
        for t in self.sin_com.values():
            todos |= set(A.literales_rust(t))
        faltan = [o for o in A.OPCIONES_T005 if o not in todos]
        self.assertEqual(faltan, [], "falta la opción %s en crates/instalar/src (contrato: --preparar, --confirmar, "
                                     "--revertir)" % faltan)
        p = A.ruta(*A.ARGS_RS)
        if not os.path.isfile(p):
            self.fail(A.falta(p))
        codigo = self.sin_com[p].split("#[cfg(test)]", 1)[0]
        opciones = set(l for l in A.literales_rust(codigo) if re.fullmatch(r"-{1,2}[A-Za-z0-9][\w-]*", l))
        sobran = sorted(opciones - set(A.OPCIONES_T003) - set(A.OPCIONES_T005))
        self.assertEqual(sobran, [], "contrato: ninguna opción más que las de T-003 y --preparar, --confirmar y "
                                     "--revertir; sin opción para cambiar rutas (k01 a k03 de T-003): %s" % sobran)

    def test_e04_sin_variables_de_entorno(self):
        malos = ["%s:%d" % (A.rel(p), linea(t, m.start()))
                 for p, t in self.limpias.items()
                 for m in re.finditer(r"\benv\s*::\s*(?:var|var_os|vars|vars_os)\b|\benv!\s*\(|\boption_env!\s*\(", t)]
        self.assertEqual(malos, [], "contrato: el crate sigue sin leer variables de entorno (k02 de T-003): %s" % malos)

    def test_e05_sin_flush_ruleset(self):
        rx = re.compile(r"flush\s+ruleset", re.I)
        malos = ["%s:%d" % (A.rel(p), linea(t, m.start())) for p, t in self.sin_com.items() for m in rx.finditer(t)]
        for d in A.DEPLOY:
            for p in A.ficheros_de(d):
                try:
                    t = A.sin_comentarios_nft(A.leer(p))
                except UnicodeDecodeError:
                    continue
                malos += ["%s:%d" % (A.rel(p), linea(t, m.start())) for m in rx.finditer(t)]
        self.assertEqual(malos, [], "contrato punto 6: nunca flush ruleset, ni en el código ni en deploy/: %s" % malos)

    def test_e06_programas_por_ruta_absoluta(self):
        malos = []
        nombres = set(A.PROGRAMAS)
        for p, t in self.sin_com.items():
            for m in re.finditer(r'Command\s*::\s*new\s*\(\s*"([^"]*)"', t):
                if not m.group(1).startswith("/"):
                    malos.append("%s:%d: Command::new(\"%s\") sin ruta" % (A.rel(p), linea(t, m.start()), m.group(1)))
            for m in re.finditer(r'\b(?:const|static)\s+\w+\s*:\s*&(?:\'static\s+)?str\s*=\s*"([^"]*)"', t):
                if m.group(1) in nombres:
                    malos.append("%s:%d: constante \"%s\" (un programa sin ruta)" % (A.rel(p), linea(t, m.start()),
                                                                                    m.group(1)))
            for lit in A.literales_rust(t):
                base = lit.rsplit("/", 1)[-1]
                if re.match(r"/(?:usr/)?(?:local/)?s?bin/", lit) and base in nombres and lit != A.PROGRAMAS[base]:
                    malos.append("%s: \"%s\" en vez de \"%s\"" % (A.rel(p), lit, A.PROGRAMAS[base]))
        self.assertEqual(malos, [], "ampliación del contrato (2026-12-26): los programas se llaman por ruta absoluta "
                                    "(%s): %s" % (", ".join(sorted(A.PROGRAMAS.values())), malos))

    def test_e07_sin_datos_reales(self):
        malos = []
        rutas = list(self.de_preparar)
        for d in A.DEPLOY:
            rutas += A.ficheros_de(d)
        for p in rutas:
            try:
                t = A.leer(p)
            except (UnicodeDecodeError, OSError):
                continue
            for rx in (A.RE_IP_PRIVADA, A.RE_MAC):
                malos += ["%s: %s" % (A.rel(p), m.group(0)) for m in rx.finditer(t)]
            for m in A.RE_IPV4.finditer(t):
                octetos = [int(x) for x in m.groups()]
                if (all(o <= 255 for o in octetos) and not A.ipv4_permitida(octetos)
                        and tuple(octetos) not in A.IPV4_PROTOCOLO):
                    malos.append("%s: %s (no es RFC 5737)" % (A.rel(p), m.group(0)))
        self.assertEqual(malos, [], "repo público: ni IP privadas, ni MAC, ni direcciones que no sean RFC 5737 en "
                                    "preparar/ y deploy/ (AGENTS.md; se admite el grupo de mDNS %s, que es de "
                                    "protocolo): %s" % (A.MDNS_GRUPO, malos))

    def test_e08_configuraciones_dentro_del_binario(self):
        incluidos = {}
        for p, t in self.sin_com.items():
            for m in re.finditer(r'include_str!\s*\(\s*"([^"]+)"\s*\)', t):
                destino = os.path.normpath(os.path.join(os.path.dirname(p), m.group(1)))
                incluidos[destino] = os.path.isfile(destino)
        malos = []
        for d in A.DEPLOY:
            base = os.path.normpath(A.ruta("deploy", d)) + os.sep
            de_d = [x for x in incluidos if x.startswith(base)]
            if not de_d:
                malos.append("ningún include_str! de deploy/%s/" % d)
            malos += ["include_str! de %s, que no existe" % A.rel(x) for x in de_d if not incluidos[x]]
        self.assertEqual(malos, [], "X1: las configuraciones van dentro del binario con include_str! desde "
                                    "deploy/{%s}/ (release.yml no empaqueta deploy/): %s" % (",".join(A.DEPLOY), malos))


class D_Deploy(unittest.TestCase):
    """deploy/{nftables,sshd,journald,sysctl,watchdog}/ existen y dicen lo que fija el contrato."""

    def textos(self, d):
        fs = A.ficheros_de(d)
        if not fs:
            self.fail(A.falta(A.ruta("deploy", d)) + "")
        res = {}
        for p in fs:
            try:
                res[p] = A.leer(p)
            except UnicodeDecodeError:
                pass
        return res

    def test_d01_sshd(self):
        ok = [p for p, t in self.textos("sshd").items()
              if ("permitrootlogin", "no") in A.directivas(t) and ("allowusers", "jalcala") in A.directivas(t)]
        self.assertTrue(ok, "contrato punto 2: deploy/sshd/ lleva el drop-in con PermitRootLogin no y AllowUsers "
                            "jalcala")

    def test_d02_journald(self):
        ok = [p for p, t in self.textos("journald").items()
              if ("Journal", "Storage", "persistent") in A.secciones(t)
              and ("Journal", "SystemMaxUse", "64M") in A.secciones(t)]
        self.assertTrue(ok, "contrato punto 7: deploy/journald/ lleva [Journal] Storage=persistent y SystemMaxUse=64M")

    def test_d03_sysctl(self):
        ok = [p for p, t in self.textos("sysctl").items() if ("kernel.sysrq", "0") in A.directivas(t, "=")]
        self.assertTrue(ok, "contrato punto 3: deploy/sysctl/ lleva kernel.sysrq = 0")

    def test_d04_watchdog(self):
        ok = [p for p, t in self.textos("watchdog").items()
              if ("Manager", "RuntimeWatchdogSec", "15s") in A.secciones(t)]
        self.assertTrue(ok, "contrato punto 7: deploy/watchdog/ lleva [Manager] RuntimeWatchdogSec=15s")

    def test_d05_nftables_reglas(self):
        def cumple(t):
            t = " ".join(A.sin_comentarios_nft(t).split()).lower()
            return all(re.search(rx, t) for rx in (
                r"table inet vanaheim",
                r"chain input \{",
                r"type filter hook input priority (?:filter|0) ?; ?policy drop",
                r"iif(?:name)? \"?lo\"? accept",
                r"ct state (?:established,related|related,established|\{ ?established, ?related ?\}) accept",
                r"\bicmp\b",
                r"(?:icmpv6|ipv6-icmp|\b58\b)",
                r"tcp dport 22 accept",
                r"tcp dport 9471-9476 accept",
            ))
        ok = [p for p, t in self.textos("nftables").items() if cumple(t)]
        self.assertTrue(ok, "contrato punto 6: deploy/nftables/ lleva las reglas de la tabla inet vanaheim (cadena "
                            "input, hook input, prioridad filter, política drop; lo, established/related, ICMP e "
                            "ICMPv6, 22 y 9471-9476)")

    def test_d07_nftables_mdns_solo_desde_la_lan(self):
        con, sin_origen = [], []
        for p, t in self.textos("nftables").items():
            if os.path.basename(p).startswith("red.conf"):
                continue
            for n, l in enumerate(A.sin_comentarios_nft(t).splitlines(), 1):
                l = " ".join(l.split()).lower()
                if not re.search(r"\budp dport (?:5353|\{[^}]*\b5353\b[^}]*\})", l) and "mdns" not in l.split():
                    continue
                if re.search(r"\bip saddr \S+", l) and re.search(r"\baccept\b", l):
                    con.append("%s:%d" % (A.rel(p), n))
                elif re.search(r"\baccept\b", l):
                    sin_origen.append("%s:%d: %s" % (A.rel(p), n, l))
        self.assertTrue(con, "CP-2.1 (2026-12-26): deploy/nftables/ acepta udp dport 5353 (mDNS, avahi de nodepi.local) "
                             "solo con ip saddr de la lan de red.conf")
        self.assertEqual(sin_origen, [], "CP-2.1: la regla de mDNS siempre lleva el origen ip saddr de la lan; desde "
                                         "fuera de la LAN se descarta: %s" % sin_origen)

    def test_d08_nftables_ssh_ipv6_solo_de_enlace_local(self):
        con, malas = [], []
        for p, t in self.textos("nftables").items():
            for n, l in enumerate(A.reglas_nft(t), 1):
                if not A.acepta_22_por_ipv6(l):
                    continue
                (con if re.search(r"\bip6 saddr fe80::/10(?=\s)", l) else malas).append("%s:%d: %s" % (A.rel(p), n, l))
        self.assertTrue(con, "ADR-0003 1.0.3: deploy/nftables/ acepta tcp dport 22 desde ip6 saddr fe80::/10 (las "
                             "direcciones de enlace local)")
        self.assertEqual(malas, [], "ADR-0003 1.0.3: el 22 por IPv6 siempre lleva el origen ip6 saddr fe80::/10; estas "
                                    "reglas lo aceptan desde cualquier otra: %s" % malas)

    def test_d06_nftables_plantilla_de_red_conf(self):
        ok = []
        for p, t in self.textos("nftables").items():
            if not os.path.basename(p).startswith("red.conf"):
                continue
            pares = dict(A.directivas(t, "="))
            lan, prom = pares.get("lan", ""), pares.get("prometheus", "")
            m1 = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)\.(\d+)/(\d+)", lan)
            m2 = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)\.(\d+)", prom)
            if (set(pares) == {"lan", "prometheus"} and m1 and m2 and A.ipv4_permitida([int(x) for x in m1.groups()[:4]])
                    and A.ipv4_permitida([int(x) for x in m2.groups()])):
                ok.append(p)
        self.assertTrue(ok, "X1: el repositorio lleva la plantilla de red.conf (deploy/nftables/red.conf*) con lan y "
                            "prometheus en RFC 5737; Jeremi escribe la real en el Pi")


if __name__ == "__main__":
    unittest.main()

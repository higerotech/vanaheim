"""T-010 (HIG-283) · nivel 1 (estático): el ejemplo de configuración, el dominio sin dependencias y los datos reales.

Oráculo: ADR-0006, punto 6 («Configuración»), AGENTS.md (datos reales, dominio puro) y el plan 0.2.12 (ureq sin TLS).
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t010 as A  # noqa: E402

RE_IPV4 = re.compile(r"\b(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\b")
DE_DOCUMENTACION = ("192.0.2.", "198.51.100.", "203.0.113.", "127.", "0.0.0.0")
CRATES_TLS = re.compile(r"^(rustls|native-tls|openssl|ring|aws-lc|boring|schannel|security-framework)")


class S10_Estatica(unittest.TestCase):

    def exigir(self, *partes):
        p = A.ruta(*partes)
        if not os.path.exists(p):
            self.fail(A.falta(p))
        return p

    def test_s01_ejemplo_de_configuracion(self):
        texto = A.leer(self.exigir(*A.EJEMPLO_CONF))
        claves = [x.split("=", 1) for x in texto.splitlines() if x.strip() and not x.strip().startswith("#")]
        valores = [v.strip() for k, v in claves if k.strip() == "resumen"]
        self.assertEqual(valores, ["http://192.0.2.1:1880/hlidskjalf/resumen"],
                         "el ejemplo lleva la clave `resumen`, sin comentar, con la dirección de documentación")

    def test_s02_sin_direcciones_reales(self):
        for base in (("deploy", "vanaheimd"), A.CRATE, A.MODULO_ESTADO):
            for d, _dirs, ficheros in os.walk(self.exigir(*base)):
                for f in ficheros:
                    texto = A.leer(os.path.join(d, f))
                    malas = [m.group(0) for m in RE_IPV4.finditer(texto) if not m.group(0).startswith(DE_DOCUMENTACION)]
                    self.assertEqual(len(malas) + len(A.T1.RE_MAC.findall(texto)), 0,
                                     "%s: solo direcciones RFC 5737 o loopback, y ninguna MAC" % A.rel(os.path.join(d, f)))

    def test_s03_dominio_sin_dependencias(self):
        self.exigir(*A.MODULO_ESTADO)
        tablas = A.T1.tablas_de_dependencias(A.T1.cargar_toml("crates", "dominio", "Cargo.toml"))
        self.assertEqual([t for t, deps in tablas if t != "dev-dependencies" and deps], [],
                         "dominio no tiene dependencias")

    def test_s04_cliente_http_sin_tls(self):
        self.exigir(*A.CRATE)
        cierre = A.T1.cierre_en_lock(A.T1.cargar_toml("Cargo.lock"), "vanaheimd")
        self.assertIn("vanaheimd", cierre, "Cargo.lock no tiene el crate vanaheimd")
        self.assertEqual(sorted(c for c in cierre if CRATES_TLS.match(c)), [],
                         "vanaheimd habla http por la LAN: sin TLS (plan 0.2.12)")


if __name__ == "__main__":
    unittest.main()

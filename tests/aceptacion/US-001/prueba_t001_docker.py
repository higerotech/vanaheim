"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-001 (HIG-271).

Ejecuta sobre una copia del árbol, dentro de la imagen oficial de Rust (rust:1-bookworm, con rustfmt, clippy y
cargo-deny añadidos), lo mismo que el CI tiene que dejar en verde (dod_base, RNF-105, X1):

- cargo fmt --check
- cargo clippy --all-targets --locked -- -D warnings
- cargo test --locked
- cargo deny --locked check bans licenses sources

`advisories` se queda fuera a propósito: necesita descargar la base de RustSec y su resultado cambia con el tiempo
sin que cambie el código. Lo cubre el CI (cargo deny check y cargo audit, nivel 1, pruebas c07 y c08). La
configuración de [advisories] la valida igualmente cargo-deny al leer deny.toml entero.

VANAHEIM_SIN_DOCKER=1 las omite con un skip explícito. Sin Docker, y sin esa variable, FALLAN.
"""

import unittest

import apoyo_t001 as A


class K_Cargo(A.CasoConDocker):
    """Una copia del árbol en un contenedor; cada prueba lanza una orden y exige que salga con 0."""

    def correr(self, orden, motivo, timeout=900):
        rc, out = self.contenedor.sh(orden, timeout=timeout)
        self.assertEqual(rc, 0, "'%s' falló (rc=%d) en %s: %s.\n--- salida (final) ---\n%s"
                         % (orden, rc, A.imagen_base(), motivo, out[-4000:]))
        return out

    def test_k01_fmt(self):
        self.correr("cargo fmt --all --check", "el código debe estar formateado con rustfmt (dod_base)")

    def test_k02_clippy(self):
        self.correr("cargo clippy --workspace --all-targets --locked -- -D warnings",
                    "clippy sin un solo aviso, con Cargo.lock al día (dod_base, RNF-105)")

    def test_k03_test(self):
        self.correr("cargo test --workspace --locked", "las pruebas del workspace pasan con Cargo.lock al día (dod_base)")

    def test_k04_deny(self):
        self.correr("cargo deny --locked check bans licenses sources",
                    "deny.toml válido y el grafo de dependencias dentro de sus reglas (RNF-105, X1)")


if __name__ == "__main__":
    unittest.main()

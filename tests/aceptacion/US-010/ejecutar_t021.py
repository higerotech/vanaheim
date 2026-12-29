"""Ejecuta las pruebas de aceptación protegidas de T-021 (HIG-295), en un solo proceso.

Uso, desde la raíz del repositorio:

    python tests/aceptacion/US-010/ejecutar_t021.py [-v]

Devuelve 0 solo si todas pasan. Con VANAHEIM_SIN_DOCKER=1 se omiten, con un skip explícito, las de Docker. Las
variables se explican en apoyo_t020.py y en el README.
"""

import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import apoyo_t021 as B  # noqa: E402


def main():
    verbosidad = 2 if "-v" in sys.argv[1:] else 1
    suite = unittest.TestLoader().discover(start_dir=AQUI, pattern="prueba_t021_*.py", top_level_dir=AQUI)
    resultado = unittest.TextTestRunner(verbosity=verbosidad).run(suite)
    if B.tiempos():
        print(B.tiempos(), file=sys.stderr)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

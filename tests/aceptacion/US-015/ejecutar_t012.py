"""Ejecuta las pruebas de aceptación protegidas de T-012 (HIG-287), en un solo proceso.

Uso, desde la raíz del repositorio:

    python tests/aceptacion/US-015/ejecutar_t012.py [-v]

Devuelve 0 solo si todas pasan. Con VANAHEIM_SIN_DOCKER=1 se omiten, con un skip explícito, las de Docker. Las
variables se explican en apoyo_t012.py y en el README.
"""

import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import apoyo_t012 as A  # noqa: E402


def main():
    verbosidad = 2 if "-v" in sys.argv[1:] else 1
    suite = unittest.TestLoader().discover(start_dir=AQUI, pattern="prueba_t012_*.py", top_level_dir=AQUI)
    resultado = unittest.TextTestRunner(verbosity=verbosidad).run(suite)
    if A.tiempos():
        print(A.tiempos(), file=sys.stderr)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

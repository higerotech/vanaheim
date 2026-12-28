"""Ejecuta las pruebas de aceptación protegidas de T-004 (US-001 y US-002) en un solo proceso.

Uso, desde la raíz del repositorio:

    python tests/aceptacion/US-001/ejecutar_t004.py [-v]

Devuelve 0 solo si todas pasan. Las variables VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER y VANAHEIM_DOCKER se explican en
apoyo_t004.py y en el README.
"""

import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
DIRECTORIOS = [AQUI, os.path.join(AQUI, "..", "US-002")]


def main():
    verbosidad = 2 if "-v" in sys.argv[1:] else 1
    suite = unittest.TestSuite()
    for d in DIRECTORIOS:
        d = os.path.abspath(d)
        # Un cargador por directorio: TestLoader recuerda el top_level_dir de la llamada anterior.
        suite.addTests(unittest.TestLoader().discover(start_dir=d, pattern="test_*.py", top_level_dir=d))
    resultado = unittest.TextTestRunner(verbosity=verbosidad).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

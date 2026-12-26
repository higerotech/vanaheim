"""Ejecuta las pruebas de aceptación protegidas de T-002 (HIG-272) en un solo proceso.

Uso, desde la raíz del repositorio:

    python tests/aceptacion/US-001/ejecutar_t002.py [-v]

Devuelve 0 solo si todas pasan. Las variables VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER y
VANAHEIM_IMAGEN_RUST se explican en apoyo_t002.py, ensayo_t002.py y el README.

Los ficheros se llaman prueba_t002_*.py, no test_*.py, para que ejecutar_t004.py (que descubre test_*.py en este
directorio) no los recoja: cada tarea ejecuta su propia suite.
"""

import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))


def main():
    verbosidad = 2 if "-v" in sys.argv[1:] else 1
    suite = unittest.TestLoader().discover(start_dir=AQUI, pattern="prueba_t002_*.py", top_level_dir=AQUI)
    resultado = unittest.TextTestRunner(verbosity=verbosidad).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

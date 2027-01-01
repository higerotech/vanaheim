"""Ejecuta las pruebas de aceptación protegidas de T-081 (HIG-369) en un solo proceso.

Uso, desde la raíz del repositorio:

    python tests/aceptacion/US-001/ejecutar_t081.py [-v]

Devuelve 0 solo si todas pasan. Con VANAHEIM_SIN_DOCKER=1 se omiten, con un skip explícito, las de Docker. Las
variables VANAHEIM_RAIZ, VANAHEIM_SIN_DOCKER, VANAHEIM_DOCKER y VANAHEIM_IMAGEN_RUST se explican en apoyo_t007.py, que
esta suite reutiliza, y en el README.

Los ficheros se llaman prueba_t081_*.py, no test_*.py, para que ejecutar_t004.py (que descubre test_*.py en este
directorio) no los recoja: cada tarea ejecuta su propia suite.
"""

import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))


def main():
    verbosidad = 2 if "-v" in sys.argv[1:] else 1
    suite = unittest.TestLoader().discover(start_dir=AQUI, pattern="prueba_t081_*.py", top_level_dir=AQUI)
    resultado = unittest.TextTestRunner(verbosity=verbosidad).run(suite)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

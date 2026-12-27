"""Ejecuta las pruebas de aceptación protegidas de T-010 (HIG-283), las de US-010 y las de US-011, en un solo proceso.

Uso, desde la raíz del repositorio:

    python tests/aceptacion/US-011/ejecutar_t010.py [-v]

Devuelve 0 solo si todas pasan. Con VANAHEIM_SIN_DOCKER=1 se omiten, con un skip explícito, las de Docker. Las
variables se explican en apoyo_t010.py y en el README.
"""

import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import apoyo_t010 as A  # noqa: E402

DIRECTORIOS = [os.path.join(AQUI, "..", "US-010"), AQUI]


def main():
    verbosidad = 2 if "-v" in sys.argv[1:] else 1
    suite = unittest.TestSuite()
    for d in DIRECTORIOS:
        d = os.path.abspath(d)
        # Un cargador por directorio: TestLoader recuerda el top_level_dir de la llamada anterior.
        suite.addTests(unittest.TestLoader().discover(start_dir=d, pattern="prueba_t010_*.py", top_level_dir=d))
    resultado = unittest.TextTestRunner(verbosity=verbosidad).run(suite)
    if A.tiempos():
        print(A.tiempos(), file=sys.stderr)
    return 0 if resultado.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())

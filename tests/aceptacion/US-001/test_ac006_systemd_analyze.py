"""T-004 (HIG-279) · AC-006 y ADR-0002 · nivel 2 (systemd-analyze en debian:bookworm, systemd 252, como el Pi).

- A01: `systemd-analyze verify --man=no` sin ningún diagnóstico sobre nuestras unidades ni sobre el drop-in del slice
  de vor (una clave mal escrita, un valor inválido o un ExecStart inexistente se ignoran en silencio en el Pi).
- A02: `systemd-analyze security --offline=true` con exposición global <= UMBRAL_EXPOSICION (2.0) en cada servicio.

Necesita Docker. Sin Docker FALLA, salvo VANAHEIM_SIN_DOCKER=1 (skip explícito).
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t004 as A  # noqa: E402


class A00_SystemdAnalyze(A.CasoConDocker):

    @classmethod
    def preparar_clase(cls):
        # En el Pi, /dev/urd lo crea la regla udev (ADR-0007) y /dev/gpiochip0 existe; aquí se simulan para que
        # verify no tropiece con su ausencia, que no es un defecto de las unidades.
        rc, out = cls.contenedor.sh("[ -e /dev/urd ] || ln -s /dev/null /dev/urd; [ -e /dev/gpiochip0 ] || ln -s /dev/null /dev/gpiochip0")
        if rc != 0:
            raise RuntimeError("no pude simular /dev/urd y /dev/gpiochip0: " + out)

    def sockets(self):
        # CP-2.1 admite crear energia.sock con una unidad .socket (SocketGroup=); si existe, también se verifica.
        return sorted(f for f in os.listdir(A.dir_systemd()) if f.endswith(".socket"))

    def nombres_propios(self):
        nombres = [n + ".service" for n in A.todas_las_unidades_de_servicio()]
        nombres += ["user-%d.slice" % uid for uid, _ in A.dropins_slice()]
        return nombres + self.sockets()

    def test_a01_verify_sin_diagnosticos(self):
        objetivos = ["/etc/systemd/system/%s.service" % n for n in A.todas_las_unidades_de_servicio()]
        objetivos += ["/etc/systemd/system/%s" % s for s in self.sockets()]
        objetivos += ["user-%d.slice" % uid for uid, _ in A.dropins_slice()]
        self.assertTrue(any(o.endswith(".slice") for o in objetivos),
                        "falta el drop-in deploy/systemd/user-<uid de vor>.slice.d/ (MemoryMax=35M)")
        propios = self.nombres_propios()
        for objetivo in objetivos:
            with self.subTest(unidad=objetivo):
                rc, out = self.contenedor.sh("systemd-analyze verify --man=no '%s' 2>&1" % objetivo, timeout=120)
                nuestras = [l for l in out.splitlines() if any(p in l for p in propios)]
                self.assertEqual(rc, 0, "systemd-analyze verify %s devolvió %d:\n%s" % (objetivo, rc, out[-2000:]))
                self.assertEqual(nuestras, [], "systemd-analyze verify %s avisa sobre nuestras unidades:\n%s"
                                 % (objetivo, "\n".join(nuestras)))

    def test_a02_security_exposicion_maxima(self):
        for nombre in A.todas_las_unidades_de_servicio():
            with self.subTest(unidad=nombre):
                rc, out = self.contenedor.sh(
                    "systemd-analyze security --offline=true --no-pager /etc/systemd/system/%s.service 2>&1" % nombre,
                    timeout=120)
                m = re.search(r"Overall exposure level for \S+: (\d+(?:\.\d+)?)", out)
                self.assertIsNotNone(m, "systemd-analyze security %s no dio exposición (rc=%d):\n%s"
                                     % (nombre, rc, out[-2000:]))
                exposicion = float(m.group(1))
                peores = [l for l in out.splitlines() if l.strip().startswith("✗")][:12]
                self.assertLessEqual(exposicion, A.UMBRAL_EXPOSICION,
                                     "%s.service: exposición %.1f > %.1f (umbral de T-004). Lo que más suma:\n%s"
                                     % (nombre, exposicion, A.UMBRAL_EXPOSICION, "\n".join(peores)))


if __name__ == "__main__":
    unittest.main()

"""T-004 (HIG-279) · AC-014 · nivel 3 (dinámico, systemd 252 como PID 1 en debian:bookworm, cgroup v2).

Para cada uno de los cinco servicios: instala las unidades reales y, con un drop-in de la propia prueba, sustituye
SOLO ExecStart por un proceso que consume 3 veces su MemoryMax esperado en el proceso principal (el resto del
endurecimiento y de los límites queda intacto). Comprueba que:

- systemd registra el OOM de la unidad (MESSAGE_ID fe6faa94e7774663a0da52717891d8ef, "killed by the OOM killer", o
  UNIT_RESULT=oom-kill en el journal: campos estructurados del catálogo de systemd, no texto libre);
- systemd lo reinicia y NRestarts crece hasta 2 o más (lo que Thor leerá en T-034).

También comprueba que el slice de vor carga con MemoryMax=35M.

Necesita Docker. Sin Docker FALLA, salvo VANAHEIM_SIN_DOCKER=1 (skip explícito).
"""

import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "US-001"))

import apoyo_t004 as A  # noqa: E402

ID_OOM = "fe6faa94e7774663a0da52717891d8ef"  # SD_MESSAGE_UNIT_OUT_OF_MEMORY
ESPERA_S = 90
REINICIOS_MINIMOS = 2


class D10_ReinicioPorMemoria(A.CasoConDocker):

    def evidencia_oom(self, unidad):
        n = 0
        for e in self.contenedor.journal(unidad):
            if e.get("MESSAGE_ID") == ID_OOM or e.get("UNIT_RESULT") == "oom-kill":
                n += 1
        return n

    def test_d10_supera_memorymax_y_systemd_lo_reinicia(self):
        c = self.contenedor
        _, swaps = c.sh("tail -n +2 /proc/swaps | wc -l")
        hay_swap = swaps.strip() not in ("", "0")
        for nombre, d in A.SERVICIOS.items():
            unidad = nombre + ".service"
            with self.subTest(unidad=nombre):
                self.assertTrue(c.controlador_memoria(),
                                "entorno, no la unidad: el controlador memory no está activo en el cgroup del "
                                "contenedor, así que ningún MemoryMax se aplicaría")
                bytes_ = max(3 * A.a_bytes(d["memoria"]), 48 * 1024 * 1024)
                c.escribir("/etc/systemd/system/%s.d/zz-prueba-oom.conf" % unidad,
                           "[Service]\nExecStart=\nExecStart=%s %d\n" % (A.RUTA_CONSUMIDOR, bytes_))
                rc, out = c.sh("systemctl daemon-reload && systemctl reset-failed %s; systemctl start --no-block %s"
                               % (unidad, unidad), timeout=120)
                self.assertEqual(rc, 0, "no pude arrancar %s: %s" % (unidad, out))

                def cumplido():
                    r = c.systemctl_show(unidad, "NRestarts").get("NRestarts", "0")
                    r = int(r) if r.isdigit() else 0
                    return r >= REINICIOS_MINIMOS and self.evidencia_oom(unidad) >= 1

                A.esperar(cumplido, ESPERA_S, intervalo=1)
                show = c.systemctl_show(unidad, "NRestarts", "Result", "ActiveState", "SubState", "MemoryMax",
                                        "MemorySwapMax", "Restart")
                ooms = self.evidencia_oom(unidad)
                _, log = c.sh("journalctl -u %s --no-pager | tail -12" % unidad)
                _, cg = c.sh("cd /sys/fs/cgroup/system.slice/%s 2>/dev/null && echo memory.max=$(cat memory.max) "
                             "memory.swap.max=$(cat memory.swap.max) || echo 'cgroup de la unidad sin memory.max'"
                             % unidad)
                log = "cgroup: %s\n%s" % (cg.strip(), log)
                c.sh("systemctl stop %s; rm -f /etc/systemd/system/%s.d/zz-prueba-oom.conf; systemctl daemon-reload"
                     % (unidad, unidad), timeout=120)
                contexto = ("%s tras %d s consumiendo %d bytes: %s; eventos OOM en el journal: %d; swap en el host "
                            "de pruebas: %s.\n%s" % (unidad, ESPERA_S, bytes_, show, ooms, "sí" if hay_swap else "no", log))
                self.assertGreaterEqual(ooms, 1, "systemd no registró ningún OOM de la unidad (AC-014). " + contexto)
                nr = int(show.get("NRestarts", "0") or 0)
                self.assertGreaterEqual(nr, REINICIOS_MINIMOS,
                                        "systemd no reinició la unidad tras el OOM (NRestarts=%d < %d, AC-014). "
                                        % (nr, REINICIOS_MINIMOS) + contexto)

    def test_d11_slice_de_vor_carga_con_35M(self):
        su = A.cargar_sysusers()
        uid = su.usuarios.get("vor", {}).get("uid")
        self.assertTrue(uid and uid.isdigit(), "vor sin UID fijo en sysusers (%r)" % uid)
        show = self.contenedor.systemctl_show("user-%s.slice" % uid, "MemoryMax")
        self.assertEqual(show.get("MemoryMax"), str(A.a_bytes(A.MEMORIA_SLICE_VOR)),
                         "user-%s.slice carga con MemoryMax=%s; se esperaba %d (35M, architecture.md)"
                         % (uid, show.get("MemoryMax"), A.a_bytes(A.MEMORIA_SLICE_VOR)))


if __name__ == "__main__":
    unittest.main()

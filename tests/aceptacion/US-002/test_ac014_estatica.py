"""T-004 (HIG-279) · AC-014 · nivel 1 (estático): MemoryMax exacto y reinicio tras un kill por OOM.

AC-014: "CUANDO un servicio supera su límite de memoria de systemd (MemoryMax) EL SISTEMA DEBERÁ reiniciarlo y
publicar el reinicio como métrica." T-004 cubre "reiniciarlo" (y que systemd lo cuente en NRestarts); la métrica la
exporta Thor en T-034 (contratos/metricas.md).

Valores: tabla de contenedores y presupuesto de recursos de architecture.md (RNF-002).
"""

import os
import sys
import unittest

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, "..", "US-001"))

import apoyo_t004 as A  # noqa: E402


class M00_Memoria(unittest.TestCase):

    def test_m01_memorymax_exacto_por_servicio(self):
        for nombre, d in A.SERVICIOS.items():
            with self.subTest(unidad=nombre):
                u = A.cargar_unidad(nombre)
                valor = u.ultimo("MemoryMax")
                esperado = A.a_bytes(d["memoria"])
                self.assertIsNotNone(valor, "%s.service no fija MemoryMax= (se esperaba %s)" % (nombre, d["memoria"]))
                self.assertEqual(A.a_bytes(valor), esperado,
                                 "%s.service: MemoryMax=%s (%s bytes); se esperaba exactamente %s = %d bytes "
                                 "(oráculo SERVICIOS de apoyo_t004.py: architecture.md y CP del PR #8; AC-014)" % (nombre, valor, A.a_bytes(valor), d["memoria"], esperado))

    def test_m02_slice_de_vor_con_memorymax_35M(self):
        su = A.cargar_sysusers()
        vor = su.usuarios.get("vor")
        self.assertIsNotNone(vor, "sysusers.d no declara 'u vor'")
        slices = A.dropins_slice()
        self.assertTrue(slices, "falta deploy/systemd/user-<uid de vor>.slice.d/*.conf con MemoryMax=35M")
        self.assertEqual(len(slices), 1, "hay más de un drop-in de slice de usuario: %s" % [A.rel(s[1]) for s in slices])
        uid, ruta_dir = slices[0]
        self.assertEqual(str(uid), vor["uid"], "el drop-in es user-%d.slice.d pero vor tiene UID %r" % (uid, vor["uid"]))
        s = A.cargar_slice(ruta_dir)
        valor = s.ultimo("MemoryMax", seccion="Slice")
        self.assertEqual(A.a_bytes(valor), A.a_bytes(A.MEMORIA_SLICE_VOR),
                         "user-%d.slice: MemoryMax=%r en [Slice]; se esperaba exactamente %s (architecture.md, "
                         "presupuesto de recursos)" % (uid, valor, A.MEMORIA_SLICE_VOR))

    def test_m03_sin_swap_que_absorba_el_exceso(self):
        # Con swap libre, el kernel saca páginas a swap en lugar de matar: el servicio "supera" MemoryMax sin que
        # haya OOM ni reinicio, y AC-014 no se cumple (comprobado en la validación del oráculo). MemorySwapMax=0
        # hace que superar MemoryMax sea un OOM en cualquier host, tenga swap o no.
        for nombre in A.SERVICIOS:
            with self.subTest(unidad=nombre):
                u = A.cargar_unidad(nombre)
                valor = u.ultimo("MemorySwapMax")
                self.assertEqual(A.a_bytes(valor), 0,
                                 "%s.service: MemorySwapMax=%r; debe ser 0 para que superar MemoryMax provoque el "
                                 "OOM y el reinicio de AC-014 aunque el Pi tenga swap" % (nombre, valor))


class M10_Reinicio(unittest.TestCase):

    def test_m10_restart_reinicia_tras_oom(self):
        for nombre in A.SERVICIOS:
            with self.subTest(unidad=nombre):
                u = A.cargar_unidad(nombre)
                valor = u.ultimo("Restart")
                self.assertIn(valor, A.RESTART_ACEPTADOS,
                              "%s.service: Restart=%r no reinicia tras Result=oom-kill; se acepta %s "
                              "(systemd.service(5); ADR-0002 pide on-failure)"
                              % (nombre, valor, sorted(A.RESTART_ACEPTADOS)))

    def test_m11_sigkill_no_impide_el_reinicio(self):
        for nombre in A.SERVICIOS:
            with self.subTest(unidad=nombre):
                u = A.cargar_unidad(nombre)
                impiden = u.tokens("RestartPreventExitStatus")
                self.assertFalse({"KILL", "SIGKILL", "9"} & set(impiden),
                                 "%s.service: RestartPreventExitStatus=%s impide reiniciar tras el SIGKILL del OOM"
                                 % (nombre, impiden))

    def test_m12_oompolicy_no_deja_el_servicio_a_medias(self):
        # OOMPolicy=continue deja viva la unidad si el OOM mata un proceso hijo: el servicio queda degradado sin
        # reinicio. stop (el valor por defecto) o kill terminan la unidad y Restart= la vuelve a levantar.
        for nombre in A.SERVICIOS:
            with self.subTest(unidad=nombre):
                u = A.cargar_unidad(nombre)
                valor = u.ultimo("OOMPolicy")
                self.assertIn(valor, (None, "stop", "kill"),
                              "%s.service: OOMPolicy=%r; se acepta stop (por defecto) o kill" % (nombre, valor))


if __name__ == "__main__":
    unittest.main()

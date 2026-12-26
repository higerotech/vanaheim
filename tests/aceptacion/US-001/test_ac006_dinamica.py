"""T-004 (HIG-279) · AC-006 · nivel 3 (dinámico, systemd 252 como PID 1 en debian:bookworm).

Instala los sysusers, tmpfiles y unidades reales de deploy/, sustituye SOLO ExecStart por un proceso que duerme
(drop-in de la prueba) y arranca los cinco servicios. Luego mira lo que el kernel dice del proceso principal:
uid, grupos, capacidades y no_new_privs. También comprueba las cuentas que crea systemd-sysusers, los directorios
que crea systemd-tmpfiles y que ningún otro usuario puede leer el .ssh de acciones.

Necesita Docker. Sin Docker FALLA, salvo VANAHEIM_SIN_DOCKER=1 (skip explícito).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t004 as A  # noqa: E402

DROPIN = "[Service]\nExecStart=\nExecStart=%s\n" % A.RUTA_DORMIR


class D00_ServiciosEnEjecucion(A.CasoConDocker):

    @classmethod
    def preparar_clase(cls):
        c = cls.contenedor
        for nombre in A.SERVICIOS:
            c.escribir("/etc/systemd/system/%s.service.d/zz-prueba-t004.conf" % nombre, DROPIN)
        rc, out = c.sh("systemctl daemon-reload", timeout=120)
        if rc != 0:
            raise RuntimeError("daemon-reload falló: " + out)
        cls.pids = {}
        cls.arranque = {}
        for nombre in A.SERVICIOS:
            rc, out = c.sh("systemctl start --no-block %s.service" % nombre, timeout=60)
            cls.arranque[nombre] = out
        for nombre in A.SERVICIOS:
            def pid_listo(n=nombre):
                p = c.systemctl_show(n + ".service", "MainPID").get("MainPID", "0")
                return p if p not in ("", "0") else None
            cls.pids[nombre] = A.esperar(pid_listo, 30)
        cls.status = {}
        for nombre, pid in cls.pids.items():
            if pid:
                rc, out = c.sh("cat /proc/%s/status" % pid)
                cls.status[nombre] = dict(l.split(":", 1) for l in out.splitlines() if ":" in l)

    def proceso(self, nombre):
        pid = self.pids.get(nombre)
        if not pid:
            show = self.contenedor.systemctl_show(nombre + ".service", "ActiveState", "SubState", "Result",
                                                  "ExecMainStatus")
            _, log = self.contenedor.sh("journalctl -u %s.service --no-pager | tail -15" % nombre)
            self.fail("%s.service no arrancó con su endurecimiento (%s):\n%s" % (nombre, show, log))
        return self.status[nombre]

    def nombre_grupo(self, gid):
        _, out = self.contenedor.sh("getent group %s | cut -d: -f1" % gid)
        return out.strip() or gid

    def uid_de(self, usuario):
        rc, out = self.contenedor.sh("id -u %s" % usuario)
        return out.strip() if rc == 0 else None

    # ------------------------------------------------------------------------------------------- pruebas

    def test_d01_cada_servicio_corre_con_su_uid(self):
        for nombre, d in A.SERVICIOS.items():
            with self.subTest(unidad=nombre):
                st = self.proceso(nombre)
                uid = self.uid_de(d["usuario"])
                self.assertIsNotNone(uid, "systemd-sysusers no creó el usuario %s" % d["usuario"])
                self.assertNotEqual(uid, "0")
                self.assertEqual(st["Uid"].split(), [uid] * 4,
                                 "%s corre con Uid %s; se esperaba %s (%s) en real, efectivo, guardado y fs (AC-006)"
                                 % (nombre, st["Uid"].split(), uid, d["usuario"]))
                self.assertNotIn("0", st["Gid"].split(), "%s corre con un gid 0" % nombre)

    def test_d02_sin_capacidades_y_sin_nuevos_privilegios(self):
        for nombre in A.SERVICIOS:
            with self.subTest(unidad=nombre):
                st = self.proceso(nombre)
                for campo in ("CapInh", "CapPrm", "CapEff", "CapBnd", "CapAmb"):
                    self.assertEqual(int(st[campo].strip(), 16), 0,
                                     "%s: %s=%s; sin privilegios significa ninguna capacidad (AC-006, ADR-0002)"
                                     % (nombre, campo, st[campo].strip()))
                self.assertEqual(st["NoNewPrivs"].strip(), "1", "%s: NoNewPrivs=%s (ADR-0002)" % (nombre, st["NoNewPrivs"].strip()))

    def test_d03_solo_energia_lleva_un_grupo_gpio_en_ejecucion(self):
        for nombre, d in A.SERVICIOS.items():
            with self.subTest(unidad=nombre):
                st = self.proceso(nombre)
                grupos = {self.nombre_grupo(g) for g in st["Groups"].split()}
                grupos.add(self.nombre_grupo(st["Gid"].split()[0]))
                gpio = grupos & A.GRUPOS_GPIO
                if nombre == "vanaheim-energia":
                    self.assertIn("vanaheim-gpio", gpio,
                                  "vanaheim-energia corre sin el grupo vanaheim-gpio (grupos: %s)" % sorted(grupos))
                else:
                    self.assertFalse(gpio, "%s corre con %s: solo energía tiene grupo gpio (AC-006)" % (nombre, sorted(gpio)))

    def test_d04_grupos_en_ejecucion_en_lista_permitida(self):
        for nombre, d in A.SERVICIOS.items():
            with self.subTest(unidad=nombre):
                st = self.proceso(nombre)
                grupos = {self.nombre_grupo(g) for g in st["Groups"].split()}
                grupos.add(self.nombre_grupo(st["Gid"].split()[0]))
                sobran = grupos - {d["usuario"]} - d["grupos_permitidos"]
                self.assertFalse(sobran, "%s corre con grupos de más %s (permitidos: %s)"
                                 % (nombre, sorted(sobran), sorted(d["grupos_permitidos"])))
                faltan = d["grupos_obligatorios"] - grupos
                self.assertFalse(faltan, "%s corre sin %s (architecture.md)" % (nombre, sorted(faltan)))

    def test_d05_cuentas_creadas_por_sysusers(self):
        su = A.cargar_sysusers()
        for usuario in A.USUARIOS:
            with self.subTest(usuario=usuario):
                rc, out = self.contenedor.sh("getent passwd %s" % usuario)
                self.assertEqual(rc, 0, "systemd-sysusers no creó %s" % usuario)
                campos = out.strip().split(":")
                shell = campos[6]
                if usuario == "vor":
                    self.assertEqual(shell, A.SHELL_VOR, "vor tiene shell %r, se esperaba %s (ADR-0003)" % (shell, A.SHELL_VOR))
                    self.assertEqual(campos[2], su.usuarios["vor"]["uid"],
                                     "vor quedó con UID %s y sysusers pide %s: el slice user-%s.slice no le aplicaría"
                                     % (campos[2], su.usuarios["vor"]["uid"], su.usuarios["vor"]["uid"]))
                else:
                    self.assertIn(shell, A.SHELLS_SIN_LOGIN, "%s tiene shell de login %r" % (usuario, shell))
                rc, out = self.contenedor.sh("id -nG %s" % usuario)
                self.assertNotIn("sudo", out.split(), "%s está en sudo" % usuario)
        for grupo, esperados in A.GRUPOS_MIEMBROS_EXACTOS.items():
            with self.subTest(grupo=grupo):
                rc, out = self.contenedor.sh("getent group %s" % grupo)
                self.assertEqual(rc, 0, "systemd-sysusers no creó el grupo %s" % grupo)
                miembros = {m for m in out.strip().split(":")[3].split(",") if m}
                self.assertEqual(miembros, esperados, "miembros de %s: %s; se esperaba %s"
                                 % (grupo, sorted(miembros), sorted(esperados)))
        grupo = A.GRUPO_CLIENTE_ENERGIA
        with self.subTest(grupo=grupo):
            rc, out = self.contenedor.sh("getent group %s" % grupo)
            self.assertEqual(rc, 0, "systemd-sysusers no creó el grupo %s (CP-2.1)" % grupo)
            miembros = {m for m in out.strip().split(":")[3].split(",") if m}
            # acciones puede entrar por SupplementaryGroups= y no figurar aquí: d04 comprueba que lo lleva en ejecución.
            self.assertTrue(miembros <= {"vanaheim-acciones", "vanaheim-energia"},
                            "miembros de %s: %s; solo acciones (y energía, como servidor) (CP-2.1)"
                            % (grupo, sorted(miembros)))

    def test_d06_ningun_otro_usuario_lee_las_llaves(self):
        rc, out = self.contenedor.sh("setpriv --reuid=vanaheim-acciones --regid=vanaheim-acciones --init-groups "
                                     "ls -a %s" % A.DIR_SSH)
        self.assertEqual(rc, 0, "vanaheim-acciones no puede leer su propio %s: %s" % (A.DIR_SSH, out))
        for usuario in [u for u in A.USUARIOS if u != "vanaheim-acciones"] + ["jalcala"]:
            with self.subTest(usuario=usuario):
                rc, out = self.contenedor.sh("setpriv --reuid=%s --regid=%s --init-groups ls -a %s 2>&1"
                                             % (usuario, usuario, A.DIR_SSH))
                self.assertNotEqual(rc, 0, "%s puede listar %s: solo acciones tiene las llaves (AC-006)\n%s"
                                    % (usuario, A.DIR_SSH, out))

    def test_d07_directorios_creados_por_tmpfiles(self):
        esperados = {"/var/lib/" + d["usuario"]: d["usuario"] for d in A.SERVICIOS.values() if d["estado"]}
        esperados[A.DIR_SSH] = "vanaheim-acciones"
        for ruta, dueno in esperados.items():
            with self.subTest(ruta=ruta):
                rc, out = self.contenedor.sh("stat -c '%%U %%a %%F' %s" % ruta)
                self.assertEqual(rc, 0, "systemd-tmpfiles no creó %s: %s" % (ruta, out))
                usuario, modo, tipo = out.strip().split(" ", 2)
                self.assertEqual((usuario, tipo), (dueno, "directory"), "%s: %s" % (ruta, out.strip()))
                m = int(modo, 8)
                limite = 0o077 if A.bajo(ruta, A.DIR_LLAVES) else 0o027
                self.assertEqual(m & limite, 0, "%s con modo %s, demasiado abierto" % (ruta, modo))
        rc, out = self.contenedor.sh("stat -c '%%a' %s" % A.RUN)
        if rc == 0:
            self.assertEqual(int(out.strip(), 8) & 0o002, 0, "%s escribible por todos (%s)" % (A.RUN, out.strip()))


if __name__ == "__main__":
    unittest.main()

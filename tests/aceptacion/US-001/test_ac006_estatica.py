"""T-004 (HIG-279) · AC-006 · nivel 1 (estático): usuarios, grupos, directorios y endurecimiento de las unidades.

AC-006: "EL SISTEMA DEBERÁ ejecutar cada servicio con su propio usuario sin privilegios; solo el de energía pertenece
al grupo gpio y solo el de acciones tiene las llaves ssh."

El endurecimiento sale de ADR-0002 punto 4; los usuarios, grupos y límites, de architecture.md y de la interfaz X1.
Pruebas protegidas: el implementador no las edita.
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t004 as A  # noqa: E402


class E01_Presencia(unittest.TestCase):
    """Los ficheros que fija la interfaz X1 existen."""

    def test_e01_existen_las_cinco_unidades(self):
        for nombre in A.SERVICIOS:
            with self.subTest(unidad=nombre):
                self.assertTrue(os.path.isfile(A.fichero_unidad(nombre)), A.falta(A.fichero_unidad(nombre)))

    def test_e02_existen_sysusers_y_tmpfiles(self):
        A.cargar_sysusers()
        A.cargar_tmpfiles()


class E10_UsuarioPropio(unittest.TestCase):
    """AC-006: cada servicio con su propio usuario sin privilegios."""

    def test_e10_cada_servicio_corre_con_su_usuario(self):
        for nombre, d in A.SERVICIOS.items():
            with self.subTest(unidad=nombre):
                u = A.cargar_unidad(nombre)
                usuario = u.ultimo("User")
                self.assertEqual(usuario, d["usuario"],
                                 "%s.service: User=%r, se esperaba User=%s (AC-006, tabla de contenedores)"
                                 % (nombre, usuario, d["usuario"]))

    def test_e11_ninguna_unidad_como_root_ni_dynamicuser(self):
        for nombre, u in A.todas_las_unidades_de_servicio().items():
            with self.subTest(unidad=nombre):
                usuario = u.ultimo("User")
                self.assertIsNotNone(usuario, "%s.service no fija User=: correría como root (AC-006)" % nombre)
                self.assertNotIn(usuario, ("root", "0"), "%s.service corre como root (AC-006)" % nombre)
                self.assertNotEqual(A.a_bool(u.ultimo("DynamicUser")), True,
                                    "%s.service usa DynamicUser=yes; la interfaz X1 pide usuarios estáticos de "
                                    "sysusers (grupos y ~/.ssh dependen de ellos)" % nombre)
                self.assertNotIn(u.ultimo("Group"), ("root", "0"), "%s.service corre con Group=root" % nombre)
                self.assertNotEqual(usuario, "vor", "%s.service corre como vor, que es la consola" % nombre)

    def test_e12_ningun_usuario_compartido_entre_servicios(self):
        vistos = {}
        for nombre, u in A.todas_las_unidades_de_servicio().items():
            usuario = u.ultimo("User")
            with self.subTest(unidad=nombre):
                self.assertNotIn(usuario, vistos,
                                 "User=%s lo comparten %s.service y %s.service (AC-006: su propio usuario)"
                                 % (usuario, vistos.get(usuario), nombre))
            vistos[usuario] = nombre

    def test_e13_usuarios_declarados_en_sysusers(self):
        su = A.cargar_sysusers()
        for usuario in A.USUARIOS:
            with self.subTest(usuario=usuario):
                self.assertIn(usuario, su.usuarios,
                              "sysusers.d no declara 'u %s' (interfaz X1)" % usuario)
        for nombre, u in A.todas_las_unidades_de_servicio().items():
            with self.subTest(unidad=nombre):
                self.assertIn(u.ultimo("User"), su.usuarios,
                              "%s.service usa User=%s, que sysusers.d no declara" % (nombre, u.ultimo("User")))

    def test_e14_sin_shell_de_login_salvo_vor(self):
        su = A.cargar_sysusers()
        for usuario in A.USUARIOS:
            with self.subTest(usuario=usuario):
                d = su.usuarios.get(usuario)
                self.assertIsNotNone(d, "sysusers.d no declara 'u %s'" % usuario)
                if usuario == "vor":
                    self.assertEqual(d["shell"], A.SHELL_VOR,
                                     "la shell de vor debe ser %s (ADR-0003, interfaz X1); es %r"
                                     % (A.SHELL_VOR, d["shell"]))
                else:
                    self.assertIn(d["shell"], A.SHELLS_SIN_LOGIN,
                                  "%s tiene shell %r; ningún usuario de servicio tiene shell de login"
                                  % (usuario, d["shell"]))

    def test_e15_vor_tiene_uid_fijo_de_sistema_y_su_slice(self):
        su = A.cargar_sysusers()
        d = su.usuarios.get("vor")
        self.assertIsNotNone(d, "sysusers.d no declara 'u vor'")
        self.assertRegex(d["uid"], r"^\d+$",
                         "vor necesita un UID fijo numérico en sysusers (su límite va en user-<uid>.slice); "
                         "tiene %r" % d["uid"])
        uid = int(d["uid"])
        self.assertTrue(1 <= uid <= 999,
                        "el UID de vor (%d) debe ser de sistema, 1 a 999 (SYS_UID_MAX de Debian y de systemd 252): "
                        "es un usuario de sistema y no debe chocar con jalcala" % uid)
        slices = A.dropins_slice()
        self.assertEqual([s[0] for s in slices], [uid],
                         "debe haber exactamente un deploy/systemd/user-%d.slice.d/ (el UID de vor); hay %s"
                         % (uid, [A.rel(s[1]) for s in slices]))

    def test_e16_uids_fijos_no_repetidos(self):
        su = A.cargar_sysusers()
        vistos = {}
        for usuario, d in su.usuarios.items():
            if re.fullmatch(r"\d+", d["uid"]):
                with self.subTest(usuario=usuario):
                    self.assertNotIn(d["uid"], vistos, "UID %s repetido en %s y %s" % (d["uid"], vistos.get(d["uid"]), usuario))
                    self.assertNotEqual(d["uid"], "0", "%s con UID 0" % usuario)
                vistos[d["uid"]] = usuario


def grupos_efectivos(usuario, su, unidades):
    """Grupos suplementarios de un usuario según sysusers y las unidades que corren con él (sin su grupo propio)."""
    res = set(su.grupos_de(usuario))
    for u in unidades.values():
        if u.ultimo("User") == usuario:
            res |= u.grupos()
    res.discard(usuario)
    return res


class E20_Grupos(unittest.TestCase):
    """AC-006 'solo el de energía pertenece al grupo gpio'; mínimo privilegio en los demás grupos."""

    def test_e20_vanaheim_gpio_declarado_y_unico_miembro_energia(self):
        su = A.cargar_sysusers()
        unidades = A.todas_las_unidades_de_servicio()
        self.assertIn("vanaheim-gpio", su.grupos, "sysusers.d no declara 'g vanaheim-gpio' (interfaz X1)")
        miembros = set(su.miembros_de("vanaheim-gpio"))
        for nombre, u in unidades.items():
            if "vanaheim-gpio" in u.grupos():
                miembros.add(u.ultimo("User"))
        self.assertEqual(miembros, {"vanaheim-energia"},
                         "vanaheim-gpio debe tener como único miembro a vanaheim-energia (AC-006, THR-005); "
                         "tiene %s" % sorted(miembros))

    def test_e21_solo_energia_en_un_grupo_gpio(self):
        su = A.cargar_sysusers()
        unidades = A.todas_las_unidades_de_servicio()
        usuarios = set(A.USUARIOS) | set(su.usuarios) | {u.ultimo("User") for u in unidades.values()}
        for usuario in sorted(x for x in usuarios if x):
            if usuario == "vanaheim-energia":
                continue
            with self.subTest(usuario=usuario):
                g = grupos_efectivos(usuario, su, unidades) & A.GRUPOS_GPIO
                self.assertFalse(g, "%s está en %s: solo vanaheim-energia puede estar en un grupo gpio (AC-006)"
                                 % (usuario, sorted(g)))
        for grupo in A.GRUPOS_GPIO:
            with self.subTest(grupo=grupo):
                otros = su.miembros_de(grupo) - {"vanaheim-energia"}
                self.assertFalse(otros, "sysusers.d mete a %s en %s (AC-006)" % (sorted(otros), grupo))

    def test_e22_grupos_obligatorios(self):
        su = A.cargar_sysusers()
        unidades = A.todas_las_unidades_de_servicio()
        for nombre, d in A.SERVICIOS.items():
            for grupo in d["grupos_obligatorios"]:
                with self.subTest(usuario=d["usuario"], grupo=grupo):
                    self.assertIn(grupo, grupos_efectivos(d["usuario"], su, unidades),
                                  "%s debe estar en %s (architecture.md, interfaz X1)" % (d["usuario"], grupo))

    def test_e23_grupos_en_lista_permitida(self):
        su = A.cargar_sysusers()
        unidades = A.todas_las_unidades_de_servicio()
        permitidos = {d["usuario"]: d["grupos_permitidos"] for d in A.SERVICIOS.values()}
        permitidos.update(A.GRUPOS_PERMITIDOS_OTROS)
        for usuario in A.USUARIOS:
            with self.subTest(usuario=usuario):
                sobran = grupos_efectivos(usuario, su, unidades) - permitidos[usuario]
                self.assertFalse(sobran,
                                 "%s tiene grupos de más %s; permitidos: %s (mínimo privilegio, AC-006; sin sudo)"
                                 % (usuario, sorted(sobran), sorted(permitidos[usuario])))

    def test_e24_miembros_exactos_de_lectura_actores_y_gpio(self):
        su = A.cargar_sysusers()
        for grupo, esperados in A.GRUPOS_MIEMBROS_EXACTOS.items():
            with self.subTest(grupo=grupo):
                self.assertIn(grupo, su.grupos, "sysusers.d no declara 'g %s'" % grupo)
                if grupo == "vanaheim-gpio":
                    continue  # lo cubre e20, que admite también SupplementaryGroups=
                self.assertEqual(su.miembros_de(grupo), esperados,
                                 "miembros de %s: %s; se esperaba exactamente %s (ADR-0002, tabla de sockets)"
                                 % (grupo, sorted(su.miembros_de(grupo)), sorted(esperados)))


    def test_e25_cliente_del_socket_de_energia(self):
        # CP-2.1 (Jeremi, 2026-12-25): energia.sock 0660 con grupo vanaheim-energia-cliente; solo acciones es cliente.
        su = A.cargar_sysusers()
        unidades = A.todas_las_unidades_de_servicio()
        grupo = A.GRUPO_CLIENTE_ENERGIA
        self.assertIn(grupo, su.grupos, "sysusers.d no declara 'g %s' (CP-2.1 de T-004)" % grupo)
        miembros = set(su.miembros_de(grupo))
        for u in unidades.values():
            if grupo in u.grupos():
                miembros.add(u.ultimo("User"))
        self.assertIn(miembros, A.MIEMBROS_CLIENTE_ENERGIA,
                      "miembros de %s: %s; se admite exactamente %s (CP-2.1: solo acciones es cliente del socket "
                      "de energía; vor y jalcala tampoco)"
                      % (grupo, sorted(miembros), " o ".join(str(sorted(m)) for m in A.MIEMBROS_CLIENTE_ENERGIA)))


class E30_Dispositivos(unittest.TestCase):
    """ADR-0002 punto 4: DevicePolicy=closed; /dev/gpiochip0 solo para energía y /dev/urd solo para urd."""

    def test_e30_devicepolicy_cerrada(self):
        for nombre, u in A.todas_las_unidades_de_servicio().items():
            with self.subTest(unidad=nombre):
                # strict es aún más restrictiva que closed (systemd.resource-control(5)); se admiten ambas.
                self.assertIn(u.ultimo("DevicePolicy"), ("closed", "strict"),
                              "%s.service: DevicePolicy=%r, se esperaba closed (ADR-0002)"
                              % (nombre, u.ultimo("DevicePolicy")))

    def test_e31_deviceallow_exacto(self):
        for nombre, u in A.todas_las_unidades_de_servicio().items():
            esperado = A.SERVICIOS.get(nombre, {}).get("dispositivos", set())
            with self.subTest(unidad=nombre):
                rutas = {v.split()[0] for v in u.asignaciones("DeviceAllow")}
                self.assertEqual(rutas, esperado,
                                 "%s.service: DeviceAllow=%s, se esperaba %s (ADR-0002 punto 4, THR-005)"
                                 % (nombre, sorted(rutas), sorted(esperado)))

    def test_e32_solo_energia_alcanza_gpiochip(self):
        for nombre, u in A.todas_las_unidades_de_servicio().items():
            if nombre == "vanaheim-energia":
                continue
            with self.subTest(unidad=nombre):
                self.assertNotIn("gpiochip", u.texto.lower(),
                                 "%s.service menciona gpiochip: solo energía toca los pines (AC-006, THR-005)" % nombre)
                self.assertNotIn("/dev/gpiomem", u.texto, "%s.service menciona /dev/gpiomem" % nombre)


class E40_Endurecimiento(unittest.TestCase):
    """ADR-0002 punto 4, directiva a directiva, en las cinco unidades (y en cualquier otra que aparezca)."""

    def unidades(self):
        return A.todas_las_unidades_de_servicio()

    def booleana(self, clave):
        for nombre, u in self.unidades().items():
            with self.subTest(unidad=nombre):
                self.assertIs(A.a_bool(u.ultimo(clave)), True,
                              "%s.service: %s=%r, se esperaba yes (ADR-0002)" % (nombre, clave, u.ultimo(clave)))

    def test_e40_no_new_privileges(self):
        self.booleana("NoNewPrivileges")

    def test_e41_protect_system_strict(self):
        for nombre, u in self.unidades().items():
            with self.subTest(unidad=nombre):
                self.assertEqual(u.ultimo("ProtectSystem"), "strict",
                                 "%s.service: ProtectSystem=%r, se esperaba strict (ADR-0002)"
                                 % (nombre, u.ultimo("ProtectSystem")))

    def test_e42_protect_home(self):
        self.booleana("ProtectHome")

    def test_e43_private_tmp(self):
        self.booleana("PrivateTmp")

    def test_e44_capability_bounding_set_vacio(self):
        for nombre, u in self.unidades().items():
            with self.subTest(unidad=nombre):
                estado = u.capacidades("CapabilityBoundingSet")
                self.assertEqual(estado, ("solo", set()),
                                 "%s.service: CapabilityBoundingSet efectivo %r, se esperaba vacío (ADR-0002; "
                                 "ping_group_range ya evita CAP_NET_RAW)" % (nombre, estado))

    def test_e45_sin_capacidades_ambientales(self):
        for nombre, u in self.unidades().items():
            with self.subTest(unidad=nombre):
                estado = u.capacidades("AmbientCapabilities")
                self.assertIn(estado, (None, ("solo", set())),
                              "%s.service: AmbientCapabilities=%r; ningún servicio tiene capacidades" % (nombre, estado))

    def test_e46_restrict_address_families(self):
        for nombre, u in self.unidades().items():
            with self.subTest(unidad=nombre):
                modo, _positivas, efectivo = u.lista_filtro("RestrictAddressFamilies")
                self.assertEqual(modo, "permitir",
                                 "%s.service: RestrictAddressFamilies debe ser una lista de permitidas "
                                 "(AF_UNIX AF_INET AF_INET6, ADR-0002); modo %r" % (nombre, modo))
                self.assertTrue(efectivo <= A.FAMILIAS_PERMITIDAS,
                                "%s.service: RestrictAddressFamilies admite %s, fuera de %s"
                                % (nombre, sorted(efectivo - A.FAMILIAS_PERMITIDAS), sorted(A.FAMILIAS_PERMITIDAS)))
                self.assertIn("AF_INET", efectivo,
                              "%s.service: sin AF_INET no puede servir /metrics (architecture.md)" % nombre)

    def test_e47_system_call_filter_system_service(self):
        for nombre, u in self.unidades().items():
            with self.subTest(unidad=nombre):
                modo, positivas, _ = u.lista_filtro("SystemCallFilter")
                self.assertEqual(modo, "permitir",
                                 "%s.service: SystemCallFilter debe empezar por la lista permitida @system-service "
                                 "(ADR-0002); modo %r" % (nombre, modo))
                self.assertEqual(positivas, {"@system-service"},
                                 "%s.service: SystemCallFilter permite %s; solo @system-service (las líneas '~' "
                                 "para restar son libres)" % (nombre, sorted(positivas)))

    def test_e48_exec_bajo_opt_vanaheim_y_sin_privilegios_completos(self):
        for nombre, u in self.unidades().items():
            with self.subTest(unidad=nombre):
                inicios = [argv for clave, _p, argv in u.exec_lineas() if clave == "ExecStart"]
                self.assertEqual(len(inicios), 1, "%s.service: debe tener un ExecStart=, tiene %d" % (nombre, len(inicios)))
                self.assertTrue(inicios[0] and inicios[0][0].startswith(A.PREFIJO_BINARIOS),
                                "%s.service: ExecStart=%s no está bajo %s (ADR-0001)"
                                % (nombre, inicios[0], A.PREFIJO_BINARIOS))
                for clave, prefijos, argv in u.exec_lineas():
                    self.assertFalse(set(prefijos) & {"+", "!"},
                                     "%s.service: %s=%s%s corre con privilegios completos o sin User= (prefijo "
                                     "'+' o '!'), contra AC-006" % (nombre, clave, prefijos, " ".join(argv)))
                self.assertNotEqual(A.a_bool(u.ultimo("PermissionsStartOnly")), True,
                                    "%s.service: PermissionsStartOnly=yes da privilegios a ExecStartPre" % nombre)


class E50_Rutas(unittest.TestCase):
    """ADR-0002: ReadWritePaths= limitado a su directorio de /var/lib (y /run/vanaheim); llaves solo para acciones."""

    def test_e50_rutas_escribibles_limitadas(self):
        for nombre, u in A.todas_las_unidades_de_servicio().items():
            usuario = u.ultimo("User") or "?"
            propio = "/var/lib/" + usuario
            with self.subTest(unidad=nombre):
                for r in u.rutas_escribibles():
                    self.assertTrue(A.bajo(r, propio) or A.bajo(r, A.RUN),
                                    "%s.service puede escribir en %s; solo en %s o %s (ADR-0002)"
                                    % (nombre, r, propio, A.RUN))

    def test_e51_servicios_con_estado_escriben_su_directorio(self):
        for nombre, d in A.SERVICIOS.items():
            if not d["estado"]:
                continue
            with self.subTest(unidad=nombre):
                u = A.cargar_unidad(nombre)
                propio = "/var/lib/" + d["usuario"]
                self.assertTrue(any(A.bajo(propio, r) and A.bajo(r, propio) for r in u.rutas_escribibles()),
                                "%s.service no puede escribir en %s con ProtectSystem=strict: falta "
                                "ReadWritePaths=%s (ADR-0002)" % (nombre, propio, propio))

    def test_e52_servidores_de_socket_escriben_run_vanaheim(self):
        for nombre, d in A.SERVICIOS.items():
            if not d["socket"]:
                continue
            with self.subTest(unidad=nombre):
                u = A.cargar_unidad(nombre)
                self.assertTrue(any(A.bajo(A.RUN, r) for r in u.rutas_escribibles()),
                                "%s.service crea su socket en %s pero no puede escribir allí con "
                                "ProtectSystem=strict (ADR-0002 punto 2)" % (nombre, A.RUN))

    def test_e53_nadie_mas_alcanza_el_directorio_de_las_llaves(self):
        for nombre, u in A.todas_las_unidades_de_servicio().items():
            if u.ultimo("User") == "vanaheim-acciones":
                continue
            with self.subTest(unidad=nombre):
                for clave, r in u.rutas_que_alcanza():
                    # TemporaryFileSystem= sobre las llaves las oculta: es protección, no acceso.
                    debajo = A.bajo(r, A.DIR_LLAVES) and clave != "TemporaryFileSystem"
                    # Una ruta padre (/var/lib) solo da acceso si es escribible o se monta en otro sitio.
                    encima = A.bajo(A.DIR_LLAVES, r) and clave in ("ReadWritePaths", "BindPaths", "BindReadOnlyPaths")
                    self.assertFalse(debajo or encima,
                                     "%s.service alcanza %s con %s=%s (AC-006: solo acciones tiene las llaves)"
                                     % (nombre, A.DIR_LLAVES, clave, r))
                for clave in ("LoadCredential", "LoadCredentialEncrypted", "SetCredential", "SetCredentialEncrypted"):
                    for v in u.asignaciones(clave):
                        self.assertNotRegex(v.lower(), r"ssh|id_ed25519|id_rsa",
                                            "%s.service carga una credencial ssh (%s=%s)" % (nombre, clave, v))
                sin_inaccesibles = "\n".join("%s=%s" % (k, v) for s in u.secciones.values() for k, v in s
                                             if k != "InaccessiblePaths")
                self.assertNotIn(".ssh", sin_inaccesibles,
                                 "%s.service menciona .ssh: solo acciones tiene las llaves (AC-006)" % nombre)


class E60_Directorios(unittest.TestCase):
    """tmpfiles.d: /run/vanaheim y un directorio en /var/lib/<usuario> por servicio con estado; .ssh solo en acciones."""

    def test_e60_directorios_de_estado_de_su_usuario_y_restrictivos(self):
        tf = A.cargar_tmpfiles()
        su = A.cargar_sysusers()
        por_ruta = {l["ruta"]: l for l in tf.directorios()}
        for nombre, d in A.SERVICIOS.items():
            if d["estado"]:
                with self.subTest(obligatorio=d["usuario"]):
                    self.assertIn("/var/lib/" + d["usuario"], por_ruta,
                                  "tmpfiles.d no crea /var/lib/%s (servicio con estado)" % d["usuario"])
        for l in tf.directorios():
            m = re.fullmatch(r"/var/lib/([^/]+)", l["ruta"])
            if not m:
                continue
            dueno = m.group(1)
            with self.subTest(ruta=l["ruta"]):
                self.assertIn(dueno, su.usuarios, "%s: /var/lib/%s no es de ningún usuario de sysusers" % (l["origen"], dueno))
                self.assertEqual(l["usuario"], dueno, "%s: %s debe ser de %s, es de %r" % (l["origen"], l["ruta"], dueno, l["usuario"]))
                self.assertIn(l["grupo"], (dueno, su.usuarios.get(dueno, {}).get("grupo_primario")),
                              "%s: el grupo de %s debe ser el de %s, es %r" % (l["origen"], l["ruta"], dueno, l["grupo"]))
                modo = A.a_modo(l["modo"])
                self.assertIsNotNone(modo, "%s: %s sin modo explícito (%r)" % (l["origen"], l["ruta"], l["modo"]))
                self.assertEqual(modo & 0o027, 0,
                                 "%s: %s con modo %04o: nada para otros ni escritura de grupo" % (l["origen"], l["ruta"], modo))
                if l["ruta"] == A.DIR_LLAVES:
                    self.assertEqual(modo & 0o077, 0,
                                     "%s: %s guarda el hash del PIN y las llaves; modo 0700, es %04o (THR-004)"
                                     % (l["origen"], l["ruta"], modo))

    def test_e61_solo_acciones_tiene_directorio_ssh(self):
        tf = A.cargar_tmpfiles()
        su = A.cargar_sysusers()
        con_ssh = [l for l in tf.lineas if ".ssh" in l["ruta"].split("/")]
        self.assertEqual([l["ruta"] for l in con_ssh], [A.DIR_SSH],
                         "tmpfiles.d debe crear un único .ssh, %s; crea %s (AC-006)"
                         % (A.DIR_SSH, [l["ruta"] for l in con_ssh]))
        l = con_ssh[0]
        self.assertEqual(l["letra"], "d", "%s: .ssh debe ser un directorio ('d')" % l["origen"])
        self.assertEqual(l["usuario"], "vanaheim-acciones", "%s: .ssh debe ser de vanaheim-acciones" % l["origen"])
        self.assertEqual(A.a_modo(l["modo"]), 0o700, "%s: .ssh debe tener modo 0700, tiene %r" % (l["origen"], l["modo"]))
        home = su.usuarios.get("vanaheim-acciones", {}).get("home")
        self.assertEqual(home, A.DIR_LLAVES,
                         "el home de vanaheim-acciones debe ser %s para que ~vanaheim-acciones/.ssh sea ese "
                         "directorio (ADR-0004); es %r" % (A.DIR_LLAVES, home))

    def test_e62_ningun_otro_home_con_llaves(self):
        su = A.cargar_sysusers()
        for usuario, d in su.usuarios.items():
            if usuario == "vanaheim-acciones":
                continue
            with self.subTest(usuario=usuario):
                self.assertFalse(d["home"] != "-" and A.bajo(d["home"], A.DIR_LLAVES),
                                 "%s tiene como home %s, dentro del directorio de las llaves" % (usuario, d["home"]))
                self.assertFalse(d["home"].startswith("/home/"),
                                 "%s tiene home en /home, que ProtectHome=yes oculta" % usuario)

    def test_e63_run_vanaheim_declarado_y_no_escribible_por_todos(self):
        tf = A.cargar_tmpfiles()
        unidades = A.todas_las_unidades_de_servicio()
        lineas = [l for l in tf.directorios() if l["ruta"] == A.RUN]
        por_runtime = [n for n, u in unidades.items() if "vanaheim" in u.tokens("RuntimeDirectory")]
        self.assertTrue(lineas or por_runtime,
                        "ni tmpfiles.d ni RuntimeDirectory= crean %s (ADR-0002 punto 2)" % A.RUN)
        for l in lineas:
            modo = A.a_modo(l["modo"])
            self.assertIsNotNone(modo, "%s: %s sin modo explícito" % (l["origen"], A.RUN))
            self.assertEqual(modo & 0o002, 0, "%s: %s escribible por todos (%04o)" % (l["origen"], A.RUN, modo))
        for n in por_runtime:
            modo = A.a_modo(unidades[n].ultimo("RuntimeDirectoryMode") or "0755")
            self.assertEqual(modo & 0o002, 0, "%s.service: RuntimeDirectoryMode escribible por todos" % n)


if __name__ == "__main__":
    unittest.main()

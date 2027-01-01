"""Nivel 2 (ejecutable, con Docker) de las pruebas de aceptación protegidas de T-007 (HIG-321): los permisos de
/run/vanaheim después de cada orden, no solo de la primera.

Oráculo: ADR-0002, punto 2 (el directorio es de root, con el bit sticky, y solo crean sockets ahí los tres servidores) y
el incidente del 2026-12-29: al actualizar el Pi de 0.2.1 a 0.2.2, vanaheimd se quedó sin poder quitar su socket anterior
y ningún cliente pudo conectar, con el fichero del socket en su sitio y la unidad en `active`.

- T_Permisos: qué puede hacer cada cuenta en el directorio, probándolo, tras cada orden. Binarios falsos.
- X_SocketReal: `vanaheimd` de verdad y un cliente que comprueba qué proceso le contesta.

Si un paso deja el directorio sin escritura, se anota y se repone la máscara antes del siguiente, para juzgar cada orden
por sí misma. Cuando todo cumple no se repone nada.
"""

import json
import os
import unittest

import apoyo_t007 as A


def load_tests(_cargador, pruebas, _patron):
    A.registrar(pruebas)
    return pruebas


class T_Permisos(A.CasoT007):
    DURA = 90

    @classmethod
    def escenario(cls, c):
        cls.pasos = {}

        def ver(paso, r=None):
            cls.pasos[paso] = (r, A.permisos_run(c))
            if not A.servidores_escriben(cls.pasos[paso][1]):
                A.dejar_escribir(c)

        def tmpfiles(paso):
            A.repetir_tmpfiles(c)
            ver(paso)

        r = c.instalar("n")
        if r.rc != A.RC_OK:
            raise A.NoCumple("la primera instalación tiene que terminar con 0: %r" % r)
        # Hace de socket de acciones, que no cambia entre N y N+1 y no se reinicia: nadie puede quitárselo.
        c.exigir_sh("install -o vanaheim-acciones -g vanaheim-acciones -m 0660 /dev/null %s/prueba-t007-vivo" % A.DIR_RUN,
                    "no se pudo dejar el fichero de acciones")
        ver("primera", r)
        ver("primera, repetida", c.instalar("n"))
        tmpfiles("tmpfiles en N")
        ver("vuelta sola", c.instalar("n1-binario"))
        ver("actualizar", c.instalar("n1"))
        ver("actualizar, repetida", c.instalar("n1"))
        tmpfiles("tmpfiles en N+1")
        ver("volver", c.volver())
        tmpfiles("tmpfiles tras volver")

    def exigir_permisos(self, paso, rc=None):
        r, permisos = self.pasos[paso]
        que = "ADR-0002 punto 2, tras «%s»" % paso
        if rc is not None:
            self.exigir_rc(r, rc, paso)
        d = dict(permisos)
        with self.subTest(paso=paso, que="los tres servidores crean y borran"):
            mal = ["%s %s: %s" % (us, x, d.get("%s %s" % (x, us))) for us in A.SERVIDORES.values()
                   for x in ("crea", "se-ve", "quita") if d.get("%s %s" % (x, us)) != "si"]
            if mal:
                self.fail("%s: cada servidor tiene que poder crear un fichero en %s, a la vista de los demás, y "
                          "borrarlo. Directorio: %s. No puede:\n%s" % (que, A.DIR_RUN, d.get("dir"), "\n".join(mal)))
        with self.subTest(paso=paso, que="nadie más"):
            probados = {k.split(" ", 1)[1] for k, _v in permisos if k.startswith("probado ")}
            faltan = {"vor", "jalcala", "urd", "vanaheim-gna", "vanaheim-radio", "nobody"} - probados
            self.assertEqual(faltan, set(), "entorno: cuentas sin probar")
            self.assertEqual([x for x in permisos if x[0].startswith("intruso ")], [],
                             "%s: solo los tres servidores pueden escribir en %s" % (que, A.DIR_RUN))
        with self.subTest(paso=paso, que="de root y sticky"):
            self.assertEqual([x for x in permisos if x[0].startswith("borra-ajeno ")], [],
                             "%s: un servidor borra el socket de otro" % que)
            dueno, modo = (d.get("dir", "").split() + ["", ""])[:2]
            self.assertEqual((dueno, modo[:-3]), ("root", "1"), "%s: %s" % (que, d.get("dir")))
        with self.subTest(paso=paso, que="lo de acciones sigue ahí"):
            self.assertEqual(d.get("vivo"), "vanaheim-acciones", "%s: acciones sigue en marcha y su fichero de %s ya no "
                             "está" % (que, A.DIR_RUN))

    def test_t01_instalar_y_repetir(self):
        self.exigir_permisos("primera", A.RC_OK)
        self.exigir_permisos("primera, repetida", A.RC_OK)

    def test_t02_actualizar_y_repetir(self):
        self.exigir_permisos("actualizar", A.RC_OK)
        self.exigir_permisos("actualizar, repetida", A.RC_OK)

    def test_t03_volver(self):
        self.exigir_permisos("volver", A.RC_OK)

    def test_t04_vuelta_atras_sola(self):
        self.exigir_permisos("vuelta sola", A.RC_SALUD)

    def test_t05_systemd_tmpfiles_por_su_cuenta(self):
        for paso in ("tmpfiles en N", "tmpfiles en N+1", "tmpfiles tras volver"):
            self.exigir_permisos(paso)


class X_SocketReal(A.CasoT007):
    """vanaheimd de verdad. Parte de una versión con el tmpfiles.d de la 0.2.2 y el directorio ya sin escritura, que es
    como está el Pi."""

    DURA = 200

    @classmethod
    def paquetes(cls):
        binario = os.path.join(A._ENTORNO.tmp, "vanaheimd")
        A.compilar_vanaheimd(binario)
        with open(binario, "rb") as h:
            return dict(A.paquetes_reales(h.read()), n=A._ENTORNO.paquetes["n"])

    @classmethod
    def escenario(cls, c):
        cls.pasos = {}
        c.escribir("/usr/local/lib/prueba-t007-cliente.pl", A.CLIENTE_ESTADO)
        # La plantilla publicada: solo direcciones de la RFC 5737. Sin red, vanaheimd sirve el estado igual.
        c.escribir("/etc/vanaheim/vanaheimd.conf", A.leer(A.ruta("deploy", "vanaheimd", "vanaheimd.conf.ejemplo")))
        rc, out = A.ejecutar([A.docker_exe(), "network", "disconnect", "bridge", c.nombre], timeout=60)
        if rc != 0:
            raise RuntimeError("entorno: no se pudo cortar la red: %s" % out[-500:])
        antes = [None]

        def ver(paso, version, r=None):
            res = A.conectar_estado(c)
            cls.pasos[paso] = (r, version, antes[0], res)
            if any(res[q].get("pid") != res["principal"] for q in A.CLIENTES):
                A.dejar_escribir(c)
                c.exigir_sh("systemctl restart vanaheimd.service", "no se pudo reiniciar vanaheimd")
                res = A.conectar_estado(c)
            antes[0] = res["principal"]

        ver("partida", A.VIEJA_REAL, c.instalar("real-vieja"))
        partida = cls.pasos["partida"]
        if partida[0].rc != A.RC_OK or partida[3]["vor"].get("pid") != partida[3]["principal"]:
            raise A.NoCumple("recién instalada, la versión de partida tiene que servir el estado: %r %r"
                             % (partida[0], partida[3]))
        A.repetir_tmpfiles(c)
        if dict(A.permisos_run(c)).get("crea vanaheim") == "si":
            raise RuntimeError("entorno: con el tmpfiles.d de la 0.2.2 aplicado dos veces, vanaheim sigue pudiendo escribir "
                               "en %s: no se reproduce el estado del Pi" % A.DIR_RUN)
        ver("desde la 0.2.2", A.N, c.instalar("real-n"))
        ver("volver a la 0.2.2", A.N, c.volver())
        cls.enlaces = c.enlaces()
        if not A.destino_es(cls.enlaces[0], A.N):
            # Se quedó en la vieja: se repone N para juzgar lo que sigue por sí mismo.
            c.instalar("real-n")
            antes[0] = A.conectar_estado(c)["principal"]
        ver("actualizar", A.N1, c.instalar("real-n1"))
        A.repetir_tmpfiles(c)
        c.exigir_sh("systemctl restart vanaheimd.service", "no se pudo reiniciar vanaheimd")
        ver("tmpfiles y reinicio", A.N1)
        ver("volver", A.N, c.volver())

    def exigir_conexion(self, paso, rc=A.RC_OK):
        r, version, antes, res = self.pasos[paso]
        if r is not None:
            self.exigir_rc(r, rc, paso)
        self.assertEqual(res.get("programa"), "%s/%s/bin/vanaheimd" % (A.BASE, version), "tras «%s»: %r" % (paso, res))
        self.assertNotEqual(res["principal"], antes, "tras «%s», vanaheimd tiene que ser otro proceso" % paso)
        for q in A.CLIENTES:
            with self.subTest(paso=paso, cliente=q):
                self.assertEqual(res[q].get("pid"), res["principal"],
                                 "tras «%s», %s tiene que poder conectar a %s, abierto por el vanaheimd que está en marcha "
                                 "(pid %s): %r; registro de vanaheimd: %r"
                                 % (paso, q, A.SOCKET_ESTADO, res["principal"], res[q], res["registro"]))
                self.assertEqual(json.loads(res[q].get("mensaje") or "{}").get("tipo"), "estado",
                                 "tras «%s», %s no recibe el estado" % (paso, q))

    def test_x01_desde_la_version_del_pi(self):
        self.exigir_conexion("desde la 0.2.2")

    def test_x02_actualizar(self):
        self.exigir_conexion("actualizar")

    def test_x03_tmpfiles_por_su_cuenta_y_reinicio(self):
        self.exigir_conexion("tmpfiles y reinicio")

    def test_x04_volver(self):
        self.exigir_conexion("volver")

    def test_x05_volver_a_la_version_del_pi_se_rechaza(self):
        """T-081 (HIG-369), regla 5: con el tmpfiles.d de la 0.2.2, el vanaheimd de verdad no puede abrir su socket al volver."""
        paso = "volver a la 0.2.2"
        self.exigir_conexion(paso, A.RC_SALUD)
        for palabra in ("salud", "estado.sock"):
            self.exigir_palabra(self.pasos[paso][0], palabra, paso)
        self.exigir_enlaces(self.enlaces, A.N, A.VIEJA_REAL, paso)


if __name__ == "__main__":
    unittest.main()

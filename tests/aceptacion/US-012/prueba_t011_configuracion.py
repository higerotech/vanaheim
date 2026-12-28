"""T-011 (HIG-284) · AC-120: las direcciones de /etc/vanaheim/vanaheimd.conf y sus cambios sin reiniciar.

Oráculo: ADR-0006, «Direcciones» y «Métricas» del sondeo local; definición de hecho de T-011 («un destino sin configurar o
desconocido no publica estado; nunca sale arriba por defecto»); y la interfaz (README).
"""

import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t011 as A  # noqa: E402

TODO = {"ping": {A.MIDGARD, A.NIDAVELLIR, A.INTERNET_1, A.INTERNET_2}, "dns": {A.MIDGARD}, "tcp": {(A.MIDGARD, A.PUERTO)}}
DE = {"midgard": ("ping", A.MIDGARD), "nidavellir": ("ping", A.NIDAVELLIR), "internet_1": ("ping", A.INTERNET_1),
      "internet_2": ("ping", A.INTERNET_2), "dns_midgard": ("dns", A.MIDGARD), "nornas": ("tcp", (A.MIDGARD, A.PUERTO))}

#: caso -> destinos que quedan sin configurar. Los demás siguen, y a esos no se les envía nada.
SIN = {}


def sin(ident, destinos, fichero, **mas):
    trafico = {k: set(v) for k, v in TODO.items()}
    for d in destinos:
        clase, que = DE[d]
        trafico[clase].discard(que)
    if "tcp" in mas:
        trafico["tcp"] = mas.pop("tcp")
    SIN[ident] = tuple(destinos)
    A.caso(ident, conf=fichero, trafico=trafico, rapido=True, **mas)


#: Lo que no es una IPv4 escrita como tal. Varias se convierten en 192.0.2.1 con un lector demasiado amable.
NO_SON_IPV4 = {"vacio": "", "nombre": "midgard.casa.example", "ipv6": "2001:db8::1", "ipv6-mapeada": "::ffff:192.0.2.1",
               "con-puerto": "192.0.2.1:53", "256": "192.0.2.256", "tres-partes": "192.0.2", "cinco-partes": "192.0.2.1.1",
               "con-mascara": "192.0.2.1/24", "dos-juntas": "192.0.2.1 192.0.2.2", "entero": "3221225985", "hexadecimal": "0xC0.0.2.1",
               "url": "http://192.0.2.1", "comillas": '"192.0.2.1"', "basura": "192.0.2.1\x07"}
for _n, _v in NO_SON_IPV4.items():
    sin("valor-" + _n, ("midgard", "dns_midgard", "internet_1"), A.conf(midgard=_v, internet_1=_v))
sin("valor-en-las-otras", ("nidavellir", "internet_2"), A.conf(nidavellir="nidavellir.casa.example", internet_2="203.0.113.1:80"))

for _k in ("midgard", "nidavellir", "internet_1", "internet_2"):
    _d = ("midgard", "dns_midgard") if _k == "midgard" else (_k,)
    sin("ausente-" + _k, _d, A.conf(_k))
sin("comentada", ("nidavellir",), A.conf("nidavellir", detras="# nidavellir = %s\n" % A.NIDAVELLIR))
sin("repetida-igual", ("nidavellir",), A.conf(detras="nidavellir = %s\n" % A.NIDAVELLIR))
sin("repetida-distinta", ("internet_1",), A.conf(detras="internet_1 = 198.51.100.9\n"))
sin("con-espacios-y-claves-de-otros", (), A.conf("midgard", detras="  midgard=%s   \n\n   # nota\notra = 1\nlinea suelta\n" % A.MIDGARD))
sin("sin-token", (), A.conf(), token=None)

# --- nornas: el servidor y el puerto de `resumen`
_EN_80 = {"ip": A.MIDGARD, "puerto": 80, "respuestas": [A.r(A.T10.ejemplo())]}
sin("nornas-sin-puerto", (), A.conf(resumen="http://192.0.2.1/hlidskjalf/resumen"), nornas=_EN_80, tcp={(A.MIDGARD, 80)})
sin("nornas-en-otra-direccion", (), A.conf(resumen="http://192.0.2.3:8080/x"), ips=[A.NORNAS], tcp={(A.NORNAS, 8080)},
    nornas={"ip": A.NORNAS, "puerto": 8080, "respuestas": [A.r(A.T10.ejemplo())]})
for _n, _v in {"https": "https://192.0.2.1/x", "puerto-imposible": "http://192.0.2.1:188000/x", "vacio": "",
               "con-usuario": "http://vor:%s@192.0.2.1/x" % A.T10.nuevo_token(20)}.items():
    sin("nornas-mal-" + _n, ("nornas",), A.conf(resumen=_v), nornas=_EN_80, tcp=set())
sin("nornas-ausente", ("nornas",), A.conf("resumen"), nornas=_EN_80, tcp=set())
#: El resumen sí admite un nombre: su cliente puede preguntar por él al DNS del sistema, que aquí no existe.
sin("nornas-con-nombre", ("nornas",), A.conf(resumen="http://nornas.casa.example:1880/x"), tcp=set())
A.CASOS["nornas-con-nombre"]["_trafico"]["dns"].add("127.0.0.1")

# --- direcciones que son el propio Pi, o que no son de una máquina
NO_SON_DE_OTRO = {"loopback": "127.0.0.1", "loopback-8": "127.8.9.10", "loopback-final": "127.255.255.254", "cero": "0.0.0.0",
                  "difusion": "255.255.255.255", "multidifusion": "224.0.0.1", "multidifusion-239": "239.255.255.250"}
for _n, _v in NO_SON_DE_OTRO.items():
    sin("propia-" + _n, ("midgard", "dns_midgard", "internet_1"), A.conf(midgard=_v, internet_1=_v))
    sin("propia-otras-" + _n, ("nidavellir", "internet_2"), A.conf(nidavellir=_v, internet_2=_v))
    # Un Nornas en el propio Pi: el resumen lo usa y el sondeo no.
    _ip = _v if _v.startswith("127.") else "127.0.0.1"
    sin("resumen-en-" + _n, ("nornas",), A.conf(resumen="http://%s:%d/x" % (_v, A.PUERTO)),
        tcp={(x, A.PUERTO) for x in (_v, _ip, A.PI, A.MIDGARD)},
        nornas={"ip": _ip, "puerto": A.PUERTO, "respuestas": [A.r(A.T10.ejemplo())]})

# --- sin fichero, o ilegible
_NADA = {"ping": set(), "dns": set(), "tcp": set()}
A.caso("fichero-ilegible", conf=A.crudo(b"\xff\xfe\x00midgard = 192.0.2.1\x80\n"), trafico=_NADA, fin={"en": 6})
A.caso("fichero-que-aparece", conf=None, fin={"ciclo": 1, "mas": 5}, tope=40, acciones=[
    A.en(12, "poner", fichero="vanaheimd.conf", f=A.conf())])

# --- el ejemplo publicado, tal cual
_ejemplo = {}
if os.path.exists(A.ruta(*A.EJEMPLO_CONF)):
    for _l in A.leer(A.ruta(*A.EJEMPLO_CONF)).splitlines():
        if "=" in _l and not _l.strip().startswith("#"):
            _k, _v = _l.split("=", 1)
            _ejemplo[_k.strip()] = _v.strip()
CLAVES = ("midgard", "nidavellir", "internet_1", "internet_2", "dns_nombre")
if all(k in _ejemplo for k in CLAVES):
    A.caso("ejemplo", conf=A.crudo(A.leer(A.ruta(*A.EJEMPLO_CONF))), rapido=True,
           icmp={_ejemplo[k]: ["si"] for k in CLAVES[:4]}, dns={_ejemplo["midgard"]: ["normal"]},
           trafico={"ping": {_ejemplo[k] for k in CLAVES[:4]}, "dns": {_ejemplo["midgard"]}, "tcp": {("192.0.2.1", 1880)}})

# --- cambios sin reiniciar

MIDGARD_NUEVO, INTERNET_NUEVO = "192.0.2.41", "203.0.113.7"
_CON_NUEVOS = {"ping": TODO["ping"] | {MIDGARD_NUEVO, INTERNET_NUEVO}, "dns": {A.MIDGARD, MIDGARD_NUEVO},
               "tcp": {(A.MIDGARD, A.PUERTO), (A.NORNAS, A.PUERTO)}}
_CONTESTAN = {ip: ["si"] for ip in (A.MIDGARD, A.NIDAVELLIR, A.INTERNET_1, A.INTERNET_2, INTERNET_NUEVO)}


def cambio(ciclo, f, mas=4):
    return A.tras(ciclo, mas, "poner", fichero="vanaheimd.conf", f=f)


#: Tras el ciclo 1: midgard y Nornas cambian a una dirección que no contesta, internet_2 a otra que sí, y nidavellir
#: desaparece. Tras el 4 vuelve todo. Tras el 5 desaparece el fichero.
A.caso("direcciones-que-cambian", icmp=_CONTESTAN, trafico=_CON_NUEVOS, fin={"ciclo": 5, "mas": 16}, acciones=[
    cambio(1, A.conf("nidavellir", midgard=MIDGARD_NUEVO, internet_2=INTERNET_NUEVO,
                     resumen="http://%s:%d/x" % (A.NORNAS, A.PUERTO))),
    cambio(4, A.conf()), cambio(5, None)])
#: El fichero se reescribe dos veces mientras midgard falla. Su dirección es la misma: los fallos se siguen contando.
_OTRO_ORDEN = "".join(reversed(A.texto_conf().splitlines(True)))
A.caso("reescribir-no-borra-la-cuenta", {"midgard": ["si", "no"]}, fin={"ciclo": 4, "mas": 5}, trafico=_CON_NUEVOS,
       acciones=[cambio(2, A.crudo("# otra nota\n" + _OTRO_ORDEN)), cambio(3, A.conf(detras="# fin\n", internet_1=A.INTERNET_1))])
A.caso("otro-nombre-de-dns", fin={"ciclo": 2, "mas": 5}, acciones=[cambio(1, A.conf(dns_nombre="otro.casa.example"))])


class C10_Configuracion(A.CasoBinario):

    def sin_configurar(self, res, destino):
        self.assertEqual([e for _t, e in res.sondeo[destino] if e != "desconocido"], ["sin_configurar"],
                         "%s: el registro tiene que decir una vez que falta su dirección.\n%s" % (destino, res.ver(destino)))
        buenas = [m for m in res.muestras if m.buena]
        self.assertTrue(buenas, "/metrics no respondió.\n" + res.ver())
        for m in buenas:
            self.assertEqual((m.arriba(destino), m.rtt(destino)), (None, None),
                             "%s no está configurado: no publica nada.\n%s" % (destino, res.ver(destino)))

    def exigir_sin(self, ident):
        # `servicio` ya comprueba que a las direcciones que faltan no se envía nada.
        res = self.servicio(ident)
        for destino in A.DESTINOS:
            if destino in SIN[ident]:
                self.sin_configurar(res, destino)
            else:
                self.seguir(res, destino, "B")
        return res

    def test_c11_lo_que_no_es_una_ipv4_es_sin_configurar_y_los_demas_siguen(self):
        for ident in [x for x in SIN if x.startswith("valor-")]:
            with self.subTest(caso=ident):
                self.exigir_sin(ident)

    def test_c12_claves_ausentes_comentadas_o_repetidas(self):
        for ident in [x for x in SIN if x.startswith(("ausente-", "comentada", "repetida-", "con-espacios"))]:
            with self.subTest(caso=ident):
                self.exigir_sin(ident)

    def test_c13_nornas_usa_el_servidor_y_el_puerto_de_resumen(self):
        for ident in [x for x in SIN if x.startswith("nornas-")]:
            with self.subTest(caso=ident):
                self.exigir_sin(ident)

    def test_c14_sin_token_nornas_se_sondea_igual(self):
        res = self.exigir_sin("sin-token")
        self.assertEqual(res.conexiones(A.MIDGARD, A.PUERTO, con_datos=True), [], "sin token no hay petición.\n" + res.ver())
        self.assertEqual(len(res.conexiones(A.MIDGARD, A.PUERTO, con_datos=False)), 1, res.ver())

    def test_c15_sin_fichero_o_ilegible_ningun_destino_y_sigue_en_marcha(self):
        res = self.servicio("fichero-ilegible")
        for destino in A.DESTINOS:
            self.sin_configurar(res, destino)

    def test_c16_cuando_aparece_el_fichero_empieza_a_sondear(self):
        res = self.servicio("fichero-que-aparece")
        puesto = res.hechas[0][0]
        self.assertTrue(0 <= res.ciclos[0] - puesto <= A.CICLO_S + 1.5, "se relee en cada ciclo: se esperaba el primer sondeo "
                        "en 10 s, y tardó %.1f.\n%s" % (res.ciclos[0] - puesto, res.ver()))
        for destino in A.DESTINOS:
            self.assertEqual([e for _t, e in res.sondeo[destino] if e != "desconocido"], ["sin_configurar", "arriba"], res.ver(destino))
            antes = {m.arriba(destino) for m in res.muestras if m.buena and m.t + m.dt < puesto}
            despues = {m.arriba(destino) for m in res.muestras if m.buena and m.t > res.ciclos[0] + A.ASENTADO_S}
            self.assertEqual((antes, despues), ({None}, {1}), "/metrics antes y después de aparecer el fichero.\n" + res.ver(destino))

    def test_c17_el_ejemplo_publicado_vale_tal_cual(self):
        faltan = [k for k in CLAVES if k not in _ejemplo]
        self.assertEqual(faltan, [], "a %s le faltan claves" % "/".join(A.EJEMPLO_CONF))
        res = self.servicio("ejemplo")
        for destino in A.DESTINOS:
            self.seguir(res, destino, "B")

    def test_c18_ni_el_propio_pi_ni_difusion_ni_multidifusion_son_un_destino(self):
        # El Pi siempre se contesta a sí mismo: saldría arriba sin haber sondeado nada.
        for ident in [x for x in SIN if x.startswith("propia-")]:
            with self.subTest(caso=ident):
                self.exigir_sin(ident)

    def test_c19_un_resumen_en_el_propio_pi_se_pide_pero_no_se_sondea(self):
        for n, v in NO_SON_DE_OTRO.items():
            with self.subTest(servidor=v):
                res = self.exigir_sin("resumen-en-" + n)
                mudas = [x[:4] for x in res.trafico if x[1] == "tcp" and not x[4]]
                self.assertEqual(mudas, [], "conexiones sin petición: es el sondeo.\n" + res.ver())
                if v.startswith("127."):
                    self.assertTrue(res.peticiones, "el resumen sí admite un servidor en loopback.\n" + res.ver())
                    self.assertTrue(res.muestras[-1].edad is not None, "el resumen no llegó.\n" + res.ver())


class C20_Cambios(A.CasoBinario):

    def duraderos(self, lista):
        """Los estados registrados, sin los «desconocido» que duran menos que un sondeo y sin repetidos."""
        res = []
        for i, (t, e) in enumerate(lista):
            if e == "desconocido" and (i == 0 or (i + 1 < len(lista) and lista[i + 1][0] - t < A.ASENTADO_S)):
                continue
            if not res or res[-1] != e:
                res.append(e)
        return res

    def test_c21_una_direccion_nueva_vuelve_a_desconocido_sin_reiniciar(self):
        res = self.servicio("direcciones-que-cambian")
        nuevo = ["arriba", "desconocido", "caido", "arriba", "sin_configurar"]
        registro = {"midgard": nuevo, "dns_midgard": nuevo, "nornas": nuevo, "internet_1": ["arriba", "sin_configurar"],
                    "internet_2": ["arriba", "sin_configurar"], "nidavellir": ["arriba", "sin_configurar", "arriba", "sin_configurar"]}
        #: /metrics en los ciclos 1 a 5 y tras quitar el fichero.
        estados = {"midgard": [1, None, None, 0, 1, None], "internet_1": [1, 1, 1, 1, 1, None],
                   "nidavellir": [1, None, None, None, 1, None]}
        estados.update(dns_midgard=estados["midgard"], nornas=estados["midgard"], internet_2=estados["internet_1"])
        ventanas = self.ventanas(res, res.ciclos + [res.ciclos[-1] + A.CICLO_S])
        self.assertEqual(len(ventanas), 6, res.ver())
        for destino in A.DESTINOS:
            with self.subTest(destino=destino):
                self.assertEqual(self.duraderos(res.sondeo[destino]), registro[destino], "cambios registrados.\n" + res.ver(destino))
                for k, (_t, muestras) in enumerate(ventanas):
                    self.assertTrue(muestras, "/metrics no respondió en el ciclo %d.\n%s" % (k + 1, res.ver()))
                    self.assertEqual({m.arriba(destino) for m in muestras}, {estados[destino][k]},
                                     "%s en el ciclo %d.\n%s" % (destino, k + 1, res.ver(destino)))
                    self.assertEqual({m.rtt(destino) is not None for m in muestras}, {estados[destino][k] == 1},
                                     "latencia de %s en el ciclo %d.\n%s" % (destino, k + 1, res.ver(destino)))
        cambiado, restaurado = res.hechas[0][0], res.hechas[1][0]
        for clase, ip in (("ping", A.MIDGARD), ("ping", A.NIDAVELLIR), ("ping", A.INTERNET_2), ("dns", A.MIDGARD)):
            self.assertEqual([t for t in res.envios(clase, ip) if cambiado < t < restaurado], [],
                             "siguió enviando a la dirección anterior.\n" + res.ver())

    def test_c22_reescribir_el_fichero_con_la_misma_direccion_no_borra_la_cuenta(self):
        res = self.seguir_guion("reescribir-no-borra-la-cuenta")
        self.assertEqual(self.duraderos(res.sondeo["midgard"]), ["arriba", "caido"], res.ver("midgard"))

    def test_c23_un_nombre_nuevo_se_pregunta_en_el_ciclo_siguiente(self):
        res = self.servicio("otro-nombre-de-dns")
        nombres = [b".".join(self.etiquetas(base64.b64decode(x[4]))).lower() for x in res.trafico if x[1] == "dns"]
        self.assertEqual(nombres, [A.NOMBRE.encode(), b"otro.casa.example"], res.ver())

    @staticmethod
    def etiquetas(q):
        i = 12
        while q[i]:
            yield q[i + 1:i + 1 + q[i]]
            i += 1 + q[i]


if __name__ == "__main__":
    unittest.main()

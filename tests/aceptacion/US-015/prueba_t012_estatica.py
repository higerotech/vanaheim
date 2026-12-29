"""T-012 (HIG-287) · nivel 1 (estático): sin `unsafe`, el socket en su sitio, sin datos reales; y el propio oráculo.

Oráculo: AGENTS.md (`unsafe`, lints, datos reales); ADR-0002, punto 2; plan 0.2.16 («sin código unsafe»).
"""

import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import apoyo_t012 as A  # noqa: E402

T1, T10, T11 = A.T1, A.T10, A.T11
VANAHEIMD = ("crates", "vanaheimd")
AQUI = os.path.dirname(os.path.abspath(__file__))
DE_DOCUMENTACION = ("192.0.2.", "198.51.100.", "203.0.113.", "127.", "0.0.0.0", "255.255.255.255")  # RFC 5737 y las que no son de nadie


class E10_Estatica(unittest.TestCase):

    def ficheros(self, *partes):
        p = A.ruta(*partes)
        if not os.path.isdir(p):
            self.fail(T11.falta(p).replace("T-011", "T-012"))
        return [os.path.join(d, f) for d, dirs, fs in os.walk(p) if "__pycache__" not in d for f in fs]

    def test_e11_sin_unsafe(self):
        for crate in (A.CRATE_IPC, VANAHEIMD):
            fuentes = [p for p in self.ficheros(*crate) if p.endswith(".rs")]
            self.assertTrue(fuentes, "%s no tiene código" % "/".join(crate))
            for p in fuentes:
                self.assertIsNone(re.search(r"\bunsafe\b(?!_code)", T1.limpiar_rust(A.leer(p))), "%s usa unsafe" % A.rel(p))
            self.assertIs(T1.cargar_toml(*crate, "Cargo.toml").get("lints", {}).get("workspace"), True,
                          "%s no hereda los lints del workspace" % "/".join(crate))
        self.assertEqual(T1.cargar_toml("Cargo.toml")["workspace"]["lints"]["rust"]["unsafe_code"], "forbid")

    def test_e12_la_ruta_del_socket_solo_en_su_sitio(self):
        """En el módulo del socket de vanaheimd, en `ipc` o en Vör, que es quien se conecta (T-020). Los comentarios no cuentan."""
        sitios = ("crates/vanaheimd/src/socket", "crates/ipc/src/", "crates/vor/src/")
        vistos = []
        for p in self.ficheros("crates"):
            for linea in A.leer(p).splitlines() if p.endswith(".rs") else []:
                if "estado.sock" in linea and not linea.strip().startswith("//"):
                    vistos.append(A.SOCKET in linea)
                    self.assertTrue(A.rel(p).startswith(sitios), "%s: %s" % (A.rel(p), linea.strip()))
        self.assertTrue(any(vistos), "no aparece %s en el código" % A.SOCKET)

    def test_e13_sin_direcciones_reales(self):
        for p in self.ficheros(*A.CRATE_IPC) + self.ficheros(*VANAHEIMD) + [os.path.join(AQUI, f) for f in os.listdir(AQUI) if f != "__pycache__"]:
            texto = A.leer(p)
            self.assertEqual([x for x in T11.RE_IPV4.findall(texto) if not x.startswith(DE_DOCUMENTACION)], [],
                             "%s: solo direcciones RFC 5737 o loopback" % A.rel(p))
            self.assertEqual(T1.RE_MAC.findall(texto), [], "%s lleva una MAC" % A.rel(p))

    def test_e14_el_propio_oraculo(self):
        """El validador, contra mensajes escritos a mano; y los resúmenes medidos, contra los límites que quieren rozar."""
        destino = {"estado": "arriba", "latencia_ms": 1.5, "ultimo_contacto_s": 0}
        bueno = {"v": 1, "tipo": "estado", "version": "0.2.0", "sondeo": [dict(destino, destino=d) for d in T11.DESTINOS],
                 "hlidskjalf": {"cabecera": {"estado": None, "texto": "sin autorización", "motivo": None}, "fallo": "sin_autorizacion",
                                "edad_s": None, "version": None, "aviso_version": None, "incompletas": [], "resumen": None}}
        self.assertEqual(A.errores_de_contrato(bueno), [])
        self.assertEqual(A.errores_de_contrato({"v": 1, "tipo": "suscribir"}, "suscribir"), [])
        h = bueno["hlidskjalf"]
        malos = [dict(bueno, v=2), dict(bueno, v=True), dict(bueno, tipo="suscribir"), dict(bueno, token="x"), dict(bueno, version="x" * 41),
                 dict(bueno, resumen_omitido=False), dict(bueno, sondeo=bueno["sondeo"][:5]), dict(bueno, sondeo=bueno["sondeo"] * 2),
                 {k: v for k, v in bueno.items() if k != "version"}]
        malos += [dict(bueno, hlidskjalf=dict(h, **x)) for x in (
            {"edad_s": -1}, {"edad_s": 1.5}, {"edad_s": True}, {"fallo": "otro"}, {"resumen": []}, {"incompletas": [1]}, {"edad": 1},
            {"cabecera": dict(h["cabecera"], estado="OK")}, {"cabecera": {"estado": None, "texto": "x"}})]
        malos += [dict(bueno, sondeo=bueno["sondeo"][:5] + [dict(destino, destino="internet_2", **x)]) for x in (
            {"estado": "bien"}, {"latencia_ms": -1}, {"latencia_ms": "1"}, {"ultimo_contacto_s": 1.5}, {"ip": "x"})]
        for x in malos:
            self.assertNotEqual(A.errores_de_contrato(x), [], str(x)[:300])
        with self.assertRaises(ValueError):
            A.validar(1, {"multipleOf": 2}, {})
        grande = A.compacto(A.resumen_grande()).encode()
        self.assertTrue(250 * 1024 < len(grande) <= T10.MAXIMO_BYTES, len(grande))
        for mas in (-6000, 6000):
            enviado, esperado = A.resumen_que_crece(A.MENSAJE_MAXIMO + mas)
            self.assertLess(len(A.compacto(enviado).encode()), T10.MAXIMO_BYTES)
            self.assertLess(len(enviado["wan"]), 4000 - 200, "vanaheimd corta las listas a 4000 elementos")
            self.assertLess(abs(len(A.compacto(esperado).encode()) - A.MENSAJE_MAXIMO - mas), 400)
        self.assertEqual(A.suma(b"a"), "1 af63dc4c8601ec8c")  # vector publicado de FNV-1a


if __name__ == "__main__":
    unittest.main()

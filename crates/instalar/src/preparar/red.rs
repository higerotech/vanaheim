//! `/etc/vanaheim/red.conf` (la red real, que solo está en el Pi) y las reglas de nftables que salen de él.

// De `core`, que solo tiene las direcciones: el instalador no abre conexiones de red.
use core::net::Ipv4Addr;
use std::path::Path;

use super::ficheros;
use crate::fallo::Fallo;

/// Lo escribe Jeremi en el Pi; sin él, `--preparar` no toca el cortafuegos.
pub const RED_CONF: &str = "/etc/vanaheim/red.conf";
/// Las reglas, con las direcciones de ejemplo de la documentación (RFC 5737).
const PLANTILLA: &str = include_str!("../../../../deploy/nftables/vanaheim.nft");

/// Quién puede entrar.
#[derive(Debug, PartialEq, Eq)]
pub struct Red {
    lan: (Ipv4Addr, u8),
    prometheus: Ipv4Addr,
}

/// Lee `red.conf`: `None` si no existe, código 8 si no es válido.
pub fn leer() -> Result<Option<Red>, Fallo> {
    let texto = ficheros::leer_texto(Path::new(RED_CONF))
        .map_err(|f| Fallo::Precondicion(format!("no se pudo usar {RED_CONF}: {f}")))?;
    texto
        .map(|t| analizar(&t).map_err(|e| Fallo::Precondicion(format!("{RED_CONF}: {e}"))))
        .transpose()
}

/// `lan = CIDR` y `prometheus = IPv4`, las dos y una sola vez; admite comentarios `#` y líneas vacías.
fn analizar(texto: &str) -> Result<Red, String> {
    let mut lan = None;
    let mut prometheus = None;
    for (n, linea) in texto.lines().enumerate() {
        let linea = linea.trim();
        if linea.is_empty() || linea.starts_with('#') {
            continue;
        }
        let n = n + 1;
        let (nombre, valor) = linea
            .split_once('=')
            .map(|(k, v)| (k.trim(), v.trim()))
            .ok_or_else(|| format!("línea {n}: falta el «=»"))?;
        let repetida = match nombre {
            "lan" => lan
                .replace(cidr(valor).ok_or_else(|| {
                    format!("línea {n}: lan no es una red IPv4 con su prefijo: {valor}")
                })?)
                .is_some(),
            "prometheus" => prometheus
                .replace(valor.parse::<Ipv4Addr>().map_err(|_| {
                    format!("línea {n}: prometheus no es una dirección IPv4: {valor}")
                })?)
                .is_some(),
            _ => return Err(format!("línea {n}: «{nombre}» no se conoce")),
        };
        if repetida {
            return Err(format!("línea {n}: {nombre} aparece dos veces"));
        }
    }
    Ok(Red {
        lan: lan.ok_or("falta lan")?,
        prometheus: prometheus.ok_or("falta prometheus")?,
    })
}

/// `a.b.c.d/n` con n de 1 a 32: un `/0` abriría ssh a cualquiera.
fn cidr(valor: &str) -> Option<(Ipv4Addr, u8)> {
    let (red, prefijo) = valor.split_once('/')?;
    if prefijo.is_empty() || !prefijo.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let prefijo = prefijo.parse().ok().filter(|p| (1..=32).contains(p))?;
    Some((red.parse().ok()?, prefijo))
}

impl Red {
    /// El contenido de `cortafuegos.nft`: la plantilla con los dos `define` de esta red.
    pub fn reglas(&self) -> String {
        let mut res = String::new();
        for linea in PLANTILLA.lines() {
            if linea.starts_with("define lan =") {
                res.push_str(&format!("define lan = {}/{}", self.lan.0, self.lan.1));
            } else if linea.starts_with("define prometheus =") {
                res.push_str(&format!("define prometheus = {}", self.prometheus));
            } else {
                res.push_str(linea);
            }
            res.push('\n');
        }
        res
    }
}

#[cfg(test)]
mod pruebas {
    use super::analizar;

    #[test]
    fn valido_con_comentarios_y_espacios() {
        let red =
            analizar("# la casa\n\n  # otra\n lan=198.51.100.0/25\nprometheus  =  198.51.100.7 \n")
                .expect("red válida");
        let reglas = red.reglas();
        assert!(reglas.contains("\ndefine lan = 198.51.100.0/25\n"));
        assert!(reglas.contains("\ndefine prometheus = 198.51.100.7\n"));
        assert!(
            !reglas.contains("192.0.2."),
            "quedan direcciones de ejemplo"
        );
    }

    #[test]
    fn la_plantilla_de_red_conf_es_valida() {
        assert!(analizar(include_str!("../../../../deploy/nftables/red.conf.ejemplo")).is_ok());
    }

    #[test]
    fn no_validos() {
        let p = "prometheus = 192.0.2.1\n";
        for lan in [
            "",
            "lan = 192.0.2.0\n",
            "lan = 192.0.2.0/\n",
            "lan = 192.0.2.0/+24\n",
            "lan = 192.0.2.0/0\n",
            "lan = 192.0.2.0/33\n",
            "lan = 2001:db8::/32\n",
            "lan 192.0.2.0/24\n",
            "lan = 192.0.2.0/24\nlan = 192.0.2.0/24\n",
            "lan = 192.0.2.0/24\ndns = 192.0.2.1\n",
            "lan = 192.0.2.0/24 } accept\n",
        ] {
            assert!(analizar(&format!("{lan}{p}")).is_err(), "{lan:?}");
        }
        for prometheus in ["", "prometheus = nodo\n", "prometheus = 192.0.2.256\n"] {
            assert!(
                analizar(&format!("lan = 192.0.2.0/24\n{prometheus}")).is_err(),
                "{prometheus:?}"
            );
        }
    }
}

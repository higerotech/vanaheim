//! `/etc/vanaheim/vanaheimd.conf` y `/etc/vanaheim/hlidskjalf.token`. Se leen en cada petición, así que se cambian sin
//! reiniciar el servicio. Ningún mensaje de aquí lleva el contenido de los ficheros.

use std::fs::{self, File};
use std::io::Read;
use std::net::{Ipv4Addr, SocketAddrV4};
use std::os::unix::fs::PermissionsExt;

use ureq::http::Uri;

/// Lo escribe Jeremi en el Pi, con la dirección real.
const CONF: &str = "/etc/vanaheim/vanaheimd.conf";
/// De `root:vanaheim`, con modo 640.
const TOKEN: &str = "/etc/vanaheim/hlidskjalf.token";
/// Ninguno de los dos ficheros se acerca a este tamaño.
const TAMANO_MAXIMO: u64 = 64 * 1024;
/// El mínimo que exige Nornas (hlidskjalf-autorizar.js).
const TOKEN_MINIMO: usize = 32;
/// Permiso de lectura para cualquier usuario.
const LECTURA_OTROS: u32 = 0o004;

/// El token de Hlidskjalf. No implementa `Debug` ni `Display`, para que no acabe en un mensaje por descuido.
pub struct Token(String);

impl Token {
    /// El valor, para la cabecera de la petición y para ocultarlo si vuelve en la respuesta.
    pub fn valor(&self) -> &str {
        &self.0
    }

    #[cfg(test)]
    pub fn de_prueba(valor: &str) -> Self {
        Self(valor.to_owned())
    }
}

/// Lo que hay en `vanaheimd.conf`: líneas `clave = valor`, con comentarios `#`. Las claves que nadie pide se ignoran.
pub struct Conf(Result<String, &'static str>);

impl Conf {
    /// Lee el fichero. Si no se puede, cada valor que se pida dirá por qué.
    pub fn leer() -> Self {
        Self(
            leer(CONF)
                .ok_or("no se pudo leer /etc/vanaheim/vanaheimd.conf")
                .and_then(|(datos, _)| {
                    String::from_utf8(datos).map_err(|_| "vanaheimd.conf no es texto UTF-8")
                }),
        )
    }

    /// El valor de una clave, que tiene que aparecer una sola vez.
    fn valor(&self, clave: &str) -> Result<&str, String> {
        let texto = self.0.as_ref().map_err(|e| (*e).to_owned())?;
        let mut valores = texto
            .lines()
            .map(str::trim)
            .filter(|l| !l.starts_with('#'))
            .filter_map(|l| l.split_once('='))
            .filter(|(k, _)| k.trim() == clave)
            .map(|(_, valor)| valor.trim());
        let valor = valores
            .next()
            .ok_or_else(|| format!("vanaheimd.conf no tiene la clave «{clave}»"))?;
        if valores.next().is_some() {
            return Err(format!("vanaheimd.conf repite la clave «{clave}»"));
        }
        Ok(valor)
    }

    /// La dirección del resumen en Nornas.
    pub fn resumen(&self) -> Result<Uri, String> {
        Ok(analizar_direccion(self.valor("resumen")?)?)
    }

    /// El servidor y el puerto de `resumen`. Con un nombre no vale: sondearlo dependería del DNS.
    pub fn nornas(&self) -> Result<SocketAddrV4, String> {
        let uri = self.resumen()?;
        let ip = uri.host().and_then(otra_maquina);
        let ip = ip.ok_or("el servidor de «resumen» no es la IPv4 de otra máquina")?;
        Ok(SocketAddrV4::new(ip, uri.port_u16().unwrap_or(80)))
    }

    /// La dirección de una máquina que se sondea.
    pub fn ipv4(&self, clave: &str) -> Result<Ipv4Addr, String> {
        otra_maquina(self.valor(clave)?)
            .ok_or_else(|| format!("«{clave}» no es la IPv4 de otra máquina"))
    }

    /// El nombre de la casa que se pregunta al DNS de midgard.
    pub fn dns_nombre(&self) -> Result<String, String> {
        let nombre = self.valor("dns_nombre")?;
        let etiqueta =
            |e: &str| (1..=63).contains(&e.len()) && e.bytes().all(|b| b.is_ascii_graphic());
        if nombre.len() <= 253 && nombre.split('.').all(etiqueta) {
            Ok(nombre.to_owned())
        } else {
            Err("«dns_nombre» no es un nombre DNS válido".to_owned())
        }
    }
}

/// Una IPv4 a la que se puede llamar. Ni `0.0.0.0` ni las de loopback: son este mismo Pi, que siempre respondería.
fn otra_maquina(texto: &str) -> Option<Ipv4Addr> {
    let ip: Ipv4Addr = texto.parse().ok()?;
    let vale = !(ip.is_unspecified() || ip.is_loopback() || ip.is_broadcast() || ip.is_multicast());
    vale.then_some(ip)
}

/// El token, si es seguro usarlo.
pub fn token() -> Result<Token, &'static str> {
    let (datos, modo) = leer(TOKEN).ok_or("no se pudo leer /etc/vanaheim/hlidskjalf.token")?;
    if modo & LECTURA_OTROS != 0 {
        return Err("cualquier usuario puede leer hlidskjalf.token; tiene que ser 640");
    }
    analizar_token(datos).ok_or("hlidskjalf.token no tiene un token válido de 32 caracteres o más")
}

/// Contenido y permisos de un fichero normal. Se mira qué es antes de abrirlo: abrir una tubería se quedaría esperando.
fn leer(ruta: &str) -> Option<(Vec<u8>, u32)> {
    if !fs::metadata(ruta).ok()?.is_file() {
        return None;
    }
    let fichero = File::open(ruta).ok()?;
    let modo = fichero.metadata().ok()?.permissions().mode();
    let mut datos = Vec::new();
    let leidos = fichero
        .take(TAMANO_MAXIMO + 1)
        .read_to_end(&mut datos)
        .ok()?;
    (leidos as u64 <= TAMANO_MAXIMO).then_some((datos, modo))
}

fn analizar_direccion(valor: &str) -> Result<Uri, &'static str> {
    let uri: Uri = valor
        .parse()
        .map_err(|_| "«resumen» no es una dirección válida")?;
    if uri.scheme_str() != Some("http") {
        return Err("«resumen» tiene que empezar por http://");
    }
    match uri.authority() {
        Some(a) if a.as_str().contains('@') => Err("«resumen» no puede llevar usuario ni clave"),
        // Con un puerto que no vale, ureq usaría el 80 y el token acabaría en otro servicio.
        Some(a) if !puerto_valido(a.as_str(), a.host()) => {
            Err("el puerto de «resumen» no es válido")
        }
        Some(a) if !a.host().is_empty() => Ok(uri),
        _ => Err("«resumen» no dice a qué servidor llamar"),
    }
}

/// Lo que sigue al servidor es nada, o `:` y un puerto escrito solo con cifras (`parse` admitiría `+80`).
fn puerto_valido(autoridad: &str, servidor: &str) -> bool {
    match autoridad.strip_prefix(servidor) {
        Some("") => true,
        Some(resto) => resto
            .strip_prefix(':')
            .is_some_and(|p| p.bytes().all(|b| b.is_ascii_digit()) && p.parse::<u16>().is_ok()),
        None => false,
    }
}

/// Quita el salto de línea final y exige ASCII visible: ni espacios ni nada que pueda partir la cabecera HTTP.
fn analizar_token(datos: Vec<u8>) -> Option<Token> {
    let mut valor = String::from_utf8(datos).ok()?;
    if valor.ends_with('\n') {
        valor.pop();
    }
    let valido = valor.len() >= TOKEN_MINIMO && valor.bytes().all(|b| b.is_ascii_graphic());
    valido.then_some(Token(valor))
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn conf(texto: &str) -> Conf {
        Conf(Ok(texto.to_owned()))
    }

    #[test]
    fn los_destinos_del_sondeo() {
        let c = conf(
            "resumen = http://192.0.2.1:1880/x\nmidgard=192.0.2.1\ninternet_1 = 0.0.0.0\ndns_nombre = pi.example\n",
        );
        assert_eq!(
            c.nornas().map(|n| n.to_string()),
            Ok("192.0.2.1:1880".to_owned())
        );
        assert_eq!(c.ipv4("midgard"), Ok(Ipv4Addr::new(192, 0, 2, 1)));
        assert!(c.ipv4("nidavellir").is_err() && c.ipv4("internet_1").is_err());
        assert_eq!(c.dns_nombre(), Ok("pi.example".to_owned()));
        assert!(conf("resumen = http://nornas.example/x").nornas().is_err());
        assert!(conf("resumen = http://127.0.0.1/x").nornas().is_err());
        assert!(conf("midgard = 127.0.0.1").ipv4("midgard").is_err());
        for mal in ["", "a..b", "a b", "a.", &"a".repeat(64)] {
            assert!(
                conf(&format!("dns_nombre = {mal}")).dns_nombre().is_err(),
                "{mal}"
            );
        }
    }

    #[test]
    fn la_direccion_tiene_que_ser_http_y_sin_credenciales() {
        let bien = "# nota\n otra = 1\n resumen = http://192.0.2.1:1880/x\n";
        assert_eq!(
            conf(bien).resumen().map(|u| u.to_string()),
            Ok("http://192.0.2.1:1880/x".to_owned())
        );
        for mal in [
            "",
            "resumen =",
            "resumen = https://192.0.2.1/x",
            "resumen = 192.0.2.1/x",
            "resumen = http://a:b@192.0.2.1/x",
            "resumen = http://192.0.2.1:188000/x",
            "resumen = http://192.0.2.1:/x",
            "resumen = http://192.0.2.1:+80/x",
            "resumen = http://192.0.2.1/x\nresumen = http://192.0.2.2/x",
        ] {
            assert!(conf(mal).resumen().is_err(), "{mal}");
        }
    }

    #[test]
    fn el_token_mide_32_o_mas_y_es_ascii_visible() {
        let vale = |t: String| analizar_token(t.into_bytes()).is_some();
        assert!(vale("a".repeat(32)) && vale("a".repeat(32) + "\n"));
        assert!(!vale("a".repeat(31)) && !vale("a".repeat(31) + "\n"));
        assert!(!vale("a".repeat(32) + "\r\n") && !vale("a b".repeat(20)) && !vale("ñ".repeat(32)));
    }
}

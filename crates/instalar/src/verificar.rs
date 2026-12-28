//! Verificación de la release antes de tocar nada (X1 punto 3, AC-004, THR-008): la firma minisign de `SHA256SUMS`
//! con la clave pública fija, el nombre del paquete tal como figura en el `SHA256SUMS` firmado y su SHA-256.

use minisign_verify::{PublicKey, Signature};
use sha2::{Digest, Sha256};

use crate::fallo::Fallo;
use crate::version::Version;

/// Clave pública de confianza. Es fija: ni opción ni variable de entorno la cambian (X1 punto 3, ADR-0001).
pub const CLAVE_PUBLICA: &str = "/etc/vanaheim/minisign.pub";

/// Comprueba la firma minisign de `sumas`, incluida la firma global del comentario de confianza, como `minisign -V`.
///
/// `minisign-verify` comprueba siempre la firma global. El tercer argumento de `verify` es `allow_legacy`: se pasa
/// `false` porque el CI firma con minisign 0.11, que firma el BLAKE2b del fichero (prehash), y una firma legacy no es
/// la que publica la release.
pub fn firma(texto_clave: &str, sumas: &[u8], texto_firma: &str) -> Result<(), Fallo> {
    let clave = PublicKey::decode(texto_clave).map_err(|e| {
        Fallo::Verificacion(format!(
            "la clave pública {CLAVE_PUBLICA} no es una clave minisign válida: {e}"
        ))
    })?;
    let firma = Signature::decode(texto_firma).map_err(|e| {
        Fallo::Verificacion(format!(
            "la firma de SHA256SUMS no es una firma minisign válida: {e}"
        ))
    })?;
    clave.verify(sumas, &firma, false).map_err(|e| {
        Fallo::Verificacion(format!(
            "la firma de SHA256SUMS no verifica con la clave {CLAVE_PUBLICA}: {e}"
        ))
    })
}

/// La versión y la suma firmada del paquete llamado `nombre`. El nombre tiene que figurar tal cual en `sumas` (ya
/// verificado) y seguir el patrón `vanaheim-X.Y.Z-aarch64.tar.gz`: la versión sale de ahí, nunca de un nombre sin
/// firmar.
pub fn nombre(sumas: &[u8], nombre: &str) -> Result<(Version, String), Fallo> {
    let texto = std::str::from_utf8(sumas).map_err(|_| {
        Fallo::Verificacion(format!(
            "el nombre {nombre} no figura en SHA256SUMS, que no es texto"
        ))
    })?;
    let suma = buscar_suma(texto, nombre).ok_or_else(|| {
        Fallo::Verificacion(format!(
            "el nombre {nombre} no figura en el SHA256SUMS firmado"
        ))
    })?;
    let version = Version::de_paquete(nombre).ok_or_else(|| {
        Fallo::Verificacion(format!(
            "el nombre {nombre} no sigue el patrón vanaheim-X.Y.Z-aarch64.tar.gz"
        ))
    })?;
    Ok((version, suma.to_ascii_lowercase()))
}

/// Compara la SHA-256 de `datos` con la suma firmada.
pub fn suma(datos: &[u8], suma_firmada: &str, nombre: &str) -> Result<(), Fallo> {
    let calculada = sha256_hex(datos);
    if calculada == suma_firmada {
        Ok(())
    } else {
        Err(Fallo::Verificacion(format!(
            "la suma SHA-256 de {nombre} ({calculada}) no coincide con la de SHA256SUMS ({suma_firmada})"
        )))
    }
}

/// La suma de la línea de `nombre` en un texto con el formato de `sha256sum`: `<64 hex>  <nombre>` o
/// `<64 hex> *<nombre>`. Las demás líneas se ignoran.
pub fn buscar_suma<'a>(texto: &'a str, nombre: &str) -> Option<&'a str> {
    texto.lines().find_map(|linea| {
        let linea = linea.strip_suffix('\r').unwrap_or(linea);
        let suma = linea.get(..64)?;
        let resto = linea.get(64..)?;
        let n = resto
            .strip_prefix("  ")
            .or_else(|| resto.strip_prefix(" *"))?;
        (suma.bytes().all(|b| b.is_ascii_hexdigit()) && n == nombre).then_some(suma)
    })
}

/// SHA-256 en hexadecimal en minúsculas.
pub fn sha256_hex(datos: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let resumen = Sha256::digest(datos);
    let mut res = String::with_capacity(64);
    for b in resumen.iter() {
        res.push(char::from(HEX[usize::from(b >> 4)]));
        res.push(char::from(HEX[usize::from(b & 0x0f)]));
    }
    res
}

#[cfg(test)]
mod pruebas {
    use super::{buscar_suma, nombre, sha256_hex, suma};
    use crate::fallo::Fallo;
    use crate::version::Version;

    const A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    const B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";

    #[test]
    fn sha256_conocido() {
        assert_eq!(
            sha256_hex(b"abc"),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        assert_eq!(
            sha256_hex(b""),
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        );
    }

    #[test]
    fn busca_la_linea_exacta() {
        let texto = format!(
            "{A}  vanaheim-1.2.0-aarch64.tar.gz\n{B} *vanaheim-orden-1.2.0-x86_64.tar.gz\n"
        );
        assert_eq!(
            buscar_suma(&texto, "vanaheim-1.2.0-aarch64.tar.gz"),
            Some(A)
        );
        assert_eq!(
            buscar_suma(&texto, "vanaheim-orden-1.2.0-x86_64.tar.gz"),
            Some(B)
        );
        assert_eq!(buscar_suma(&texto, "vanaheim-1.2.0-aarch64.tar"), None);
        assert_eq!(buscar_suma(&texto, "1.2.0-aarch64.tar.gz"), None);
        assert_eq!(buscar_suma("zz  x\n", "x"), None);
        assert_eq!(buscar_suma(&format!("{A} x\n"), "x"), None);
        assert_eq!(buscar_suma("ñ", "x"), None);
    }

    #[test]
    fn nombre_firmado_y_con_patron() {
        let texto = format!("{A}  vanaheim-1.4.0-aarch64.tar.gz\n{B}  vanaheim-1.4.0.tar.gz\n");
        let (v, s) =
            nombre(texto.as_bytes(), "vanaheim-1.4.0-aarch64.tar.gz").expect("nombre válido");
        assert_eq!((Some(v), s.as_str()), (Version::analizar("1.4.0"), A));
        assert!(
            matches!(nombre(texto.as_bytes(), "vanaheim-1.9.9-aarch64.tar.gz"), Err(Fallo::Verificacion(m)) if m.contains("nombre"))
        );
        assert!(
            matches!(nombre(texto.as_bytes(), "vanaheim-1.4.0.tar.gz"), Err(Fallo::Verificacion(m)) if m.contains("nombre"))
        );
    }

    #[test]
    fn suma_que_no_coincide() {
        let s = sha256_hex(b"paquete");
        assert_eq!(suma(b"paquete", &s, "p"), Ok(()));
        assert!(
            matches!(suma(b"otro", &s, "p"), Err(Fallo::Verificacion(m)) if m.contains("suma"))
        );
    }
}

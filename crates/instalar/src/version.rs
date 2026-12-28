//! Versiones `X.Y.Z` y nombres de paquete `vanaheim-X.Y.Z-aarch64.tar.gz`.

use std::fmt;

/// Versión `X.Y.Z` de enteros sin ceros a la izquierda y sin prerelease. Se ordena como semver numérico:
/// 1.10.0 es superior a 1.9.0.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct Version {
    mayor: u64,
    menor: u64,
    parche: u64,
}

impl Version {
    /// `X.Y.Z`, o `None` si el texto no es exactamente eso.
    pub fn analizar(texto: &str) -> Option<Version> {
        let mut partes = texto.split('.');
        let version = Version {
            mayor: numero(partes.next()?)?,
            menor: numero(partes.next()?)?,
            parche: numero(partes.next()?)?,
        };
        partes.next().is_none().then_some(version)
    }

    /// La versión de un nombre de paquete `vanaheim-X.Y.Z-aarch64.tar.gz`, o `None` si no sigue el patrón.
    pub fn de_paquete(nombre: &str) -> Option<Version> {
        nombre
            .strip_prefix("vanaheim-")?
            .strip_suffix("-aarch64.tar.gz")
            .and_then(Version::analizar)
    }
}

fn numero(texto: &str) -> Option<u64> {
    let digitos = !texto.is_empty() && texto.bytes().all(|b| b.is_ascii_digit());
    if !digitos || (texto.len() > 1 && texto.starts_with('0')) {
        return None;
    }
    texto.parse().ok()
}

impl fmt::Display for Version {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}.{}.{}", self.mayor, self.menor, self.parche)
    }
}

#[cfg(test)]
mod pruebas {
    use super::Version;

    #[test]
    fn analiza_y_escribe() {
        for t in ["0.0.0", "1.2.3", "1.10.0", "10.0.12"] {
            assert_eq!(
                Version::analizar(t).map(|v| v.to_string()).as_deref(),
                Some(t)
            );
        }
    }

    #[test]
    fn rechaza_lo_que_no_es_x_y_z() {
        for t in [
            "",
            "1",
            "1.2",
            "1.2.3.4",
            "01.2.3",
            "1.02.3",
            "1.2.03",
            "1.2.3-rc1",
            "1.2.x",
            "v1.2.3",
            "1..3",
            " 1.2.3",
        ] {
            assert_eq!(Version::analizar(t), None, "{t:?}");
        }
    }

    #[test]
    fn orden_semver_numerico() {
        let v = |t| Version::analizar(t).expect("versión válida");
        assert!(v("1.10.0") > v("1.9.0"));
        assert!(v("1.9.0") < v("1.10.0"));
        assert!(v("2.0.0") > v("1.99.99"));
        assert!(v("1.2.4") > v("1.2.3"));
        assert_eq!(v("1.2.3"), v("1.2.3"));
    }

    #[test]
    fn nombre_de_paquete() {
        assert_eq!(
            Version::de_paquete("vanaheim-1.4.0-aarch64.tar.gz"),
            Version::analizar("1.4.0")
        );
        for n in [
            "vanaheim-1.4.0.tar.gz",
            "vanaheim-orden-1.4.0-x86_64.tar.gz",
            "vanaheim-1.4-aarch64.tar.gz",
            "vanaheim-01.4.0-aarch64.tar.gz",
            "otro-1.4.0-aarch64.tar.gz",
            "vanaheim-1.4.0-aarch64.tar.gz.bak",
        ] {
            assert_eq!(Version::de_paquete(n), None, "{n}");
        }
    }
}

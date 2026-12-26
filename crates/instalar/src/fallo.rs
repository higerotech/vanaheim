//! Causas de fallo y sus códigos de salida (contratos T-003 y T-005 del README de las pruebas de aceptación).

use std::fmt;

/// Por qué no terminó bien una orden. Cada variante tiene su código de salida, y su mensaje nombra la causa con la
/// palabra que fija el contrato (`clave`, `firma`, `nombre`, `suma`, `paquete`, `inferior`, `salud`, `anterior`; en
/// `--preparar`, `llave`, `red.conf`, `sshd` o `nft`; al instalar servicios, `memory`, `jalcala` o `470`).
#[derive(Debug, PartialEq, Eq)]
pub enum Fallo {
    /// E/S, systemd o cualquier otro error no previsto: código 1.
    Otro(String),
    /// Uso incorrecto, sin tocar nada: código 2.
    Uso(String),
    /// Clave pública, firma, nombre o suma, sin tocar nada: código 3.
    Verificacion(String),
    /// El paquete no es un tar.gz válido o no es seguro: código 4.
    Paquete(String),
    /// Versión inferior a la actual sin `--forzar-version`, sin tocar nada: código 5.
    Inferior(String),
    /// Una unidad reiniciada no quedó sana; ya se volvió a la versión anterior: código 6.
    Salud(String),
    /// `--volver` sin versión anterior, sin tocar nada: código 7.
    SinAnterior(String),
    /// `--preparar` o los servicios de la versión no se pueden aplicar tal como está el Pi: código 8.
    Precondicion(String),
}

impl Fallo {
    /// Código de salida del proceso.
    pub fn codigo(&self) -> u8 {
        match self {
            Fallo::Otro(_) => 1,
            Fallo::Uso(_) => 2,
            Fallo::Verificacion(_) => 3,
            Fallo::Paquete(_) => 4,
            Fallo::Inferior(_) => 5,
            Fallo::Salud(_) => 6,
            Fallo::SinAnterior(_) => 7,
            Fallo::Precondicion(_) => 8,
        }
    }

    /// Error de E/S con su contexto: código 1.
    pub fn es(contexto: &str, error: &std::io::Error) -> Fallo {
        Fallo::Otro(format!("{contexto}: {error}"))
    }
}

impl fmt::Display for Fallo {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let texto = match self {
            Fallo::Otro(t)
            | Fallo::Uso(t)
            | Fallo::Verificacion(t)
            | Fallo::Paquete(t)
            | Fallo::Inferior(t)
            | Fallo::Salud(t)
            | Fallo::SinAnterior(t)
            | Fallo::Precondicion(t) => t,
        };
        f.write_str(texto)
    }
}

#[cfg(test)]
mod pruebas {
    use super::Fallo;

    #[test]
    fn codigos_del_contrato() {
        let casos = [
            (Fallo::Otro(String::new()), 1),
            (Fallo::Uso(String::new()), 2),
            (Fallo::Verificacion(String::new()), 3),
            (Fallo::Paquete(String::new()), 4),
            (Fallo::Inferior(String::new()), 5),
            (Fallo::Salud(String::new()), 6),
            (Fallo::SinAnterior(String::new()), 7),
            (Fallo::Precondicion(String::new()), 8),
        ];
        for (fallo, codigo) in casos {
            assert_eq!(fallo.codigo(), codigo, "{fallo:?}");
        }
    }
}

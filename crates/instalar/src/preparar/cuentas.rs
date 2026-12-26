//! Cuentas: fuera `scpserver` y sin contraseñas (Gate 1, THR-025). jalcala entra solo con su llave.

use std::path::Path;

use super::ficheros::{self, Respaldos};
use super::programas::{PASSWD, USERDEL, correr};
use crate::fallo::Fallo;

/// La única cuenta que entra por ssh.
const ADMINISTRADOR: &str = "jalcala";
/// La cuenta que se borra.
const SOBRANTE: &str = "scpserver";
/// Los ficheros que reescriben `userdel` y `passwd -l`.
const FICHEROS: [&str; 6] = [
    "/etc/passwd",
    "/etc/shadow",
    "/etc/group",
    "/etc/gshadow",
    "/etc/subuid",
    "/etc/subgid",
];

/// Código 8 si jalcala no tiene ninguna llave autorizada: bloquear su contraseña la dejaría fuera.
pub fn exigir_llave() -> Result<(), Fallo> {
    let passwd = leer("/etc/passwd")?;
    let Some(home) = campo(&passwd, ADMINISTRADOR, 5) else {
        return Err(Fallo::Precondicion(format!(
            "la cuenta {ADMINISTRADOR} no existe, así que no tiene llave con la que entrar"
        )));
    };
    let ruta = Path::new(home).join(".ssh/authorized_keys");
    let hay = ficheros::leer_texto(&ruta)?.is_some_and(|t| {
        t.lines()
            .map(str::trim)
            .any(|l| !l.is_empty() && !l.starts_with('#'))
    });
    if hay {
        return Ok(());
    }
    Err(Fallo::Precondicion(format!(
        "{ADMINISTRADOR} no tiene ninguna llave en {}: sin contraseña no podría entrar",
        ruta.display()
    )))
}

/// Borra `scpserver` con su home y bloquea las contraseñas de jalcala y root. Devuelve lo que hizo.
pub fn aplicar(respaldos: &mut Respaldos) -> Result<Vec<String>, Fallo> {
    let passwd = leer("/etc/passwd")?;
    let shadow = leer("/etc/shadow")?;
    let home = campo(&passwd, SOBRANTE, 5);
    // Una cuenta ya bloqueada no se vuelve a bloquear: `passwd -l` reescribiría /etc/shadow.
    let abiertas: Vec<&str> = [ADMINISTRADOR, "root"]
        .into_iter()
        .filter(|c| campo(&shadow, c, 1).is_some_and(|v| !v.starts_with('!')))
        .collect();
    let mut hecho = Vec::new();
    if home.is_none() && abiertas.is_empty() {
        return Ok(hecho);
    }
    for f in FICHEROS {
        respaldos.guardar(Path::new(f))?;
    }
    if let Some(home) = home {
        // `userdel -r` borra el home: solo si es el suyo de siempre.
        if Path::new(home) != Path::new("/home").join(SOBRANTE) {
            return Err(Fallo::Otro(format!(
                "el home de {SOBRANTE} es {home}, no /home/{SOBRANTE}: bórrala a mano"
            )));
        }
        correr(USERDEL, &["-r", SOBRANTE]).map_err(Fallo::Otro)?;
        hecho.push(format!("cuenta {SOBRANTE} borrada"));
    }
    for cuenta in abiertas {
        correr(PASSWD, &["-l", cuenta]).map_err(Fallo::Otro)?;
        hecho.push(format!("contraseña de {cuenta} bloqueada"));
    }
    Ok(hecho)
}

fn leer(ruta: &str) -> Result<String, Fallo> {
    ficheros::leer_texto(Path::new(ruta))?.ok_or_else(|| Fallo::Otro(format!("no existe {ruta}")))
}

/// El campo `n` (desde 0) de la línea de `cuenta` en un fichero de campos separados por `:`.
fn campo<'a>(texto: &'a str, cuenta: &str, n: usize) -> Option<&'a str> {
    texto
        .lines()
        .find(|l| l.split(':').next() == Some(cuenta))
        .and_then(|l| l.split(':').nth(n))
}

#[cfg(test)]
mod pruebas {
    use super::campo;

    #[test]
    fn campos() {
        let t = "root:*:1:0\njalcala2:x\njalcala:!abc:2:0\n";
        assert_eq!(campo(t, "root", 1), Some("*"));
        assert_eq!(campo(t, "jalcala", 1), Some("!abc"));
        assert_eq!(campo(t, "scpserver", 1), None);
    }
}

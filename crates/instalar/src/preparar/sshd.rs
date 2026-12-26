//! Comprobación de la configuración de sshd que quedaría, antes de tocar `/etc`.

use std::fs;
use std::path::Path;

use super::ficheros;
use super::programas::{SSHD, correr};
use crate::fallo::Fallo;

/// El drop-in, tal cual se instala.
pub const DROP_IN: &str = include_str!("../../../../deploy/sshd/vanaheim.conf");
/// Dónde se instala.
pub const RUTA_DROP_IN: &str = "/etc/ssh/sshd_config.d/vanaheim.conf";
/// Directorio de los drop-ins.
const DIR: &str = "/etc/ssh/sshd_config.d";

/// Copia la configuración a `tmp`, le pone el drop-in y comprueba que es válida y que de verdad deja fuera a root y
/// deja entrar solo a jalcala: otro drop-in anterior por orden alfabético ganaría al nuestro. Código 8 si no.
pub fn comprobar(tmp: &Path) -> Result<(), Fallo> {
    let principal = Path::new("/etc/ssh/sshd_config");
    let texto = ficheros::leer_texto(principal)?
        .ok_or_else(|| Fallo::Precondicion(format!("sshd: no existe {}", principal.display())))?;
    let dir = tmp.join("sshd_config.d");
    let es = |e: &std::io::Error| Fallo::es("no se pudo copiar la configuración de sshd", e);
    fs::create_dir(&dir).map_err(|e| es(&e))?;
    if Path::new(DIR).is_dir() {
        for e in fs::read_dir(DIR).map_err(|e| es(&e))? {
            let e = e.map_err(|e| es(&e))?;
            if e.path().is_file() {
                fs::copy(e.path(), dir.join(e.file_name())).map_err(|e| es(&e))?;
            }
        }
    }
    let _ = fs::remove_file(dir.join("vanaheim.conf"));
    fs::write(dir.join("vanaheim.conf"), DROP_IN).map_err(|e| es(&e))?;
    let copia = tmp.join("sshd_config");
    fs::write(&copia, con_directorio(&texto, &dir.to_string_lossy())).map_err(|e| es(&e))?;

    let copia = copia.to_string_lossy();
    let mal = |e: String| Fallo::Precondicion(format!("la configuración de sshd no sirve: {e}"));
    correr(SSHD, &["-t", "-f", &copia]).map_err(mal)?;
    for usuario in ["root", "jalcala"] {
        let conexion =
            format!("user={usuario},host=localhost,addr=127.0.0.1,laddr=127.0.0.1,lport=22");
        let efectiva = correr(SSHD, &["-T", "-C", &conexion, "-f", &copia]).map_err(mal)?;
        if !es_la_esperada(&efectiva) {
            return Err(mal(format!(
                "con {RUTA_DROP_IN} puesto, otra directiva de /etc/ssh sigue mandando sobre PermitRootLogin o \
                 AllowUsers"
            )));
        }
    }
    Ok(())
}

/// La configuración con sus `Include` de `/etc/ssh/sshd_config.d` apuntando a `dir`.
fn con_directorio(texto: &str, dir: &str) -> String {
    let mut res = String::new();
    for linea in texto.lines() {
        let mut partes = linea.split_whitespace();
        if partes
            .next()
            .is_some_and(|p| p.eq_ignore_ascii_case("include"))
        {
            res.push_str("Include");
            for ruta in partes {
                let ruta = ruta.trim_matches('"');
                let resto = ruta
                    .strip_prefix("/etc/ssh/")
                    .unwrap_or(ruta)
                    .strip_prefix("sshd_config.d/");
                match resto {
                    Some(resto) => res.push_str(&format!(" {dir}/{resto}")),
                    None => res.push_str(&format!(" {ruta}")),
                }
            }
        } else {
            res.push_str(linea);
        }
        res.push('\n');
    }
    res
}

/// Si la salida de `sshd -T` deja fuera a root y admite solo a jalcala.
fn es_la_esperada(efectiva: &str) -> bool {
    let lineas = |nombre: &str| -> Vec<&str> {
        efectiva
            .lines()
            .filter_map(|l| l.split_once(' '))
            .filter(|(k, _)| k.eq_ignore_ascii_case(nombre))
            .map(|(_, v)| v.trim())
            .collect()
    };
    lineas("permitrootlogin") == ["no"] && lineas("allowusers") == ["jalcala"]
}

#[cfg(test)]
mod pruebas {
    use super::{con_directorio, es_la_esperada};

    #[test]
    fn include_apunta_a_la_copia() {
        assert_eq!(
            con_directorio(
                "Include /etc/ssh/sshd_config.d/*.conf\n#Include x\ninclude sshd_config.d/a /otro/b\nPort 22",
                "/run/t"
            ),
            "Include /run/t/*.conf\n#Include x\nInclude /run/t/a /otro/b\nPort 22\n"
        );
    }

    #[test]
    fn efectiva() {
        assert!(es_la_esperada(
            "port 22\npermitrootlogin no\nallowusers jalcala\n"
        ));
        for mala in [
            "permitrootlogin yes\nallowusers jalcala\n",
            "permitrootlogin no\n",
            "permitrootlogin no\nallowusers jalcala\nallowusers otro\n",
        ] {
            assert!(!es_la_esperada(mala), "{mala:?}");
        }
    }
}

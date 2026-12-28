//! Usuarios y grupos de `/etc/passwd` y `/etc/group`. Se leen en cada consulta: un cambio vale desde la siguiente.
//!
//! Los uid y gid los reparte sysusers en cada máquina, así que aquí todo se pide por nombre.

use std::{fs, io};

/// Un grupo de `/etc/group`.
#[derive(Debug, PartialEq, Eq)]
pub struct Grupo {
    /// Su número.
    pub gid: u32,
    /// Los usuarios declarados en él. Quien lo tiene como grupo principal no sale aquí.
    pub miembros: Vec<String>,
}

/// El uid de un usuario; `None` si no existe.
///
/// # Errors
///
/// Si no se puede leer `/etc/passwd`.
pub fn uid(usuario: &str) -> io::Result<Option<u32>> {
    Ok(uid_en(&leer("/etc/passwd")?, usuario))
}

/// Un grupo por su nombre; `None` si no existe.
///
/// # Errors
///
/// Si no se puede leer `/etc/group`.
pub fn grupo(nombre: &str) -> io::Result<Option<Grupo>> {
    Ok(grupo_en(&leer("/etc/group")?, nombre))
}

/// Un nombre que no sea UTF-8 no puede dejar fuera a todos los demás.
fn leer(ruta: &str) -> io::Result<String> {
    Ok(String::from_utf8_lossy(&fs::read(ruta)?).into_owned())
}

fn uid_en(passwd: &str, usuario: &str) -> Option<u32> {
    entrada(passwd, usuario)?.next()?.parse().ok()
}

fn grupo_en(group: &str, nombre: &str) -> Option<Grupo> {
    let mut campos = entrada(group, nombre)?;
    Some(Grupo {
        gid: campos.next()?.parse().ok()?,
        miembros: campos
            .next()?
            .split(',')
            .map(str::trim)
            .filter(|m| !m.is_empty())
            .map(String::from)
            .collect(),
    })
}

/// Los campos de la línea de `nombre`, a partir del tercero: los dos primeros son el nombre y la contraseña.
fn entrada<'a>(fichero: &'a str, nombre: &str) -> Option<impl Iterator<Item = &'a str> + use<'a>> {
    fichero.lines().find_map(|linea| {
        let mut campos = linea.split(':');
        (campos.next() == Some(nombre)).then(|| campos.skip(1))
    })
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn el_nombre_tiene_que_ser_exacto() {
        let passwd = "vor-viejo:x:1::/:/bin/sh\nvor:x:470:470::/:/bin/sh\nroto:x\n";
        assert_eq!(uid_en(passwd, "vor"), Some(470));
        assert_eq!(uid_en(passwd, "vo"), None);
        assert_eq!(uid_en(passwd, "roto"), None);
    }

    #[test]
    fn los_miembros_de_un_grupo() {
        let group = "lectura-vieja:x:9:otro\nlectura:x:10:vor,jalcala\nsolo:x:11:\n";
        let g = grupo_en(group, "lectura").expect("existe");
        assert_eq!(
            (g.gid, g.miembros),
            (10, vec!["vor".into(), "jalcala".into()])
        );
        assert_eq!(
            grupo_en(group, "solo").map(|g| g.miembros),
            Some(Vec::new())
        );
        assert_eq!(grupo_en(group, "nadie"), None);
    }
}

//! El paquete tar.gz (X1 punto 4). Se lee entero en memoria, con los mismos bytes cuya suma se verificó, y se valida
//! antes de escribir nada: solo ficheros regulares y directorios, con rutas relativas y sin `..`. Lo que se extrae es
//! exactamente lo que se validó.

use std::collections::HashSet;
use std::fs::{self, DirBuilder, File, OpenOptions};
use std::io::{self, Read, Write};
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt, PermissionsExt};
use std::path::{Component, Path, PathBuf};

use flate2::read::GzDecoder;

use crate::fallo::Fallo;

/// Tope de lo descomprimido: un paquete de Vanaheim ocupa unos MB, y el Pi tiene 1 GB de RAM.
const TOPE_BYTES: u64 = 256 * 1024 * 1024;
/// Tope de entradas del tar.
const TOPE_ENTRADAS: usize = 10_000;

/// Una entrada válida del paquete, con su ruta relativa ya normalizada.
#[derive(Debug, PartialEq, Eq)]
pub struct Entrada {
    /// Ruta relativa, sin `.` ni `..`.
    pub ruta: PathBuf,
    /// Directorio o fichero regular.
    pub tipo: Tipo,
}

/// Tipos de entrada admitidos.
#[derive(Debug, PartialEq, Eq)]
pub enum Tipo {
    /// Directorio (se crea con modo 0755).
    Directorio,
    /// Fichero regular con sus permisos (sin setuid, setgid ni sticky) y su contenido.
    Fichero {
        /// Permisos `rwx` del tar.
        modo: u32,
        /// Contenido.
        datos: Vec<u8>,
    },
}

/// Lee y valida el tar.gz. Cualquier cosa que no sea un tar.gz válido y seguro es `Fallo::Paquete` (código 4).
pub fn leer(tar_gz: &[u8]) -> Result<Vec<Entrada>, Fallo> {
    let mut crudo = Vec::new();
    GzDecoder::new(tar_gz)
        .take(TOPE_BYTES + 1)
        .read_to_end(&mut crudo)
        .map_err(|e| Fallo::Paquete(format!("el paquete no es un tar.gz válido: {e}")))?;
    if u64::try_from(crudo.len()).unwrap_or(u64::MAX) > TOPE_BYTES {
        return Err(Fallo::Paquete(format!(
            "el paquete descomprimido pasa de {TOPE_BYTES} bytes"
        )));
    }
    let mut archivo = tar::Archive::new(crudo.as_slice());
    let invalido = |e: io::Error| Fallo::Paquete(format!("el paquete no es un tar válido: {e}"));
    let mut entradas = Vec::new();
    let mut ficheros = HashSet::new();
    for entrada in archivo.entries().map_err(invalido)? {
        let mut entrada = entrada.map_err(invalido)?;
        let cruda = entrada.path().map_err(invalido)?.into_owned();
        let ruta = normalizar(&cruda).map_err(|motivo| {
            Fallo::Paquete(format!(
                "el paquete no es seguro: {} {motivo}",
                cruda.display()
            ))
        })?;
        let tipo_tar = entrada.header().entry_type();
        let tipo = if tipo_tar.is_dir() {
            Tipo::Directorio
        } else if tipo_tar.is_file() {
            // Sin setuid, setgid ni sticky, y sin escritura para grupo y otros: systemd ejecuta estos binarios.
            let modo = entrada.header().mode().map_err(invalido)? & 0o755;
            let mut datos = Vec::new();
            entrada.read_to_end(&mut datos).map_err(invalido)?;
            Tipo::Fichero { modo, datos }
        } else {
            return Err(Fallo::Paquete(format!(
                "el paquete no es seguro: {} es de un tipo no admitido ({:?}); solo se admiten ficheros regulares y \
                 directorios",
                cruda.display(),
                tipo_tar
            )));
        };
        let Some(ruta) = ruta else {
            if tipo == Tipo::Directorio {
                continue;
            }
            return Err(Fallo::Paquete(format!(
                "el paquete no es seguro: {} no tiene nombre",
                cruda.display()
            )));
        };
        if matches!(tipo, Tipo::Fichero { .. }) && !ficheros.insert(ruta.clone()) {
            return Err(Fallo::Paquete(format!(
                "el paquete no es seguro: {} aparece dos veces",
                ruta.display()
            )));
        }
        entradas.push(Entrada { ruta, tipo });
        if entradas.len() > TOPE_ENTRADAS {
            return Err(Fallo::Paquete(format!(
                "el paquete tiene más de {TOPE_ENTRADAS} entradas"
            )));
        }
    }
    let choca = |e: &Entrada| {
        e.ruta.ancestors().skip(1).any(|a| ficheros.contains(a))
            || (e.tipo == Tipo::Directorio && ficheros.contains(&e.ruta))
    };
    if let Some(e) = entradas.iter().find(|e| choca(e)) {
        return Err(Fallo::Paquete(format!(
            "el paquete no es seguro: {} choca con un fichero",
            e.ruta.display()
        )));
    }
    Ok(entradas)
}

/// Ruta relativa sin `.`; `None` si queda vacía (la raíz del paquete). Rechaza rutas absolutas y con `..`.
fn normalizar(ruta: &Path) -> Result<Option<PathBuf>, &'static str> {
    let mut res = PathBuf::new();
    for c in ruta.components() {
        match c {
            Component::Normal(parte) => res.push(parte),
            Component::CurDir => {}
            Component::ParentDir => return Err("tiene un componente '..'"),
            Component::RootDir | Component::Prefix(_) => return Err("es una ruta absoluta"),
        }
    }
    Ok((!res.as_os_str().is_empty()).then_some(res))
}

/// Escribe las entradas en `destino`, que no puede existir, y lo deja todo en disco (fsync) antes de volver.
pub fn extraer(entradas: &[Entrada], destino: &Path) -> io::Result<()> {
    DirBuilder::new().mode(0o755).create(destino)?;
    // mkdir(2) aplica la umask de quien lanza el instalador (027 o 077 en un sistema endurecido): los permisos se
    // fijan después, o las unidades, que no corren como root, no podrían entrar en el directorio de la versión.
    fs::set_permissions(destino, fs::Permissions::from_mode(0o755))?;
    for e in entradas {
        let ruta = destino.join(&e.ruta);
        match &e.tipo {
            Tipo::Directorio => crear_directorios(destino, &e.ruta)?,
            Tipo::Fichero { modo, datos } => {
                if let Some(padre) = e.ruta.parent() {
                    crear_directorios(destino, padre)?;
                }
                let mut f = OpenOptions::new()
                    .write(true)
                    .create_new(true)
                    .mode(*modo)
                    .open(&ruta)?;
                f.write_all(datos)?;
                f.set_permissions(fs::Permissions::from_mode(*modo))?;
                f.sync_all()?;
            }
        }
    }
    sincronizar_arbol(destino)
}

/// Crea `relativa` dentro de `destino`, componente a componente, cada directorio con modo 0755 sea cual sea la umask.
fn crear_directorios(destino: &Path, relativa: &Path) -> io::Result<()> {
    let mut ruta = destino.to_path_buf();
    for parte in relativa.components() {
        ruta.push(parte);
        match DirBuilder::new().mode(0o755).create(&ruta) {
            Ok(()) => {}
            Err(e)
                if e.kind() == io::ErrorKind::AlreadyExists
                    && fs::symlink_metadata(&ruta)?.is_dir() => {}
            Err(e) => return Err(e),
        }
        fs::set_permissions(&ruta, fs::Permissions::from_mode(0o755))?;
    }
    Ok(())
}

/// fsync de `dir` y de cada subdirectorio, para que las entradas nuevas sobrevivan a un corte de corriente.
fn sincronizar_arbol(dir: &Path) -> io::Result<()> {
    for e in fs::read_dir(dir)? {
        let e = e?;
        if e.file_type()?.is_dir() {
            sincronizar_arbol(&e.path())?;
        }
    }
    File::open(dir)?.sync_all()
}

#[cfg(test)]
mod pruebas {
    use super::{Entrada, Tipo, extraer, leer, normalizar};
    use crate::fallo::Fallo;
    use flate2::Compression;
    use flate2::write::GzEncoder;
    use std::io::Write;
    use std::path::{Path, PathBuf};
    use tar::{EntryType, Header};

    /// Cabecera GNU con el nombre escrito en crudo: `Header::set_path` se niega a escribir rutas peligrosas.
    fn cabecera(nombre: &str, tipo: EntryType, tam: u64, enlace: &str) -> Header {
        let mut h = Header::new_gnu();
        if let Some(g) = h.as_gnu_mut() {
            g.name.fill(0);
            g.name[..nombre.len()].copy_from_slice(nombre.as_bytes());
        }
        h.set_entry_type(tipo);
        h.set_size(tam);
        h.set_mode(if tipo == EntryType::Directory {
            0o755
        } else {
            0o4755
        });
        if !enlace.is_empty() {
            h.set_link_name(enlace).expect("nombre de enlace válido");
        }
        h.set_cksum();
        h
    }

    fn tar_gz(entradas: &[(&str, EntryType, &[u8], &str)]) -> Vec<u8> {
        let mut b = tar::Builder::new(Vec::new());
        for (nombre, tipo, datos, enlace) in entradas {
            let h = cabecera(nombre, *tipo, datos.len() as u64, enlace);
            b.append(&h, *datos).expect("entrada escrita");
        }
        let tar = b.into_inner().expect("tar terminado");
        let mut gz = GzEncoder::new(Vec::new(), Compression::default());
        gz.write_all(&tar).expect("gzip escrito");
        gz.finish().expect("gzip terminado")
    }

    fn rechaza(entradas: &[(&str, EntryType, &[u8], &str)]) -> bool {
        matches!(leer(&tar_gz(entradas)), Err(Fallo::Paquete(m)) if m.contains("paquete"))
    }

    const DIR: EntryType = EntryType::Directory;
    const REG: EntryType = EntryType::Regular;

    #[test]
    fn paquete_normal() {
        let e = leer(&tar_gz(&[
            ("bin/", DIR, b"", ""),
            ("./bin/uno", REG, b"#!/bin/sh\n", ""),
            ("deploy/", DIR, b"", ""),
        ]))
        .expect("paquete válido");
        assert_eq!(
            e,
            vec![
                Entrada {
                    ruta: PathBuf::from("bin"),
                    tipo: Tipo::Directorio
                },
                Entrada {
                    ruta: PathBuf::from("bin/uno"),
                    tipo: Tipo::Fichero {
                        modo: 0o755,
                        datos: b"#!/bin/sh\n".to_vec()
                    }
                },
                Entrada {
                    ruta: PathBuf::from("deploy"),
                    tipo: Tipo::Directorio
                },
            ]
        );
    }

    #[test]
    fn rechaza_lo_inseguro() {
        assert!(rechaza(&[("bin/../../fuga", REG, b"x", "")]));
        assert!(rechaza(&[("/tmp/fuga", REG, b"x", "")]));
        assert!(rechaza(&[(
            "bin/enlace",
            EntryType::Symlink,
            b"",
            "/etc/passwd"
        )]));
        assert!(rechaza(&[("bin/enlace", EntryType::Symlink, b"", "uno")]));
        assert!(rechaza(&[(
            "bin/duro",
            EntryType::Link,
            b"",
            "/etc/passwd"
        )]));
        assert!(rechaza(&[("bin/fifo", EntryType::Fifo, b"", "")]));
        assert!(rechaza(&[("bin/dev", EntryType::Char, b"", "")]));
        assert!(rechaza(&[("bin/dev", EntryType::Block, b"", "")]));
        assert!(rechaza(&[
            ("bin/uno", REG, b"a", ""),
            ("bin/uno", REG, b"b", "")
        ]));
        assert!(rechaza(&[
            ("bin/uno", REG, b"a", ""),
            ("bin/uno/dos", REG, b"b", "")
        ]));
        assert!(rechaza(&[
            ("bin/uno", REG, b"a", ""),
            ("bin/uno/", DIR, b"", "")
        ]));
        assert!(rechaza(&[("./", REG, b"a", "")]));
    }

    #[test]
    fn rechaza_lo_que_no_es_tar_gz() {
        assert!(matches!(
            leer(b"esto no es un tar.gz\n"),
            Err(Fallo::Paquete(_))
        ));
        let mut gz = GzEncoder::new(Vec::new(), Compression::default());
        gz.write_all(&[7u8; 1024]).expect("gzip escrito");
        assert!(matches!(
            leer(&gz.finish().expect("gzip terminado")),
            Err(Fallo::Paquete(_))
        ));
    }

    /// Los permisos no dependen de la umask: `cargo test` se lanza también con `umask 077` (revisión del PR #15).
    #[test]
    fn extrae_con_permisos_fijos() {
        use std::os::unix::fs::PermissionsExt;
        let modo = |p: &Path| {
            std::fs::metadata(p)
                .map(|m| m.permissions().mode() & 0o7777)
                .expect("metadatos")
        };
        let destino = std::env::temp_dir().join(format!("instalar-prueba-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&destino);
        let entradas = vec![
            // Sin entrada para bin/: el directorio padre se crea implícitamente.
            Entrada {
                ruta: PathBuf::from("bin/uno"),
                tipo: Tipo::Fichero {
                    modo: 0o755,
                    datos: b"x".to_vec(),
                },
            },
            Entrada {
                ruta: PathBuf::from("deploy/a/b"),
                tipo: Tipo::Directorio,
            },
            Entrada {
                ruta: PathBuf::from("deploy/a/b/c.conf"),
                tipo: Tipo::Fichero {
                    modo: 0o644,
                    datos: b"y".to_vec(),
                },
            },
        ];
        extraer(&entradas, &destino).expect("extracción");
        let vistos: Vec<u32> = ["", "bin", "deploy", "deploy/a", "deploy/a/b"]
            .iter()
            .map(|d| modo(&destino.join(d)))
            .collect();
        assert_eq!(vistos, vec![0o755; 5]);
        assert_eq!(modo(&destino.join("bin/uno")), 0o755);
        assert_eq!(modo(&destino.join("deploy/a/b/c.conf")), 0o644);
        assert!(
            extraer(&entradas, &destino).is_err(),
            "el destino no puede existir"
        );
        std::fs::remove_dir_all(&destino).expect("limpieza");
    }

    #[test]
    fn normaliza_rutas() {
        assert_eq!(
            normalizar(Path::new("./bin/./uno")),
            Ok(Some(PathBuf::from("bin/uno")))
        );
        assert_eq!(normalizar(Path::new("./")), Ok(None));
        assert!(normalizar(Path::new("bin/../x")).is_err());
        assert!(normalizar(Path::new("/x")).is_err());
    }
}

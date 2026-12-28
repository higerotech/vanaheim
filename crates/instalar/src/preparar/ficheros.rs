//! Escritura de ficheros de configuración: siempre entera o nada, y con copia previa en `/root/respaldos-config/`.

use std::ffi::OsString;
use std::fs::{self, DirBuilder, File, Permissions};
use std::io::{self, Write};
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt, chown};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

use crate::fallo::Fallo;

/// Dónde van las copias: nunca dentro de un directorio `*.d`, donde el servicio las leería.
const RESPALDOS: &str = "/root/respaldos-config";

/// Modo y dueño de un fichero.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Permisos {
    /// Los 12 bits de modo.
    pub modo: u32,
    /// Usuario.
    pub uid: u32,
    /// Grupo.
    pub gid: u32,
}

impl Permisos {
    /// Los de un fichero de configuración: de root y legible.
    pub const CONFIGURACION: Permisos = Permisos {
        modo: 0o644,
        uid: 0,
        gid: 0,
    };

    fn de(m: &fs::Metadata) -> Permisos {
        Permisos {
            modo: m.mode() & 0o7777,
            uid: m.uid(),
            gid: m.gid(),
        }
    }
}

/// Contenido y permisos de un fichero, o `None` si no existe.
pub fn leer(ruta: &Path) -> Result<Option<(Vec<u8>, Permisos)>, Fallo> {
    let error = |e: &io::Error| Fallo::es(&format!("no se pudo leer {}", ruta.display()), e);
    match fs::read(ruta) {
        Ok(datos) => {
            let m = fs::metadata(ruta).map_err(|e| error(&e))?;
            Ok(Some((datos, Permisos::de(&m))))
        }
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(error(&e)),
    }
}

/// Texto de un fichero, o `None` si no existe.
pub fn leer_texto(ruta: &Path) -> Result<Option<String>, Fallo> {
    match leer(ruta)? {
        Some((datos, _)) => String::from_utf8(datos)
            .map(Some)
            .map_err(|_| Fallo::Otro(format!("{} no es texto UTF-8", ruta.display()))),
        None => Ok(None),
    }
}

/// Copias de esta ejecución: un directorio con la fecha, que solo se crea si hay algo que copiar.
pub struct Respaldos {
    dir: Option<PathBuf>,
}

impl Respaldos {
    /// Todavía sin copias.
    pub fn nuevo() -> Respaldos {
        Respaldos { dir: None }
    }

    /// Guarda una copia de `ruta`, si existe, con su ruta completa dentro del directorio de esta ejecución. Las copias
    /// son 0600 en directorios 0700: entre ellas está `/etc/shadow`.
    pub fn guardar(&mut self, ruta: &Path) -> Result<(), Fallo> {
        let Some((datos, _)) = leer(ruta)? else {
            return Ok(());
        };
        let dir = match &self.dir {
            Some(d) => d.clone(),
            None => {
                let segundos = SystemTime::now()
                    .duration_since(UNIX_EPOCH)
                    .map_or(0, |d| d.as_secs());
                let d = Path::new(RESPALDOS).join(format!(
                    "{}-{}",
                    fecha(segundos),
                    std::process::id()
                ));
                self.dir.insert(d).clone()
            }
        };
        let destino = dir.join(ruta.strip_prefix("/").unwrap_or(ruta));
        if let Some(padre) = destino.parent() {
            DirBuilder::new()
                .recursive(true)
                .mode(0o700)
                .create(padre)
                .map_err(|e| Fallo::es(&format!("no se pudo crear {}", padre.display()), &e))?;
        }
        escribir(
            &destino,
            &datos,
            Permisos {
                modo: 0o600,
                uid: 0,
                gid: 0,
            },
        )
    }
}

/// `AAAAMMDDTHHMMSSZ` de unos segundos desde 1970 (algoritmo civil_from_days de Howard Hinnant).
fn fecha(segundos: u64) -> String {
    let (dias, resto) = (segundos / 86_400, segundos % 86_400);
    let z = dias + 719_468;
    let era = z / 146_097;
    let doe = z % 146_097;
    let yoe = (doe - doe / 1_460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let dia = doy - (153 * mp + 2) / 5 + 1;
    let mes = if mp < 10 { mp + 3 } else { mp - 9 };
    let anio = yoe + era * 400 + u64::from(mes <= 2);
    format!(
        "{anio:04}{mes:02}{dia:02}T{:02}{:02}{:02}Z",
        resto / 3_600,
        resto % 3_600 / 60,
        resto % 60
    )
}

/// Escribe `ruta` entera o nada: temporal al lado, fsync y `rename(2)`. Tras un corte de luz queda el contenido viejo
/// o el nuevo, salvo en la partición de arranque: en FAT el renombrado no es atómico y queda una ventana mínima. El temporal empieza por `.` y no acaba en `.conf`: ningún servicio lo lee.
pub fn escribir(ruta: &Path, datos: &[u8], permisos: Permisos) -> Result<(), Fallo> {
    let mut nombre = OsString::from(".");
    nombre.push(ruta.file_name().unwrap_or_default());
    nombre.push(format!(".tmp-{}", std::process::id()));
    let temporal = ruta.with_file_name(nombre);
    let resultado = (|| {
        let _ = fs::remove_file(&temporal);
        let mut f = File::options()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&temporal)?;
        f.write_all(datos)?;
        // En la partición de arranque (FAT) todos los ficheros tienen ya el mismo modo y dueño, y cambiarlos falla.
        let puestos = Permisos::de(&f.metadata()?);
        if (puestos.uid, puestos.gid) != (permisos.uid, permisos.gid) {
            chown(&temporal, Some(permisos.uid), Some(permisos.gid))?;
        }
        if puestos.modo != permisos.modo {
            f.set_permissions(Permissions::from_mode(permisos.modo))?;
        }
        f.sync_all()?;
        fs::rename(&temporal, ruta)
    })();
    resultado.map_err(|e| {
        let _ = fs::remove_file(&temporal);
        Fallo::es(&format!("no se pudo escribir {}", ruta.display()), &e)
    })?;
    sincronizar_padre(ruta)
}

/// Deja `ruta` con ese contenido y esos permisos. Si ya estaba así no la toca y devuelve `false`; si cambia, guarda
/// antes una copia.
pub fn poner(
    ruta: &Path,
    datos: &[u8],
    permisos: Permisos,
    respaldos: &mut Respaldos,
) -> Result<bool, Fallo> {
    if esta(ruta, datos, permisos)? {
        return Ok(false);
    }
    respaldos.guardar(ruta)?;
    escribir(ruta, datos, permisos)?;
    Ok(true)
}

/// Si `ruta` ya tiene ese contenido y esos permisos.
pub fn esta(ruta: &Path, datos: &[u8], permisos: Permisos) -> Result<bool, Fallo> {
    Ok(leer(ruta)?.is_some_and(|(d, p)| d == datos && p == permisos))
}

/// Borra un fichero, si existe.
pub fn quitar(ruta: &Path) -> Result<(), Fallo> {
    match fs::remove_file(ruta) {
        Ok(()) => sincronizar_padre(ruta),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(Fallo::es(
            &format!("no se pudo quitar {}", ruta.display()),
            &e,
        )),
    }
}

/// Crea el directorio si no existe, con ese modo aunque la umask sea otra. Su padre ya tiene que existir.
pub fn crear_dir(dir: &Path, modo: u32) -> Result<(), Fallo> {
    let error = |e: &io::Error| Fallo::es(&format!("no se pudo crear {}", dir.display()), e);
    match fs::create_dir(dir) {
        Ok(()) => {
            fs::set_permissions(dir, Permissions::from_mode(modo)).map_err(|e| error(&e))?;
            sincronizar_padre(dir)
        }
        Err(e) if e.kind() == io::ErrorKind::AlreadyExists && dir.is_dir() => Ok(()),
        Err(e) => Err(error(&e)),
    }
}

/// fsync de un directorio: los renombrados y borrados de dentro sobreviven a un corte de luz.
pub fn sincronizar(dir: &Path) -> Result<(), Fallo> {
    File::open(dir)
        .and_then(|f| f.sync_all())
        .map_err(|e| Fallo::es(&format!("no se pudo sincronizar {}", dir.display()), &e))
}

fn sincronizar_padre(ruta: &Path) -> Result<(), Fallo> {
    ruta.parent().map_or(Ok(()), sincronizar)
}

#[cfg(test)]
mod pruebas {
    use super::fecha;

    #[test]
    fn fechas() {
        assert_eq!(fecha(0), "19700101T000000Z");
        assert_eq!(fecha(951_782_400), "20000229T000000Z");
        assert_eq!(fecha(1_798_252_279), "20261226T023119Z");
        assert_eq!(fecha(1_735_689_599), "20241231T235959Z");
    }
}

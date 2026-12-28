//! Abrir el socket: con sus permisos desde el primer momento y sin quitarle el sitio a nadie.

use std::fs::{self, Permissions};
use std::io::{self, ErrorKind};
use std::os::unix::fs::{FileTypeExt, MetadataExt, PermissionsExt, chown};
use std::os::unix::net::UnixListener;
use std::path::Path;
use std::time::Duration;

use ipc::cuentas;

use super::GRUPO;

const RUTA: &str = "/run/vanaheim/estado.sock";
/// Para saber si contesta alguien en un socket que ya estaba.
const PLAZO: Duration = Duration::from_secs(1);

/// El error es un motivo para el registro.
pub fn abrir() -> Result<UnixListener, String> {
    let ruta = Path::new(RUTA);
    let gid = cuentas::grupo(GRUPO)
        .map_err(|e| format!("no se pudo leer /etc/group: {e}"))?
        .ok_or_else(|| format!("no existe el grupo {GRUPO}"))?
        .gid;
    quitar_abandonado(ruta)?;
    let socket =
        UnixListener::bind(ruta).map_err(|e| format!("no se pudo abrir el socket: {e}"))?;
    // Nace sin permiso de escritura para el grupo ni para los demás (UMask=0027), así que hasta aquí nadie ha podido
    // conectar. El grupo va antes que el modo: al revés, por un momento entraría el grupo equivocado.
    chown(ruta, None, Some(gid))
        .and_then(|()| fs::set_permissions(ruta, Permissions::from_mode(0o660)))
        .map_err(|e| {
            let _ = fs::remove_file(ruta);
            format!("no se pudo dar el socket al grupo {GRUPO}: {e}")
        })?;
    Ok(socket)
}

/// Quita el socket que dejó un `vanaheimd` anterior. Lo que sea de otro, o no sea un socket, o conteste, no se toca.
fn quitar_abandonado(ruta: &Path) -> Result<(), String> {
    let hay = match fs::symlink_metadata(ruta) {
        Ok(hay) => hay,
        Err(e) if e.kind() == ErrorKind::NotFound => return Ok(()),
        Err(e) => return Err(format!("no se pudo mirar el socket: {e}")),
    };
    if !hay.file_type().is_socket() {
        return Err("en su sitio hay algo que no es un socket".into());
    }
    if hay.uid() != rustix::process::geteuid().as_raw() {
        return Err("el socket que hay es de otro usuario".into());
    }
    match ipc::conectar(ruta, PLAZO).map_err(|e: io::Error| e.kind()) {
        Err(ErrorKind::ConnectionRefused) => {
            fs::remove_file(ruta).map_err(|e| format!("no se pudo quitar el socket anterior: {e}"))
        }
        _ => Err("el socket lo tiene otro proceso".into()),
    }
}

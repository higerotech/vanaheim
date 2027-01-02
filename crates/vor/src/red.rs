//! La conexión con `vanaheimd` (ADR-0002, punto 5). Vör solo se suscribe; todo lo demás lo recibe.

use std::io::{self, ErrorKind};
use std::path::Path;
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

use ipc::Conexion;
use time::OffsetDateTime;

use crate::comun::{COMUN, VIGENCIA};
use crate::estado;

const SOCKET: &str = "/run/vanaheim/estado.sock";
const USUARIO: &str = "vanaheim";
const SUSCRIBIR: &[u8] = br#"{"v":1,"tipo":"suscribir"}"#;
/// De un intento de conexión al siguiente, también si el servidor contesta y cierra.
const REINTENTO: Duration = Duration::from_secs(5);

/// Mantiene una conexión abierta. No termina.
pub fn escuchar() {
    loop {
        let inicio = Instant::now();
        let Err(e) = conexion();
        COMUN.anotar(|v| v.corte = Some(motivo(&e)));
        thread::sleep(REINTENTO.saturating_sub(inicio.elapsed()));
    }
}

/// Recibe hasta que la conexión falla o lleva [`VIGENCIA`] sin traer un mensaje legible.
fn conexion() -> io::Result<std::convert::Infallible> {
    let mut conexion = Conexion::abrir(Path::new(SOCKET), USUARIO)?;
    conexion.enviar(SUSCRIBIR)?;
    let mut limite = Instant::now() + VIGENCIA;
    loop {
        let plazo = limite.saturating_duration_since(Instant::now());
        let datos = conexion.recibir(plazo).inspect_err(|e| {
            // Uno que no cabe tampoco se puede leer.
            if e.kind() == ErrorKind::InvalidData {
                COMUN.anotar(|v| v.ilegible = true);
            }
        })?;
        let Some(mensaje) = estado::leer(&datos) else {
            COMUN.anotar(|v| v.ilegible = true);
            continue;
        };
        let ahora = Instant::now();
        limite = ahora + VIGENCIA;
        COMUN.anotar(|v| {
            v.ultimo = Some((Arc::new(mensaje), ahora));
            // Sin zona horaria, la UTC.
            v.hora = OffsetDateTime::now_local().unwrap_or_else(|_| OffsetDateTime::now_utc());
            v.ilegible = false;
            v.corte = None;
        });
    }
}

/// La causa de que no haya conexión, para quien mira la pantalla.
fn motivo(e: &io::Error) -> String {
    match e.kind() {
        ErrorKind::NotFound | ErrorKind::ConnectionRefused => "vanaheimd no está en marcha".into(),
        ErrorKind::TimedOut => "vanaheimd no contesta".into(),
        ErrorKind::UnexpectedEof => "vanaheimd cerró la conexión".into(),
        ErrorKind::InvalidData => "vanaheimd envió un mensaje demasiado grande".into(),
        // Sin código del sistema, el de `ipc`: al otro lado hay un usuario que no es el de vanaheimd.
        ErrorKind::PermissionDenied if e.raw_os_error().is_some() => {
            // Una sesión abierta antes de entrar en el grupo sigue sin él.
            "sin permiso para leer el estado; cierra la sesión y vuelve a entrar".into()
        }
        _ => e.to_string(),
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn sin_permiso_dice_que_hacer_y_cabe() {
        let texto = motivo(&io::Error::from_raw_os_error(nix::libc::EACCES));
        assert!(texto.contains("cierra la sesión"), "{texto}");
        // Con el espacio de delante, en 80 columnas.
        assert!(texto.chars().count() < 80, "{texto}");
    }
}

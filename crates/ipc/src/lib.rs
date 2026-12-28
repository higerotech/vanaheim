//! Lo que comparten los dos extremos de los sockets de `/run/vanaheim/` (ADR-0002, punto 2): los tamaños, quién está al
//! otro lado según el kernel, y la conexión de cliente. Los mensajes los define `ipc-v1.schema.json`.

pub mod cuentas;

mod conexion;

use std::io::{self, ErrorKind};
use std::os::unix::net::UnixStream;
use std::path::Path;
use std::time::Duration;

use rustix::net::{AddressFamily, SocketAddrUnix, SocketFlags, SocketType, sockopt};

pub use conexion::Conexion;

/// De un cliente a un servidor, con su salto de línea.
pub const PETICION_MAXIMA: usize = 8 * 1024;
/// De un servidor a un cliente, con su salto de línea.
pub const RESPUESTA_MAXIMA: usize = 512 * 1024;

/// Conecta con el socket de `ruta`. El plazo cuenta si el servidor existe pero no da abasto, y sirve también después,
/// para cada envío. Al agotarse, [`ErrorKind::TimedOut`].
///
/// # Errors
///
/// El del sistema: `NotFound` si no hay nada en `ruta`, `ConnectionRefused` si nadie escucha en ese socket.
pub fn conectar(ruta: &Path, plazo: Duration) -> io::Result<UnixStream> {
    let direccion = SocketAddrUnix::new(ruta)?;
    let socket = rustix::net::socket_with(
        AddressFamily::UNIX,
        SocketType::STREAM,
        SocketFlags::CLOEXEC,
        None,
    )?;
    let socket = UnixStream::from(socket);
    socket.set_write_timeout(Some(plazo))?;
    match rustix::net::connect(&socket, &direccion).map_err(io::Error::from) {
        Err(e) if e.kind() == ErrorKind::WouldBlock => Err(ErrorKind::TimedOut.into()),
        otro => otro.map(|()| socket),
    }
}

/// El uid del otro extremo, que da el kernel y nadie puede falsificar (`SO_PEERCRED`).
///
/// # Errors
///
/// El del sistema.
pub fn uid_del_otro(socket: &UnixStream) -> io::Result<u32> {
    Ok(sockopt::socket_peercred(socket)?.uid.as_raw())
}

//! El extremo cliente: el que usan Vör y `acciones`.

use std::io::{self, ErrorKind, Read, Write};
use std::net::Shutdown;
use std::os::unix::net::UnixStream;
use std::path::Path;
use std::time::{Duration, Instant};

use crate::{PETICION_MAXIMA, RESPUESTA_MAXIMA, conectar, cuentas, uid_del_otro};

/// Para conectar y para cada envío.
const PLAZO: Duration = Duration::from_secs(2);

/// Una conexión con un servidor que ya se ha comprobado quién es.
#[derive(Debug)]
pub struct Conexion {
    socket: UnixStream,
    /// Lo que ha llegado y aún no se ha entregado.
    recibido: Vec<u8>,
}

impl Conexion {
    /// Conecta y comprueba, antes de enviar nada, que el servidor corre con el usuario esperado: si el de verdad está
    /// caído, otro proceso puede haber puesto su propio socket en esa ruta (THR-027).
    ///
    /// # Errors
    ///
    /// `PermissionDenied` si es otro usuario; los de [`conectar`]; y otro cualquiera si `usuario` no existe.
    pub fn abrir(ruta: &Path, usuario: &str) -> io::Result<Self> {
        let esperado = cuentas::uid(usuario)?
            .ok_or_else(|| io::Error::other(format!("no existe el usuario {usuario}")))?;
        let socket = conectar(ruta, PLAZO)?;
        let uid = uid_del_otro(&socket)?;
        if uid != esperado {
            return Err(io::Error::new(
                ErrorKind::PermissionDenied,
                format!("el servidor corre con el uid {uid} y no con el de {usuario}"),
            ));
        }
        Ok(Self {
            socket,
            recibido: Vec::new(),
        })
    }

    /// Envía un mensaje y su salto de línea.
    ///
    /// # Errors
    ///
    /// `InvalidInput`, sin enviar nada, si no cabe en [`PETICION_MAXIMA`] o lleva un salto de línea. Con cualquier otro
    /// error la conexión queda cortada, porque el mensaje pudo salir a medias.
    pub fn enviar(&mut self, mensaje: &[u8]) -> io::Result<()> {
        if mensaje.len() >= PETICION_MAXIMA || mensaje.contains(&b'\n') {
            return Err(ErrorKind::InvalidInput.into());
        }
        self.socket
            .write_all(&[mensaje, b"\n"].concat())
            .inspect_err(|_| self.cortar())
    }

    /// El siguiente mensaje, sin su salto de línea. El plazo es para el mensaje entero; con cero se entrega solo lo que
    /// ya haya llegado.
    ///
    /// # Errors
    ///
    /// `TimedOut` si se agota el plazo: lo que llegó se conserva y se puede volver a llamar. `UnexpectedEof` si el
    /// servidor cerró. `InvalidData`, y la conexión queda cortada, si el mensaje no cabe en [`RESPUESTA_MAXIMA`].
    pub fn recibir(&mut self, plazo: Duration) -> io::Result<Vec<u8>> {
        let limite = Instant::now() + plazo;
        let mut bloque = [0; 16 * 1024];
        let mut mirado = 0;
        let mut ultima = false;
        loop {
            let nuevo = &self.recibido[mirado..];
            if let Some(i) = nuevo.iter().position(|b| *b == b'\n') {
                let resto = self.recibido.split_off(mirado + i + 1);
                let mut mensaje = std::mem::replace(&mut self.recibido, resto);
                mensaje.pop();
                if mensaje.len() < RESPUESTA_MAXIMA {
                    return Ok(mensaje);
                }
                self.cortar();
                return Err(ErrorKind::InvalidData.into());
            }
            mirado = self.recibido.len();
            if mirado >= RESPUESTA_MAXIMA {
                self.cortar();
                return Err(ErrorKind::InvalidData.into());
            }
            if ultima {
                return Err(ErrorKind::TimedOut.into());
            }
            // Agotado el plazo se mira una última vez, casi sin esperar: así, con cero, sale lo que ya estaba.
            let queda = limite.saturating_duration_since(Instant::now());
            ultima = queda.is_zero();
            self.socket
                .set_read_timeout(Some(queda.max(Duration::from_millis(1))))?;
            match self.socket.read(&mut bloque) {
                Ok(0) => return Err(ErrorKind::UnexpectedEof.into()),
                Ok(n) => self.recibido.extend(&bloque[..n]),
                Err(e) => match e.kind() {
                    ErrorKind::Interrupted | ErrorKind::WouldBlock | ErrorKind::TimedOut => {}
                    _ => return Err(e),
                },
            }
        }
    }

    /// Lo que quedara por entregar ya no vale: después de esto, `recibir` da `UnexpectedEof`.
    fn cortar(&mut self) {
        self.recibido.clear();
        let _ = self.socket.shutdown(Shutdown::Both);
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn pareja() -> (UnixStream, Conexion) {
        let (servidor, socket) = UnixStream::pair().expect("pareja");
        let recibido = Vec::new();
        (servidor, Conexion { socket, recibido })
    }

    #[test]
    fn un_mensaje_partido_no_se_pierde_al_agotarse_el_plazo() {
        let (mut servidor, mut c) = pareja();
        servidor.write_all(b"uno\ndo").expect("cabe");
        let mut recibir = || c.recibir(Duration::ZERO).map_err(|e| e.kind());
        assert_eq!(recibir(), Ok(b"uno".to_vec()));
        assert_eq!(recibir(), Err(ErrorKind::TimedOut));
        servidor.write_all(b"s\n").expect("cabe");
        assert_eq!(recibir(), Ok(b"dos".to_vec()));
        drop(servidor);
        assert_eq!(recibir(), Err(ErrorKind::UnexpectedEof));
    }

    #[test]
    fn lo_que_no_cabe_corta() {
        let (mut servidor, mut c) = pareja();
        let envio = std::thread::spawn(move || servidor.write_all(&[b'a'; RESPUESTA_MAXIMA + 1]));
        let mut recibir = || c.recibir(Duration::from_secs(5)).map_err(|e| e.kind());
        assert_eq!(recibir(), Err(ErrorKind::InvalidData));
        assert_eq!(recibir(), Err(ErrorKind::UnexpectedEof));
        // Puede haber terminado o haberse encontrado el corte.
        let _ = envio.join().expect("sin pánico");
    }
}

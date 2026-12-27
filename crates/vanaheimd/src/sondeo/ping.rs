//! Ping sin privilegios: un socket ICMP de datagramas, que el sistema permite según `net.ipv4.ping_group_range`.

use std::io::ErrorKind;
use std::net::{IpAddr, Ipv4Addr, UdpSocket};
use std::time::Instant;

use socket2::{Domain, Protocol, Socket, Type};

use super::{al_azar, queda};

/// Cabecera de una petición de eco, número de secuencia 1. El núcleo pone el identificador y la suma de comprobación.
const PETICION: [u8; 8] = [8, 0, 0, 0, 0, 0, 0, 1];

/// `Some` si `ip` contesta antes de `limite`. Lo que llega de otra máquina o de otro ping no cuenta, y se sigue esperando.
pub fn responde(ip: Ipv4Addr, limite: Instant) -> Option<()> {
    let socket: UdpSocket = Socket::new(Domain::IPV4, Type::DGRAM, Some(Protocol::ICMPV4))
        .ok()?
        .into();
    let marca = al_azar().to_be_bytes();
    socket.send_to(&[PETICION, marca].concat(), (ip, 0)).ok()?;
    let mut datos = [0; 64];
    loop {
        socket.set_read_timeout(Some(queda(limite)?)).ok()?;
        match socket.recv_from(&mut datos) {
            Ok((n, origen)) => {
                if origen.ip() == IpAddr::V4(ip) && es_respuesta(&datos[..n], marca) {
                    return Some(());
                }
            }
            Err(e) if e.kind() == ErrorKind::Interrupted => {}
            Err(_) => return None,
        }
    }
}

/// Una respuesta de eco (tipo 0, código 0) con la marca que se envió.
fn es_respuesta(datos: &[u8], marca: [u8; 8]) -> bool {
    datos.starts_with(&[0, 0]) && datos.get(8..) == Some(&marca)
}

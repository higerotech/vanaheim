//! `GET /metrics` en el puerto 9472, para Prometheus (docs/02-design/contratos/metricas.md). El cortafuegos del Pi solo
//! deja entrar a midgard. No lleva direcciones ni nada del token.

mod texto;

use std::io::{self, ErrorKind, Read, Write};
use std::net::{Ipv4Addr, Shutdown, TcpListener, TcpStream};
use std::thread;
use std::time::{Duration, Instant};

use crate::{Comun, registrar};

const PUERTO: u16 = 9472;
/// Entre intentos de abrir el puerto, si lo tiene otro proceso.
const REINTENTO: Duration = Duration::from_secs(5);
/// Cuántos clientes se atienden a la vez. Quien conecta y calla ocupa uno hasta que se le acaba el plazo.
const CLIENTES: usize = 16;
/// Para recibir la petición entera, y otro tanto para enviar la respuesta.
const PLAZO: Duration = Duration::from_secs(2);
/// Una petición de Prometheus no llega a 1 KB.
const PETICION_MAXIMA: usize = 8 * 1024;

/// Sirve para siempre. Si el puerto está ocupado, lo reintenta; el sondeo sigue mientras tanto.
pub fn servicio(comun: &Comun) -> ! {
    let mut avisado = false;
    let puerto = loop {
        match TcpListener::bind((Ipv4Addr::UNSPECIFIED, PUERTO)) {
            Ok(p) => break p,
            Err(e) => {
                if !avisado {
                    registrar(&format!(
                        "metricas: estado=sin_puerto · no se pudo abrir el {PUERTO}: {e}"
                    ));
                    avisado = true;
                }
                thread::sleep(REINTENTO);
            }
        }
    };
    registrar("metricas: estado=escuchando");
    thread::scope(|s| {
        for _ in 1..CLIENTES {
            s.spawn(|| aceptar(&puerto, comun));
        }
        aceptar(&puerto, comun)
    })
}

fn aceptar(puerto: &TcpListener, comun: &Comun) -> ! {
    loop {
        match puerto.accept() {
            // Que un cliente se vaya a medias no importa a nadie más.
            Ok((cliente, _)) => drop(atender(cliente, comun)),
            Err(_) => thread::sleep(Duration::from_millis(100)),
        }
    }
}

/// Una petición por conexión.
fn atender(mut cliente: TcpStream, comun: &Comun) -> io::Result<()> {
    let peticion = recibir(&mut cliente)?;
    let (codigo, cuerpo) = match ruta(&peticion) {
        Ok("/metrics") => ("200 OK", texto::metricas(comun)),
        Ok(_) => ("404 Not Found", String::new()),
        Err(codigo) => (codigo, String::new()),
    };
    let respuesta = format!(
        "HTTP/1.1 {codigo}\r\nContent-Type: text/plain; version=0.0.4; charset=utf-8\r\n\
         Content-Length: {}\r\nConnection: close\r\n\r\n{cuerpo}",
        cuerpo.len()
    );
    cliente.set_write_timeout(Some(PLAZO))?;
    cliente.write_all(respuesta.as_bytes())?;
    cliente.shutdown(Shutdown::Write)
}

/// Lee hasta la línea en blanco que cierra las cabeceras, con un tope de tiempo y otro de tamaño.
fn recibir(cliente: &mut TcpStream) -> io::Result<Vec<u8>> {
    let limite = Instant::now() + PLAZO;
    let mut peticion = Vec::new();
    let mut bloque = [0; 1024];
    while !peticion.windows(4).any(|w| w == b"\r\n\r\n") {
        let queda = limite.saturating_duration_since(Instant::now());
        if queda.is_zero() || peticion.len() >= PETICION_MAXIMA {
            return Err(ErrorKind::InvalidData.into());
        }
        cliente.set_read_timeout(Some(queda))?;
        match cliente.read(&mut bloque) {
            Ok(0) => return Err(ErrorKind::UnexpectedEof.into()),
            Ok(n) => peticion.extend(&bloque[..n]),
            Err(e) if e.kind() == ErrorKind::Interrupted => {}
            Err(e) => return Err(e),
        }
    }
    Ok(peticion)
}

/// La ruta de un `GET`, sin sus parámetros, o el código de error.
fn ruta(peticion: &[u8]) -> Result<&str, &'static str> {
    const MAL: &str = "400 Bad Request";
    let linea = peticion.split(|b| *b == b'\r').next().unwrap_or_default();
    let linea = std::str::from_utf8(linea).map_err(|_| MAL)?;
    match *linea.split(' ').collect::<Vec<_>>() {
        ["GET", ruta, "HTTP/1.1" | "HTTP/1.0"] => Ok(ruta.split('?').next().unwrap_or(ruta)),
        [_, _, "HTTP/1.1" | "HTTP/1.0"] => Err("405 Method Not Allowed"),
        _ => Err(MAL),
    }
}

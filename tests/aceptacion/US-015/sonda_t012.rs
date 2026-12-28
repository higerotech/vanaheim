//! Sonda de T-012 (HIG-287): usa el crate `ipc` como lo haría Vör y enseña lo que devuelve.
//!
//! La compila `apoyo_t012.py` en Docker, como crate temporal fuera del workspace. No contiene ningún oráculo.
//!
//! Uso: `sonda-t012 <socket> <usuario del servidor>`, con una orden por línea en la entrada estándar:
//!   E <texto>    enviar ese texto
//!   N <n>        enviar n letras
//!   L            enviar un texto con un salto de línea en medio
//!   R <ms>       recibir, con ese plazo; enseña el tamaño y la suma FNV-1a de lo recibido
//!   V <ms>       recibir y enseñar el contenido
//!   M            como V, con el plazo más largo que existe
//!   S <ms>       esperar, con la conexión en la mano
//! Por cada orden, y antes por la conexión, una línea: `<orden> <ms que tardó> <resultado>`.

use std::io::{self, BufRead, Write};
use std::path::Path;
use std::thread::sleep;
use std::time::{Duration, Instant};

use ipc::Conexion;

fn suma(datos: &[u8]) -> u64 {
    datos.iter().fold(0xcbf2_9ce4_8422_2325, |h, b| {
        (h ^ u64::from(*b)).wrapping_mul(0x0100_0000_01b3)
    })
}

fn ensenar(orden: &str, inicio: Instant, resultado: io::Result<Vec<u8>>) {
    let mut salida = io::stdout().lock();
    write!(salida, "{orden} {} ", inicio.elapsed().as_millis()).expect("salida");
    match resultado {
        Ok(datos) => salida.write_all(&datos).expect("salida"),
        Err(e) => write!(salida, "error {:?}", e.kind()).expect("salida"),
    }
    writeln!(salida).expect("salida");
    salida.flush().expect("salida");
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let inicio = Instant::now();
    let abierta: io::Result<Conexion> = Conexion::abrir(Path::new(&args[1]), &args[2]);
    let mut conexion = match abierta {
        Ok(c) => {
            ensenar("A", inicio, Ok(b"ok".to_vec()));
            Some(c)
        }
        Err(e) => {
            ensenar("A", inicio, Err(e));
            None
        }
    };
    for linea in io::stdin().lock().lines() {
        let linea = linea.expect("entrada");
        let (orden, valor) = linea.split_once(' ').unwrap_or((&linea, ""));
        let ms = || Duration::from_millis(valor.parse().expect("ms"));
        let inicio = Instant::now();
        if orden == "S" {
            sleep(ms());
            continue;
        }
        let Some(c) = conexion.as_mut() else { continue };
        let resultado: io::Result<Vec<u8>> = match orden {
            "E" => c.enviar(valor.as_bytes()).map(|()| b"ok".to_vec()),
            "N" => c
                .enviar(&vec![b'x'; valor.parse().expect("n")])
                .map(|()| b"ok".to_vec()),
            "L" => c.enviar(b"{\"v\":1}\n{\"v\":1}").map(|()| b"ok".to_vec()),
            "R" => c
                .recibir(ms())
                .map(|m| format!("{} {:016x}", m.len(), suma(&m)).into_bytes()),
            "V" => c.recibir(ms()),
            "M" => c.recibir(Duration::MAX),
            otra => panic!("orden que la sonda no conoce: {otra}"),
        };
        ensenar(orden, inicio, resultado);
    }
}

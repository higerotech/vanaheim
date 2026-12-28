//! El mensaje `estado` de `ipc-v1.schema.json`. Se escribe directamente en el socket: con dieciséis sesiones, una copia
//! del resumen para cada una no cabría bien en los 30 MB del servicio.

use std::io::{self, BufWriter, ErrorKind, Write};
use std::os::unix::net::UnixStream;
use std::time::{Duration, Instant};

use dominio::sondeo::Estado;
use ipc::RESPUESTA_MAXIMA;
use serde::ser::{Serialize, SerializeMap, Serializer};
use serde_json::json;

use crate::resumen::Informe;
use crate::sondeo::Medida;
use crate::{Comun, bloquear};

/// Para que el cliente lea el mensaje entero.
const PLAZO: Duration = Duration::from_secs(5);
/// Lo que cabe de una vez en la cola de envío (`COLA`). Con más, el kernel esperaría por partes, cada una con su plazo.
const TROZO: usize = 2048;

struct Mensaje {
    informe: Informe,
    sondeo: Vec<Medida>,
}

impl Serialize for Mensaje {
    fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> {
        let sondeo: Vec<_> = self
            .sondeo
            .iter()
            .map(|m| {
                json!({
                    "destino": m.destino,
                    "estado": estado(m),
                    "latencia_ms": m.latencia.map(|l| l.as_secs_f64() * 1000.0),
                    "ultimo_contacto_s": m.ultimo_contacto.map(|c| c.as_secs()),
                })
            })
            .collect();
        let mut m = s.serialize_map(None)?;
        m.serialize_entry("v", &1)?;
        m.serialize_entry("tipo", "estado")?;
        m.serialize_entry("version", env!("CARGO_PKG_VERSION"))?;
        m.serialize_entry("hlidskjalf", &self.informe)?;
        if self.informe.omitido {
            m.serialize_entry("resumen_omitido", &true)?;
        }
        m.serialize_entry("sondeo", &sondeo)?;
        m.end()
    }
}

const fn estado(m: &Medida) -> &'static str {
    match m.estado {
        _ if !m.configurado => "sin_configurar",
        Estado::Desconocido => "desconocido",
        Estado::Arriba => "arriba",
        Estado::Caido => "caido",
    }
}

/// Envía lo que se sabe en este instante.
pub fn enviar(cliente: &UnixStream, comun: &Comun) -> io::Result<()> {
    let ahora = comun.ahora();
    let mut mensaje = Mensaje {
        informe: bloquear(&comun.resumen).informe(ahora),
        sondeo: bloquear(&comun.sondeo).medidas(ahora).collect(),
    };
    let mut tamano = Contador(1); // el salto de línea
    serde_json::to_writer(&mut tamano, &mensaje)?;
    mensaje.informe.omitido = tamano.0 > RESPUESTA_MAXIMA;

    let mut salida = BufWriter::with_capacity(
        TROZO,
        Salida {
            cliente,
            limite: Instant::now() + PLAZO,
        },
    );
    serde_json::to_writer(&mut salida, &mensaje)?;
    salida.write_all(b"\n")?;
    salida.flush()
}

/// Cuenta lo que se escribiría.
struct Contador(usize);

impl Write for Contador {
    fn write(&mut self, datos: &[u8]) -> io::Result<usize> {
        self.0 += datos.len();
        Ok(datos.len())
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

/// El socket, con un plazo para todo el mensaje y no para cada envío.
struct Salida<'a> {
    cliente: &'a UnixStream,
    limite: Instant,
}

impl Write for Salida<'_> {
    fn write(&mut self, datos: &[u8]) -> io::Result<usize> {
        let queda = self.limite.saturating_duration_since(Instant::now());
        if queda.is_zero() {
            return Err(ErrorKind::TimedOut.into());
        }
        self.cliente.set_write_timeout(Some(queda))?;
        self.cliente.write(&datos[..datos.len().min(TROZO)])
    }

    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

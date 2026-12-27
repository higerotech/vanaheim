//! Cliente del resumen v2 de Hlidskjalf (T-010; las reglas están en ADR-0006, punto 6).

mod esquema;
mod informe;
mod lectura;
mod peticion;
mod texto;

use std::io::{self, Write};
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};

use dominio::estado::{Cabecera, Fallo, Seguimiento};

use crate::configuracion;
use lectura::Resumen;

/// De inicio a inicio de cada petición.
const CICLO: Duration = Duration::from_secs(5);

/// Por qué no hay resumen. El detalle es para una persona y nunca lleva nada que venga de la respuesta.
struct Falla {
    fallo: Fallo,
    detalle: String,
}

impl Falla {
    fn nueva(fallo: Fallo, detalle: impl Into<String>) -> Self {
        Self {
            fallo,
            detalle: detalle.into(),
        }
    }
}

/// Una petición completa, con la dirección y el token que haya ahora mismo en los ficheros.
fn consultar() -> Result<Resumen, Falla> {
    let direccion =
        configuracion::direccion().map_err(|d| Falla::nueva(Fallo::SinConfigurar, d))?;
    let token = configuracion::token().map_err(|d| Falla::nueva(Fallo::TokenInvalido, d))?;
    let cuerpo = peticion::pedir(&direccion, &token)?;
    lectura::leer(&cuerpo, &token).ok_or_else(|| {
        Falla::nueva(
            Fallo::Ilegible,
            "la respuesta no es un objeto JSON que se pueda leer",
        )
    })
}

/// `vanaheimd --resumen`.
pub fn una_vez() -> ExitCode {
    let resultado = consultar();
    let escrito = writeln!(io::stdout(), "{:#}", informe::json(&resultado));
    if resultado.is_ok() && escrito.is_ok() {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}

/// El servicio. No termina: sin configuración o sin Nornas sigue en marcha y lo dice.
pub fn servicio() -> ! {
    let origen = Instant::now();
    let mut seguimiento = Seguimiento::nuevo();
    let mut registrado = None;
    loop {
        let inicio = Instant::now();
        let detalle = match consultar() {
            Ok(r) => {
                seguimiento.recibir(origen.elapsed(), r.generado, r.estado);
                None
            }
            Err(f) => {
                seguimiento.fallar(f.fallo);
                Some(f)
            }
        };
        let cabecera = seguimiento.cabecera(origen.elapsed());
        // Solo los cambios, para no gastar la SD.
        let actual = (cabecera.estado, cabecera.fallo);
        if registrado != Some(actual) {
            registrar(&cabecera, detalle.as_ref());
            registrado = Some(actual);
        }
        thread::sleep(CICLO.saturating_sub(inicio.elapsed()));
    }
}

/// Una línea en stderr, que systemd lleva al journal. Que no se pueda escribir no para el servicio.
fn registrar(cabecera: &Cabecera, falla: Option<&Falla>) {
    let linea = informe::linea(cabecera, falla);
    let _ = writeln!(io::stderr(), "{linea}");
}

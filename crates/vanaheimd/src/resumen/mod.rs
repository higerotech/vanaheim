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

use dominio::estado::Fallo;

use crate::configuracion::{self, Conf};
use crate::{Comun, bloquear, registrar};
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
    let direccion = Conf::leer()
        .resumen()
        .map_err(|d| Falla::nueva(Fallo::SinConfigurar, d))?;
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

/// Pide el resumen para siempre: sin configuración o sin Nornas sigue en marcha y lo dice.
pub fn servicio(comun: &Comun) -> ! {
    let mut registrado = None;
    loop {
        let inicio = Instant::now();
        let resultado = consultar();
        let mut seguimiento = bloquear(&comun.resumen);
        match &resultado {
            Ok(r) => seguimiento.recibir(comun.ahora(), r.generado, r.estado),
            Err(f) => seguimiento.fallar(f.fallo),
        }
        let cabecera = seguimiento.cabecera(comun.ahora());
        drop(seguimiento);
        // Solo los cambios, para no gastar la SD.
        let actual = (cabecera.estado, cabecera.fallo);
        if registrado != Some(actual) {
            registrar(&informe::linea(&cabecera, resultado.as_ref().err()));
            registrado = Some(actual);
        }
        thread::sleep(CICLO.saturating_sub(inicio.elapsed()));
    }
}

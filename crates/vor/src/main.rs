//! `vor`: el estado de la casa en una terminal (ADR-0002, punto 5). Solo lee: enseña lo que `vanaheimd` envía por
//! `estado.sock` y ninguna tecla cambia nada fuera de su pantalla (AC-107).
//!
//! ```text
//! vor             la pantalla; q o Ctrl+C salen
//! vor --version   la versión y el commit
//! ```
//!
//! Es también la shell de la cuenta `vor` (ADR-0003): cualquier otro argumento es un error, y `vor -c orden` no ejecuta
//! nada.

#![forbid(unsafe_code)]

mod bloques;
mod cabecera;
mod comun;
mod estado;
mod fecha;
mod pantalla;
mod red;
mod terminal;

use std::io::{self, Write};
use std::process::ExitCode;
use std::thread;
use std::time::{Duration, Instant};

use comun::COMUN;
use time::UtcOffset;

/// Entre dos dibujos. Con mensajes sin parar, Vör no gasta la CPU en pintar lo que nadie llega a ver.
const PAUSA: Duration = Duration::from_millis(20);

fn main() -> ExitCode {
    let argumentos: Vec<_> = std::env::args_os().skip(1).collect();
    match argumentos.as_slice() {
        [] => sesion(),
        [unico] if unico == "--version" => {
            let _ = writeln!(io::stdout(), "vor {}", pantalla::VERSION);
            ExitCode::SUCCESS
        }
        _ => {
            decir("uso: vor [--version]");
            ExitCode::from(2)
        }
    }
}

/// `eprintln!` entra en pánico si no puede escribir, y aquí la terminal puede haber desaparecido.
fn decir(linea: &str) {
    let _ = writeln!(io::stderr(), "{linea}");
}

fn sesion() -> ExitCode {
    // Antes que nada: con más de un hilo no se puede leer. Un cambio de zona horaria se ve al volver a abrir Vör.
    let zona = UtcOffset::current_local_offset().unwrap_or(UtcOffset::UTC);
    let resultado = terminal::abrir().and_then(|pantalla| dibujar(pantalla, zona));
    terminal::restaurar();
    match (COMUN.bloquear().salir, resultado) {
        (Some(codigo), _) | (None, Ok(codigo)) => ExitCode::from(codigo),
        (None, Err(e)) => {
            decir(&format!("vor: {e}"));
            ExitCode::FAILURE
        }
    }
}

/// Dibuja cada novedad y, mientras no la haya, una vez por segundo, por la antigüedad. Termina cuando alguien pide salir.
fn dibujar(mut pantalla: terminal::Pantalla, zona: UtcOffset) -> io::Result<u8> {
    thread::spawn(red::escuchar);
    thread::spawn(terminal::teclado);
    let mut area = None;
    loop {
        let visto = COMUN.tomar();
        if let Some(codigo) = visto.salir {
            return Ok(codigo);
        }
        // Falla si la terminal ya no existe.
        let ahora = Some(terminal::area()?);
        if visto.repintar || area != ahora {
            area = ahora;
            pantalla.resize(area.unwrap_or_default())?;
        }
        pantalla.draw(|marco| pantalla::pintar(marco, &visto, zona, Instant::now()))?;
        thread::sleep(PAUSA);
        COMUN.esperar(visto.hasta_el_siguiente_segundo(Instant::now()));
    }
}

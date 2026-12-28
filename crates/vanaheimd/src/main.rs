//! `vanaheimd`: el núcleo de solo lectura de Vanaheim (architecture.md, ADR-0002).
//!
//! ```text
//! vanaheimd             servicio: pide el resumen de Hlidskjalf cada 5 s, sondea los destinos cada 10 s, registra los
//!                       cambios de estado, sirve :9472/metrics y envía todo a Vör por /run/vanaheim
//! vanaheimd --resumen   una sola petición; enseña el resultado en JSON, sin el token
//! ```
//!
//! Con `--resumen` termina con 0 si llegó un resumen y con 1 si no. Cualquier otro argumento da 2.

#![forbid(unsafe_code)]

mod configuracion;
mod metricas;
mod resumen;
mod socket;
mod sondeo;

use std::io::{self, Write};
use std::process::ExitCode;
use std::sync::{Mutex, MutexGuard, PoisonError};
use std::thread;
use std::time::{Duration, Instant};

/// Lo que comparten las partes del servicio.
struct Comun {
    origen: Instant,
    resumen: Mutex<resumen::Visto>,
    sondeo: Mutex<sondeo::Sondeo>,
    sesiones: Mutex<socket::Sesiones>,
}

impl Comun {
    /// El reloj monótono que esperan las reglas de `dominio`.
    fn ahora(&self) -> Duration {
        self.origen.elapsed()
    }
}

/// Un hilo que falla termina el proceso (ver [`servicio`]), así que nunca queda un dato a medias que temer.
fn bloquear<T>(dato: &Mutex<T>) -> MutexGuard<'_, T> {
    dato.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Una línea en stderr, que systemd lleva al journal. Que no se pueda escribir no para el servicio.
fn registrar(linea: &str) {
    let _ = writeln!(io::stderr(), "{linea}");
}

fn main() -> ExitCode {
    let argumentos: Vec<_> = std::env::args_os().skip(1).collect();
    match argumentos.as_slice() {
        [] => servicio(),
        [unico] if unico == "--resumen" => resumen::una_vez(),
        _ => {
            eprintln!("uso: vanaheimd [--resumen]");
            ExitCode::from(2)
        }
    }
}

/// No termina. Si un hilo falla, termina todo y systemd lo arranca de nuevo: sin eso, los demás seguirían publicando sus
/// últimos datos como si nada.
fn servicio() -> ! {
    let avisar = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |fallo| {
        avisar(fallo);
        std::process::exit(101);
    }));
    let comun = Comun {
        origen: Instant::now(),
        resumen: Mutex::default(),
        sondeo: Mutex::new(sondeo::Sondeo::nuevo()),
        sesiones: Mutex::default(),
    };
    thread::scope(|s| {
        s.spawn(|| sondeo::servicio(&comun));
        s.spawn(|| metricas::servicio(&comun));
        s.spawn(|| socket::servicio(&comun));
        resumen::servicio(&comun)
    })
}

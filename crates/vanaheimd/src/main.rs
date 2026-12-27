//! `vanaheimd`: el núcleo de solo lectura de Vanaheim (architecture.md, ADR-0002).
//!
//! ```text
//! vanaheimd             servicio: pide el resumen de Hlidskjalf cada 5 s y registra los cambios de estado
//! vanaheimd --resumen   una sola petición; enseña el resultado en JSON, sin el token
//! ```
//!
//! Con `--resumen` termina con 0 si llegó un resumen y con 1 si no. Cualquier otro argumento da 2.

#![forbid(unsafe_code)]

mod configuracion;
mod resumen;

use std::process::ExitCode;

fn main() -> ExitCode {
    let argumentos: Vec<_> = std::env::args_os().skip(1).collect();
    match argumentos.as_slice() {
        [] => resumen::servicio(),
        [unico] if unico == "--resumen" => resumen::una_vez(),
        _ => {
            eprintln!("uso: vanaheimd [--resumen]");
            ExitCode::from(2)
        }
    }
}

//! `vanaheim-instalar`: instala en el Pi una versión de Vanaheim publicada y firmada por el CI (T-003, ADR-0001).
//!
//! ```text
//! vanaheim-instalar --desde <tar.gz> --sumas <SHA256SUMS> --firma <SHA256SUMS.minisig> [--forzar-version]
//! vanaheim-instalar --volver
//! vanaheim-instalar --preparar [--confirmar | --revertir]
//! ```
//!
//! Se ejecuta como root y sin red. Antes de tocar nada verifica la firma de `SHA256SUMS` con la clave pública fija
//! `/etc/vanaheim/minisign.pub`, la suma del paquete y que el tar sea seguro. Después descomprime en
//! `/opt/vanaheim/X.Y.Z/`, cambia el enlace `/opt/vanaheim/actual` con un `rename(2)` atómico, deja la versión que
//! había en `/opt/vanaheim/anterior`, instala las unidades de los servicios que trae el paquete, arranca las nuevas y
//! reinicia solo las que cambiaron. Si alguna no queda sana, vuelve solo a la versión anterior.
//!
//! `--preparar` deja el sistema del Pi como pide ADR-0003 (T-005). Los contratos (códigos de salida, mensajes, salud)
//! están en las secciones T-003 y T-005 de `tests/aceptacion/US-001/README.md`.

#![forbid(unsafe_code)]

mod args;
mod fallo;
mod instalacion;
mod paquete;
mod preparar;
mod salud;
mod systemd;
mod unidades;
mod verificar;
mod version;

use std::process::ExitCode;

use args::Peticion;
use fallo::Fallo;

fn main() -> ExitCode {
    let peticion = match args::analizar(std::env::args_os().skip(1)) {
        Ok(peticion) => peticion,
        Err(fallo) => return informar(&fallo),
    };
    let resultado = match &peticion {
        Peticion::Version(orden) => instalacion::ejecutar(orden),
        Peticion::Preparar(modo) => preparar::ejecutar(*modo),
    };
    match resultado {
        Ok(mensaje) => {
            println!("vanaheim-instalar: {mensaje}");
            ExitCode::SUCCESS
        }
        Err(fallo) => informar(&fallo),
    }
}

/// Escribe la causa del fallo en stderr y devuelve su código de salida.
fn informar(fallo: &Fallo) -> ExitCode {
    eprintln!("vanaheim-instalar: {fallo}");
    if matches!(fallo, Fallo::Uso(_)) {
        eprintln!("{}", args::USO);
    }
    ExitCode::from(fallo.codigo())
}

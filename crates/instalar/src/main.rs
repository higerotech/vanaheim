//! `vanaheim-instalar`: instala en el Pi una versión de Vanaheim publicada y firmada por el CI (T-003, ADR-0001).
//!
//! ```text
//! vanaheim-instalar --desde <tar.gz> --sumas <SHA256SUMS> --firma <SHA256SUMS.minisig> [--forzar-version]
//! vanaheim-instalar --volver
//! ```
//!
//! Se ejecuta como root y sin red. Antes de tocar nada verifica la firma de `SHA256SUMS` con la clave pública fija
//! `/etc/vanaheim/minisign.pub`, la suma del paquete y que el tar sea seguro. Después descomprime en
//! `/opt/vanaheim/X.Y.Z/`, cambia el enlace `/opt/vanaheim/actual` con un `rename(2)` atómico, deja la versión que
//! había en `/opt/vanaheim/anterior` y reinicia solo los servicios cuyo binario cambió. Si alguno no queda sano, vuelve
//! solo a la versión anterior. El contrato (códigos de salida, mensajes, salud) está en la sección T-003 de
//! `tests/aceptacion/US-001/README.md`.

#![forbid(unsafe_code)]

mod args;
mod fallo;
mod instalacion;
mod paquete;
mod salud;
mod systemd;
mod verificar;
mod version;

use std::process::ExitCode;

use fallo::Fallo;

fn main() -> ExitCode {
    let orden = match args::analizar(std::env::args_os().skip(1)) {
        Ok(orden) => orden,
        Err(fallo) => return informar(&fallo),
    };
    match instalacion::ejecutar(&orden) {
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

//! Programas del sistema que usa `--preparar`, siempre por ruta absoluta y con argv fijo, sin shell: el instalador
//! corre como root y no busca nada en el PATH.

use std::process::{Command, Stdio};

/// Reglas del cortafuegos.
pub const NFT: &str = "/usr/sbin/nft";
/// Comprobación de la configuración de ssh.
pub const SSHD: &str = "/usr/sbin/sshd";
/// Borrado de cuentas.
pub const USERDEL: &str = "/usr/sbin/userdel";
/// Bloqueo de contraseñas.
pub const PASSWD: &str = "/usr/bin/passwd";
/// Parámetros del kernel.
pub const SYSCTL: &str = "/usr/sbin/sysctl";
/// Unidades.
pub const SYSTEMCTL: &str = "/usr/bin/systemctl";
/// Temporizador transitorio de la reversión.
pub const SYSTEMD_RUN: &str = "/usr/bin/systemd-run";

/// Ejecuta el programa y devuelve su stdout; si no termina con 0, el error lleva lo que escribió.
pub fn correr(programa: &str, args: &[&str]) -> Result<String, String> {
    let salida = Command::new(programa)
        .args(args)
        .stdin(Stdio::null())
        .output()
        .map_err(|e| format!("no se pudo ejecutar {programa}: {e}"))?;
    let stdout = String::from_utf8_lossy(&salida.stdout).into_owned();
    if salida.status.success() {
        return Ok(stdout);
    }
    let stderr = String::from_utf8_lossy(&salida.stderr);
    let detalle = if stderr.trim().is_empty() {
        stdout.trim()
    } else {
        stderr.trim()
    };
    Err(format!(
        "{programa} {} terminó con {}: {detalle}",
        args.join(" "),
        salida.status
    ))
}

/// `systemctl` con estos argumentos.
pub fn systemctl(args: &[&str]) -> Result<String, String> {
    correr(SYSTEMCTL, args)
}

/// Una propiedad de una unidad (`LoadState`, `ActiveState`...). También vale para unidades que no existen.
pub fn propiedad(unidad: &str, nombre: &str) -> Result<String, String> {
    systemctl(&["show", "-p", nombre, "--value", "--", unidad]).map(|s| s.trim().to_string())
}

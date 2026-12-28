//! Programas del sistema que usa `--preparar`, siempre por ruta absoluta y con argv fijo, sin shell: el instalador
//! corre como root y no busca nada en el PATH.

use std::io::Read;
use std::os::unix::process::CommandExt;
use std::process::{Command, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

/// Lo que puede tardar un programa. Uno que no vuelve dejaría la orden parada con el cerrojo tomado.
const LIMITE: Duration = Duration::from_secs(60);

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

/// Ejecuta el programa y devuelve su stdout; si no termina con 0 en [`LIMITE`], el error lleva lo que escribió.
///
/// Va en su propio grupo de procesos: un Ctrl-C o el corte de la sesión ssh llegan al grupo de la terminal entero, y
/// matarían a `userdel` o a `nft` a medias.
pub fn correr(programa: &str, args: &[&str]) -> Result<String, String> {
    correr_con_limite(programa, args, LIMITE)
}

fn correr_con_limite(programa: &str, args: &[&str], limite: Duration) -> Result<String, String> {
    let error = |e: std::io::Error| format!("no se pudo ejecutar {programa}: {e}");
    let mut hijo = Command::new(programa)
        .args(args)
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .process_group(0)
        .spawn()
        .map_err(error)?;
    let stdout = leer_aparte(hijo.stdout.take());
    let stderr = leer_aparte(hijo.stderr.take());
    let fin = Instant::now() + limite;
    let estado = loop {
        if let Some(estado) = hijo.try_wait().map_err(error)? {
            break estado;
        }
        if Instant::now() >= fin {
            let _ = hijo.kill();
            let _ = hijo.wait();
            return Err(format!(
                "{programa} {} no terminó en {} s",
                args.join(" "),
                limite.as_secs()
            ));
        }
        thread::sleep(Duration::from_millis(5));
    };
    // Con plazo también aquí: un nieto podría quedarse con la tubería abierta.
    let recibir = |r: mpsc::Receiver<Vec<u8>>| {
        r.recv_timeout(Duration::from_secs(5))
            .map(|d| String::from_utf8_lossy(&d).into_owned())
            .map_err(|_| format!("no se pudo leer la salida de {programa}"))
    };
    let stdout = recibir(stdout)?;
    let stderr = recibir(stderr)?;
    if estado.success() {
        return Ok(stdout);
    }
    let detalle = if stderr.trim().is_empty() {
        stdout.trim()
    } else {
        stderr.trim()
    };
    Err(format!(
        "{programa} {} terminó con {}: {detalle}",
        args.join(" "),
        estado
    ))
}

/// Lee una tubería en otro hilo, para que el programa no se pare al llenarla.
fn leer_aparte<R: Read + Send + 'static>(tuberia: Option<R>) -> mpsc::Receiver<Vec<u8>> {
    let (envio, recepcion) = mpsc::channel();
    thread::spawn(move || {
        let mut datos = Vec::new();
        if tuberia.is_none_or(|mut t| t.read_to_end(&mut datos).is_ok()) {
            let _ = envio.send(datos);
        }
    });
    recepcion
}

/// `systemctl` con estos argumentos.
pub fn systemctl(args: &[&str]) -> Result<String, String> {
    correr(SYSTEMCTL, args)
}

/// Una propiedad de una unidad (`LoadState`, `ActiveState`...). También vale para unidades que no existen.
pub fn propiedad(unidad: &str, nombre: &str) -> Result<String, String> {
    systemctl(&["show", "-p", nombre, "--value", "--", unidad]).map(|s| s.trim().to_string())
}

#[cfg(test)]
mod pruebas {
    use super::correr_con_limite;
    use std::time::{Duration, Instant};

    #[test]
    fn salida_error_y_limite() {
        let largo = Duration::from_secs(30);
        assert_eq!(
            correr_con_limite("/bin/echo", &["a"], largo).as_deref(),
            Ok("a\n")
        );
        let e = correr_con_limite("/bin/ls", &["/no-existe"], largo).expect_err("ls falla");
        assert!(e.contains("/no-existe"), "{e}");
        let inicio = Instant::now();
        let e = correr_con_limite("/bin/sleep", &["20"], Duration::from_millis(100))
            .expect_err("pasa del límite");
        assert!(e.contains("no terminó"), "{e}");
        assert!(inicio.elapsed() < Duration::from_secs(10));
    }
}

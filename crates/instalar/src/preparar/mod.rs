//! `--preparar`: deja el Pi como pide ADR-0003 (T-005). Es idempotente: una segunda ejecución no toca nada.
//!
//! Primero se comprueba todo lo que puede impedirlo, sin cambiar nada (código 8). Después van los cambios que no
//! afectan al acceso (cuentas, teclado, servicios, arranque, watchdog y diario) y, al final, los dos que pueden dejar
//! fuera a Jeremi, sshd y el cortafuegos, que se deshacen solos si no se confirman: ver [`reversion`].

mod arranque;
mod cuentas;
mod ficheros;
mod programas;
mod red;
mod reversion;
mod sshd;
mod temporal;

use std::fs::{self, File, TryLockError};
use std::path::Path;
use std::sync::Arc;
use std::sync::atomic::AtomicBool;
use std::thread;
use std::time::{Duration, Instant};

use signal_hook::consts::{SIGHUP, SIGINT, SIGTERM, SIGTSTP};

use crate::fallo::Fallo;
use ficheros::{Permisos, Respaldos};
use programas::{SYSCTL, correr, propiedad, systemctl};
use reversion::Resultado;
use temporal::Temporal;

/// El mismo cerrojo que la instalación de versiones.
const CERROJO: &str = "/run/vanaheim-instalar.lock";
/// Lo que la reversión espera el cerrojo antes de seguir sin él.
const ESPERA: Duration = Duration::from_secs(60);
/// Servicios que el nodo no usa. avahi se queda: publica `nodepi.local`.
const SERVICIOS: [&str; 6] = [
    "ModemManager.service",
    "bluetooth.service",
    // El socket antes que su servicio: lo despertaría, y sin él falla en cada arranque.
    "triggerhappy.socket",
    "triggerhappy.service",
    "wpa_supplicant.service",
    "pigpiod.service",
];
/// El alias que activa Ctrl-Alt-Supr. Se enmascara él y no `reboot.target`, que hace falta para reiniciar.
const CTRL_ALT_SUPR: &str = "ctrl-alt-del.target";

const RUTA_SYSRQ: &str = "/etc/sysctl.d/90-vanaheim.conf";
const SYSRQ: &str = include_str!("../../../../deploy/sysctl/90-vanaheim.conf");
const DIR_WATCHDOG: &str = "/etc/systemd/system.conf.d";
const WATCHDOG: &str = include_str!("../../../../deploy/watchdog/vanaheim-watchdog.conf");
const DIR_DIARIO: &str = "/etc/systemd/journald.conf.d";
const DIARIO: &str = include_str!("../../../../deploy/journald/vanaheim.conf");

/// Qué se pide a `--preparar`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Modo {
    /// Aplicar.
    Aplicar,
    /// Hacer permanentes los cambios pendientes de sshd y cortafuegos.
    Confirmar,
    /// Deshacerlos.
    Revertir,
}

/// Ejecuta la orden y devuelve el mensaje de éxito.
pub fn ejecutar(modo: Modo) -> Result<String, Fallo> {
    // La reversión espera a que termine otra ejecución en vez de rendirse: la lanza el temporizador, una sola vez.
    let _cerrojo = cerrojo(modo == Modo::Revertir)?;
    match modo {
        Modo::Aplicar => aplicar(),
        Modo::Confirmar => {
            proteger_de_senales();
            Ok(if reversion::confirmar()? {
                "cambios de sshd y cortafuegos confirmados: ya no se deshacen solos"
            } else {
                "no hay cambios pendientes de confirmar"
            }
            .to_string())
        }
        Modo::Revertir => {
            proteger_de_senales();
            Ok(if reversion::revertir()? {
                "sshd y cortafuegos vuelven al último estado confirmado"
            } else {
                "no hay cambios pendientes que deshacer"
            }
            .to_string())
        }
    }
}

fn aplicar() -> Result<String, Fallo> {
    // 1. Todo lo que puede impedirlo, sin tocar nada: solo se escribe en un directorio temporal de /run.
    cuentas::exigir_llave()?;
    let red = red::leer()?;
    let cambios_de_arranque = arranque::cambios()?;
    {
        let tmp = Temporal::nuevo()?;
        sshd::comprobar(tmp.ruta())?;
        if let Some(red) = &red {
            reversion::comprobar_reglas(red, tmp.ruta())?;
        }
    }

    // 2. Desde aquí un Ctrl-C o un corte de la sesión ssh no dejan la orden a medias.
    proteger_de_senales();
    let mut respaldos = Respaldos::nuevo();
    let mut hecho = cuentas::aplicar(&mut respaldos)?;
    hecho.extend(teclado(&mut respaldos)?);
    for servicio in SERVICIOS {
        if enmascarar(servicio)? {
            hecho.push(format!("{servicio} parado y enmascarado"));
        }
    }
    let reiniciar = !cambios_de_arranque.is_empty();
    for c in cambios_de_arranque {
        let permisos = ficheros::leer(&c.ruta)?.map_or(Permisos::CONFIGURACION, |(_, p)| p);
        ficheros::poner(&c.ruta, c.texto.as_bytes(), permisos, &mut respaldos)?;
        hecho.push(format!("{} actualizado", c.ruta.display()));
    }
    if drop_in(
        DIR_WATCHDOG,
        "vanaheim-watchdog.conf",
        WATCHDOG,
        &mut respaldos,
    )? {
        // systemd solo relee system.conf.d al recargarse.
        systemctl(&["daemon-reload"]).map_err(Fallo::Otro)?;
        hecho.push("watchdog de 15 s y Ctrl-Alt-Supr repetido sin efecto".to_string());
    }
    if drop_in(DIR_DIARIO, "vanaheim.conf", DIARIO, &mut respaldos)? {
        systemctl(&["restart", "systemd-journald.service"]).map_err(Fallo::Otro)?;
        hecho.push("diario persistente, con 64 MB como mucho".to_string());
    }

    // 3. Lo que puede cortar el acceso, al final y con la reversión armada.
    let resultado = reversion::aplicar(red.as_ref(), &mut respaldos)?;
    if let Resultado::Cambiado(cambios) = &resultado {
        hecho.extend(cambios.iter().cloned());
    }

    Ok(mensaje(&hecho, &resultado, red.is_some(), reiniciar))
}

fn mensaje(hecho: &[String], resultado: &Resultado, hay_red: bool, arranque: bool) -> String {
    let mut lineas = Vec::new();
    if hecho.is_empty() {
        lineas.push("el Pi ya estaba preparado; no se cambió nada".to_string());
    } else {
        lineas.push("hecho:".to_string());
        lineas.extend(hecho.iter().map(|h| format!("  - {h}")));
    }
    if !hay_red {
        lineas.push(format!(
            "no existe {}: el cortafuegos no se toca (plantilla: deploy/nftables/red.conf.ejemplo)",
            red::RED_CONF
        ));
    }
    if arranque || !arranque::hay_controlador_de_memoria() {
        lineas.push(
            "falta reiniciar para que se apliquen los cambios de arranque; confirma antes lo que esté pendiente"
                .to_string(),
        );
    }
    if *resultado != Resultado::Igual {
        lineas.push(if matches!(resultado, Resultado::Cambiado(_)) {
            format!(
                "ATENCIÓN: los cambios de sshd y cortafuegos se deshacen solos en {} s, o al reiniciar.",
                reversion::PLAZO
            )
        } else {
            "ATENCIÓN: siguen pendientes los cambios de una ejecución anterior, que se deshacen solos.".to_string()
        });
        // Por IPv4: ssh por fe80 entra aunque la `lan` de red.conf esté mal, y confirmar dejaría cerrado el 22 por IPv4.
        lineas.push(
            "Sin cerrar esta sesión, abre una sesión ssh nueva por IPv4 (ssh -4) y, si entras, ejecuta en ella como root:"
                .to_string(),
        );
        lineas.push("  vanaheim-instalar --preparar --confirmar".to_string());
        lineas.push(format!(
            "Si no encuentra la orden: {} --preparar --confirmar",
            reversion::COPIA
        ));
    }
    lineas.join("\n")
}

/// Ctrl-Alt-Supr y las teclas SysRq no hacen nada (THR-011). Pulsar Ctrl-Alt-Supr más de 7 veces en 2 s reinicia aunque
/// el target esté enmascarado: eso lo quita `CtrlAltDelBurstAction=none`, en el drop-in del watchdog.
fn teclado(respaldos: &mut Respaldos) -> Result<Vec<String>, Fallo> {
    let mut hecho = Vec::new();
    if enmascarar(CTRL_ALT_SUPR)? {
        hecho.push("Ctrl-Alt-Supr desactivado".to_string());
    }
    let cambia = ficheros::poner(
        Path::new(RUTA_SYSRQ),
        SYSRQ.as_bytes(),
        Permisos::CONFIGURACION,
        respaldos,
    )?;
    let en_vivo = fs::read_to_string("/proc/sys/kernel/sysrq")
        .map_err(|e| Fallo::es("no se pudo leer /proc/sys/kernel/sysrq", &e))?;
    if cambia || en_vivo.trim() != "0" {
        correr(SYSCTL, &["-p", RUTA_SYSRQ]).map_err(Fallo::Otro)?;
        hecho.push("teclas SysRq desactivadas".to_string());
    }
    Ok(hecho)
}

/// Enmascara la unidad, exista o no, y la para si está en marcha. `false` si ya estaba así.
fn enmascarar(unidad: &str) -> Result<bool, Fallo> {
    let mascara = Path::new("/etc/systemd/system").join(unidad);
    let puesta = fs::read_link(&mascara).is_ok_and(|d| d == Path::new("/dev/null"));
    let estado = propiedad(unidad, "ActiveState").map_err(Fallo::Otro)?;
    if puesta && estado == "inactive" {
        return Ok(false);
    }
    if !puesta {
        systemctl(&["mask", unidad]).map_err(Fallo::Otro)?;
    }
    if estado != "inactive" {
        if estado != "failed" {
            systemctl(&["stop", unidad]).map_err(Fallo::Otro)?;
        }
        // Si terminó mal al pararse se quedaría en failed para siempre.
        let _ = systemctl(&["reset-failed", unidad]);
    }
    Ok(true)
}

/// Instala un drop-in de systemd, creando su directorio si falta.
fn drop_in(dir: &str, nombre: &str, texto: &str, respaldos: &mut Respaldos) -> Result<bool, Fallo> {
    let dir = Path::new(dir);
    ficheros::crear_dir(dir, 0o755)?;
    ficheros::poner(
        &dir.join(nombre),
        texto.as_bytes(),
        Permisos::CONFIGURACION,
        respaldos,
    )
}

/// Toma el cerrojo exclusivo; se suelta al cerrar el fichero, también si el proceso muere.
///
/// La reversión (`esperar`) lo espera [`ESPERA`] y después sigue sin él: es lo último que devuelve el acceso al Pi y no
/// puede depender de que una ejecución atascada o parada lo suelte. Sus pasos se pueden repetir.
fn cerrojo(esperar: bool) -> Result<File, Fallo> {
    let error =
        |e: &std::io::Error| Fallo::es(&format!("no se pudo tomar el cerrojo {CERROJO}"), e);
    let f = File::options()
        .create(true)
        .truncate(false)
        .write(true)
        .open(CERROJO)
        .map_err(|e| error(&e))?;
    if esperar {
        let fin = Instant::now() + ESPERA;
        loop {
            match f.try_lock() {
                Ok(()) => return Ok(f),
                Err(TryLockError::WouldBlock) if Instant::now() < fin => {
                    thread::sleep(Duration::from_millis(200));
                }
                Err(TryLockError::WouldBlock) => {
                    eprintln!(
                        "vanaheim-instalar: aviso: otra ejecución no suelta el cerrojo; se revierte sin él"
                    );
                    return Ok(f);
                }
                Err(TryLockError::Error(e)) => return Err(error(&e)),
            }
        }
    }
    match f.try_lock() {
        Ok(()) => Ok(f),
        Err(TryLockError::WouldBlock) => Err(Fallo::Otro(
            "hay otra ejecución de vanaheim-instalar en curso".into(),
        )),
        Err(TryLockError::Error(e)) => Err(error(&e)),
    }
}

/// Desde aquí SIGINT, SIGTERM y SIGHUP ya no terminan el proceso, ni Ctrl-Z lo para.
fn proteger_de_senales() {
    let recibida = Arc::new(AtomicBool::new(false));
    for senal in [SIGINT, SIGTERM, SIGHUP, SIGTSTP] {
        if let Err(e) = signal_hook::flag::register(senal, Arc::clone(&recibida)) {
            eprintln!(
                "vanaheim-instalar: aviso: no se pudo proteger la orden de la señal {senal}: {e}"
            );
        }
    }
}

//! El texto de `/metrics`, en el formato de exposición 0.0.4 de Prometheus. Lo que no se sabe no se publica.

use std::fmt::Write;
use std::fs;

use dominio::sondeo::Estado;

use crate::socket::ORIGENES;
use crate::{Comun, bloquear};

/// Los tiempos de CPU de `/proc` van en centésimas en todas las arquitecturas de Linux que usa Vanaheim.
const TICS_POR_SEGUNDO: f64 = 100.0;

/// Todas las métricas, con los valores de este instante.
pub fn metricas(comun: &Comun) -> String {
    let medidas: Vec<_> = bloquear(&comun.sondeo).medidas(comun.ahora()).collect();
    let edad = bloquear(&comun.resumen).edad(comun.ahora());
    let sesiones = bloquear(&comun.sesiones).suscritas();
    let destino = |d: &str| format!("{{destino=\"{d}\"}}");
    let sola = |v: Option<f64>| v.map(|v| (String::new(), v));

    let mut t = String::new();
    familia(
        &mut t,
        "vanaheim_sondeo_arriba",
        "gauge",
        "1 si el destino responde desde el Pi; 0 tras 3 sondeos fallidos seguidos",
        medidas.iter().filter_map(|m| {
            let arriba = match m.estado {
                Estado::Arriba => 1.0,
                Estado::Caido => 0.0,
                Estado::Desconocido => return None,
            };
            Some((destino(m.destino), arriba))
        }),
    );
    familia(
        &mut t,
        "vanaheim_sondeo_rtt_segundos",
        "gauge",
        "Latencia del ultimo sondeo, si respondio",
        medidas
            .iter()
            .filter_map(|m| Some((destino(m.destino), m.latencia?.as_secs_f64()))),
    );
    familia(
        &mut t,
        "vanaheim_resumen_edad_segundos",
        "gauge",
        "Antiguedad del ultimo resumen de Hlidskjalf",
        sola(edad.map(|e| e.as_secs_f64())),
    );
    familia(
        &mut t,
        "vanaheim_sesiones_vor",
        "gauge",
        "Sesiones suscritas al socket de estado: consola es el usuario vor; ssh, los demas",
        ORIGENES
            .iter()
            .zip(sesiones)
            .map(|(origen, n)| (format!("{{origen=\"{origen}\"}}"), f64::from(n))),
    );
    familia(
        &mut t,
        "process_resident_memory_bytes",
        "gauge",
        "Memoria residente del proceso",
        sola(memoria()),
    );
    familia(
        &mut t,
        "process_cpu_seconds_total",
        "counter",
        "Segundos de CPU del proceso",
        sola(cpu()),
    );
    t
}

/// Una métrica con sus muestras (etiquetas y valor). Sin muestras no se escribe nada.
fn familia(
    t: &mut String,
    nombre: &str,
    tipo: &str,
    ayuda: &str,
    muestras: impl IntoIterator<Item = (String, f64)>,
) {
    let mut muestras = muestras.into_iter().peekable();
    if muestras.peek().is_none() {
        return;
    }
    // Escribir en un String no falla.
    let _ = writeln!(t, "# HELP {nombre} {ayuda}\n# TYPE {nombre} {tipo}");
    for (etiquetas, valor) in muestras {
        let _ = writeln!(t, "{nombre}{etiquetas} {valor}");
    }
}

fn memoria() -> Option<f64> {
    let estado = fs::read_to_string("/proc/self/status").ok()?;
    let kib = estado.lines().find_map(|l| l.strip_prefix("VmRSS:"))?;
    let kib: f64 = kib.trim().strip_suffix(" kB")?.parse().ok()?;
    Some(kib * 1024.0)
}

fn cpu() -> Option<f64> {
    let stat = fs::read_to_string("/proc/self/stat").ok()?;
    // El nombre del proceso va entre paréntesis y puede llevar espacios: se cuenta desde detrás. utime y stime son los
    // campos 14 y 15 (proc(5)).
    let mut campos = stat.rsplit_once(')')?.1.split_whitespace().skip(11);
    let mut tics = || campos.next()?.parse::<f64>().ok();
    Some((tics()? + tics()?) / TICS_POR_SEGUNDO)
}

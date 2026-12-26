//! `config.txt` y `cmdline.txt` de la partición de arranque: radio y audio apagados, consola siempre encendida y
//! controlador de memoria (ADR-0003). Aquí solo se calcula el texto nuevo; no se escribe nada.

use std::path::{Path, PathBuf};

use super::ficheros;
use crate::fallo::Fallo;

/// Líneas de `config.txt` que tienen que quedar una sola vez y fuera de secciones condicionales.
const LINEAS: [&str; 3] = [
    "dtoverlay=disable-wifi",
    "dtoverlay=disable-bt",
    AUDIO_APAGADO,
];
const AUDIO_APAGADO: &str = "dtparam=audio=off";
const AUDIO_ENCENDIDO: &str = "dtparam=audio=on";

/// Un fichero de arranque y el contenido que tiene que tener.
pub struct Cambio {
    /// El fichero.
    pub ruta: PathBuf,
    /// Su contenido nuevo.
    pub texto: String,
}

/// Los ficheros de arranque que hay que cambiar; vacío si ya están bien. Falla si alguno falta.
pub fn cambios() -> Result<Vec<Cambio>, Fallo> {
    let base = if Path::new("/boot/firmware").is_dir() {
        Path::new("/boot/firmware")
    } else {
        Path::new("/boot")
    };
    let mut res = Vec::new();
    for nombre in ["config.txt", "cmdline.txt"] {
        let ruta = base.join(nombre);
        let viejo = ficheros::leer_texto(&ruta)?
            .ok_or_else(|| Fallo::Otro(format!("no existe {}", ruta.display())))?;
        let texto = if nombre == "config.txt" {
            config(&viejo)
        } else {
            cmdline(&viejo)
        };
        if texto != viejo {
            res.push(Cambio { ruta, texto });
        }
    }
    Ok(res)
}

/// `config.txt` con las líneas de [`LINEAS`] una vez cada una. Una que ya estaba en la parte global o en `[all]` se
/// queda donde está (`audio=on` se convierte en `audio=off` en su sitio); las que faltan van al final, bajo `[all]`.
/// El resto no cambia.
fn config(viejo: &str) -> String {
    let mut puestas = [false; LINEAS.len()];
    let mut incondicional = true;
    let mut ultima_es_all = false;
    let mut lineas: Vec<&str> = Vec::new();
    for linea in viejo.lines() {
        let limpia = linea.trim();
        if limpia.starts_with('[') {
            ultima_es_all = limpia.eq_ignore_ascii_case("[all]");
            incondicional = ultima_es_all;
        }
        let buscada = if limpia == AUDIO_ENCENDIDO {
            AUDIO_APAGADO
        } else {
            limpia
        };
        match LINEAS.iter().position(|l| *l == buscada) {
            Some(i) => {
                // Repetida o en una sección condicional: sobra.
                if incondicional && !puestas[i] {
                    puestas[i] = true;
                    lineas.push(if limpia == buscada { linea } else { buscada });
                }
            }
            None => lineas.push(linea),
        }
    }
    let faltan: Vec<&str> = LINEAS
        .iter()
        .zip(puestas)
        .filter(|(_, puesta)| !puesta)
        .map(|(l, _)| *l)
        .collect();
    if !faltan.is_empty() && !ultima_es_all {
        lineas.push("[all]");
    }
    lineas.extend(faltan);
    if lineas.iter().copied().eq(viejo.lines()) {
        return viejo.to_string();
    }
    let mut res = lineas.join("\n");
    res.push('\n');
    res
}

/// `cmdline.txt` sin repetidos, con `consoleblank=0` y `cgroup_enable=memory` y sin `cgroup_disable=memory`. El
/// firmware solo lee la primera línea.
fn cmdline(viejo: &str) -> String {
    let previos: Vec<&str> = viejo
        .lines()
        .next()
        .unwrap_or_default()
        .split_whitespace()
        .collect();
    let mut nuevos: Vec<&str> = Vec::new();
    for p in &previos {
        let p = if p.starts_with("consoleblank=") {
            "consoleblank=0"
        } else {
            p
        };
        if p != "cgroup_disable=memory" && !nuevos.contains(&p) {
            nuevos.push(p);
        }
    }
    for p in ["consoleblank=0", "cgroup_enable=memory"] {
        if !nuevos.contains(&p) {
            nuevos.push(p);
        }
    }
    if nuevos == previos {
        return viejo.to_string();
    }
    let mut res = nuevos.join(" ");
    res.push('\n');
    res
}

/// Si el kernel que está corriendo tiene el controlador de memoria de cgroups; sin él, `MemoryMax` no hace nada.
pub fn hay_controlador_de_memoria() -> bool {
    std::fs::read_to_string("/sys/fs/cgroup/cgroup.controllers")
        .is_ok_and(|t| t.split_whitespace().any(|c| c == "memory"))
}

#[cfg(test)]
mod pruebas {
    use super::{cmdline, config};

    #[test]
    fn config_apaga_el_audio_en_su_sitio_y_no_repite() {
        let viejo = "# nota\ndtparam=audio=on\n#dtoverlay=disable-wifi\ndtoverlay=disable-bt\n[cm4]\notg_mode=1\n\
                     dtoverlay=disable-bt\n[all]\nenable_uart=1\n";
        let nuevo = config(viejo);
        assert_eq!(
            nuevo,
            "# nota\ndtparam=audio=off\n#dtoverlay=disable-wifi\ndtoverlay=disable-bt\n[cm4]\notg_mode=1\n\
             [all]\nenable_uart=1\ndtoverlay=disable-wifi\n"
        );
        assert_eq!(config(&nuevo), nuevo);
    }

    #[test]
    fn config_en_seccion_condicional_no_cuenta() {
        let nuevo = config("[pi4]\ndtparam=audio=on\ndtoverlay=disable-wifi\nx=1");
        assert_eq!(
            nuevo,
            "[pi4]\nx=1\n[all]\ndtoverlay=disable-wifi\ndtoverlay=disable-bt\ndtparam=audio=off\n"
        );
        assert_eq!(config(&nuevo), nuevo);
    }

    #[test]
    fn config_ya_buena_no_cambia_ni_un_byte() {
        let buena = "dtparam=audio=off\r\ndtoverlay=disable-wifi\n[all]\ndtoverlay=disable-bt\n[cm4]\n\nx=1";
        assert_eq!(config(buena), buena);
    }

    #[test]
    fn cmdline_sin_repetidos_y_con_memoria() {
        let nuevo = cmdline(
            "console=serial0,115200 console=tty1 quiet cgroup_disable=memory consoleblank=600 quiet rootwait\n",
        );
        assert_eq!(
            nuevo,
            "console=serial0,115200 console=tty1 quiet consoleblank=0 rootwait cgroup_enable=memory\n"
        );
        assert_eq!(cmdline(&nuevo), nuevo);
        let sin_salto = nuevo.trim_end();
        assert_eq!(cmdline(sin_salto), sin_salto);
    }
}

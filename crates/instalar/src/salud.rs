//! Salud tras reiniciar (X1 de T-003 punto 6, sin `/metrics`; X1 de T-081).
//!
//! Una unidad reiniciada queda sana si, dentro de los 30 s siguientes, se observa de forma continuada durante
//! [`VENTANA`] con `ActiveState=active` y `SubState=running`, sin que cambien su `InvocationID` ni su `NRestarts`.
//! Con `Type=simple`, systemd da la unidad por `active` en cuanto hace el fork, y con `Restart=on-failure` vuelve a
//! estar `active` tras cada reinicio automático: un solo `is-active` daría por sana una versión que se cae en bucle.
//!
//! [`VANAHEIMD`] necesita además que su proceso sirva [`SOCKET`]: puede correr sin haberlo podido abrir, y entonces Vör
//! se queda sin datos. Si hay datos o no, no se mira: dependen de la red.

use std::collections::HashMap;
use std::fs;
use std::io::ErrorKind;
use std::os::unix::fs::FileTypeExt;
use std::path::Path;
use std::thread;
use std::time::{Duration, Instant};

use crate::systemd::{self, Observacion};

/// La unidad que sirve [`SOCKET`].
pub const VANAHEIMD: &str = "vanaheimd.service";
/// El socket de estado, del que lee Vör (ADR-0002).
const SOCKET: &str = "/run/vanaheim/estado.sock";
/// Lo que se espera a que [`SOCKET`] acepte, si quien lo sirve no da abasto. Después se vuelve a probar.
const ESPERA_SOCKET: Duration = Duration::from_secs(1);
/// Plazo para que cada unidad quede sana.
pub const PLAZO: Duration = Duration::from_secs(30);
/// Ventana de estabilidad (el contrato admite de 3 a 10 s).
pub const VENTANA: Duration = Duration::from_secs(5);
/// Pausa entre observaciones.
const PAUSA: Duration = Duration::from_millis(250);

/// Resultado de una observación de una unidad.
#[derive(Debug, PartialEq, Eq)]
pub enum Veredicto {
    /// Ya cumplió la ventana de estabilidad.
    Sana,
    /// No puede quedar sana: está `failed` o se paró sola.
    Enferma(String),
    /// Todavía no se sabe.
    Esperando,
}

/// Por qué no quedaron sanas las unidades.
#[derive(Debug, PartialEq, Eq)]
pub struct Insanas {
    /// La causa, para el mensaje.
    pub causa: String,
    /// Si [`VANAHEIMD`] es una de ellas.
    pub vanaheimd: bool,
}

/// Cuándo se hizo una lectura, desde el reinicio. systemd puede tardar en contestar, y el estado que da es el de algún
/// momento entre los dos.
#[derive(Debug, Clone, Copy)]
pub struct Lectura {
    /// Cuándo se pidió.
    pub pedida: Duration,
    /// Cuándo llegó.
    pub llegada: Duration,
}

/// Lleva, por unidad, desde cuándo se la ve estable y con qué `InvocationID` y `NRestarts`.
#[derive(Debug, Default)]
pub struct Vigilancia {
    estable_desde: HashMap<String, (Duration, (String, String))>,
}

impl Vigilancia {
    /// Registra la observación `o` de `unidad`, leída en `l`. La ventana va desde que llegó la primera lectura hasta que
    /// se pidió la última: es el único tramo en el que seguro que corría.
    pub fn observar(&mut self, unidad: &str, o: &Observacion, l: Lectura) -> Veredicto {
        if o.activa == "failed" || o.activa == "inactive" {
            self.estable_desde.remove(unidad);
            return Veredicto::Enferma(format!("{unidad} quedó {} ({})", o.activa, o.sub));
        }
        if o.activa != "active" || o.sub != "running" {
            self.estable_desde.remove(unidad);
            return Veredicto::Esperando;
        }
        let firma = (o.invocacion.clone(), o.reinicios.clone());
        match self.estable_desde.get(unidad) {
            Some((desde, f)) if *f == firma => {
                if l.pedida.saturating_sub(*desde) >= VENTANA {
                    Veredicto::Sana
                } else {
                    Veredicto::Esperando
                }
            }
            _ => {
                self.estable_desde
                    .insert(unidad.to_string(), (l.llegada, firma));
                Veredicto::Esperando
            }
        }
    }
}

/// Observa las unidades hasta que todas queden sanas (`Ok`) o una no pueda quedarlo o venza [`PLAZO`] (`Err` con la
/// causa). Con `hasta_vanaheimd`, que otra falle no basta para acabar: se sigue hasta saber si [`VANAHEIMD`] queda sano.
pub fn vigilar(unidades: &[String], hasta_vanaheimd: bool) -> Result<(), Insanas> {
    let inicio = Instant::now();
    let seguir = hasta_vanaheimd && unidades.iter().any(|u| u == VANAHEIMD);
    let mut vigilancia = Vigilancia::default();
    let mut vigiladas = unidades.to_vec();
    let mut causas: Vec<String> = Vec::new();
    loop {
        let pedida = inicio.elapsed();
        let estados = systemd::estado(&vigiladas).map_err(|causa| Insanas {
            causa,
            vanaheimd: false,
        })?;
        let l = Lectura {
            pedida,
            llegada: inicio.elapsed(),
        };
        // Se observan todas en cada vuelta, también las que ya cumplieron su ventana: si una se cae mientras otra
        // todavía no está sana, su ventana vuelve a empezar.
        let mut inestables: Vec<String> = Vec::new();
        let mut sin_socket = None;
        let mut caidas: Vec<String> = Vec::new();
        for u in &vigiladas {
            let o = estados.get(u).cloned().unwrap_or_default();
            match vigilancia.observar(u, &o, l) {
                Veredicto::Sana if u == VANAHEIMD => sin_socket = sirve_el_socket(&o).err(),
                Veredicto::Sana => {}
                Veredicto::Enferma(causa) => {
                    causas.push(causa);
                    if !seguir || u == VANAHEIMD {
                        return Err(Insanas {
                            causa: causas.join("; "),
                            vanaheimd: u == VANAHEIMD,
                        });
                    }
                    caidas.push(u.clone());
                }
                Veredicto::Esperando => inestables.push(u.clone()),
            }
        }
        vigiladas.retain(|u| !caidas.contains(u));
        let vanaheimd = sin_socket.is_some() || inestables.iter().any(|u| u == VANAHEIMD);
        if causas.is_empty() && inestables.is_empty() && !vanaheimd {
            return Ok(());
        }
        let vencido = inicio.elapsed() >= PLAZO;
        if vencido && !inestables.is_empty() {
            causas.push(format!(
                "{} no quedó active y estable {} s seguidos en {} s",
                inestables.join(", "),
                VENTANA.as_secs(),
                PLAZO.as_secs()
            ));
        }
        if vencido && let Some(motivo) = sin_socket {
            causas.push(format!(
                "{VANAHEIMD} corre, pero en {} s no sirvió {SOCKET}: {motivo}",
                PLAZO.as_secs()
            ));
        }
        // Sin vencer, solo hay causas si otra falló y se seguía por vanaheimd, que ya está sano.
        if vencido || (!causas.is_empty() && !vanaheimd) {
            return Err(Insanas {
                causa: causas.join("; "),
                vanaheimd,
            });
        }
        thread::sleep(PAUSA);
    }
}

/// `Ok` si [`SOCKET`] acepta conexiones y quien lo sirve es el proceso de `o`. A root lo echa sin decirle nada, así que
/// no se espera respuesta.
fn sirve_el_socket(o: &Observacion) -> Result<(), String> {
    let socket = ipc::conectar(Path::new(SOCKET), ESPERA_SOCKET).map_err(|e| match e.kind() {
        ErrorKind::NotFound => "no existe".to_string(),
        // A un fichero cualquiera tampoco se puede conectar, y vanaheimd no quita lo que no es suyo.
        _ if fs::symlink_metadata(SOCKET).is_ok_and(|m| !m.file_type().is_socket()) => {
            "en su sitio hay algo que no es un socket; mira qué es y quítalo".to_string()
        }
        ErrorKind::ConnectionRefused => "nadie escucha en él".to_string(),
        _ => format!("no se pudo conectar: {e}"),
    })?;
    // Lo apunta el kernel cuando el servidor empieza a escuchar, y nadie puede falsificarlo.
    let quien = rustix::net::sockopt::socket_peercred(&socket)
        .map_err(|e| format!("no se pudo saber quién lo sirve: {e}"))?
        .pid
        .as_raw_nonzero()
        .to_string();
    if quien == o.principal {
        Ok(())
    } else {
        Err(format!(
            "lo sirve el proceso {quien} y no el suyo, {}",
            o.principal
        ))
    }
}

#[cfg(test)]
mod pruebas {
    use super::{Lectura, VENTANA, Veredicto, Vigilancia};
    use crate::systemd::Observacion;
    use std::time::Duration;

    fn obs(activa: &str, sub: &str, inv: &str, n: &str) -> Observacion {
        Observacion {
            activa: activa.into(),
            sub: sub.into(),
            invocacion: inv.into(),
            reinicios: n.into(),
            principal: "7".into(),
        }
    }

    /// Una lectura que llega al momento.
    fn s(segundos: f64) -> Lectura {
        lenta(segundos, segundos)
    }

    fn lenta(pedida: f64, llegada: f64) -> Lectura {
        Lectura {
            pedida: Duration::from_secs_f64(pedida),
            llegada: Duration::from_secs_f64(llegada),
        }
    }

    #[test]
    fn lo_que_tarda_systemd_no_cuenta() {
        let o = obs("active", "running", "a", "0");
        // La segunda lectura pudo tomarse nada más pedirla.
        let mut v = Vigilancia::default();
        assert_eq!(v.observar("u", &o, s(0.0)), Veredicto::Esperando);
        assert_eq!(v.observar("u", &o, lenta(0.3, 6.0)), Veredicto::Esperando);
        assert_eq!(v.observar("u", &o, lenta(6.3, 6.4)), Veredicto::Sana);
        // Y la primera, justo antes de llegar.
        let mut v = Vigilancia::default();
        assert_eq!(v.observar("u", &o, lenta(0.0, 6.0)), Veredicto::Esperando);
        assert_eq!(v.observar("u", &o, s(6.3)), Veredicto::Esperando);
        assert_eq!(v.observar("u", &o, s(11.0)), Veredicto::Sana);
    }

    #[test]
    fn estable_durante_la_ventana_es_sana() {
        let mut v = Vigilancia::default();
        let o = obs("active", "running", "a", "0");
        assert_eq!(v.observar("u", &o, s(0.0)), Veredicto::Esperando);
        assert_eq!(v.observar("u", &o, s(2.0)), Veredicto::Esperando);
        assert_eq!(
            v.observar("u", &o, s(VENTANA.as_secs_f64())),
            Veredicto::Sana
        );
    }

    #[test]
    fn un_reinicio_automatico_reinicia_la_ventana() {
        let mut v = Vigilancia::default();
        assert_eq!(
            v.observar("u", &obs("active", "running", "a", "0"), s(0.0)),
            Veredicto::Esperando
        );
        assert_eq!(
            v.observar("u", &obs("activating", "auto-restart", "a", "0"), s(1.1)),
            Veredicto::Esperando
        );
        assert_eq!(
            v.observar("u", &obs("active", "running", "b", "1"), s(2.2)),
            Veredicto::Esperando
        );
        // A los 5 s del primer arranque todavía no lleva 5 s estable desde el segundo.
        assert_eq!(
            v.observar("u", &obs("active", "running", "b", "1"), s(5.0)),
            Veredicto::Esperando
        );
        assert_eq!(
            v.observar("u", &obs("active", "running", "b", "1"), s(7.3)),
            Veredicto::Sana
        );
    }

    #[test]
    fn cambio_de_invocacion_sin_verlo_caer_reinicia_la_ventana() {
        let mut v = Vigilancia::default();
        assert_eq!(
            v.observar("u", &obs("active", "running", "a", "0"), s(0.0)),
            Veredicto::Esperando
        );
        assert_eq!(
            v.observar("u", &obs("active", "running", "b", "1"), s(4.0)),
            Veredicto::Esperando
        );
        assert_eq!(
            v.observar("u", &obs("active", "running", "b", "1"), s(6.0)),
            Veredicto::Esperando
        );
        assert_eq!(
            v.observar("u", &obs("active", "running", "b", "1"), s(9.0)),
            Veredicto::Sana
        );
    }

    #[test]
    fn failed_o_parada_es_enferma() {
        let mut v = Vigilancia::default();
        assert!(matches!(
            v.observar("u", &obs("failed", "failed", "a", "5"), s(8.0)),
            Veredicto::Enferma(_)
        ));
        assert!(matches!(
            v.observar("u", &obs("inactive", "dead", "a", "0"), s(1.0)),
            Veredicto::Enferma(_)
        ));
    }
}

//! Salud tras reiniciar (X1 punto 6, decisión de Jeremi: solo `active`, sin `/metrics`).
//!
//! Una unidad reiniciada queda sana si, dentro de los 30 s siguientes, se observa de forma continuada durante
//! [`VENTANA`] con `ActiveState=active` y `SubState=running`, sin que cambien su `InvocationID` ni su `NRestarts`.
//! Con `Type=simple`, systemd da la unidad por `active` en cuanto hace el fork, y con `Restart=on-failure` vuelve a
//! estar `active` tras cada reinicio automático: un solo `is-active` daría por sana una versión que se cae en bucle.

use std::collections::{HashMap, HashSet};
use std::thread;
use std::time::{Duration, Instant};

use crate::systemd::{self, Observacion};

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

/// Lleva, por unidad, desde cuándo se la ve estable y con qué `InvocationID` y `NRestarts`.
#[derive(Debug, Default)]
pub struct Vigilancia {
    estable_desde: HashMap<String, (Duration, (String, String))>,
}

impl Vigilancia {
    /// Registra la observación `o` de `unidad` en el instante `t` (desde el reinicio).
    pub fn observar(&mut self, unidad: &str, o: &Observacion, t: Duration) -> Veredicto {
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
                if t.saturating_sub(*desde) >= VENTANA {
                    Veredicto::Sana
                } else {
                    Veredicto::Esperando
                }
            }
            _ => {
                self.estable_desde.insert(unidad.to_string(), (t, firma));
                Veredicto::Esperando
            }
        }
    }
}

/// Observa las unidades hasta que todas queden sanas (`Ok`) o una no pueda quedarlo o venza [`PLAZO`] (`Err` con la
/// causa).
pub fn vigilar(unidades: &[String]) -> Result<(), String> {
    let inicio = Instant::now();
    let mut vigilancia = Vigilancia::default();
    loop {
        let estados = systemd::estado(unidades)?;
        let t = inicio.elapsed();
        // Se observan todas en cada vuelta, también las que ya cumplieron su ventana: si una se cae mientras otra
        // todavía no está sana, su ventana vuelve a empezar.
        let mut sanas: HashSet<&String> = HashSet::new();
        for u in unidades {
            let o = estados.get(u).cloned().unwrap_or_default();
            match vigilancia.observar(u, &o, t) {
                Veredicto::Sana => {
                    sanas.insert(u);
                }
                Veredicto::Enferma(causa) => return Err(causa),
                Veredicto::Esperando => {}
            }
        }
        if sanas.len() == unidades.len() {
            return Ok(());
        }
        if t >= PLAZO {
            let pendientes: Vec<&str> = unidades
                .iter()
                .filter(|u| !sanas.contains(u))
                .map(String::as_str)
                .collect();
            return Err(format!(
                "{} no quedó active y estable {} s seguidos en {} s",
                pendientes.join(", "),
                VENTANA.as_secs(),
                PLAZO.as_secs()
            ));
        }
        thread::sleep(PAUSA);
    }
}

#[cfg(test)]
mod pruebas {
    use super::{VENTANA, Veredicto, Vigilancia};
    use crate::systemd::Observacion;
    use std::time::Duration;

    fn obs(activa: &str, sub: &str, inv: &str, n: &str) -> Observacion {
        Observacion {
            activa: activa.into(),
            sub: sub.into(),
            invocacion: inv.into(),
            reinicios: n.into(),
        }
    }

    fn s(segundos: f64) -> Duration {
        Duration::from_secs_f64(segundos)
    }

    #[test]
    fn estable_durante_la_ventana_es_sana() {
        let mut v = Vigilancia::default();
        let o = obs("active", "running", "a", "0");
        assert_eq!(v.observar("u", &o, s(0.0)), Veredicto::Esperando);
        assert_eq!(v.observar("u", &o, s(2.0)), Veredicto::Esperando);
        assert_eq!(v.observar("u", &o, VENTANA), Veredicto::Sana);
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

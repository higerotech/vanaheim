//! Si un destino del sondeo local está arriba o caído (AC-124). Las reglas están en ADR-0006, punto 6.

use core::time::Duration;

/// Sondeos fallidos seguidos para declarar caído un destino. Para recuperarlo basta uno bueno.
pub const FALLOS_PARA_CAIDO: u8 = 3;

/// Lo que se sabe de un destino.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum Estado {
    /// Aún no hay un sondeo bueno ni bastantes fallidos.
    #[default]
    Desconocido,
    /// Respondió, y desde entonces no ha fallado tres veces seguidas.
    Arriba,
    /// Falló tres veces seguidas o más.
    Caido,
}

/// La cuenta de sondeos de un destino. El reloj entra por parámetro, como en [`crate::estado`].
#[derive(Debug, Clone, Default)]
pub struct Histeresis {
    estado: Estado,
    fallos: u8,
    ultimo_contacto: Option<Duration>,
}

impl Histeresis {
    /// Sin ningún sondeo todavía.
    #[must_use]
    pub fn nueva() -> Self {
        Self::default()
    }

    /// Terminó un sondeo en el instante `ahora`.
    pub fn anotar(&mut self, ahora: Duration, bueno: bool) {
        if bueno {
            self.estado = Estado::Arriba;
            self.fallos = 0;
            self.ultimo_contacto = Some(ahora);
        } else {
            self.fallos = self.fallos.saturating_add(1);
            if self.fallos >= FALLOS_PARA_CAIDO {
                self.estado = Estado::Caido;
            }
        }
    }

    /// El estado después del último sondeo.
    #[must_use]
    pub const fn estado(&self) -> Estado {
        self.estado
    }

    /// Cuándo respondió por última vez.
    #[must_use]
    pub const fn ultimo_contacto(&self) -> Option<Duration> {
        self.ultimo_contacto
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn cae_con_tres_fallos_seguidos_y_vuelve_con_uno_bueno() {
        let mut h = Histeresis::nueva();
        let mut t = 0;
        let mut sondeo = |bueno| {
            t += 10;
            h.anotar(Duration::from_secs(t), bueno);
            (h.estado(), h.ultimo_contacto().map(|u| u.as_secs()))
        };
        assert_eq!(sondeo(false), (Estado::Desconocido, None));
        assert_eq!(sondeo(false), (Estado::Desconocido, None));
        assert_eq!(sondeo(false), (Estado::Caido, None));
        assert_eq!(sondeo(true), (Estado::Arriba, Some(40)));
        assert_eq!(sondeo(false), (Estado::Arriba, Some(40)));
        assert_eq!(sondeo(false), (Estado::Arriba, Some(40)));
        assert_eq!(sondeo(false), (Estado::Caido, Some(40)));
    }
}

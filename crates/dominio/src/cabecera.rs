//! Cuándo el sondeo local manda en la cabecera de Vör sobre el resumen (AC-121 y AC-122; X1 de T-023).

use crate::sondeo::Estado;

/// Lo que ha caído.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Caida {
    /// midgard no da señales: ni su ping, ni su DNS, ni Nornas.
    Midgard,
    /// midgard contesta, pero Nornas no.
    Yggdrasil,
}

/// `None` si manda el resumen. El ping y el DNS de midgard son `None` si no están configurados: entonces decide el otro.
///
/// Con `resumen_bueno`, la última petición a Nornas salió bien, y eso es más reciente que tres sondeos fallidos.
#[must_use]
pub fn caida(
    ping: Option<Estado>,
    dns: Option<Estado>,
    nornas: Option<Estado>,
    resumen_bueno: bool,
) -> Option<Caida> {
    if resumen_bueno || nornas != Some(Estado::Caido) {
        return None;
    }
    let alguno = |estado| [ping, dns].contains(&Some(estado));
    if alguno(Estado::Arriba) {
        Some(Caida::Yggdrasil)
    } else if alguno(Estado::Desconocido) {
        // Falta uno por medir: todavía puede contestar.
        None
    } else {
        alguno(Estado::Caido).then_some(Caida::Midgard)
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    const ARRIBA: Option<Estado> = Some(Estado::Arriba);
    const CAIDO: Option<Estado> = Some(Estado::Caido);
    const SIN_MEDIR: Option<Estado> = Some(Estado::Desconocido);

    #[test]
    fn quien_manda() {
        for (ping, dns, esperada) in [
            (CAIDO, CAIDO, Some(Caida::Midgard)),
            (CAIDO, None, Some(Caida::Midgard)),
            (None, CAIDO, Some(Caida::Midgard)),
            (ARRIBA, CAIDO, Some(Caida::Yggdrasil)),
            (CAIDO, ARRIBA, Some(Caida::Yggdrasil)),
            (SIN_MEDIR, ARRIBA, Some(Caida::Yggdrasil)),
            (CAIDO, SIN_MEDIR, None),
            (SIN_MEDIR, None, None),
            (None, None, None),
        ] {
            assert_eq!(caida(ping, dns, CAIDO, false), esperada, "{ping:?} {dns:?}");
            assert_eq!(caida(ping, dns, CAIDO, true), None, "{ping:?} {dns:?}");
            for nornas in [ARRIBA, SIN_MEDIR, None] {
                assert_eq!(caida(ping, dns, nornas, false), None, "{ping:?} {dns:?}");
            }
        }
    }
}

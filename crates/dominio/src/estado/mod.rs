//! Estado global de la casa según el resumen de Hlidskjalf, y hasta cuándo vale (AC-101, AC-110 y AC-112).
//!
//! Las reglas están en ADR-0006, punto 6. El reloj entra por parámetro: un instante monótono con origen cualquiera, así
//! que la hora del Pi no influye.

use core::time::Duration;

/// Hasta qué antigüedad vale un resumen; con más, SIN DATOS (AC-110). La tablet usa el mismo umbral.
pub const VIGENCIA: Duration = Duration::from_secs(60);

/// El valor de `estado_global.estado` del resumen.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EstadoGlobal {
    /// Sin incidentes.
    Normal,
    /// Algún incidente, ninguno crítico.
    Degradada,
    /// Algún incidente crítico.
    Critica,
    /// No se sabe si hay incidentes.
    SinDatos,
}

impl EstadoGlobal {
    /// Reconoce el valor tal como llega. Lo que solo se le parece (minúsculas, espacios) no es un estado.
    #[must_use]
    pub fn desde_texto(texto: &str) -> Option<Self> {
        match texto {
            "NORMAL" => Some(Self::Normal),
            "DEGRADADA" => Some(Self::Degradada),
            "CRITICA" => Some(Self::Critica),
            "SIN_DATOS" => Some(Self::SinDatos),
            _ => None,
        }
    }

    /// El mismo valor que usa el resumen.
    #[must_use]
    pub const fn como_texto(self) -> &'static str {
        match self {
            Self::Normal => "NORMAL",
            Self::Degradada => "DEGRADADA",
            Self::Critica => "CRITICA",
            Self::SinDatos => "SIN_DATOS",
        }
    }
}

/// Por qué no se pudo conseguir un resumen.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Fallo {
    /// Falta la dirección de Nornas o no vale.
    SinConfigurar,
    /// Falta el token o no vale; no se envía.
    TokenInvalido,
    /// Nornas respondió 401.
    SinAutorizacion,
    /// No hubo conexión o se agotó el plazo.
    SinRespuesta,
    /// Nornas respondió con otro código.
    Http,
    /// La respuesta no es un resumen.
    Ilegible,
}

/// Lo que se puede decir de la casa en un instante.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Cabecera {
    /// `None` solo con [`Fallo::SinAutorizacion`]: no se enseña ningún estado (AC-112).
    pub estado: Option<EstadoGlobal>,
    /// Antigüedad del último resumen; `None` si no ha llegado ninguno.
    pub edad: Option<Duration>,
    /// El fallo que sigue sin resolverse.
    pub fallo: Option<Fallo>,
}

/// Recuerda el último resumen bueno y el fallo pendiente.
#[derive(Debug, Clone, Default)]
pub struct Seguimiento {
    ultimo: Option<Ultimo>,
    fallo: Option<Fallo>,
}

#[derive(Debug, Clone)]
struct Ultimo {
    llegada: Duration,
    generado: Option<u64>,
    estado: EstadoGlobal,
}

impl Seguimiento {
    /// Sin ningún resumen todavía.
    #[must_use]
    pub fn nuevo() -> Self {
        Self::default()
    }

    /// Llegó un resumen. Con el mismo `generado` que el anterior manda su contenido, pero la antigüedad no se renueva:
    /// un Nornas parado que repite la misma respuesta tiene que caducar. Sin un estado reconocido, SIN DATOS.
    pub fn recibir(
        &mut self,
        ahora: Duration,
        generado: Option<u64>,
        estado: Option<EstadoGlobal>,
    ) {
        let llegada = match &self.ultimo {
            Some(u) if generado.is_some() && u.generado == generado => u.llegada,
            _ => ahora,
        };
        self.ultimo = Some(Ultimo {
            llegada,
            generado,
            estado: estado.unwrap_or(EstadoGlobal::SinDatos),
        });
        self.fallo = None;
    }

    /// No se consiguió un resumen.
    ///
    /// Un 401 anula el estado que hubiera, que no vuelve a salir hasta el siguiente resumen. Después, un fallo de la red
    /// o de Nornas no lo tapa: no dice nada nuevo del token. Uno de la configuración sí, porque es lo que hay que
    /// arreglar.
    pub fn fallar(&mut self, fallo: Fallo) {
        match fallo {
            Fallo::SinAutorizacion => {
                if let Some(u) = &mut self.ultimo {
                    u.estado = EstadoGlobal::SinDatos;
                }
            }
            Fallo::SinRespuesta | Fallo::Http | Fallo::Ilegible => {
                if self.fallo == Some(Fallo::SinAutorizacion) {
                    return;
                }
            }
            Fallo::SinConfigurar | Fallo::TokenInvalido => {}
        }
        self.fallo = Some(fallo);
    }

    /// La cabecera en el instante `ahora`.
    #[must_use]
    pub fn cabecera(&self, ahora: Duration) -> Cabecera {
        let edad = self
            .ultimo
            .as_ref()
            .map(|u| ahora.saturating_sub(u.llegada));
        let estado = match (&self.ultimo, edad) {
            _ if self.fallo == Some(Fallo::SinAutorizacion) => None,
            (Some(u), Some(edad)) if edad <= VIGENCIA => Some(u.estado),
            _ => Some(EstadoGlobal::SinDatos),
        };
        Cabecera {
            estado,
            edad,
            fallo: self.fallo,
        }
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    const fn s(segundos: u64) -> Duration {
        Duration::from_secs(segundos)
    }

    #[test]
    fn caduca_pasados_los_60_segundos() {
        let mut seg = Seguimiento::nuevo();
        assert_eq!(seg.cabecera(s(5)).estado, Some(EstadoGlobal::SinDatos));
        seg.recibir(s(100), Some(1), Some(EstadoGlobal::Normal));
        assert_eq!(seg.cabecera(s(160)).estado, Some(EstadoGlobal::Normal));
        let vieja = seg.cabecera(s(160) + Duration::from_nanos(1));
        assert_eq!(vieja.estado, Some(EstadoGlobal::SinDatos));
        // Una respuesta repetida no renueva la antigüedad.
        seg.recibir(s(161), Some(1), Some(EstadoGlobal::Critica));
        assert_eq!(seg.cabecera(s(161)).estado, Some(EstadoGlobal::SinDatos));
        seg.recibir(s(162), Some(2), Some(EstadoGlobal::Critica));
        assert_eq!(seg.cabecera(s(162)).estado, Some(EstadoGlobal::Critica));
    }

    #[test]
    fn el_401_anula_el_estado_hasta_el_siguiente_resumen() {
        let mut seg = Seguimiento::nuevo();
        seg.recibir(s(0), Some(1), Some(EstadoGlobal::Normal));
        seg.fallar(Fallo::SinAutorizacion);
        seg.fallar(Fallo::Http);
        let c = seg.cabecera(s(1));
        assert_eq!((c.estado, c.fallo), (None, Some(Fallo::SinAutorizacion)));
        seg.fallar(Fallo::TokenInvalido);
        seg.fallar(Fallo::SinRespuesta);
        let c = seg.cabecera(s(2));
        assert_eq!(c.estado, Some(EstadoGlobal::SinDatos));
        assert_eq!(c.fallo, Some(Fallo::SinRespuesta));
    }
}

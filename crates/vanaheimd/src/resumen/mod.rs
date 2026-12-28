//! Cliente del resumen v2 de Hlidskjalf (T-010; las reglas están en ADR-0006, punto 6) y lo último que se supo de él.

mod esquema;
mod informe;
mod lectura;
mod peticion;
mod texto;

use std::io::{self, Write};
use std::process::ExitCode;
use std::sync::Arc;
use std::thread;
use std::time::{Duration, Instant};

use dominio::estado::{EstadoGlobal, Fallo, Seguimiento, VIGENCIA};

use crate::configuracion::{self, Conf};
use crate::{Comun, bloquear, registrar};
use informe::Contenido;
pub use informe::Informe;

/// De inicio a inicio de cada petición.
const CICLO: Duration = Duration::from_secs(5);

/// Por qué no hay resumen. El detalle es para una persona y nunca lleva nada que venga de la respuesta.
struct Falla {
    fallo: Fallo,
    detalle: String,
}

impl Falla {
    fn nueva(fallo: Fallo, detalle: impl Into<String>) -> Self {
        Self {
            fallo,
            detalle: detalle.into(),
        }
    }
}

/// Lo que se sabe del resumen: el último que llegó y qué ha pasado desde entonces.
#[derive(Default)]
pub struct Visto {
    seguimiento: Seguimiento,
    contenido: Option<Arc<Contenido>>,
    /// El detalle del fallo que manda, que puede no ser el último (un 503 después de un 401).
    detalle: Option<String>,
}

impl Visto {
    fn anotar(&mut self, ahora: Duration, resultado: Result<Recibido, Falla>) {
        match resultado {
            Ok(r) => {
                self.seguimiento.recibir(ahora, r.generado, r.estado);
                self.contenido = Some(Arc::new(r.contenido));
                self.detalle = None;
            }
            Err(f) => {
                self.seguimiento.fallar(f.fallo);
                if self.seguimiento.cabecera(ahora).fallo == Some(f.fallo) {
                    self.detalle = Some(f.detalle);
                }
                // El token ya no vale: lo que se leyó con él no se vuelve a enseñar.
                if f.fallo == Fallo::SinAutorizacion {
                    self.contenido = None;
                }
            }
        }
    }

    /// La antigüedad del último resumen, si llegó alguno.
    pub fn edad(&self, ahora: Duration) -> Option<Duration> {
        self.seguimiento.cabecera(ahora).edad
    }

    /// Lo que se puede enseñar en el instante `ahora`.
    pub fn informe(&self, ahora: Duration) -> Informe {
        let cabecera = self.seguimiento.cabecera(ahora);
        let caducado = cabecera.edad.is_some_and(|e| e > VIGENCIA);
        // Con un resumen vigente, el estado y el motivo son los suyos aunque la última petición fallara.
        let detalle = match (&self.contenido, &self.detalle) {
            (Some(_), _) if !caducado => None,
            (Some(_), None) => Some(format!(
                "Nornas repite un resumen de hace más de {} s",
                VIGENCIA.as_secs()
            )),
            (_, detalle) => detalle.clone(),
        };
        Informe {
            cabecera,
            detalle,
            contenido: self.contenido.clone(),
            omitido: false,
        }
    }
}

/// Un resumen que acaba de llegar.
struct Recibido {
    estado: Option<EstadoGlobal>,
    generado: Option<u64>,
    contenido: Contenido,
}

/// Una petición completa, con la dirección y el token que haya ahora mismo en los ficheros.
fn consultar() -> Result<Recibido, Falla> {
    let direccion = Conf::leer()
        .resumen()
        .map_err(|d| Falla::nueva(Fallo::SinConfigurar, d))?;
    let token = configuracion::token().map_err(|d| Falla::nueva(Fallo::TokenInvalido, d))?;
    let cuerpo = peticion::pedir(&direccion, &token)?;
    lectura::leer(&cuerpo, &token)
        .and_then(|r| {
            Some(Recibido {
                estado: r.estado,
                generado: r.generado,
                contenido: Contenido::nuevo(r).ok()?,
            })
        })
        .ok_or_else(|| {
            Falla::nueva(
                Fallo::Ilegible,
                "la respuesta no es un objeto JSON que se pueda leer",
            )
        })
}

/// `vanaheimd --resumen`.
pub fn una_vez() -> ExitCode {
    let resultado = consultar();
    let llego = resultado.is_ok();
    let mut visto = Visto::default();
    visto.anotar(Duration::ZERO, resultado);
    let json = serde_json::to_value(visto.informe(Duration::ZERO)).unwrap_or_default();
    let escrito = writeln!(io::stdout(), "{json:#}");
    if llego && escrito.is_ok() {
        ExitCode::SUCCESS
    } else {
        ExitCode::FAILURE
    }
}

/// Pide el resumen para siempre: sin configuración o sin Nornas sigue en marcha y lo dice.
pub fn servicio(comun: &Comun) -> ! {
    let mut registrado = None;
    loop {
        let inicio = Instant::now();
        let resultado = consultar();
        let mut visto = bloquear(&comun.resumen);
        visto.anotar(comun.ahora(), resultado);
        let cabecera = visto.seguimiento.cabecera(comun.ahora());
        let detalle = visto.detalle.clone();
        drop(visto);
        // Solo los cambios, para no gastar la SD.
        let actual = (cabecera.estado, cabecera.fallo);
        if registrado != Some(actual) {
            registrar(&informe::linea(&cabecera, detalle.as_deref()));
            registrado = Some(actual);
        }
        thread::sleep(CICLO.saturating_sub(inicio.elapsed()));
    }
}

#[cfg(test)]
mod pruebas {
    use dominio::estado::EstadoGlobal;
    use serde_json::{Value, json};

    use super::*;

    fn recibido() -> Result<Recibido, Falla> {
        let contenido =
            json!({"version": 2, "estado_global": {"estado": "NORMAL", "motivo": "todo bien"}});
        let contenido = Contenido::nuevo(lectura::Resumen {
            estado: None,
            generado: None,
            incompletas: Vec::new(),
            contenido,
        });
        Ok(Recibido {
            estado: Some(EstadoGlobal::Normal),
            generado: Some(1),
            contenido: contenido.expect("se puede escribir"),
        })
    }

    fn ver(visto: &Visto, segundo: u64) -> [Value; 4] {
        let v = serde_json::to_value(visto.informe(Duration::from_secs(segundo))).expect("JSON");
        [
            v["cabecera"]["estado"].clone(),
            v["cabecera"]["motivo"].clone(),
            v["edad_s"].clone(),
            v["resumen"]["version"].clone(),
        ]
    }

    #[test]
    fn el_ultimo_resumen_se_conserva_salvo_tras_un_401() {
        let mut visto = Visto::default();
        visto.anotar(Duration::ZERO, recibido());
        let falla = |fallo, detalle| Err(Falla::nueva(fallo, detalle));
        visto.anotar(
            Duration::from_secs(5),
            falla(Fallo::SinRespuesta, "no contesta"),
        );
        assert_eq!(
            ver(&visto, 60),
            [json!("NORMAL"), json!("todo bien"), json!(60), json!(2)]
        );
        assert_eq!(
            ver(&visto, 61),
            [
                json!("SIN_DATOS"),
                json!("no contesta"),
                json!(61),
                json!(2)
            ]
        );
        visto.anotar(
            Duration::from_secs(62),
            falla(Fallo::SinAutorizacion, "401"),
        );
        visto.anotar(Duration::from_secs(63), falla(Fallo::Http, "503"));
        assert_eq!(
            ver(&visto, 64),
            [Value::Null, json!("401"), Value::Null, Value::Null]
        );
    }
}

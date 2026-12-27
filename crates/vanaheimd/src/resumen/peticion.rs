//! La petición a Nornas: un `GET` con el token, que no sale hacia ningún otro sitio.

use std::io::Read;
use std::time::Duration;

use dominio::estado::Fallo;
use ureq::Agent;
use ureq::http::Uri;
use ureq::http::header::{AUTHORIZATION, HeaderValue};

use super::Falla;
use crate::configuracion::Token;

/// Para la petición entera, desde la conexión hasta el último byte.
const PLAZO: Duration = Duration::from_secs(3);
/// Un resumen real ocupa unos 9 KB.
pub const CUERPO_MAXIMO: usize = 256 * 1024;

/// El cuerpo de una respuesta 200.
pub fn pedir(direccion: &Uri, token: &Token) -> Result<Vec<u8>, Falla> {
    let agente: Agent = Agent::config_builder()
        .timeout_global(Some(PLAZO))
        // ureq toma el proxy del entorno si no se le dice que no, y sigue redirecciones: el token iría con ellas.
        .proxy(None)
        .max_redirects(0)
        .max_redirects_will_error(false)
        .http_status_as_error(false)
        .user_agent("vanaheimd")
        .build()
        .into();
    let mut autorizacion =
        HeaderValue::from_str(&format!("Bearer {}", token.valor())).map_err(|_| {
            Falla::nueva(
                Fallo::TokenInvalido,
                "el token no cabe en una cabecera HTTP",
            )
        })?;
    autorizacion.set_sensitive(true);

    let respuesta = agente
        .get(direccion)
        .header(AUTHORIZATION, autorizacion)
        .call()
        .map_err(|e| sin_respuesta(&e))?;
    match respuesta.status().as_u16() {
        200 => {}
        401 => {
            return Err(Falla::nueva(
                Fallo::SinAutorizacion,
                "Nornas no acepta el token",
            ));
        }
        codigo => {
            return Err(Falla::nueva(
                Fallo::Http,
                format!("Nornas respondió con el código {codigo}"),
            ));
        }
    }
    let mut cuerpo = Vec::new();
    respuesta
        .into_body()
        .into_reader()
        .take(CUERPO_MAXIMO as u64 + 1)
        .read_to_end(&mut cuerpo)
        .map_err(|e| sin_respuesta(&ureq::Error::from(e)))?;
    if cuerpo.len() > CUERPO_MAXIMO {
        return Err(Falla::nueva(Fallo::Ilegible, "la respuesta pasa de 256 KB"));
    }
    Ok(cuerpo)
}

/// El texto del error de ureq no se enseña: puede citar lo que envió el servidor.
fn sin_respuesta(error: &ureq::Error) -> Falla {
    let detalle = if matches!(error, ureq::Error::Timeout(_)) {
        "Nornas no respondió en 3 s"
    } else {
        "no se pudo conectar con Nornas, o la conexión se cortó"
    };
    Falla::nueva(Fallo::SinRespuesta, detalle)
}

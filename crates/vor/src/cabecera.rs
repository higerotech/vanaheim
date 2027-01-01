//! Las dos líneas de arriba: qué pasa en la casa y, debajo, qué más no responde (X1 de T-023).

use std::time::Instant;

use dominio::cabecera::{Caida, caida};
use dominio::estado::EstadoGlobal;
use dominio::sondeo::Estado;
use ratatui::style::{Color, Style, Stylize};
use ratatui::text::{Line, Span};
use time::{Duration, OffsetDateTime, UtcOffset};

use crate::bloques::{antiguedad, recortar};
use crate::comun::Visto;
use crate::estado::{Mensaje, Sondeo};
use crate::pantalla::{RESUMEN_S, viejo};

/// La edad del resumen que se enseña, y si ya no es actual.
pub struct Edad {
    pub segundos: Option<f64>,
    pub caduco: bool,
}

/// El rótulo, su color y lo que se dice al lado.
type Titular = (&'static str, Color, String);

pub fn lineas(
    visto: &Visto,
    edad: &Edad,
    zona: UtcOffset,
    ahora: Instant,
    ancho: usize,
) -> Vec<Line<'static>> {
    let sin_noticias = visto.ultimo.is_none() || viejo(visto, ahora);
    let mut avisos = Vec::new();
    let (rotulo, color, detalle) = match &visto.ultimo {
        None => sin_datos("todavía no ha llegado ningún mensaje de vanaheimd".into()),
        Some((_, llegada)) if sin_noticias => {
            let hace = ahora.saturating_duration_since(*llegada).as_secs();
            sin_datos(format!(
                "último mensaje de vanaheimd: hace {}",
                antiguedad(hace)
            ))
        }
        Some((mensaje, llegada)) => {
            let caida = que_ha_caido(mensaje);
            avisos.extend(otros_caidos(&mensaje.sondeo, caida));
            let desde_el_mensaje = ahora.saturating_duration_since(*llegada).as_secs_f64();
            let contacto = |destinos: &[&str]| {
                let hace = mensaje.sondeo.contacto(destinos);
                ultimo_contacto(hace, desde_el_mensaje, visto.hora.to_offset(zona))
            };
            match caida {
                Some(Caida::Midgard) => (
                    "midgard no responde (sondeo local)",
                    Color::Red,
                    contacto(&["midgard", "dns_midgard", "nornas"]),
                ),
                Some(Caida::Yggdrasil) => (
                    "midgard vivo, Yggdrasil sin responder",
                    Color::Yellow,
                    contacto(&["nornas"]),
                ),
                None => del_resumen(mensaje, edad),
            }
        }
    };
    if visto.ilegible {
        avisos.push("último mensaje ilegible".into());
    }
    // Un corte breve no se anuncia: lo último que se supo sigue siendo reciente.
    if sin_noticias {
        avisos.extend(visto.corte.clone());
    }
    let rotulo = Span::styled(
        format!(" {rotulo} "),
        Style::new().fg(Color::Black).bg(color),
    );
    // Con un solo hueco, el titular más largo cabe justo en 80 columnas.
    let libre = ancho.saturating_sub(rotulo.width() + 1);
    vec![
        Line::from(vec![
            rotulo,
            Span::raw(format!(" {}", recortar(&detalle, libre))),
        ]),
        Line::from(format!(" {}", avisos.join(" · "))).fg(Color::Yellow),
    ]
}

fn sin_datos(detalle: String) -> Titular {
    ("SIN DATOS", Color::Gray, detalle)
}

fn que_ha_caido(mensaje: &Mensaje) -> Option<Caida> {
    let h = &mensaje.hlidskjalf;
    // Uno que no cupo en el mensaje también llegó: trae su edad.
    let resumen_bueno = h.fallo.is_none() && (h.resumen.is_some() || h.edad_s.is_some());
    let [ping, dns, nornas] =
        ["midgard", "dns_midgard", "nornas"].map(|d| mensaje.sondeo.estado(d));
    caida(ping, dns, nornas, resumen_bueno)
}

/// De qué más hay que avisar. Por midgard pasan su DNS e internet: con él caído no dicen nada nuevo.
fn otros_caidos(sondeo: &Sondeo, caida: Option<Caida>) -> Option<String> {
    let caido = |destino| sondeo.estado(destino) == Some(Estado::Caido);
    let nidavellir = caido("nidavellir");
    if caida == Some(Caida::Midgard) {
        return nidavellir
            .then(|| "nidavellir tampoco responde: puede ser la red del Pi".to_owned());
    }
    let otros: Vec<_> = [
        (nidavellir, "nidavellir"),
        (caido("dns_midgard"), "DNS de midgard"),
        (caido("internet_1") && caido("internet_2"), "internet"),
    ]
    .into_iter()
    .filter_map(|(caido, nombre)| caido.then_some(nombre))
    .collect();
    let verbo = match otros.len() {
        0 => return None,
        1 => "no responde",
        _ => "no responden",
    };
    Some(format!("{verbo}: {}", otros.join(", ")))
}

/// `hace`: los segundos que decía el mensaje. `recibido`: la hora del Pi cuando llegó. Cuánto hace no depende de ese reloj.
fn ultimo_contacto(hace: Option<f64>, desde_el_mensaje: f64, recibido: OffsetDateTime) -> String {
    let Some(hace) = hace else {
        return "sin contacto desde que arrancó vanaheimd".into();
    };
    let cuando = recibido
        .checked_sub(Duration::saturating_seconds_f64(hace))
        .map(|c| {
            let hora = format!("{:02}:{:02}, ", c.hour(), c.minute());
            if c.date() == recibido.date() {
                hora
            } else {
                format!("{:02}/{:02} {hora}", c.day(), u8::from(c.month()))
            }
        });
    format!(
        "último contacto {}hace {}",
        cuando.unwrap_or_default(),
        antiguedad((hace + desde_el_mensaje) as u64)
    )
}

/// El estado del resumen, salvo que ya no sea actual.
fn del_resumen(mensaje: &Mensaje, edad: &Edad) -> Titular {
    let h = &mensaje.hlidskjalf;
    let motivo = h.cabecera.motivo.as_ref().map_or("", |m| m.0.trim());
    let Some(estado) = h.cabecera.estado else {
        return ("sin autorización", Color::Gray, motivo.to_owned());
    };
    let ya_sin_datos = estado == EstadoGlobal::SinDatos;
    match edad.segundos {
        Some(s) if edad.caduco => {
            // Si lo dio por viejo vanaheimd, su motivo es la causa; si no, es el del estado que ya no vale.
            let lo_dijo = ya_sin_datos && h.edad_s.is_some_and(|s| s.floor() > RESUMEN_S);
            let causa = if lo_dijo && !motivo.is_empty() {
                motivo
            } else {
                causa(h.fallo.as_deref())
            };
            return sin_datos(format!(
                "el resumen es de hace {} · {causa}",
                antiguedad(s as u64)
            ));
        }
        None if h.resumen.is_some() && !ya_sin_datos => {
            return sin_datos("no se sabe de cuándo es el resumen".into());
        }
        _ => {}
    }
    let (texto, color) = match estado {
        EstadoGlobal::Normal => ("NORMAL", Color::Green),
        EstadoGlobal::Degradada => ("DEGRADADA", Color::Yellow),
        EstadoGlobal::Critica => ("CRITICA", Color::Red),
        EstadoGlobal::SinDatos => ("SIN DATOS", Color::Gray),
    };
    (texto, color, motivo.to_owned())
}

/// Por qué no hay un resumen más nuevo, según el `fallo` del mensaje.
fn causa(fallo: Option<&str>) -> &'static str {
    match fallo {
        None => "Nornas repite el mismo resumen",
        Some("sin_respuesta") => "Nornas no responde",
        Some("http") => "Nornas responde con un error",
        Some("ilegible") => "no se entiende lo que envía Nornas",
        Some("token_invalido") => "falta el token o no vale",
        Some("sin_configurar") => "falta la dirección de Nornas o no vale",
        Some("sin_autorizacion") => "Nornas no acepta el token",
        // De un vanaheimd más nuevo.
        Some(_) => "Nornas no da otro más nuevo",
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    /// 2027-01-02 a las 02:30 UTC, en una zona de cuatro horas menos: aún es día 1.
    fn recibido() -> OffsetDateTime {
        let zona = UtcOffset::from_hms(-4, 0, 0).expect("zona");
        let hora = OffsetDateTime::from_unix_timestamp(1_798_857_000).expect("hora");
        hora.to_offset(zona)
    }

    #[test]
    fn el_ultimo_contacto() {
        for (hace, esperado) in [
            (None, "sin contacto desde que arrancó vanaheimd"),
            (Some(725.0), "último contacto 22:17, hace 12 min"),
            (Some(86_400.0), "último contacto 31/12 22:30, hace 24 h"),
            // Antes del año -9999 no hay fecha que dar.
            (Some(1e15), "último contacto hace 11574074074 d"),
        ] {
            assert_eq!(ultimo_contacto(hace, 2.0, recibido()), esperado);
        }
    }

    #[test]
    fn los_titulares_mas_largos_caben_en_80_columnas() {
        let peor = ultimo_contacto(
            Some(59.0 * 60.0),
            0.0,
            recibido().replace_hour(0).expect("hora"),
        );
        assert_eq!(peor, "último contacto 31/12 23:31, hace 59 min");
        for detalle in [peor, ultimo_contacto(None, 0.0, recibido())] {
            let linea = format!(" midgard vivo, Yggdrasil sin responder  {detalle}");
            assert!(linea.chars().count() <= 80, "{linea}");
        }
    }
}

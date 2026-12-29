//! Lo que Vör entiende del mensaje `estado` de `ipc-v1.schema.json`. Los campos que no conoce se ignoran, para que una
//! sesión abierta aguante una actualización de `vanaheimd`; los que faltan en el resumen llegan como null.

use dominio::estado::EstadoGlobal;
use serde::de::{Deserialize, Deserializer, Error, IgnoredAny};

#[derive(Debug, serde::Deserialize)]
pub struct Mensaje {
    v: u64,
    tipo: String,
    /// La de `vanaheimd`.
    pub version: Texto,
    pub hlidskjalf: Hlidskjalf,
}

#[derive(Debug, serde::Deserialize)]
pub struct Hlidskjalf {
    pub cabecera: Cabecera,
    /// Segundos desde el último resumen bueno.
    pub edad_s: Option<f64>,
    pub resumen: Option<Resumen>,
    /// Las partes del resumen que faltan o llegaron mal.
    pub incompletas: Option<Vec<Texto>>,
}

#[derive(Debug, serde::Deserialize)]
pub struct Cabecera {
    /// `None`: sin autorización (AC-112).
    #[serde(deserialize_with = "estado")]
    pub estado: Option<EstadoGlobal>,
    pub motivo: Option<Texto>,
}

#[derive(Debug, serde::Deserialize)]
pub struct Resumen {
    /// Su hora, en segundos desde 1970.
    pub generado: Option<f64>,
    pub fuentes: Option<Fuentes>,
    pub wan: Option<Vec<Wan>>,
    pub incidentes: Option<Vec<Incidente>>,
    pub avisos: Option<Vec<Aviso>>,
    pub hallazgos: Option<Vec<Hallazgo>>,
    pub pia: Option<Pia>,
    /// midgard.
    pub host: Option<Host>,
    /// Los de midgard; los de los demás van en su host.
    pub servicios: Option<Vec<Servicio>>,
    pub hosts: Option<Vec<Host>>,
}

#[derive(Debug, serde::Deserialize)]
pub struct Fuentes {
    pub mimir: Option<bool>,
    pub gjallarhorn: Option<bool>,
}

/// En los números, 1 es que sí y 0 que no.
#[derive(Debug, serde::Deserialize)]
pub struct Wan {
    pub wan: Option<Texto>,
    pub up: Option<f64>,
    pub en_ruta: Option<f64>,
    pub perdida_pct: Option<f64>,
    pub latencia_p95_ms: Option<f64>,
    pub bajada_mbps: Option<f64>,
    pub subida_mbps: Option<f64>,
    pub slo_bajada_mbps: Option<f64>,
    pub slo_subida_mbps: Option<f64>,
    pub medicion_hace_s: Option<f64>,
    pub sleipnir_midiendo: Option<f64>,
}

#[derive(Debug, Default, serde::Deserialize)]
pub struct Pia {
    pub tunel_up: Option<f64>,
    pub desvio_activo: Option<f64>,
    pub equipos: Option<f64>,
}

/// El de midgard no trae `nombre`, `up` ni `servicios`.
#[derive(Debug, Default, serde::Deserialize)]
pub struct Host {
    pub nombre: Option<Texto>,
    pub up: Option<f64>,
    /// Cuánto hace de los datos de este host.
    pub thor_hace_s: Option<f64>,
    pub cpu_temperatura_c: Option<f64>,
    pub cpu_pct: Option<f64>,
    pub memoria_pct: Option<f64>,
    pub fs: Option<Vec<Fs>>,
    pub servicios: Option<Vec<Servicio>>,
    pub respaldos: Option<Vec<Respaldo>>,
    pub actualizacion: Option<Actualizacion>,
}

#[derive(Debug, serde::Deserialize)]
pub struct Fs {
    pub punto: Option<Texto>,
    pub montado: Option<f64>,
    pub tamano_bytes: Option<f64>,
    pub libre_bytes: Option<f64>,
}

#[derive(Debug, serde::Deserialize)]
pub struct Servicio {
    pub nombre: Option<Texto>,
    pub ok: Option<f64>,
}

#[derive(Debug, serde::Deserialize)]
pub struct Respaldo {
    pub nombre: Option<Texto>,
    pub hace_h: Option<f64>,
}

#[derive(Debug, serde::Deserialize)]
pub struct Actualizacion {
    /// De la última que salió bien.
    pub hace_s: Option<f64>,
    /// El de la última, saliera bien o no.
    pub resultado: Option<f64>,
}

#[derive(Debug, serde::Deserialize)]
pub struct Incidente {
    pub entidad: Option<Entidad>,
    pub severidad: Option<Texto>,
    pub titulo: Option<Texto>,
    pub desde: Option<Texto>,
    /// Solo importa cuántas son.
    pub alertas: Option<Vec<IgnoredAny>>,
}

/// A qué afecta algo.
#[derive(Debug, serde::Deserialize)]
pub struct Entidad {
    tipo: Option<Texto>,
    pub id: Option<Texto>,
    /// El equipo de un servicio, si se sabe.
    pub host: Option<Texto>,
}

/// No cambia el estado global: una alerta informativa o un recordatorio.
#[derive(Debug, serde::Deserialize)]
pub struct Aviso {
    pub entidad: Option<Entidad>,
    pub alerta: Option<Alerta>,
}

impl Aviso {
    pub fn titulo(&self) -> Option<&Texto> {
        self.alerta.as_ref()?.titulo.as_ref()
    }

    pub fn desde(&self) -> Option<&Texto> {
        self.alerta.as_ref()?.desde.as_ref()
    }
}

#[derive(Debug, serde::Deserialize)]
pub struct Alerta {
    pub titulo: Option<Texto>,
    pub desde: Option<Texto>,
}

/// Una alerta silenciada o un contador de disco estable, según su origen.
#[derive(Debug, serde::Deserialize)]
pub struct Hallazgo {
    pub origen: Option<Texto>,
    pub entidad: Option<Entidad>,
    pub titulo: Option<Texto>,
    pub silencio: Option<Silencio>,
}

#[derive(Debug, serde::Deserialize)]
pub struct Silencio {
    pub hasta: Option<Texto>,
}

impl Incidente {
    /// La WAN a la que afecta; `None` si es de otra cosa.
    pub fn wan(&self) -> Option<&str> {
        let entidad = self.entidad.as_ref()?;
        let es_wan = entidad.tipo.as_ref().is_some_and(|t| t.0 == "wan");
        es_wan.then(|| entidad.id.as_ref().map_or("", |id| &id.0))
    }
}

/// Un texto que ya se puede escribir en la terminal.
#[derive(Debug, serde::Deserialize)]
#[serde(from = "String")]
pub struct Texto(pub String);

impl From<String> for Texto {
    fn from(texto: String) -> Self {
        Self(limpiar(&texto))
    }
}

/// Más de lo que cabe en una línea.
const LARGO: usize = 400;

/// Quita lo que daría órdenes a la terminal o cambiaría el orden de lo que se lee (AC-114).
fn limpiar(texto: &str) -> String {
    texto
        .chars()
        .filter(|c| !invisible(*c))
        .map(|c| match c {
            '\u{2028}' | '\u{2029}' => ' ',
            c if c.is_control() => ' ',
            c => c,
        })
        .take(LARGO)
        .collect()
}

/// Los que Unicode manda no dibujar (`Default_Ignorable_Code_Point`), entre ellos los de dirección del texto, y las
/// anotaciones entre líneas.
const fn invisible(c: char) -> bool {
    matches!(c, '\u{ad}' | '\u{34f}' | '\u{61c}' | '\u{3164}' | '\u{feff}' | '\u{ffa0}'
        | '\u{115f}'..='\u{1160}' | '\u{17b4}'..='\u{17b5}' | '\u{180b}'..='\u{180f}'
        | '\u{200b}'..='\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2060}'..='\u{206f}'
        | '\u{fe00}'..='\u{fe0f}' | '\u{fff0}'..='\u{fffb}' | '\u{1bca0}'..='\u{1bca3}'
        | '\u{1d173}'..='\u{1d17a}' | '\u{e0000}'..='\u{e0fff}')
}

/// Un estado que no se conoce no se puede enseñar como si nada: el mensaje es ilegible.
fn estado<'de, D: Deserializer<'de>>(d: D) -> Result<Option<EstadoGlobal>, D::Error> {
    Option::<String>::deserialize(d)?
        .map(|texto| EstadoGlobal::desde_texto(&texto).ok_or_else(|| Error::custom("estado")))
        .transpose()
}

/// `None` si es ilegible.
pub fn leer(datos: &[u8]) -> Option<Mensaje> {
    let mensaje: Mensaje = serde_json::from_slice(datos).ok()?;
    (mensaje.v == 1 && mensaje.tipo == "estado").then_some(mensaje)
}

#[cfg(test)]
mod pruebas {
    use super::*;

    const BUENO: &str = r#"{"v":1,"tipo":"estado","version":"1.0","nuevo":[{}],
        "hlidskjalf":{"cabecera":{"estado":null,"motivo":null},"resumen":null}}"#;

    #[test]
    fn un_mensaje_legible() {
        let m = leer(BUENO.as_bytes()).expect("legible");
        assert!(m.hlidskjalf.cabecera.estado.is_none() && m.hlidskjalf.resumen.is_none());
    }

    #[test]
    fn uno_ilegible() {
        for (de, a) in [
            (r#""v":1"#, r#""v":2"#),
            (r#""tipo":"estado""#, r#""tipo":"serie""#),
            (r#""estado":null"#, r#""estado":"BIEN""#),
            // Que falte el estado no es lo mismo que no tener autorización.
            (r#""estado":null,"#, ""),
            (r#""resumen":null"#, r#""resumen":"x""#),
        ] {
            let malo = BUENO.replacen(de, a, 1);
            assert_ne!(malo, BUENO);
            assert!(leer(malo.as_bytes()).is_none(), "{malo}");
        }
    }

    #[test]
    fn los_textos_no_dan_ordenes() {
        assert_eq!(limpiar("a\u{1b}[2Jb"), "a [2Jb");
        assert_eq!(limpiar("a\r\n\u{9b}\u{2028}b"), "a    b");
        assert_eq!(limpiar("a\u{202e}\u{200b}\u{2066}b"), "ab");
        assert_eq!(limpiar("Conexión 回線"), "Conexión 回線");
    }
}

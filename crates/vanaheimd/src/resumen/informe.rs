//! Lo que `vanaheimd` enseña del resumen: el JSON de `--resumen` y del socket, que es el mismo, y las líneas del registro.
//! Los formatos los fijan `ipc-v1.schema.json` y las suites protegidas (`tests/aceptacion/US-011/README.md`).

use std::sync::Arc;

use dominio::estado::{Cabecera, EstadoGlobal, Fallo};
use serde::ser::{Serialize, SerializeMap, Serializer};
use serde_json::value::{RawValue, to_raw_value};
use serde_json::{Value, json};

use super::lectura::Resumen;

/// La versión del resumen para la que está escrito `esquema`.
const VERSION: i64 = 2;

/// Un resumen recibido, listo para enseñarlo las veces que haga falta.
pub struct Contenido {
    motivo: Value,
    version: Value,
    aviso_version: Option<String>,
    incompletas: Vec<&'static str>,
    /// Ya escrito: se guarda una vez y todas las sesiones envían los mismos bytes, sin copias.
    texto: Box<RawValue>,
}

impl Contenido {
    pub fn nuevo(resumen: Resumen) -> serde_json::Result<Self> {
        let contenido = &resumen.contenido;
        Ok(Self {
            motivo: contenido["estado_global"]["motivo"].clone(),
            version: contenido["version"].clone(),
            aviso_version: aviso_version(&contenido["version"]),
            texto: to_raw_value(contenido)?,
            incompletas: resumen.incompletas,
        })
    }
}

/// Lo que se sabe del resumen en un instante.
pub struct Informe {
    pub cabecera: Cabecera,
    /// Por qué el estado no es el del resumen, si no lo es.
    pub detalle: Option<String>,
    /// El último resumen, salvo tras un 401.
    pub contenido: Option<Arc<Contenido>>,
    /// El resumen no cabe en el mensaje: sale todo lo demás.
    pub omitido: bool,
}

impl Serialize for Informe {
    fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> {
        let c = self.contenido.as_deref();
        let motivo = match (&self.detalle, c) {
            (Some(detalle), _) => json!(detalle),
            (None, Some(c)) => c.motivo.clone(),
            (None, None) => Value::Null,
        };
        let mut m = s.serialize_map(None)?;
        m.serialize_entry(
            "cabecera",
            &json!({
                "estado": self.cabecera.estado.map(EstadoGlobal::como_texto),
                "texto": texto(self.cabecera.estado),
                "motivo": motivo,
            }),
        )?;
        m.serialize_entry("fallo", &self.cabecera.fallo.map(nombre))?;
        // La antigüedad es la del resumen que se enseña.
        let edad = self.cabecera.edad.filter(|_| c.is_some());
        m.serialize_entry("edad_s", &edad.map(|e| e.as_secs()))?;
        m.serialize_entry("version", &c.map(|c| &c.version))?;
        m.serialize_entry("aviso_version", &c.and_then(|c| c.aviso_version.as_ref()))?;
        m.serialize_entry("incompletas", c.map_or(&[][..], |c| &c.incompletas))?;
        let texto = c.filter(|_| !self.omitido).map(|c| &c.texto);
        m.serialize_entry("resumen", &texto)?;
        m.end()
    }
}

/// La línea del registro para un cambio de estado o de fallo.
pub fn linea(cabecera: &Cabecera, detalle: Option<&str>) -> String {
    let estado = cabecera
        .estado
        .map_or("SIN_AUTORIZACION", EstadoGlobal::como_texto);
    let fallo = cabecera.fallo.map_or("ninguno", nombre);
    let mut linea = format!("resumen: estado={estado} fallo={fallo}");
    if let Some(detalle) = detalle {
        linea.push_str(" · ");
        linea.push_str(detalle);
    }
    linea
}

/// Lo que lee una persona en la cabecera.
const fn texto(estado: Option<EstadoGlobal>) -> &'static str {
    match estado {
        Some(EstadoGlobal::SinDatos) => "SIN DATOS",
        Some(otro) => otro.como_texto(),
        None => "sin autorización",
    }
}

const fn nombre(fallo: Fallo) -> &'static str {
    match fallo {
        Fallo::SinConfigurar => "sin_configurar",
        Fallo::TokenInvalido => "token_invalido",
        Fallo::SinAutorizacion => "sin_autorizacion",
        Fallo::SinRespuesta => "sin_respuesta",
        Fallo::Http => "http",
        Fallo::Ilegible => "ilegible",
    }
}

/// El aviso de AC-113.
fn aviso_version(version: &Value) -> Option<String> {
    if version.as_i64() == Some(VERSION) {
        None
    } else if version.is_null() {
        Some(format!(
            "el resumen no dice una versión legible; se esperaba la {VERSION}"
        ))
    } else {
        Some(format!(
            "el resumen es de la versión {version}; se esperaba la {VERSION}"
        ))
    }
}

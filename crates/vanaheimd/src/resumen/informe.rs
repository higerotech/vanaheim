//! Lo que `vanaheimd` enseña: el JSON de `--resumen` y las líneas del registro. Los formatos los fija la suite protegida
//! (`tests/aceptacion/US-011/README.md`).

use std::time::Duration;

use dominio::estado::{Cabecera, EstadoGlobal, Fallo, Seguimiento};
use serde_json::{Value, json};

use super::Falla;
use super::lectura::Resumen;

/// La versión del resumen para la que está escrito `esquema`.
const VERSION: i64 = 2;

/// El resultado de una petición.
pub fn json(resultado: &Result<Resumen, Falla>) -> Value {
    let mut seguimiento = Seguimiento::nuevo();
    match resultado {
        Ok(r) => seguimiento.recibir(Duration::ZERO, r.generado, r.estado),
        Err(f) => seguimiento.fallar(f.fallo),
    }
    let cabecera = seguimiento.cabecera(Duration::ZERO);
    let (motivo, version, aviso, incompletas, contenido) = match resultado {
        Ok(r) => (
            r.contenido["estado_global"]["motivo"].clone(),
            r.contenido["version"].clone(),
            aviso_version(&r.contenido["version"]),
            r.incompletas.clone(),
            r.contenido.clone(),
        ),
        Err(f) => (
            f.detalle.clone().into(),
            Value::Null,
            None,
            Vec::new(),
            Value::Null,
        ),
    };
    json!({
        "cabecera": {
            "estado": cabecera.estado.map(EstadoGlobal::como_texto),
            "texto": texto(cabecera.estado),
            "motivo": motivo,
        },
        "fallo": cabecera.fallo.map(nombre),
        "edad_s": cabecera.edad.map(|e| e.as_secs()),
        "version": version,
        "aviso_version": aviso,
        "incompletas": incompletas,
        "resumen": contenido,
    })
}

/// La línea del registro para un cambio de estado o de fallo.
pub fn linea(cabecera: &Cabecera, falla: Option<&Falla>) -> String {
    let estado = cabecera
        .estado
        .map_or("SIN_AUTORIZACION", EstadoGlobal::como_texto);
    let fallo = cabecera.fallo.map_or("ninguno", nombre);
    let mut linea = format!("resumen: estado={estado} fallo={fallo}");
    // El detalle es del último fallo, que puede no ser el que manda (un 503 después de un 401).
    if let Some(f) = falla.filter(|f| cabecera.fallo == Some(f.fallo)) {
        linea.push_str(" · ");
        linea.push_str(&f.detalle);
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

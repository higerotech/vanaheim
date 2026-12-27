//! Lectura tolerante del resumen (AC-113): se queda con lo que entiende y anota qué partes llegaron incompletas.
//!
//! Recorre el JSON según llega, guiada por `esquema`. Lo desconocido se salta sin construirlo, así que una respuesta
//! hostil no se convierte en decenas de MB en memoria (el servicio tiene 30, ADR-0002).

use std::cell::Cell;
use std::fmt;

use dominio::estado::EstadoGlobal;
use serde::de::{DeserializeSeed, Deserializer, IgnoredAny, MapAccess, SeqAccess, Visitor};
use serde_json::{Map, Value};

use super::esquema::{Campo, PARTES, Tipo};
use super::texto;
use crate::configuracion::Token;

/// Elementos de todas las listas juntas. Un resumen real tiene unos cien; los que pasen de aquí se dejan fuera y su parte
/// queda incompleta.
const ELEMENTOS_MAXIMOS: usize = 4000;

/// Lo que se entendió de un resumen.
pub struct Resumen {
    /// `None` si `estado_global.estado` falta o no se reconoce.
    pub estado: Option<EstadoGlobal>,
    /// Marca de tiempo de Nornas, en segundos.
    pub generado: Option<u64>,
    /// Partes de primer nivel que faltan o tienen algo ilegible. Sin `version`, que tiene su propio aviso.
    pub incompletas: Vec<&'static str>,
    /// Las partes conocidas, con los nombres del esquema y los textos limpios. Lo ilegible va a `null`.
    pub contenido: Value,
}

/// Lee el cuerpo de la respuesta. `None` si no es un objeto JSON.
pub fn leer(cuerpo: &[u8], token: &Token) -> Option<Resumen> {
    // Lo desconocido se salta sin mirar su contenido, así que el UTF-8 se comprueba antes y en todo.
    let texto = cambiar_sustitutos_sueltos(std::str::from_utf8(cuerpo).ok()?);
    let contexto = Contexto {
        token,
        elementos: Cell::new(ELEMENTOS_MAXIMOS),
    };
    let mut json = serde_json::Deserializer::from_str(&texto);
    let (partes, completas) = json.deserialize_map(Raiz(&contexto)).ok()?;
    json.end().ok()?;

    let incompletas = PARTES
        .iter()
        .zip(completas)
        .filter(|(parte, completa)| !completa && parte.nombre != "version")
        .map(|(parte, _)| parte.nombre)
        .collect();
    let contenido = Value::Object(partes);
    Some(Resumen {
        estado: contenido["estado_global"]["estado"]
            .as_str()
            .and_then(EstadoGlobal::desde_texto),
        generado: contenido["generado"].as_u64(),
        incompletas,
        contenido,
    })
}

/// Cambia por U+FFFD cada escape `\ud800` a `\udfff` sin su pareja.
///
/// Nornas recorta los textos contando en UTF-16, así que puede partir un emoji. JavaScript manda y lee esa mitad sin
/// problema, pero serde_json rechaza el documento entero, y con él un incidente crítico.
fn cambiar_sustitutos_sueltos(json: &str) -> String {
    /// El valor de `\uXXXX`, si `resto` empieza por ahí.
    fn escape(resto: &str) -> Option<u16> {
        let cifras = resto.strip_prefix("\\u")?.get(..4)?;
        u16::from_str_radix(cifras, 16).ok()
    }
    let mut salida = String::with_capacity(json.len());
    let mut resto = json;
    while let Some(i) = resto.find('\\') {
        salida.push_str(&resto[..i]);
        resto = &resto[i..];
        let largo = match escape(resto) {
            Some(0xD800..=0xDBFF) if matches!(escape(&resto[6..]), Some(0xDC00..=0xDFFF)) => 12,
            Some(0xD800..=0xDFFF) => {
                salida.push('\u{FFFD}');
                resto = &resto[6..];
                continue;
            }
            Some(_) => 6,
            // Otro escape, como `\\`: la barra y lo que la sigue van juntos.
            None => 1 + resto[1..].chars().next().map_or(0, char::len_utf8),
        };
        salida.push_str(&resto[..largo]);
        resto = &resto[largo..];
    }
    salida.push_str(resto);
    salida
}

struct Contexto<'a> {
    token: &'a Token,
    /// Los que aún se admiten.
    elementos: Cell<usize>,
}

/// Los campos conocidos de un objeto y, en el orden del esquema, si cada uno llegó completo.
type Leido = (Map<String, Value>, Vec<bool>);

/// Lee un objeto que tiene los `campos` del esquema.
fn leer_objeto<'de, A: MapAccess<'de>>(
    mut acceso: A,
    campos: &'static [Campo],
    contexto: &Contexto<'_>,
) -> Result<Leido, A::Error> {
    let mut objeto = Map::new();
    let mut completos: Vec<bool> = campos.iter().map(|c| !c.obligatorio).collect();
    while let Some(clave) = acceso.next_key::<String>()? {
        if let Some(i) = campos.iter().position(|c| c.nombre == clave) {
            let tipo = campos[i].tipo;
            let (valor, completo) = acceso.next_value_seed(Semilla { tipo, contexto })?;
            objeto.insert(clave, valor);
            completos[i] = completo;
        } else {
            acceso.next_value::<IgnoredAny>()?;
        }
    }
    for campo in campos.iter().filter(|c| c.obligatorio) {
        if !objeto.contains_key(campo.nombre) {
            objeto.insert(campo.nombre.to_owned(), Value::Null);
        }
    }
    Ok((objeto, completos))
}

/// El resumen entero, que tiene que ser un objeto.
struct Raiz<'a>(&'a Contexto<'a>);

impl<'de> Visitor<'de> for Raiz<'_> {
    type Value = Leido;

    fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("un resumen")
    }

    fn visit_map<A: MapAccess<'de>>(self, acceso: A) -> Result<Self::Value, A::Error> {
        leer_objeto(acceso, PARTES, self.0)
    }
}

/// Lee un valor del tipo que se espera. Devuelve el valor y si está completo; si es de otro tipo, `null` e incompleto.
struct Semilla<'a> {
    tipo: Tipo,
    contexto: &'a Contexto<'a>,
}

const ILEGIBLE: (Value, bool) = (Value::Null, false);

impl<'de> DeserializeSeed<'de> for Semilla<'_> {
    type Value = (Value, bool);

    fn deserialize<D: Deserializer<'de>>(self, d: D) -> Result<Self::Value, D::Error> {
        d.deserialize_any(self)
    }
}

impl<'de> Visitor<'de> for Semilla<'_> {
    type Value = (Value, bool);

    fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("un valor del resumen")
    }

    fn visit_unit<E>(self) -> Result<Self::Value, E> {
        let admite_null = matches!(
            self.tipo,
            Tipo::Numero | Tipo::EnteroONull | Tipo::TextoONull | Tipo::ObjetoONull(_)
        );
        Ok((Value::Null, admite_null))
    }

    fn visit_bool<E>(self, v: bool) -> Result<Self::Value, E> {
        Ok(match self.tipo {
            Tipo::Booleano => (v.into(), true),
            _ => ILEGIBLE,
        })
    }

    fn visit_u64<E>(self, v: u64) -> Result<Self::Value, E> {
        Ok(match self.tipo {
            Tipo::Numero | Tipo::Entero | Tipo::EnteroONull => (v.into(), true),
            _ => ILEGIBLE,
        })
    }

    fn visit_i64<E>(self, v: i64) -> Result<Self::Value, E> {
        Ok(match self.tipo {
            Tipo::Numero | Tipo::Entero | Tipo::EnteroONull => (v.into(), true),
            _ => ILEGIBLE,
        })
    }

    fn visit_f64<E>(self, v: f64) -> Result<Self::Value, E> {
        Ok(match self.tipo {
            Tipo::Numero => (v.into(), true),
            _ => ILEGIBLE,
        })
    }

    fn visit_str<E>(self, v: &str) -> Result<Self::Value, E> {
        Ok(match self.tipo {
            Tipo::Texto | Tipo::TextoONull => (texto::limpiar(v, self.contexto.token).into(), true),
            // Uno que no se reconoce sale como SIN_DATOS: limpio, «NOR<control>MAL» se leería como NORMAL.
            Tipo::Estado => {
                let estado = EstadoGlobal::desde_texto(v).unwrap_or(EstadoGlobal::SinDatos);
                (estado.como_texto().into(), true)
            }
            _ => ILEGIBLE,
        })
    }

    fn visit_map<A: MapAccess<'de>>(self, mut acceso: A) -> Result<Self::Value, A::Error> {
        if let Tipo::Objeto(campos) | Tipo::ObjetoONull(campos) = self.tipo {
            let (objeto, completos) = leer_objeto(acceso, campos, self.contexto)?;
            return Ok((objeto.into(), completos.into_iter().all(|c| c)));
        }
        while acceso.next_entry::<IgnoredAny, IgnoredAny>()?.is_some() {}
        Ok(ILEGIBLE)
    }

    fn visit_seq<A: SeqAccess<'de>>(self, mut acceso: A) -> Result<Self::Value, A::Error> {
        let Tipo::Lista(campos, identificador) = self.tipo else {
            while acceso.next_element::<IgnoredAny>()?.is_some() {}
            return Ok(ILEGIBLE);
        };
        let contexto = self.contexto;
        let mut lista = Vec::new();
        let mut completa = true;
        loop {
            let Some(quedan) = contexto.elementos.get().checked_sub(1) else {
                while acceso.next_element::<IgnoredAny>()?.is_some() {
                    completa = false;
                }
                break;
            };
            // Se descuenta antes de leerlo: sus propias listas gastan de la misma cuenta.
            contexto.elementos.set(quedan);
            let tipo = Tipo::Objeto(campos);
            let Some((elemento, completo)) =
                acceso.next_element_seed(Semilla { tipo, contexto })?
            else {
                break;
            };
            completa &= completo;
            let se_identifica = identificador.is_none_or(|id| !elemento[id].is_null());
            if elemento.is_object() && se_identifica {
                lista.push(elemento);
            }
        }
        Ok((lista.into(), completa))
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn leido(cuerpo: &str) -> Option<Resumen> {
        leer(cuerpo.as_bytes(), &Token::de_prueba(&"t".repeat(32)))
    }

    #[test]
    fn lo_desconocido_se_ignora_y_lo_ilegible_se_anota() {
        let r = leido(r#"{"nuevo": [[{}]], "generado": 5, "estado_global": {"estado": "NOR\u0007MAL", "motivo": null},
            "servicios": [{"tipo": "unidad", "nombre": "a", "ok": "1", "x": 1}, {"tipo": "unidad", "ok": 1}, 3]}"#)
        .expect("es un objeto");
        assert_eq!(
            (r.estado, r.generado),
            (Some(EstadoGlobal::SinDatos), Some(5))
        );
        assert!(!r.incompletas.contains(&"estado_global") && r.incompletas.contains(&"wan"));
        assert!(r.incompletas.contains(&"servicios") && r.contenido.get("nuevo").is_none());
        let esperado = serde_json::json!([{"tipo": "unidad", "nombre": "a", "ok": null}]);
        assert_eq!(r.contenido["servicios"], esperado);
    }

    #[test]
    fn un_emoji_partido_no_tira_el_resumen() {
        for (llega, sale) in [
            ("a\\ud83d", "a\u{FFFD}"),
            ("\\udf33b", "\u{FFFD}b"),
            ("\\ud83d\\ud83c\\udf33", "\u{FFFD}🌳"),
            ("\\\\ud83d \\n\\u00f1", "\\ud83d  ñ"),
        ] {
            let r = leido(&format!(
                r#"{{"estado_global": {{"estado": "CRITICA", "motivo": "{llega}"}}}}"#
            ))
            .expect("se puede leer");
            assert_eq!(r.estado, Some(EstadoGlobal::Critica));
            assert_eq!(r.contenido["estado_global"]["motivo"], sale, "{llega}");
        }
    }

    #[test]
    fn solo_vale_un_objeto_json_entero() {
        for mal in ["", "[]", "null", "{} {}", r#"{"version": 2"#] {
            assert!(leido(mal).is_none(), "{mal}");
        }
    }

    #[test]
    fn las_listas_enormes_se_cortan_y_se_dice() {
        let servicio = r#"{"tipo": "unidad", "nombre": "a", "ok": 1},"#;
        let caso = |n: usize| {
            let lista = servicio.repeat(n);
            let r = leido(&format!(
                r#"{{"servicios": [{}]}}"#,
                lista.trim_end_matches(',')
            ))
            .expect("es un objeto");
            let largo = r.contenido["servicios"].as_array().map_or(0, Vec::len);
            (largo, r.incompletas.contains(&"servicios"))
        };
        assert_eq!(caso(ELEMENTOS_MAXIMOS), (ELEMENTOS_MAXIMOS, false));
        assert_eq!(caso(ELEMENTOS_MAXIMOS + 1), (ELEMENTOS_MAXIMOS, true));
    }
}

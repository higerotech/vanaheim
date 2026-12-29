//! Qué se entiende del resumen: las partes y los campos obligatorios de `hlidskjalf-resumen-v2.schema.json` (yggdrasil).
//!
//! Aquí solo está la forma. De las restricciones del esquema (patrones, enumerados, mínimos) no se comprueba ninguna:
//! un valor que hoy no se conoce, como una severidad nueva, se enseña tal cual (AC-113).

/// Un campo con nombre de un objeto.
pub struct Campo {
    pub nombre: &'static str,
    pub tipo: Tipo,
    /// Si no es obligatorio, que falte no deja incompleta la parte.
    pub obligatorio: bool,
}

/// Lo que se espera encontrar en un campo.
#[derive(Clone, Copy)]
pub enum Tipo {
    /// Número o `null`: Nornas manda `null` cuando Mimir no tiene el dato.
    Numero,
    Entero,
    EnteroONull,
    Booleano,
    Texto,
    TextoONull,
    /// `estado_global.estado`, que se compara tal como llega.
    Estado,
    Objeto(&'static [Campo]),
    ObjetoONull(&'static [Campo]),
    /// Lista de objetos. Con identificador, un elemento sin él no se puede enseñar y se quita.
    Lista(&'static [Campo], Option<&'static str>),
}

use Tipo::{
    Booleano, Entero, EnteroONull, Estado, Lista, Numero, Objeto, ObjetoONull, Texto, TextoONull,
};

const fn campo(nombre: &'static str, tipo: Tipo) -> Campo {
    Campo {
        nombre,
        tipo,
        obligatorio: true,
    }
}

const fn opcional(nombre: &'static str, tipo: Tipo) -> Campo {
    Campo {
        nombre,
        tipo,
        obligatorio: false,
    }
}

/// Las partes de primer nivel.
pub const PARTES: &[Campo] = &[
    campo("version", Entero),
    campo("generado", Entero),
    campo("fuentes", Objeto(FUENTES)),
    campo("hogar", Objeto(HOGAR)),
    campo("wan", Lista(WAN, Some("wan"))),
    campo("alertas", Lista(ALERTA_V1, Some("nombre"))),
    campo("host", Objeto(HOST)),
    campo("servicios", Lista(SERVICIO, Some("nombre"))),
    campo("hosts", Lista(OTRO_HOST, Some("nombre"))),
    campo("estado_global", Objeto(ESTADO_GLOBAL)),
    campo("contadores", Objeto(CONTADORES)),
    campo("incidentes", Lista(INCIDENTE, Some("id"))),
    campo("avisos", Lista(AVISO, None)),
    campo("hallazgos", Lista(HALLAZGO, None)),
    campo("frescura", Lista(FRESCURA, Some("fuente"))),
    // Un Nornas anterior a HIG-295 no lo manda, ni los campos opcionales de cada host.
    opcional("pia", Objeto(PIA)),
];

const PIA: &[Campo] = &[
    campo("tunel_up", Numero),
    campo("desvio_activo", Numero),
    campo("equipos", Numero),
];

const ACTUALIZACION: &[Campo] = &[
    campo("ultimo_exito", Numero),
    campo("hace_s", Numero),
    campo("resultado", Numero),
];

const FUENTES: &[Campo] = &[campo("mimir", Booleano), campo("gjallarhorn", Booleano)];

const HOGAR: &[Campo] = &[campo("up", Numero), campo("disponibilidad_30d", Numero)];

const WAN: &[Campo] = &[
    campo("wan", Texto),
    campo("up", Numero),
    campo("en_ruta", Numero),
    campo("perdida_pct", Numero),
    campo("latencia_p95_ms", Numero),
    campo("disponibilidad_30d", Numero),
    campo("bajada_mbps", Numero),
    campo("subida_mbps", Numero),
    campo("slo_bajada_mbps", Numero),
    campo("slo_subida_mbps", Numero),
    campo("medicion_hace_s", Numero),
    campo("sleipnir_midiendo", Numero),
];

const ALERTA_V1: &[Campo] = &[
    campo("nombre", Texto),
    campo("severidad", Texto),
    campo("wan", TextoONull),
    campo("resumen", Texto),
    campo("desde", Texto),
];

const HOST: &[Campo] = &[
    campo("thor_hace_s", Numero),
    campo("arranque_hace_s", Numero),
    campo("cpu_temperatura_c", Numero),
    campo("discos", Lista(DISCO, Some("disco"))),
    campo("fs", Lista(FS, Some("punto"))),
    campo("respaldo", Objeto(ULTIMO_RESPALDO)),
    campo("respaldos", Lista(RESPALDO, Some("nombre"))),
    opcional("cpu_pct", Numero),
    opcional("memoria_pct", Numero),
    opcional("actualizacion", Objeto(ACTUALIZACION)),
];

const OTRO_HOST: &[Campo] = &[
    campo("nombre", Texto),
    campo("up", Numero),
    campo("thor_hace_s", Numero),
    campo("arranque_hace_s", Numero),
    campo("cpu_temperatura_c", Numero),
    campo("discos", Lista(DISCO, Some("disco"))),
    campo("fs", Lista(FS, Some("punto"))),
    campo("servicios", Lista(SERVICIO, Some("nombre"))),
    opcional("respaldos", Lista(RESPALDO, Some("nombre"))),
    opcional("cpu_pct", Numero),
    opcional("memoria_pct", Numero),
    opcional("actualizacion", Objeto(ACTUALIZACION)),
];

const DISCO: &[Campo] = &[
    campo("disco", Texto),
    campo("lectura_ok", Numero),
    campo("salud", Numero),
    campo("reasignados", Numero),
    campo("no_corregidos", Numero),
    campo("pendientes", Numero),
    campo("incorregibles", Numero),
    campo("errores_cable", Numero),
    campo("temperatura_c", Numero),
    campo("horas", Numero),
    campo("rotacional", Numero),
    campo("errores_kernel", Numero),
];

const FS: &[Campo] = &[
    campo("punto", Texto),
    campo("montado", Numero),
    campo("tamano_bytes", Numero),
    campo("libre_bytes", Numero),
];

const ULTIMO_RESPALDO: &[Campo] = &[campo("ultimo_exito", Numero), campo("hace_h", Numero)];

const RESPALDO: &[Campo] = &[
    campo("nombre", Texto),
    campo("ultimo_exito", Numero),
    campo("hace_h", Numero),
];

const SERVICIO: &[Campo] = &[
    campo("tipo", Texto),
    campo("nombre", Texto),
    campo("ok", Numero),
];

const ESTADO_GLOBAL: &[Campo] = &[campo("estado", Estado), campo("motivo", TextoONull)];

const CONTADORES: &[Campo] = &[
    campo("incidentes", Entero),
    campo("avisos", Entero),
    campo("hallazgos", Entero),
];

const ENTIDAD: &[Campo] = &[
    campo("tipo", Texto),
    campo("id", Texto),
    campo("host", TextoONull),
];

const ALERTA: &[Campo] = &[
    campo("nombre", Texto),
    campo("severidad", Texto),
    campo("titulo", Texto),
    campo("resumen", Texto),
    campo("desde", Texto),
];

const INCIDENTE: &[Campo] = &[
    campo("id", Texto),
    campo("entidad", Objeto(ENTIDAD)),
    campo("severidad", Texto),
    campo("desde", Texto),
    campo("titulo", Texto),
    campo("alertas", Lista(ALERTA, Some("nombre"))),
    campo("impactos", Lista(ALERTA, Some("nombre"))),
];

const AVISO: &[Campo] = &[
    campo("entidad", Objeto(ENTIDAD)),
    campo("motivo", Texto),
    campo("alerta", Objeto(ALERTA)),
];

const HALLAZGO: &[Campo] = &[
    campo("origen", Texto),
    campo("entidad", Objeto(ENTIDAD)),
    campo("titulo", Texto),
    campo("desde", TextoONull),
    campo("silencio", ObjetoONull(SILENCIO)),
    campo("contador", ObjetoONull(CONTADOR)),
];

const SILENCIO: &[Campo] = &[
    campo("alerta", Objeto(ALERTA)),
    campo("comentario", Texto),
    campo("hasta", Texto),
];

const CONTADOR: &[Campo] = &[campo("disco", Texto), campo("atributos", Objeto(ATRIBUTOS))];

/// Nornas solo manda los que no son cero.
const ATRIBUTOS: &[Campo] = &[
    opcional("reasignados", Numero),
    opcional("no_corregidos", Numero),
    opcional("pendientes", Numero),
    opcional("incorregibles", Numero),
];

const FRESCURA: &[Campo] = &[
    campo("fuente", Texto),
    campo("entidad", TextoONull),
    campo("ok", Booleano),
    campo("hace_s", EnteroONull),
    campo("umbral_s", EnteroONull),
];

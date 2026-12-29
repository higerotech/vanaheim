//! El bloque RED: una fila por WAN con sus incidentes debajo, y el túnel PIA (reglas 1 a 4 de T-021).

use ratatui::style::{Color, Stylize};
use ratatui::text::{Line, Span};

use super::{
    Celda, Fila, Nivel, RAYA, Turno, antiguedad, con_unidad, entero, recortar, tabla, titulos,
};
use crate::estado::{Incidente, Pia, Resumen, Wan};

/// Desde ahí, ámbar: los umbrales de la tablet (`nivelWan`, en `tablero.js` de yggdrasil).
const PERDIDA_PCT: f64 = 1.0;
const LATENCIA_MS: f64 = 200.0;
/// Medir llena la línea. Hasta que pasa este tiempo, la pérdida y la latencia son de la propia medición.
const TRAS_MEDIR_S: f64 = 330.0;

/// Título, ancho y si se alinea a la derecha.
const COLUMNAS: [(&str, usize, bool); 7] = [
    ("RUTA", 7, false),
    ("PÉRD.", 6, true),
    ("P95", 7, true),
    ("BAJADA", 6, true),
    ("SUBIDA", 6, true),
    ("MÍNIMO", 9, true),
    ("MEDIDA", 6, true),
];

pub fn filas(resumen: &Resumen, ancho: usize) -> Vec<Fila> {
    let nombres = nombres(resumen);
    let largo = |n: &&str| Span::raw(*n).width();
    let columna = nombres.iter().map(largo).max().unwrap_or(0).clamp(4, 12);
    let mut filas = Vec::new();
    if nombres.is_empty() {
        filas.push(Fila::texto("el resumen no trae ninguna línea"));
    } else {
        filas.push(titulos(("WAN", columna), &COLUMNAS, ancho));
    }
    for nombre in nombres {
        let mut suyos: Vec<_> = incidentes(resumen)
            .filter(|i| i.wan() == Some(nombre))
            .map(gravedad)
            .collect();
        // Lo más grave primero: si no cabe todo, que se vea.
        suyos.sort_by_key(|(turno, _)| *turno);
        let de_la_lista = |w: &&Wan| w.wan.as_ref().is_some_and(|w| w.0 == nombre);
        let wan = resumen.wan.iter().flatten().find(de_la_lista);
        let nivel = wan.map_or(Nivel::NoSeSabe, nivel);
        // Una WAN sana con un incidente se queda antes que él.
        let turno = match suyos.first() {
            Some((Turno::IncidenteRojo, _)) => Turno::Rojo,
            Some(_) => nivel.turno().min(Turno::Ambar),
            None if wan.is_some_and(lenta) => nivel.turno().min(Turno::Ambar),
            None => nivel.turno(),
        };
        let celdas = wan.map_or_else(sin_datos, |w| celdas(w, nivel));
        let linea = tabla(nivel.marca(), rotulo(nombre, columna), celdas, ancho);
        filas.push(Fila::new(turno, linea));
        filas.extend(suyos.into_iter().map(|(turno, l)| Fila::new(turno, l)));
    }
    let mut tunel = pia(resumen.pia.as_ref().unwrap_or(&Pia::default()), columna);
    if incidentes(resumen).any(|i| i.wan().is_some()) {
        tunel.turno = tunel.turno.min(Turno::Ambar);
    }
    filas.push(tunel);
    filas
}

fn rotulo(texto: &str, columna: usize) -> Celda {
    let texto = match texto.trim() {
        "" => "sin nombre",
        texto => texto,
    };
    Celda(columna, false, recortar(texto, columna).bold())
}

fn nivel(wan: &Wan) -> Nivel {
    let midiendo =
        wan.sleipnir_midiendo == Some(1.0) || wan.medicion_hace_s.is_some_and(|s| s < TRAS_MEDIR_S);
    let pierde = wan.perdida_pct.is_some_and(|p| p >= PERDIDA_PCT);
    let tarda = wan.latencia_p95_ms.is_some_and(|l| l >= LATENCIA_MS);
    match wan.up {
        None => Nivel::NoSeSabe,
        Some(0.0) => Nivel::Rojo,
        _ if wan.en_ruta == Some(0.0) => Nivel::Ambar,
        _ if !midiendo && (pierde || tarda) => Nivel::Ambar,
        _ => Nivel::Bien,
    }
}

fn en_columnas(datos: [Span<'static>; 7]) -> Vec<Celda> {
    COLUMNAS
        .iter()
        .zip(datos)
        .map(|((_, ancho, derecha), dato)| Celda(*ancho, *derecha, dato))
        .collect()
}

/// Una WAN que solo sale en un incidente.
fn sin_datos() -> Vec<Celda> {
    en_columnas(std::array::from_fn(|_| RAYA.into()))
}

fn celdas(wan: &Wan, nivel: Nivel) -> Vec<Celda> {
    let minimo = match (wan.slo_bajada_mbps, wan.slo_subida_mbps) {
        (None, None) => RAYA.to_owned(),
        (Some(b), Some(s)) if b == s => entero(b),
        (b, s) => format!("{}/{}", velocidad(b), velocidad(s)),
    };
    let medida = wan.medicion_hace_s;
    let medida = medida.map_or_else(|| RAYA.to_owned(), |s| antiguedad(s as u64));
    // Lo último que se midió antes de caer no dice nada de cómo está ahora.
    let cifras = if nivel == Nivel::Rojo {
        [
            "caída".fg(Color::Red),
            "".into(),
            "".into(),
            "".into(),
            "".into(),
        ]
    } else {
        let ruta = match wan.en_ruta {
            None => RAYA,
            Some(0.0) => "fuera",
            Some(_) => "en ruta",
        };
        [
            ruta.into(),
            wan.perdida_pct
                .map_or_else(|| RAYA.to_owned(), perdida)
                .into(),
            con_unidad(wan.latencia_p95_ms, "ms").into(),
            medido(wan.bajada_mbps, wan.slo_bajada_mbps),
            medido(wan.subida_mbps, wan.slo_subida_mbps),
        ]
    };
    let [ruta, perdida, latencia, bajada, subida] = cifras;
    en_columnas([
        ruta,
        perdida,
        latencia,
        bajada,
        subida,
        minimo.into(),
        medida.into(),
    ])
}

fn velocidad(mbps: Option<f64>) -> String {
    mbps.map_or_else(|| RAYA.to_owned(), entero)
}

fn por_debajo(mbps: Option<f64>, minimo: Option<f64>) -> bool {
    mbps.zip(minimo).is_some_and(|(v, m)| v < m)
}

/// Su fila no va en ámbar, pero tampoco se queda fuera antes que una sana.
fn lenta(wan: &Wan) -> bool {
    por_debajo(wan.bajada_mbps, wan.slo_bajada_mbps)
        || por_debajo(wan.subida_mbps, wan.slo_subida_mbps)
}

/// Regla 3: por debajo de su mínimo, solo esa cifra en ámbar.
fn medido(mbps: Option<f64>, minimo: Option<f64>) -> Span<'static> {
    if por_debajo(mbps, minimo) {
        format!("▼{}", velocidad(mbps)).fg(Color::Yellow)
    } else {
        velocidad(mbps).into()
    }
}

/// Con un decimal si lo tiene, porque el aviso empieza en el 1 %.
fn perdida(pct: f64) -> String {
    let decimas = (pct * 10.0 + 1e-6).trunc();
    if decimas % 10.0 == 0.0 {
        format!("{} %", entero(pct))
    } else {
        format!("{:.1} %", decimas / 10.0).replace('.', ",")
    }
}

/// Regla 4: ámbar si el túnel está caído o si hay equipos que salen sin pasar por él.
fn pia(pia: &Pia, columna: usize) -> Fila {
    let sin_pasar = pia.desvio_activo == Some(0.0) && pia.equipos.is_some_and(|n| n > 0.0);
    let nivel = match (pia.tunel_up, pia.desvio_activo) {
        (Some(0.0), _) => Nivel::Ambar,
        _ if sin_pasar => Nivel::Ambar,
        (Some(_), Some(0.0)) if pia.equipos.is_none() => Nivel::NoSeSabe,
        (Some(_), Some(_)) => Nivel::Bien,
        _ => Nivel::NoSeSabe,
    };
    let tunel = match pia.tunel_up {
        None => RAYA,
        Some(0.0) => "caído",
        Some(_) => "arriba",
    };
    let equipos = recortar(&velocidad(pia.equipos), 8);
    let plural = if equipos == "1" { "" } else { "s" };
    let desvio = match pia.desvio_activo {
        None => format!(" · desvío {RAYA}"),
        Some(_) if sin_pasar => " sin pasar por él".to_owned(),
        Some(_) => String::new(),
    };
    let linea = Line::from(vec![
        nivel.marca(),
        format!("{:columna$} ", "PIA").bold(),
        format!("túnel {tunel} · {equipos} equipo{plural}{desvio}").into(),
    ]);
    Fila::new(nivel.turno(), linea)
}

fn incidentes(resumen: &Resumen) -> impl Iterator<Item = &Incidente> {
    resumen.incidentes.iter().flatten()
}

/// Las WAN, sin repetir y en su orden, y detrás las que solo salen en un incidente.
fn nombres(resumen: &Resumen) -> Vec<&str> {
    let lista = resumen.wan.iter().flatten();
    let conocidas = lista.filter_map(|w| Some(w.wan.as_ref()?.0.as_str()));
    let mut nombres = Vec::new();
    for nombre in conocidas.chain(incidentes(resumen).filter_map(Incidente::wan)) {
        if !nombres.contains(&nombre) {
            nombres.push(nombre);
        }
    }
    nombres
}

/// La línea de un incidente y su turno. Una gravedad que no se conoce se enseña tal cual.
fn gravedad(incidente: &Incidente) -> (Turno, Line<'static>) {
    let (turno, color, palabra) = match incidente.severidad.as_ref().map(|s| s.0.as_str()) {
        Some("critical") => (Turno::IncidenteRojo, Color::Red, "crítico"),
        Some("warning") => (Turno::DetalleAmbar, Color::Yellow, "aviso"),
        Some(otra) => (Turno::DetalleAmbar, Color::Yellow, otra),
        None => (Turno::DetalleAmbar, Color::Yellow, "incidente"),
    };
    let titulo = match incidente.titulo.as_ref().map(|t| t.0.trim()) {
        None | Some("") => "sin título",
        Some(titulo) => titulo,
    };
    let linea = Line::from(vec![
        format!("    {palabra}: ").fg(color).bold(),
        titulo.to_owned().into(),
    ]);
    (turno, linea)
}

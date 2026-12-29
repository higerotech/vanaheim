//! Qué se ve: la cabecera con el estado, los cuatro bloques y el pie. Solo dibuja; no sabe de dónde sale nada. Lo que
//! llevan los bloques está en `bloques`.

use std::time::{Duration, Instant};

use dominio::estado::EstadoGlobal;
use ratatui::Frame;
use ratatui::layout::{Alignment, Constraint, Layout, Rect};
use ratatui::style::{Color, Style, Stylize};
use ratatui::text::{Line, Span};
use ratatui::widgets::{Block, Borders, Padding, Paragraph};

use crate::bloques::{self, APAGADO, Fila};
use crate::comun::{VIGENCIA, Visto};
use crate::estado::Resumen;

/// La de este programa y el commit del que se compiló (AC-007).
pub const VERSION: &str = concat!(env!("CARGO_PKG_VERSION"), " (", env!("VOR_COMMIT"), ")");

/// Desde este tamaño, dos columnas; por debajo, los bloques apilados.
const DOS_COLUMNAS: (u16, u16) = (120, 30);
/// Un resumen de hace más ya no es actual (ADR-0002, punto 5).
const RESUMEN_S: f64 = 60.0;
/// Un bloque sin contenido: el título y una línea.
const VACIO: u16 = 2;

pub fn pintar(marco: &mut Frame, visto: &Visto, ahora: Instant) {
    let area = marco.area();
    let [cabecera, cuerpo, pie] = Layout::vertical([
        Constraint::Length(2),
        Constraint::Min(0),
        Constraint::Length(1),
    ])
    .areas(area);
    marco.render_widget(Paragraph::new(lineas_cabecera(visto, ahora)), cabecera);
    pintar_pie(marco, pie, visto);

    let dos_columnas = area.width >= DOS_COLUMNAS.0 && area.height >= DOS_COLUMNAS.1;
    let (bordes, de_borde) = if dos_columnas {
        (Borders::ALL, 2)
    } else {
        (Borders::TOP, 1)
    };
    let marco_de = |titulo| {
        Block::new()
            .borders(bordes)
            .border_style(APAGADO)
            .padding(Padding::horizontal(1))
            .title(Span::from(titulo).reset().bold())
    };
    let [izquierda, derecha] = if dos_columnas {
        Layout::horizontal([Constraint::Percentage(60), Constraint::Min(0)]).areas(cuerpo)
    } else {
        // Lo que no necesitan los que están vacíos es para los otros.
        let alto = cuerpo.height.saturating_sub(2 * VACIO).max(2 * VACIO);
        Layout::vertical([Constraint::Max(alto), Constraint::Min(0)]).areas(cuerpo)
    };

    let ancho = usize::from(marco_de("").inner(izquierda).width);
    let red = contenido(visto, ahora, |r| bloques::red::filas(r, ancho));
    let nodos = contenido(visto, ahora, |r| bloques::nodos::filas(r, ancho));
    let pide = |filas: &[Fila]| u16::try_from(filas.len()).unwrap_or(u16::MAX / 4) + de_borde;
    let mitad = izquierda.height / 2;
    let base = if dos_columnas { mitad } else { 0 };
    let alto = reparto(izquierda.height, base, pide(&red), pide(&nodos));
    let en_dos = |area, alto| -> [Rect; 2] {
        Layout::vertical([Constraint::Max(alto), Constraint::Min(0)]).areas(area)
    };
    let areas = en_dos(izquierda, alto);
    for ((titulo, filas), area) in [(" RED ", red), (" NODOS Y SERVICIOS ", nodos)]
        .into_iter()
        .zip(areas)
    {
        let bloque = marco_de(titulo);
        let lineas = bloques::que_quepan(filas, usize::from(bloque.inner(area).height));
        marco.render_widget(Paragraph::new(lineas).block(bloque), area);
    }
    // Los llena T-022.
    let areas = en_dos(derecha, if dos_columnas { alto } else { VACIO });
    for (titulo, area) in [" ALERTAS ", " SENSORES "].into_iter().zip(areas) {
        let texto = Paragraph::new("sin contenido todavía").fg(APAGADO);
        marco.render_widget(texto.block(marco_de(titulo)), area);
    }
}

/// Cuántas líneas son para la red; el resto, para los nodos. Si caben las dos, `base` o lo que haga falta; si no, ninguna le
/// quita a la otra más de lo que le sobra a partir de la mitad.
fn reparto(total: u16, base: u16, red: u16, nodos: u16) -> u16 {
    if red + nodos <= total {
        base.clamp(red, total - nodos)
    } else {
        red.min(total / 2).max(total.saturating_sub(nodos))
    }
}

/// Lo último que se supo ya no es actual.
fn viejo(visto: &Visto, ahora: Instant) -> bool {
    visto.edad(ahora).is_some_and(|edad| edad > VIGENCIA)
}

/// El estado y su motivo; debajo, lo que falla entre Vör y `vanaheimd`.
fn lineas_cabecera(visto: &Visto, ahora: Instant) -> Vec<Line<'_>> {
    let sin_noticias = visto.ultimo.is_none() || viejo(visto, ahora);
    let (estado, detalle) = match &visto.ultimo {
        None => (
            Some(EstadoGlobal::SinDatos),
            "todavía no ha llegado ningún mensaje de vanaheimd".into(),
        ),
        Some((_, llegada)) if sin_noticias => (
            Some(EstadoGlobal::SinDatos),
            format!(
                "último mensaje de vanaheimd: {}",
                hace(ahora.saturating_duration_since(*llegada))
            ),
        ),
        Some((mensaje, _)) => {
            let cabecera = &mensaje.hlidskjalf.cabecera;
            let motivo = cabecera.motivo.as_ref().map_or("", |m| &m.0);
            (cabecera.estado, motivo.to_owned())
        }
    };
    let (texto, color) = match estado {
        Some(EstadoGlobal::Normal) => ("NORMAL", Color::Green),
        Some(EstadoGlobal::Degradada) => ("DEGRADADA", Color::Yellow),
        Some(EstadoGlobal::Critica) => ("CRITICA", Color::Red),
        Some(EstadoGlobal::SinDatos) => ("SIN DATOS", Color::Gray),
        None => ("sin autorización", Color::Gray),
    };
    let rotulo = Style::new().fg(Color::Black).bg(color);
    let mut avisos = Vec::new();
    if visto.ilegible {
        avisos.push("el último mensaje de vanaheimd es ilegible");
    }
    // Un corte breve no se anuncia: lo último que se supo sigue siendo reciente.
    if sin_noticias {
        avisos.extend(visto.corte.as_deref());
    }
    vec![
        Line::from(vec![
            Span::styled(format!(" {texto} "), rotulo),
            Span::raw(format!("  {detalle}")),
        ]),
        Line::from(format!(" {}", avisos.join(" · "))).fg(Color::Yellow),
    ]
}

fn hace(edad: Duration) -> String {
    format!("hace {}", bloques::antiguedad(edad.as_secs()))
}

/// Las líneas de un bloque, sin colores si lo último que se supo ya no es actual.
fn contenido(visto: &Visto, ahora: Instant, filas: impl Fn(&Resumen) -> Vec<Fila>) -> Vec<Fila> {
    let Some((mensaje, _)) = &visto.ultimo else {
        return vec![Fila::texto("todavía no se sabe nada")];
    };
    let filas = match &mensaje.hlidskjalf.resumen {
        Some(resumen) => filas(resumen),
        None => vec![Fila::texto("el último mensaje no trae el resumen")],
    };
    // SIN DATOS puede ser también que Gjallarhorn no responda, con el resto del resumen al día: decide la edad.
    let caduco = mensaje.hlidskjalf.edad_s.is_none_or(|s| s > RESUMEN_S);
    if caduco || viejo(visto, ahora) {
        filas.into_iter().map(Fila::apagada).collect()
    } else {
        filas
    }
}

/// Las teclas que funcionan y las versiones: la de `vanaheimd`, solo si es otra.
fn pintar_pie(marco: &mut Frame, area: Rect, visto: &Visto) {
    let mut version = format!("Vör {VERSION}");
    if let Some((mensaje, _)) = &visto.ultimo
        && mensaje.version.0 != env!("CARGO_PKG_VERSION")
    {
        version = format!("{version} · vanaheimd {}", mensaje.version.0);
    }
    let version = Line::from(format!("{version} "))
        .fg(APAGADO)
        .alignment(Alignment::Right);
    let teclas = Line::from(vec![
        " q".bold(),
        " o ".fg(APAGADO),
        "Ctrl+C".bold(),
        " salir".fg(APAGADO),
    ]);
    let ancho = u16::try_from(teclas.width() + 2).unwrap_or(u16::MAX);
    let [izquierda, derecha] =
        Layout::horizontal([Constraint::Length(ancho), Constraint::Min(0)]).areas(area);
    marco.render_widget(teclas, izquierda);
    // Un texto más ancho que su sitio y alineado a la derecha perdería el principio, que es la versión de Vör.
    let version = if version.width() > usize::from(derecha.width) {
        version.left_aligned()
    } else {
        version
    };
    marco.render_widget(version, derecha);
}

#[cfg(test)]
mod pruebas {
    use super::*;

    #[test]
    fn el_reparto_entre_la_red_y_los_nodos() {
        // Caben: la mitad, o lo que pida el que necesita más.
        assert_eq!(reparto(27, 13, 6, 9), 13);
        assert_eq!(reparto(27, 13, 6, 20), 7);
        assert_eq!(reparto(27, 13, 16, 9), 16);
        assert_eq!(reparto(17, 0, 5, 8), 5);
        // No caben: al que pide poco no le falta.
        assert_eq!(reparto(17, 0, 5, 40), 5);
        assert_eq!(reparto(17, 0, 24, 8), 9);
        assert_eq!(reparto(17, 0, 24, 40), 8);
    }
}

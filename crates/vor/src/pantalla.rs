//! Qué se ve: la cabecera con el estado, los cuatro bloques y el pie. Solo dibuja; no sabe de dónde sale nada.

use std::time::{Duration, Instant};

use dominio::estado::EstadoGlobal;
use ratatui::Frame;
use ratatui::layout::{Alignment, Constraint, Layout, Rect};
use ratatui::style::{Color, Style, Stylize};
use ratatui::text::{Line, Span};
use ratatui::widgets::{Block, Borders, Padding, Paragraph};

use crate::comun::{VIGENCIA, Visto};
use crate::estado::{Incidente, Mensaje, Resumen};

/// La de este programa y el commit del que se compiló (AC-007).
pub const VERSION: &str = concat!(env!("CARGO_PKG_VERSION"), " (", env!("VOR_COMMIT"), ")");

/// Desde este tamaño, dos columnas; por debajo, los bloques apilados.
const DOS_COLUMNAS: (u16, u16) = (120, 30);
/// Lo secundario y lo que ya no es actual.
const APAGADO: Color = Color::DarkGray;
/// Ancho máximo del nombre de una WAN, para que un nombre larguísimo no esconda su incidente.
const NOMBRE: usize = 16;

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
    let (red, otros) = if dos_columnas {
        let [izquierda, derecha] =
            Layout::horizontal([Constraint::Percentage(60), Constraint::Min(0)]).areas(cuerpo);
        let mitades = Layout::vertical([Constraint::Percentage(50), Constraint::Min(0)]);
        let [red, nodos] = mitades.areas(izquierda);
        let [alertas, sensores] = mitades.areas(derecha);
        (red, [nodos, alertas, sensores])
    } else {
        // Lo que sobra es para la red, que es la única con contenido.
        let [red, nodos, alertas, sensores] = Layout::vertical([
            Constraint::Min(2),
            Constraint::Length(2),
            Constraint::Length(2),
            Constraint::Length(2),
        ])
        .areas(cuerpo);
        (red, [nodos, alertas, sensores])
    };
    let marco_de = |titulo| {
        let bordes = if dos_columnas {
            Borders::ALL
        } else {
            Borders::TOP
        };
        Block::new()
            .borders(bordes)
            .border_style(APAGADO)
            .padding(Padding::horizontal(1))
            .title(Span::from(titulo).reset().bold())
    };

    let bloque = marco_de(" RED ");
    let alto = usize::from(bloque.inner(red).height);
    let lineas = que_quepan(lineas_red(visto, ahora), alto);
    marco.render_widget(Paragraph::new(lineas).block(bloque), red);
    // Los llenan T-021 y T-022.
    for (titulo, area) in [" NODOS Y SERVICIOS ", " ALERTAS ", " SENSORES "]
        .into_iter()
        .zip(otros)
    {
        let texto = Paragraph::new("sin contenido todavía").fg(APAGADO);
        marco.render_widget(texto.block(marco_de(titulo)), area);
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

/// Cuánto hace de algo, en su unidad mayor.
fn hace(edad: Duration) -> String {
    match edad.as_secs() {
        s @ ..60 => format!("hace {s} s"),
        s @ ..3600 => format!("hace {} min", s / 60),
        s @ ..86_400 => format!("hace {} h", s / 3600),
        s => format!("hace {} d", s / 86_400),
    }
}

/// Las WAN del resumen, con sus incidentes debajo o al lado, y detrás las que solo salen en un incidente.
fn lineas_red(visto: &Visto, ahora: Instant) -> Vec<Line<'_>> {
    let Some((mensaje, _)) = &visto.ultimo else {
        return vec![Line::from("todavía no se sabe nada")];
    };
    let lineas = lineas_wan(mensaje);
    // Con SIN DATOS, el resumen que trae el mensaje es el último que hubo (ADR-0002, punto 5).
    let sin_datos = mensaje.hlidskjalf.cabecera.estado == Some(EstadoGlobal::SinDatos);
    if !sin_datos && !viejo(visto, ahora) {
        return lineas;
    }
    let apagar = |s: Span<'_>| Span::styled(s.content.into_owned(), APAGADO);
    lineas
        .into_iter()
        .map(|l| l.spans.into_iter().map(apagar).collect())
        .collect()
}

fn lineas_wan(mensaje: &Mensaje) -> Vec<Line<'_>> {
    let Some(resumen) = &mensaje.hlidskjalf.resumen else {
        return vec![Line::from("el último mensaje no trae las líneas")];
    };
    let mut lineas = Vec::new();
    for wan in nombres(resumen) {
        let mut suyos: Vec<_> = incidentes(resumen)
            .filter(|i| i.wan() == Some(wan))
            .map(gravedad)
            .collect();
        // Lo más grave primero: si no cabe todo, que se vea.
        suyos.sort_by_key(|(orden, ..)| *orden);
        let nombre: String = wan.chars().take(NOMBRE).collect();
        if suyos.is_empty() {
            lineas.push(Line::from(format!("  {nombre}")));
        }
        for (i, (_, color, gravedad, titulo)) in suyos.into_iter().enumerate() {
            let nombre = if i == 0 { nombre.as_str() } else { "" };
            lineas.push(Line::from(vec![
                Span::from("▲ ").fg(color),
                Span::from(format!("{nombre:6}  ")).bold(),
                Span::from(format!("{gravedad}: ")).fg(color).bold(),
                Span::from(titulo),
            ]));
        }
    }
    if lineas.is_empty() {
        lineas.push(Line::from("el resumen no trae ninguna línea"));
    }
    lineas
}

fn incidentes(resumen: &Resumen) -> impl Iterator<Item = &Incidente> {
    resumen.incidentes.iter().flatten()
}

/// Las WAN, sin repetir y en su orden.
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

/// Orden, color, palabra y título de un incidente. Una gravedad que no se conoce se enseña tal cual.
fn gravedad(incidente: &Incidente) -> (u8, Color, &str, &str) {
    let (orden, color, palabra) = match incidente.severidad.as_ref().map(|s| s.0.as_str()) {
        Some("critical") => (0, Color::Red, "crítico"),
        Some("warning") => (1, Color::Yellow, "aviso"),
        Some(otra) => (2, Color::Yellow, otra),
        None => (2, Color::Yellow, "incidente"),
    };
    let titulo = incidente.titulo.as_ref().map_or("", |t| t.0.trim());
    let titulo = if titulo.is_empty() {
        "sin título"
    } else {
        titulo
    };
    (orden, color, palabra, titulo)
}

/// Si no caben todas, la última dice cuántas faltan.
fn que_quepan(mut lineas: Vec<Line<'_>>, alto: usize) -> Vec<Line<'_>> {
    let sobran = lineas.len().saturating_sub(alto);
    if sobran > 0 && alto > 0 {
        lineas.truncate(alto - 1);
        lineas.push(Line::from(format!("+{} líneas más", sobran + 1)).bold());
    }
    lineas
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
    fn la_antiguedad_en_su_unidad() {
        let casos = [
            (59, "59 s"),
            (60, "1 min"),
            (3599, "59 min"),
            (3600, "1 h"),
            (86_400, "1 d"),
        ];
        for (segundos, texto) in casos {
            assert_eq!(hace(Duration::from_secs(segundos)), format!("hace {texto}"));
        }
    }

    #[test]
    fn lo_que_no_cabe_se_cuenta() {
        let lineas = |n: usize| (0..n).map(|i| Line::from(i.to_string())).collect();
        let texto = |n, alto| -> Vec<String> {
            que_quepan(lineas(n), alto)
                .iter()
                .map(ToString::to_string)
                .collect()
        };
        assert_eq!(texto(2, 2), ["0", "1"]);
        assert_eq!(texto(4, 2), ["0", "+3 líneas más"]);
        assert_eq!(texto(2, 1), ["+2 líneas más"]);
        assert_eq!(texto(0, 0), [""; 0]);
    }
}

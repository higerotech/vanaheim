//! Qué se ve: la cabecera con el estado, los cuatro bloques y el pie. Solo dibuja; no sabe de dónde sale nada. Lo que
//! llevan los bloques está en `bloques`.

use std::time::{Duration, Instant};

use dominio::estado::EstadoGlobal;
use ratatui::Frame;
use ratatui::layout::{Alignment, Constraint, Layout, Rect};
use ratatui::style::{Color, Style, Stylize};
use ratatui::text::{Line, Span};
use ratatui::widgets::{Block, Borders, Padding, Paragraph};

use crate::bloques::alertas::Alertas;
use crate::bloques::{self, APAGADO, Fila};
use crate::comun::{VIGENCIA, Visto};
use crate::estado::{Hlidskjalf, Resumen};

/// La de este programa y el commit del que se compiló (AC-007).
pub const VERSION: &str = concat!(env!("CARGO_PKG_VERSION"), " (", env!("VOR_COMMIT"), ")");

/// Desde este tamaño, dos columnas; por debajo, los bloques apilados.
const DOS_COLUMNAS: (u16, u16) = (120, 30);
/// Un resumen de hace más ya no es actual (ADR-0002, punto 5). En segundos enteros, como llega su edad.
const RESUMEN_S: f64 = 60.0;
/// Lo que dice SENSORES hasta que haya uno (T-065).
const SIN_SENSORES: &str = "sin sensores dados de alta";

pub fn pintar(marco: &mut Frame, visto: &Visto, ahora: Instant) {
    let area = marco.area();
    let [cabecera, cuerpo, pie] = Layout::vertical([
        Constraint::Length(2),
        Constraint::Min(0),
        Constraint::Length(1),
    ])
    .areas(area);
    let datos = Datos::new(visto, ahora);
    let lineas = lineas_cabecera(visto, &datos, ahora);
    marco.render_widget(Paragraph::new(lineas), cabecera);
    pintar_pie(marco, pie, visto);

    let dos_columnas = area.width >= DOS_COLUMNAS.0 && area.height >= DOS_COLUMNAS.1;
    let (bordes, de_borde) = if dos_columnas {
        (Borders::ALL, 2)
    } else {
        (Borders::TOP, 1)
    };
    let marco_de = |titulo: &str, detalle: &str| {
        let titulo = Line::from(vec![
            Span::from(format!(" {titulo} ")).reset().bold(),
            Span::from(detalle.to_owned()).reset(),
        ]);
        Block::new()
            .borders(bordes)
            .border_style(APAGADO)
            .padding(Padding::horizontal(1))
            .title(titulo)
    };
    let columnas = if dos_columnas {
        Layout::horizontal([Constraint::Percentage(60), Constraint::Min(0)]).areas(cuerpo)
    } else {
        [cuerpo, cuerpo]
    };
    let [izquierda, derecha] = columnas.map(|c| usize::from(marco_de("", "").inner(c).width));

    let red = datos.filas(|r| bloques::red::filas(r, izquierda));
    let nodos = datos.filas(|r| bloques::nodos::filas(r, izquierda));
    let alertas = datos.alertas(derecha);
    let pide = |lineas: usize| u16::try_from(lineas.min(10_000)).unwrap_or(10_000) + de_borde;
    let pide_alertas = alertas.as_ref().map_or(1, Alertas::pide);
    let pedidos = [red.len(), nodos.len(), pide_alertas].map(pide);
    let areas = if dos_columnas {
        en_dos_columnas(columnas, pedidos, pide(1))
    } else {
        apilados(cuerpo, pedidos, pide(1))
    };

    let [de_mimir, del_resumen] = datos.titulos();
    let alto = |area| usize::from(marco_de("", "").inner(area).height);
    let bloques = [
        ("RED", &*de_mimir, bloques::que_quepan(red, alto(areas[0]))),
        (
            "NODOS Y SERVICIOS",
            &*de_mimir,
            bloques::que_quepan(nodos, alto(areas[1])),
        ),
        (
            "ALERTAS",
            &*del_resumen,
            datos.lineas(alertas.as_ref(), alto(areas[2])),
        ),
        ("SENSORES", "", vec![Line::from(SIN_SENSORES).fg(APAGADO)]),
    ];
    for ((titulo, detalle, lineas), area) in bloques.into_iter().zip(areas) {
        let bloque = marco_de(titulo, detalle);
        marco.render_widget(Paragraph::new(lineas).block(bloque), area);
    }
}

/// La red y los nodos a la izquierda, las alertas y los sensores a la derecha. SENSORES cede lo que necesite ALERTAS.
fn en_dos_columnas(columnas: [Rect; 2], pedidos: [u16; 3], sensores: u16) -> [Rect; 4] {
    let [red, nodos, alertas] = pedidos;
    let total = columnas[0].height;
    let alto = reparto(total, total / 2, red, nodos);
    let de_alertas = alertas.max(alto).min(total.saturating_sub(sensores));
    let partir = |columna, alto| -> [Rect; 2] {
        Layout::vertical([Constraint::Length(alto), Constraint::Min(0)]).areas(columna)
    };
    let [red, nodos] = partir(columnas[0], alto);
    let [alertas, sensores] = partir(columnas[1], de_alertas);
    [red, nodos, alertas, sensores]
}

/// Los cuatro bloques, uno debajo de otro. SENSORES, abajo y con lo justo; lo que sobra, para ALERTAS.
fn apilados(cuerpo: Rect, pedidos: [u16; 3], sensores: u16) -> [Rect; 4] {
    let [red, nodos, _] = a_partes(cuerpo.height.saturating_sub(sensores), pedidos);
    Layout::vertical([
        Constraint::Length(red),
        Constraint::Length(nodos),
        Constraint::Fill(1),
        Constraint::Length(sensores),
    ])
    .areas(cuerpo)
}

/// A cada uno, lo que pide. Si no llega, nadie se queda con más que otro al que le falte.
fn a_partes(total: u16, pedidos: [u16; 3]) -> [u16; 3] {
    let mut orden = [0, 1, 2];
    orden.sort_by_key(|i| pedidos[*i]);
    let (mut quedan, mut partes) = (total, [0; 3]);
    for (i, bloques) in orden.into_iter().zip([3, 2, 1]) {
        partes[i] = pedidos[i].min(quedan / bloques);
        quedan -= partes[i];
    }
    partes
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
fn lineas_cabecera<'a>(visto: &'a Visto, datos: &Datos, ahora: Instant) -> Vec<Line<'a>> {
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
        // El estado salió de ese resumen. Si ya es SIN DATOS, el motivo de `vanaheimd` dice más.
        Some((mensaje, _))
            if datos.resumen_viejo()
                && !matches!(
                    mensaje.hlidskjalf.cabecera.estado,
                    None | Some(EstadoGlobal::SinDatos)
                ) =>
        {
            let detalle = match datos.edad {
                Some(s) => format!("el resumen es de hace {}", bloques::antiguedad(s as u64)),
                None => "no se sabe de cuándo es el resumen".to_owned(),
            };
            (Some(EstadoGlobal::SinDatos), detalle)
        }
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

/// Lo último que se supo, y si todavía es actual.
struct Datos<'a> {
    /// `None`: no ha llegado ningún mensaje.
    hlidskjalf: Option<&'a Hlidskjalf>,
    /// Los segundos que tiene el resumen: los que dijo `vanaheimd` y los que han pasado desde entonces.
    edad: Option<f64>,
    caduco: bool,
}

impl<'a> Datos<'a> {
    fn new(visto: &'a Visto, ahora: Instant) -> Self {
        let hlidskjalf = visto.ultimo.as_ref().map(|(m, _)| &m.hlidskjalf);
        let desde_el_mensaje = visto.edad(ahora).unwrap_or_default().as_secs_f64();
        let edad = hlidskjalf.and_then(|h| h.edad_s);
        let edad = edad.map(|s| s + desde_el_mensaje);
        // SIN DATOS puede ser también que Gjallarhorn no responda, con el resto del resumen al día: decide la edad.
        let caduco = edad.is_none_or(|s| s.floor() > RESUMEN_S) || viejo(visto, ahora);
        Self {
            hlidskjalf,
            edad,
            caduco,
        }
    }

    /// Hay un resumen y ya no es actual, aunque `vanaheimd` siga contestando.
    fn resumen_viejo(&self) -> bool {
        match self.edad {
            Some(s) => s.floor() > RESUMEN_S,
            None => self.hlidskjalf.is_some_and(|h| h.resumen.is_some()),
        }
    }

    /// El resumen o, si no lo hay, por qué.
    fn resumen(&self) -> Result<&'a Resumen, &'static str> {
        let hlidskjalf = self.hlidskjalf.ok_or("todavía no se sabe nada")?;
        let resumen = hlidskjalf.resumen.as_ref();
        resumen.ok_or("el último mensaje no trae el resumen")
    }

    /// Las líneas de un bloque, sin colores si ya no son actuales.
    fn filas(&self, filas: impl Fn(&Resumen) -> Vec<Fila>) -> Vec<Fila> {
        let filas = match self.resumen() {
            Ok(resumen) => filas(resumen),
            Err(motivo) => vec![Fila::texto(motivo)],
        };
        if self.caduco {
            filas.into_iter().map(Fila::apagada).collect()
        } else {
            filas
        }
    }

    fn alertas(&self, ancho: usize) -> Result<Alertas, &'static str> {
        let resumen = self.resumen()?;
        let ahora = resumen.generado.zip(self.edad).map(|(g, edad)| g + edad);
        let incompletas = self.hlidskjalf.and_then(|h| h.incompletas.as_ref());
        let incompletos = incompletas.is_some_and(|i| i.iter().any(|p| p.0 == "incidentes"));
        Ok(Alertas::new(resumen, incompletos, ahora, ancho))
    }

    fn lineas(&self, alertas: Result<&Alertas, &&'static str>, alto: usize) -> Vec<Line<'static>> {
        let mut lineas = match alertas {
            Ok(alertas) => alertas.lineas(alto),
            Err(motivo) => vec![(*motivo).into()],
        };
        if self.caduco {
            lineas.iter_mut().for_each(bloques::apagar);
        }
        lineas
    }

    /// Lo que va detrás del título: en los bloques que salen de Mimir y en ALERTAS, que sale de Gjallarhorn.
    fn titulos(&self) -> [String; 2] {
        let Ok(resumen) = self.resumen() else {
            return Default::default();
        };
        let edad = self.edad.filter(|_| self.caduco);
        let edad = edad.map(|s| format!("hace {}", bloques::antiguedad(s as u64)));
        let calla = resumen.fuentes.as_ref().and_then(|f| f.mimir) == Some(false);
        let mimir = calla.then(|| "Mimir no responde".to_owned());
        [
            mimir.into_iter().chain(edad.clone()).collect(),
            edad.into_iter().collect(),
        ]
        .map(|partes: Vec<_>| partes.iter().map(|p| format!("· {p} ")).collect())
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
        // No caben: al que pide poco no le falta.
        assert_eq!(reparto(27, 13, 5, 40), 5);
        assert_eq!(reparto(27, 13, 34, 8), 19);
        assert_eq!(reparto(27, 13, 34, 40), 13);
    }

    #[test]
    fn el_reparto_de_los_apilados() {
        assert_eq!(a_partes(19, [5, 8, 2]), [5, 8, 2]);
        assert_eq!(a_partes(19, [5, 40, 40]), [5, 7, 7]);
        assert_eq!(a_partes(19, [40, 40, 40]), [6, 6, 7]);
        assert_eq!(a_partes(12, [9, 9, 2]), [5, 5, 2]);
        assert_eq!(a_partes(1, [9, 9, 9]), [0, 0, 1]);
    }
}

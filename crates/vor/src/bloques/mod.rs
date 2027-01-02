//! Los bloques con contenido. Aquí está lo que comparten: los niveles, las columnas y, en los dos que dan líneas con su
//! turno, qué se queda fuera cuando no cabe todo. ALERTAS se reparte el sitio por su cuenta.

pub mod alertas;
pub mod nodos;
pub mod red;

use ratatui::style::{Color, Style, Stylize};
use ratatui::text::{Line, Span};

use crate::estado::Texto;

/// Lo secundario y lo que ya no es actual.
pub const APAGADO: Color = Color::DarkGray;
/// Lo que falta: nunca un 0, ni verde (regla 10 de T-021).
const RAYA: &str = "—";
/// Con menos líneas, los títulos de las columnas ceden su sitio a los datos.
const ALTO_CON_TITULOS: usize = 7;

/// Cómo está algo, de peor a mejor.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Nivel {
    Rojo,
    Ambar,
    NoSeSabe,
    Bien,
}

impl Nivel {
    /// La marca de una fila. Distinta en cada nivel, para que se lea también sin color.
    fn marca(self) -> Span<'static> {
        match self {
            Self::Rojo => "■ ".fg(Color::Red),
            Self::Ambar => "▲ ".fg(Color::Yellow),
            Self::NoSeSabe => "? ".into(),
            Self::Bien => "• ".fg(Color::Green),
        }
    }

    /// Una cifra con su marca y su color, si avisa de algo.
    fn cifra(self, texto: &str) -> Span<'static> {
        match self {
            Self::Rojo => format!("■{texto}").fg(Color::Red),
            Self::Ambar => format!("▲{texto}").fg(Color::Yellow),
            Self::NoSeSabe | Self::Bien => texto.to_owned().into(),
        }
    }

    fn turno(self) -> Turno {
        match self {
            Self::Rojo => Turno::Rojo,
            Self::Ambar => Turno::Ambar,
            Self::NoSeSabe => Turno::SinDato,
            Self::Bien => Turno::Sano,
        }
    }
}

/// Quién se queda si no caben todos, por orden (regla 11). El detalle de una fila va siempre después que ella.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Turno {
    Titulos,
    Rojo,
    DetalleRojo,
    Ambar,
    /// El de una WAN. También cuenta en ALERTAS: cede antes que el túnel.
    IncidenteRojo,
    DetalleAmbar,
    SinDato,
    /// Muchos servicios caídos en un nodo no esconden a otro nodo que falla.
    MasNombres,
    Sano,
    DetalleSano,
}

/// Una línea de un bloque.
#[derive(Debug, Clone)]
pub struct Fila {
    turno: Turno,
    linea: Line<'static>,
}

impl Fila {
    fn new(turno: Turno, linea: impl Into<Line<'static>>) -> Self {
        Self {
            turno,
            linea: linea.into(),
        }
    }

    /// Un texto suelto, cuando no hay nada que enseñar.
    pub fn texto(texto: &'static str) -> Self {
        Self::new(Turno::SinDato, texto)
    }

    /// Lo mismo, sin colores: ya no es actual.
    pub fn apagada(mut self) -> Self {
        apagar(&mut self.linea);
        self
    }
}

/// Quita los colores: ya no es actual.
pub fn apagar(linea: &mut Line) {
    for trozo in &mut linea.spans {
        trozo.style = Style::new().fg(APAGADO);
    }
}

/// Las líneas que caben, en su orden. Si sobran, se quedan las de los primeros turnos y la última dice cuántas faltan, con el
/// color de la peor.
pub fn que_quepan(filas: Vec<Fila>, alto: usize) -> Vec<Line<'static>> {
    let caben = if filas.len() <= alto {
        filas.len()
    } else {
        alto.saturating_sub(1)
    };
    let fuera = filas.len() - caben;
    let mut orden: Vec<usize> = (0..filas.len()).collect();
    orden.sort_by_key(|i| match filas[*i].turno {
        Turno::Titulos if alto < ALTO_CON_TITULOS => Turno::SinDato,
        turno => turno,
    });
    let escondidas = orden.split_off(caben);
    let esconde = |color| {
        let mut trozos = escondidas.iter().flat_map(|i| &filas[*i].linea.spans);
        trozos.any(|t| t.style.fg == Some(color))
    };
    let color = [Color::Red, Color::Yellow]
        .into_iter()
        .find(|c| esconde(*c));
    orden.sort_unstable();
    let mut lineas: Vec<_> = orden.into_iter().map(|i| filas[i].linea.clone()).collect();
    if fuera > 0 && alto > 0 {
        let resto = Span::from(format!("+{fuera} líneas más")).bold();
        lineas.push(Line::from(resto.fg(color.unwrap_or_default())));
    }
    lineas
}

/// Una celda de una tabla: su ancho, si se alinea a la derecha, y lo que lleva.
struct Celda(usize, bool, Span<'static>);

/// La marca, el nombre y las celdas que caben enteras: media cifra se leería como otra.
fn tabla(marca: Span<'static>, nombre: Celda, celdas: Vec<Celda>, ancho: usize) -> Line<'static> {
    let mut linea = Line::from(vec![marca, ajustar(nombre)]);
    for celda in celdas {
        if linea.width() + 1 + celda.0 > ancho {
            break;
        }
        linea.push_span(" ");
        linea.push_span(ajustar(celda));
    }
    linea
}

fn ajustar(Celda(ancho, derecha, dato): Celda) -> Span<'static> {
    let texto = recortar(&dato.content, ancho);
    let relleno = " ".repeat(ancho.saturating_sub(Span::raw(&texto).width()));
    let texto = if derecha {
        relleno + &texto
    } else {
        texto + &relleno
    };
    Span::styled(texto, dato.style)
}

/// Los títulos de las columnas, con los mismos anchos que las filas.
fn titulos(
    nombre: (&'static str, usize),
    columnas: &[(&'static str, usize, bool)],
    ancho: usize,
) -> Fila {
    let celda = |titulo: &'static str, ancho, derecha| Celda(ancho, derecha, titulo.fg(APAGADO));
    let celdas = columnas.iter().map(|(t, a, d)| celda(t, *a, *d)).collect();
    let nombre = celda(nombre.0, nombre.1, false);
    Fila::new(Turno::Titulos, tabla("  ".into(), nombre, celdas, ancho))
}

/// Varias piezas seguidas, en las líneas que hagan falta y sin partir ninguna.
fn envolver(
    piezas: Vec<Vec<Span<'static>>>,
    union: &'static str,
    ancho: usize,
) -> Vec<Line<'static>> {
    let mut lineas: Vec<Line> = Vec::new();
    for pieza in piezas {
        let largo: usize = pieza.iter().map(Span::width).sum();
        match lineas.last_mut() {
            Some(l) if l.width() + Span::raw(union).width() + largo <= ancho => l.push_span(union),
            _ => lineas.push(Line::from("  ")),
        }
        if let Some(linea) = lineas.last_mut() {
            linea.spans.extend(pieza);
        }
    }
    lineas
}

/// Como mucho `ancho` columnas de la terminal, donde un carácter puede ocupar dos o ninguna.
pub fn recortar(texto: &str, ancho: usize) -> String {
    if Span::raw(texto).width() <= ancho {
        return texto.to_owned();
    }
    let mut corto = String::new();
    let mut ocupado = 0;
    for c in texto.chars() {
        ocupado += Span::raw(c.to_string()).width();
        if ocupado + 1 > ancho {
            break;
        }
        corto.push(c);
    }
    corto + "…"
}

/// Un nombre que llega de fuera: puede no estar, venir vacío o ser larguísimo.
fn nombre(texto: Option<&Texto>, ancho: usize) -> String {
    match texto.map_or("", |t| t.0.trim()) {
        "" => recortar("sin nombre", ancho),
        texto => recortar(texto, ancho),
    }
}

/// Un número sin decimales. Se corta en vez de redondear: 199,9 no llega a 200, y así tampoco lo parece.
fn entero(valor: f64) -> String {
    // La millonésima absorbe el error de las cuentas; sumar 0 quita el signo a un «-0».
    format!("{:.0}", (valor + 1e-6).trunc() + 0.0)
}

fn con_unidad(valor: Option<f64>, unidad: &str) -> String {
    valor.map_or_else(|| RAYA.to_owned(), |v| format!("{} {unidad}", entero(v)))
}

/// Una antigüedad en su unidad mayor. En horas hasta los dos días: «1 d» no distingue 26 h de 47.
pub fn antiguedad(segundos: u64) -> String {
    match segundos {
        s @ ..60 => format!("{s} s"),
        s @ ..3600 => format!("{} min", s / 60),
        s @ ..172_800 => format!("{} h", s / 3600),
        s => format!("{} d", s / 86_400),
    }
}

/// La conversión satura: un valor imposible no hace fallar nada.
fn hace(segundos: Option<f64>) -> String {
    segundos.map_or_else(
        || RAYA.to_owned(),
        |s| format!("hace {}", antiguedad(s as u64)),
    )
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn textos(lineas: &[Line]) -> Vec<String> {
        lineas.iter().map(ToString::to_string).collect()
    }

    #[test]
    fn la_antiguedad_en_su_unidad() {
        let casos = [
            (59, "59 s"),
            (60, "1 min"),
            (3599, "59 min"),
            (3600, "1 h"),
            (172_799, "47 h"),
            (172_800, "2 d"),
        ];
        for (segundos, texto) in casos {
            assert_eq!(antiguedad(segundos), texto);
        }
    }

    #[test]
    fn lo_que_no_cabe_se_cuenta() {
        let filas = |n: usize| {
            (0..n)
                .map(|i| Fila::new(Turno::Sano, i.to_string()))
                .collect()
        };
        assert_eq!(textos(&que_quepan(filas(2), 2)), ["0", "1"]);
        assert_eq!(textos(&que_quepan(filas(4), 2)), ["0", "+3 líneas más"]);
        assert_eq!(textos(&que_quepan(filas(2), 1)), ["+2 líneas más"]);
        assert!(que_quepan(filas(1), 0).is_empty());
    }

    #[test]
    fn lo_que_falla_se_queda_y_en_su_sitio() {
        let filas = || {
            vec![
                Fila::new(Turno::Titulos, "títulos"),
                Fila::new(Turno::Sano, "sana"),
                Fila::new(Turno::Ambar, "ámbar"),
                Fila::new(Turno::DetalleAmbar, "detalle"),
                Fila::new(Turno::Rojo, "roja"),
            ]
        };
        // Con tan poco alto, los títulos tampoco pasan delante de lo que falla.
        let cuatro = ["ámbar", "detalle", "roja", "+2 líneas más"];
        assert_eq!(textos(&que_quepan(filas(), 4)), cuatro);
        let tres = ["ámbar", "roja", "+3 líneas más"];
        assert_eq!(textos(&que_quepan(filas(), 3)), tres);
    }

    #[test]
    fn se_recorta_por_columnas() {
        assert_eq!(recortar("respaldos", 9), "respaldos");
        assert_eq!(recortar("respaldos", 5), "resp…");
        assert_eq!(recortar("全角の", 5), "全角…");
        assert_eq!(recortar("全角の", 4), "全…");
    }

    #[test]
    fn los_numeros_no_se_redondean_hacia_arriba() {
        for (valor, texto) in [
            (199.9, "199"),
            (-0.5, "0"),
            (0.0, "0"),
            (69.999_999_9, "70"),
        ] {
            assert_eq!(entero(valor), texto);
        }
    }

    #[test]
    fn una_celda_que_no_cabe_entera_no_sale() {
        let fila = |ancho| {
            let celdas = vec![Celda(3, true, "12".into()), Celda(3, false, "7".into())];
            tabla("• ".into(), Celda(4, false, "wan1".into()), celdas, ancho).to_string()
        };
        assert_eq!(fila(14), "• wan1  12 7  ");
        assert_eq!(fila(13), "• wan1  12");
    }
}

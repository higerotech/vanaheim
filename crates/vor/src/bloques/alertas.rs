//! El bloque ALERTAS: los incidentes, los avisos y, aparte, las silenciadas y lo que está en observación (reglas 1 a 5, 9 y
//! 10 de T-022). Aquí el alto se reparte por entradas y no por líneas: un título largo cede antes que esconder un incidente.

use ratatui::style::{Color, Stylize};
use ratatui::text::{Line, Span};

use super::{Celda, Nivel, RAYA, ajustar, antiguedad, nombre, recortar};
use crate::estado::{Entidad, Hallazgo, Incidente, Resumen, Texto};
use crate::fecha;

/// Más ancho, un nombre se corta. En columnas estrechas, un tercio.
const NOMBRE: usize = 24;
/// Lo mínimo de un nombre o de una palabra que se acortan: tres letras y su «…».
const CORTO: usize = 4;
/// Las horas imposibles no se quedan con el sitio del título.
const CUANDO: usize = 13;

/// Lo que hay que enseñar y en qué orden, sin saber aún cuánto cabe.
pub struct Alertas {
    /// Lo que se dice si no hay ningún incidente, o si puede haber más.
    nota: Option<Line<'static>>,
    incidentes: Vec<Entrada>,
    avisos: Vec<Entrada>,
    aparte: Vec<Entrada>,
    ancho: usize,
    /// Lo que ocupan las columnas del nombre y de la antigüedad.
    nombre: usize,
    cuando: usize,
}

struct Entrada {
    marca: Span<'static>,
    nombre: String,
    titulo: Vec<String>,
    /// `+N`: las alertas que hay además de la del título.
    mas: Option<String>,
    equipo: Option<String>,
    cuando: String,
}

impl Alertas {
    /// `ahora`: la hora del resumen más lo que ha pasado desde entonces.
    pub fn new(resumen: &Resumen, incompletos: bool, ahora: Option<f64>, ancho: usize) -> Self {
        let mut incidentes: Vec<_> = resumen.incidentes.iter().flatten().collect();
        let desde = |t: Option<&Texto>| t.and_then(|t| fecha::segundos(&t.0));
        // De la que no se sabe la hora, la última de su gravedad.
        let antes = |t: Option<&Texto>| desde(t).unwrap_or(f64::INFINITY);
        incidentes.sort_by(|a, b| {
            let clave = |i: &Incidente| (gravedad(i.severidad.as_ref()), antes(i.desde.as_ref()));
            let (a, b) = (clave(a), clave(b));
            a.0.cmp(&b.0).then(a.1.total_cmp(&b.1))
        });
        let mut avisos: Vec<_> = resumen.avisos.iter().flatten().collect();
        avisos.sort_by(|a, b| antes(a.desde()).total_cmp(&antes(b.desde())));

        let largo = NOMBRE.min(ancho / 3);
        let hace = |t: Option<&Texto>| {
            let segundos = ahora.zip(desde(t)).map(|(ahora, desde)| ahora - desde);
            super::hace(segundos)
        };
        let nota = if incidentes.is_empty() {
            Some(sin_incidentes(resumen, incompletos))
        } else {
            // No se afirma que falten: a uno de la lista le puede faltar solo un campo.
            incompletos.then(|| "? puede haber más incidentes".into())
        };
        let incidentes: Vec<_> = incidentes
            .into_iter()
            .map(|i| Entrada {
                mas: match i.alertas.as_ref().map_or(0, Vec::len) {
                    0 | 1 => None,
                    n => Some(format!("(+{})", n - 1)),
                },
                cuando: hace(i.desde.as_ref()),
                ..Entrada::new(
                    gravedad(i.severidad.as_ref()).marca(),
                    i.entidad.as_ref(),
                    i.titulo.as_ref(),
                    largo,
                )
            })
            .collect();
        let avisos: Vec<_> = avisos
            .into_iter()
            .map(|a| Entrada {
                cuando: hace(a.desde()),
                ..Entrada::new("• ".into(), a.entidad.as_ref(), a.titulo(), largo)
            })
            .collect();
        let aparte: Vec<_> = resumen
            .hallazgos
            .iter()
            .flatten()
            .map(|h| Entrada {
                cuando: queda(h, ahora),
                ..Entrada::new("  ".into(), h.entidad.as_ref(), h.titulo.as_ref(), largo)
            })
            .collect();

        let todas = || incidentes.iter().chain(&avisos).chain(&aparte);
        let maximo = |de: fn(&Entrada) -> &str| todas().map(|e| Span::raw(de(e)).width()).max();
        let nombre = maximo(|e| &e.nombre).unwrap_or(0);
        let cuando = maximo(|e| &e.cuando).unwrap_or(0).min(CUANDO);
        let mut alertas = Self {
            nota,
            incidentes,
            avisos,
            aparte,
            ancho,
            nombre,
            cuando,
        };
        // Una palabra que no cabe en una línea se parte ya, con sitio para «…»: así el corte es siempre entre trozos.
        let trozo = alertas.huecos().1.saturating_sub(1).max(1);
        for entradas in [
            &mut alertas.incidentes,
            &mut alertas.avisos,
            &mut alertas.aparte,
        ] {
            for entrada in entradas {
                let palabras = entrada.titulo.iter();
                entrada.titulo = palabras
                    .flat_map(|p| partir(std::slice::from_ref(p), (trozo, trozo)))
                    .collect();
            }
        }
        alertas
    }

    /// Las líneas que harían falta para enseñarlo todo entero.
    pub fn pide(&self) -> usize {
        let entradas = self
            .incidentes
            .iter()
            .chain(&self.avisos)
            .chain(&self.aparte);
        let altos: usize = entradas.map(|e| self.alto(e)).sum();
        usize::from(self.nota.is_some()) + usize::from(!self.aparte.is_empty()) + altos
    }

    /// Las líneas que caben. Primero la nota y una por incidente; después sus títulos enteros; y solo entonces lo que no es un incidente.
    pub fn lineas(&self, alto: usize) -> Vec<Line<'static>> {
        let altos: Vec<_> = self.incidentes.iter().map(|i| self.alto(i)).collect();
        let rotulo = usize::from(!self.aparte.is_empty());
        let demas = self.avisos.len() + self.aparte.len();
        // La nota deja sitio al incidente más grave y a `+N`.
        let nota = self.nota.as_ref();
        let nota = nota.filter(|_| altos.is_empty() || alto > (altos.len() + demas).min(2));
        let minimo = usize::from(nota.is_some())
            + if demas == 0 {
                altos.len()
            } else {
                altos.iter().sum()
            }
            + demas
            + rotulo;
        // Si no se va a ver todo, la última línea dice cuánto falta.
        let falta = minimo > alto;
        let mut libres = alto.saturating_sub(usize::from(falta));

        let mut lineas = Vec::new();
        let nota = nota.filter(|_| libres > 0);
        libres -= usize::from(nota.is_some());
        let mut incidentes = vec![1; libres.min(altos.len())];
        libres -= incidentes.len();
        let caben = incidentes.len() == altos.len();
        let enteros = self.estirar(&mut incidentes, &self.incidentes, &mut libres) && caben;
        let (mut avisos, mut aparte) = (Vec::new(), Vec::new());
        if enteros {
            avisos = vec![1; libres.min(self.avisos.len())];
            libres -= avisos.len();
            // El rótulo no va solo.
            if rotulo == 1 && avisos.len() == self.avisos.len() && libres > 1 {
                aparte = vec![1; (libres - 1).min(self.aparte.len())];
                libres -= 1 + aparte.len();
            }
            for (altos, entradas) in [(&mut avisos, &self.avisos), (&mut aparte, &self.aparte)] {
                self.estirar(altos, entradas, &mut libres);
            }
        }

        let vistas = incidentes.len() + avisos.len() + aparte.len();
        let con_rotulo = !aparte.is_empty();
        let pintar = |lineas: &mut Vec<_>, entradas: &[Entrada], altos: Vec<usize>| {
            for (entrada, alto) in entradas.iter().zip(altos) {
                lineas.extend(self.pintar(entrada, alto));
            }
        };
        let peor = self.incidentes.get(incidentes.len()).map(|i| i.marca.style);
        pintar(&mut lineas, &self.incidentes, incidentes);
        lineas.extend(nota.cloned());
        pintar(&mut lineas, &self.avisos, avisos);
        if con_rotulo {
            lineas.push("  Silenciadas y en observación".fg(super::APAGADO).into());
        }
        pintar(&mut lineas, &self.aparte, aparte);
        let fuera = self.incidentes.len() + demas - vistas;
        if fuera > 0 && alto > 0 {
            // Van de lo más grave a lo menos: el primero que no cabe es lo peor que se esconde.
            let resto = Span::styled(format!("+{fuera} más"), peor.unwrap_or_default());
            lineas.push(resto.bold().into());
        }
        lineas
    }

    /// Lo que queda para el título: en la primera línea, que lleva también la antigüedad, y en las demás.
    fn huecos(&self) -> (usize, usize) {
        let ancho = self.ancho.saturating_sub(2 + self.nombre + 1).max(1);
        (ancho.saturating_sub(self.cuando + 1).max(1), ancho)
    }

    /// Da a cada entrada, por orden, las líneas que le faltan y puede usar: a veces la palabra siguiente no cabe en ellas.
    /// Dice si todas se ven enteras.
    fn estirar(&self, altos: &mut [usize], entradas: &[Entrada], libres: &mut usize) -> bool {
        let mut todas = true;
        for (alto, entrada) in altos.iter_mut().zip(entradas) {
            let entero = self.alto(entrada);
            if *alto < entero && *libres > 0 {
                let usadas = entrada.en(entero.min(*alto + *libres), self.huecos()).len();
                *libres -= usadas - *alto;
                *alto = usadas;
            }
            todas &= *alto == entero;
        }
        todas
    }

    fn alto(&self, entrada: &Entrada) -> usize {
        partir(&entrada.piezas(entrada.titulo.len(), NOMBRE), self.huecos()).len()
    }

    fn pintar(&self, entrada: &Entrada, alto: usize) -> Vec<Line<'static>> {
        let huecos = self.huecos();
        let mut textos = entrada.en(alto, huecos).into_iter();
        let primera = Celda(huecos.0, false, textos.next().unwrap_or_default().into());
        let cuando = recortar(&entrada.cuando, self.cuando);
        let mut lineas = vec![Line::from(vec![
            entrada.marca.clone(),
            ajustar(Celda(self.nombre, false, entrada.nombre.clone().bold())),
            " ".into(),
            ajustar(primera),
            " ".into(),
            ajustar(Celda(self.cuando, true, cuando.into())),
        ])];
        let sangria = " ".repeat(2 + self.nombre + 1);
        lineas.extend(textos.map(|t| Line::from(format!("{sangria}{t}"))));
        lineas
    }
}

impl Entrada {
    fn new(
        marca: Span<'static>,
        entidad: Option<&Entidad>,
        titulo: Option<&Texto>,
        largo: usize,
    ) -> Self {
        let titulo = match titulo.map_or("", |t| t.0.trim()) {
            "" => "sin título",
            titulo => titulo,
        };
        let equipo = entidad.and_then(|e| e.host.as_ref());
        let equipo = equipo.filter(|h| !h.0.trim().is_empty());
        Self {
            marca,
            nombre: nombre(entidad.and_then(|e| e.id.as_ref()), largo),
            titulo: titulo.split_whitespace().map(str::to_owned).collect(),
            mas: None,
            equipo: equipo.map(|h| nombre(Some(h), largo)),
            cuando: String::new(),
        }
    }

    /// Las primeras palabras del título y lo que va detrás de él, con el equipo en ese ancho como mucho.
    fn piezas(&self, palabras: usize, equipo: usize) -> Vec<String> {
        let mut piezas = self.titulo[..palabras].to_vec();
        if palabras < self.titulo.len()
            && let Some(ultima) = piezas.last_mut()
        {
            ultima.push('…');
        }
        piezas.extend(self.mas.clone());
        if let Some(nombre) = self.equipo.as_ref().filter(|_| equipo > 0) {
            piezas.push(format!("en {}", recortar(nombre, equipo)));
        }
        piezas
    }

    /// El texto en esas líneas como mucho. Lo que cede es el final del título, por palabras; si no cabe ni una, se acorta el
    /// equipo, luego esa palabra y al final se va el equipo: el mismo servicio puede estar en dos.
    fn en(&self, alto: usize, huecos: (usize, usize)) -> Vec<String> {
        // Una palabra ocupa al menos dos columnas, con su espacio.
        let sitio = huecos.0 + alto.saturating_sub(1) * huecos.1;
        let tope = self.titulo.len().min(sitio / 2 + 1);
        for equipo in [NOMBRE, CORTO, 0] {
            if equipo == 0
                && let Some(lineas) = self.con_la_palabra_partida(alto, huecos)
            {
                return lineas;
            }
            for palabras in (1..=tope).rev() {
                let lineas = partir(&self.piezas(palabras, equipo), huecos);
                if lineas.len() <= alto {
                    return lineas;
                }
            }
        }
        // Ni la primera palabra cabe entera con lo que va detrás.
        let mas = self
            .mas
            .as_deref()
            .map_or_else(String::new, |m| format!(" {m}"));
        let sitio = huecos.0.saturating_sub(Span::raw(&mas).width());
        vec![recortar(&self.titulo.join(" "), sitio) + &mas]
    }

    /// «Conte… en mid…»: en qué equipo es dice más que el resto de la palabra. Con otra línea, el equipo va en ella.
    fn con_la_palabra_partida(&self, alto: usize, huecos: (usize, usize)) -> Option<Vec<String>> {
        self.equipo.as_ref()?;
        let titulo = |sitio| recortar(&self.titulo.join(" "), sitio);
        let cabe = |equipo, ancho: usize| {
            let detras = self.piezas(0, equipo).join(" ");
            Some((ancho.checked_sub(Span::raw(&detras).width())?, detras))
        };
        if alto > 1
            && huecos.0 >= CORTO
            && let Some((_, detras)) = cabe(NOMBRE, huecos.1).or_else(|| cabe(CORTO, huecos.1))
        {
            return Some(vec![titulo(huecos.0), detras]);
        }
        let (sitio, detras) = cabe(CORTO, huecos.0)?;
        (sitio > CORTO).then(|| vec![format!("{} {detras}", titulo(sitio - 1))])
    }
}

/// Las piezas en líneas, sin partir ninguna salvo que no quepa en una entera.
fn partir(piezas: &[String], (primera, demas): (usize, usize)) -> Vec<String> {
    let mut lineas = vec![String::new()];
    let mut ocupado = 0;
    for pieza in piezas {
        let largo = Span::raw(pieza).width();
        let hueco = |lineas: &Vec<String>| if lineas.len() == 1 { primera } else { demas };
        let union = usize::from(ocupado > 0);
        if ocupado + union + largo <= hueco(&lineas) {
            if union == 1 {
                push(&mut lineas, ' ');
            }
            ocupado += union + largo;
            pieza.chars().for_each(|c| push(&mut lineas, c));
            continue;
        }
        if ocupado > 0 || largo <= demas {
            lineas.push(String::new());
            ocupado = 0;
        }
        for c in pieza.chars() {
            let ancho = Span::raw(c.to_string()).width();
            if ocupado > 0 && ocupado + ancho > hueco(&lineas) {
                lineas.push(String::new());
                ocupado = 0;
            }
            push(&mut lineas, c);
            ocupado += ancho;
        }
    }
    lineas
}

fn push(lineas: &mut [String], c: char) {
    if let Some(linea) = lineas.last_mut() {
        linea.push(c);
    }
}

/// Un incidente siempre cambia el estado global: si no se sabe cuánto, es un aviso.
fn gravedad(severidad: Option<&Texto>) -> Nivel {
    match severidad.map(|s| s.0.as_str()) {
        Some("critical") => Nivel::Rojo,
        _ => Nivel::Ambar,
    }
}

/// Regla 4: que la lista llegue vacía no es que no los haya.
fn sin_incidentes(resumen: &Resumen, incompletos: bool) -> Line<'static> {
    let responde = resumen.fuentes.as_ref().and_then(|f| f.gjallarhorn);
    match responde {
        Some(false) => "? no se sabe: Gjallarhorn no responde".into(),
        Some(true) if resumen.incidentes.is_some() && !incompletos => {
            "• sin incidentes".fg(Color::Green).into()
        }
        _ => "? no se sabe si hay incidentes".into(),
    }
}

/// Lo que le queda a un silencio. Un contador no tiene hora: no se sabe desde cuándo.
fn queda(hallazgo: &Hallazgo, ahora: Option<f64>) -> String {
    if hallazgo.origen.as_ref().is_some_and(|o| o.0 == "contador") {
        return String::new();
    }
    let hasta = hallazgo.silencio.as_ref().and_then(|s| s.hasta.as_ref());
    let hasta = hasta.and_then(|h| fecha::segundos(&h.0));
    match hasta.zip(ahora).map(|(hasta, ahora)| hasta - ahora) {
        None => RAYA.to_owned(),
        Some(s) if s <= 0.0 => "vencido".to_owned(),
        Some(s) => {
            // Hacia arriba: a uno que aún no ha vencido no le quedan 0 s.
            let cuanto = antiguedad(s.ceil() as u64);
            let plural = if cuanto.starts_with("1 ") { "" } else { "n" };
            format!("queda{plural} {cuanto}")
        }
    }
}

#[cfg(test)]
mod pruebas {
    use super::*;

    fn entrada(titulo: &str, equipo: Option<&str>) -> Entrada {
        Entrada {
            mas: None,
            equipo: equipo.map(str::to_owned),
            cuando: "hace 2 h".to_owned(),
            ..Entrada::new("■ ".into(), None, Some(&Texto(titulo.to_owned())), 10)
        }
    }

    #[test]
    fn el_mismo_servicio_en_dos_equipos_no_se_lee_igual() {
        let en =
            |equipo| entrada("Unidad en fallo desde el arranque", Some(equipo)).en(1, (15, 24));
        assert_eq!(en("midgard"), ["Unidad… en mid…"]);
        assert_eq!(en("nidavellir"), ["Unidad… en nid…"]);
    }

    #[test]
    fn la_primera_palabra_se_parte_antes_de_perder_el_equipo() {
        let en = |ancho| entrada("Contenedor caído", Some("midgard")).en(1, (ancho, 40));
        assert_eq!(en(19), ["Contenedor… en mid…"]);
        assert_eq!(en(18), ["Contenedo… en mid…"]);
        assert_eq!(en(12), ["Con… en mid…"]);
        // Con menos de tres letras no diría nada: cede el equipo.
        assert_eq!(en(11), ["Contenedor…"]);
        // Una palabra que no cabe en su línea, con otra libre: el equipo va en ella.
        let larga = entrada("PrometheusTargetMissing", Some("midgard"));
        assert_eq!(larga.en(2, (17, 26)), ["PrometheusTarget…", "en midgard"]);
    }

    #[test]
    fn una_palabra_interminable_usa_las_lineas_que_hay() {
        let ruta = format!("Sin montar /srv/{}fin", "directorio/".repeat(30));
        let resumen: Resumen = serde_json::from_value(serde_json::json!({
            "incidentes": [{"severidad": "critical", "titulo": ruta}, {"titulo": "Otro"}]
        }))
        .expect("es un resumen");
        let alertas = Alertas::new(&resumen, false, None, 60);
        assert!(alertas.pide() > 6);
        for alto in 2..=alertas.pide() {
            assert_eq!(alertas.lineas(alto).len(), alto);
        }
        let textos: Vec<_> = alertas.lineas(4).iter().map(Line::to_string).collect();
        assert!(textos[2].trim_end().ends_with('…'), "{textos:?}");
    }

    #[test]
    fn la_linea_que_uno_no_puede_usar_es_para_otro() {
        // Con dos líneas, «uno» no gana ni una palabra: la siguiente pide otra más por el «(+1)».
        let largo = "interminable".repeat(4);
        let resumen: Resumen = serde_json::from_value(serde_json::json!({"incidentes": [
            {"severidad": "critical", "titulo": format!("Uno {largo}"), "alertas": [1, 2]},
            {"titulo": "Dos palabras que pasan a la segunda línea porque no caben en una"}
        ]}))
        .expect("es un resumen");
        let alertas = Alertas::new(&resumen, false, None, 60);
        assert_eq!(alertas.pide(), 5);
        for alto in 2..=5 {
            assert_eq!(alertas.lineas(alto).len(), alto, "con {alto}");
        }
    }

    #[test]
    fn partir_no_pierde_nada() {
        let piezas = ["uno", "dos", "tresytres", "回線回線"].map(str::to_owned);
        assert_eq!(
            partir(&piezas, (7, 5)),
            ["uno dos", "tresy", "tres", "回線", "回線"]
        );
    }
}

//! El bloque NODOS Y SERVICIOS: dos líneas por nodo, y los servicios caídos por su nombre (reglas 5 a 10 de T-021).

use ratatui::style::{Color, Stylize};
use ratatui::text::{Line, Span};

use super::{
    Celda, Fila, Nivel, RAYA, Turno, con_unidad, entero, envolver, hace, nombre, tabla, titulos,
};
use crate::estado::{Fs, Host, Resumen, Servicio};

/// Siempre están y en este orden, vengan o no en el resumen.
const CASA: [&str; 3] = ["midgard", "nidavellir", "vanaheim"];
/// Aún no tiene quien lo copie (T-064): no es un dato que falte.
const SIN_RESPALDO: &str = "vanaheim";

/// Los umbrales de la tablet (`tablero.js`, en yggdrasil): ámbar y rojo.
const CPU_C: (f64, f64) = (80.0, 90.0);
const LIBRE: (f64, f64) = (0.10, 0.03);
const RESPALDO_H: f64 = 26.0;
/// Con más, Thor calla y lo que se sabe es viejo.
const THOR_S: f64 = 300.0;
/// Como la alerta `ActualizacionAtrasada`: quince días.
const ACTUALIZACION_S: f64 = 15.0 * 86_400.0;

/// Más ancho, un nombre de servicio se corta.
const SERVICIO: usize = 32;
/// Lo que ocupa una fila sin su nombre ni su disco.
const FIJO: usize = 34;

/// Un dato y cómo está.
type Dato = (String, Nivel);

struct Nodo<'a> {
    nombre: String,
    /// `None`: no viene en el resumen.
    host: Option<&'a Host>,
    servicios: &'a [Servicio],
}

struct Anchos {
    nombre: usize,
    disco: usize,
    total: usize,
}

pub fn filas(resumen: &Resumen, ancho: usize) -> Vec<Fila> {
    let nodos = nodos(resumen);
    let largo = |n: &Nodo| Span::raw(&n.nombre).width();
    let nombre = nodos.iter().map(largo).max().unwrap_or(0).clamp(10, 16);
    let anchos = Anchos {
        nombre,
        disco: ancho.saturating_sub(FIJO + nombre).clamp(10, 34),
        total: ancho,
    };
    let columnas = columnas(anchos.disco);
    let mut filas = vec![titulos(("NODO", nombre), &columnas, ancho)];
    // Sin Mimir no se sabe nada de ningún nodo, y no es culpa del nodo.
    let hay_mimir = resumen.fuentes.as_ref().and_then(|f| f.mimir) == Some(true);
    for nodo in nodos {
        filas.extend(nodo.filas(hay_mimir, &anchos));
    }
    filas
}

const fn columnas(disco: usize) -> [(&'static str, usize, bool); 5] {
    [
        ("CPU", 5, true),
        ("RAM", 5, true),
        ("TEMP.", 6, true),
        (" DISCO MÁS LLENO", disco, false),
        (" SERVICIOS", 11, false),
    ]
}

/// Los tres de la casa y, detrás, cualquier otro.
fn nodos(resumen: &Resumen) -> Vec<Nodo<'_>> {
    let otros = || resumen.hosts.iter().flatten();
    let se_llama = |h: &Host, n: &str| h.nombre.as_ref().is_some_and(|x| x.0 == n);
    let de_la_casa = CASA.iter().map(|n| {
        let (host, servicios) = if *n == CASA[0] {
            (resumen.host.as_ref(), resumen.servicios.as_deref())
        } else {
            let host = otros().find(|h| se_llama(h, n));
            (host, host.and_then(|h| h.servicios.as_deref()))
        };
        Nodo {
            nombre: (*n).to_owned(),
            host,
            servicios: servicios.unwrap_or_default(),
        }
    });
    let demas = otros().filter(|h| !CASA.iter().any(|n| se_llama(h, n)));
    let demas = demas.map(|h| Nodo {
        nombre: nombre(h.nombre.as_ref(), 16),
        host: Some(h),
        servicios: h.servicios.as_deref().unwrap_or_default(),
    });
    de_la_casa.chain(demas).collect()
}

impl Nodo<'_> {
    fn filas(&self, hay_mimir: bool, anchos: &Anchos) -> Vec<Fila> {
        let rotulo = Celda(anchos.nombre, false, self.nombre.clone().bold());
        if self.host.is_some_and(|h| h.up == Some(0.0)) {
            let dato = vec![Celda(11, false, "no responde".fg(Color::Red))];
            let linea = tabla(Nivel::Rojo.marca(), rotulo, dato, anchos.total);
            return vec![Fila::new(Turno::Rojo, linea)];
        }
        let nada = Host::default();
        let host = self.host.unwrap_or(&nada);
        let disco = disco(host.fs.as_deref().unwrap_or_default());
        let temperatura = temperatura(host.cpu_temperatura_c);
        let servicios = self.cuenta();
        let respaldo = self.respaldo(host);
        let actualizado = actualizado(host);

        let juzgados = [
            temperatura.1,
            disco.0.1,
            servicios.1,
            respaldo.0.1,
            actualizado.1,
        ];
        // Con un dato que falta, un nodo en el que nada falla no se da por bueno.
        let peor = if host.cpu_pct.is_none() || host.memoria_pct.is_none() {
            Nivel::NoSeSabe
        } else {
            Nivel::Bien
        };
        let peor = juzgados.into_iter().fold(peor, Nivel::min);
        let viejo = host.thor_hace_s.filter(|s| *s > THOR_S);
        let nivel = match host.thor_hace_s {
            _ if viejo.is_some() => Nivel::Ambar,
            // Mimir contesta y del nodo no llega nada: calla él, como dice la tablet.
            None if self.host.is_some() && hay_mimir => Nivel::Rojo,
            _ => peor,
        };

        let mut disco_y_punto = alinear(pintar(&disco.0), disco.0.1);
        if !disco.1.is_empty() {
            disco_y_punto.content = format!("{} {}", disco_y_punto.content, disco.1).into();
        }
        let datos = [
            con_unidad(host.cpu_pct, "%").into(),
            con_unidad(host.memoria_pct, "%").into(),
            pintar(&temperatura),
            disco_y_punto,
            alinear(pintar(&servicios), servicios.1),
        ];
        let celdas = columnas(anchos.disco)
            .into_iter()
            .zip(datos)
            .map(|((_, ancho, derecha), dato)| Celda(ancho, derecha, dato))
            .collect();
        let linea = tabla(nivel.marca(), rotulo, celdas, anchos.total);
        let mut filas = vec![Fila::new(nivel.turno(), linea)];

        for (i, linea) in self.caidos(anchos.total).into_iter().enumerate() {
            let turno = match i {
                0 if viejo.is_some() => Turno::DetalleAmbar,
                0 => Turno::DetalleRojo,
                _ => Turno::MasNombres,
            };
            filas.push(Fila::new(turno, linea));
        }
        let avisa =
            viejo.is_some() || respaldo.0.1 == Nivel::Ambar || actualizado.1 == Nivel::Ambar;
        let turno = if avisa {
            Turno::DetalleAmbar
        } else {
            Turno::DetalleSano
        };
        let mut piezas = Vec::new();
        if respaldo.0.0.is_empty() {
            piezas.push(vec!["sin respaldo".into()]);
        } else {
            piezas.push(vec![
                "respaldo ".into(),
                pintar(&respaldo.0),
                respaldo.1.into(),
            ]);
        }
        piezas.push(vec!["actualizado ".into(), pintar(&actualizado)]);
        if let Some(segundos) = viejo {
            piezas.insert(0, vec![format!("datos: {}", hace(Some(segundos))).into()]);
        }
        let detalle = envolver(piezas, " · ", anchos.total);
        filas.extend(detalle.into_iter().map(|l| Fila::new(turno, l)));

        if viejo.is_none() {
            return filas;
        }
        // Atenuado entero, menos lo que dice por qué.
        let mut filas: Vec<_> = filas.into_iter().map(Fila::apagada).collect();
        filas[0].linea.spans[0] = Nivel::Ambar.marca();
        for trozo in filas.iter_mut().flat_map(|f| &mut f.linea.spans) {
            if trozo.content.starts_with("datos: ") {
                trozo.style = trozo.style.fg(Color::Yellow);
            }
        }
        filas
    }

    /// Regla 7. Uno sin dato no cuenta como bueno ni como caído.
    fn cuenta(&self) -> Dato {
        let con = |ok| self.servicios.iter().filter(|s| s.ok == Some(ok)).count();
        if self.servicios.is_empty() {
            return (RAYA.to_owned(), Nivel::NoSeSabe);
        }
        let (bien, total) = (con(1.0), self.servicios.len());
        let nivel = if con(0.0) > 0 {
            Nivel::Rojo
        } else if bien < total {
            Nivel::NoSeSabe
        } else {
            Nivel::Bien
        };
        (format!("{bien} de {total}"), nivel)
    }

    fn caidos(&self, ancho: usize) -> Vec<Line<'static>> {
        let caidos = self.servicios.iter().filter(|s| s.ok == Some(0.0));
        let nombre = |s: &Servicio| nombre(s.nombre.as_ref(), SERVICIO).fg(Color::Red);
        let mut piezas: Vec<_> = caidos.map(|s| vec![nombre(s)]).collect();
        if let Some(primera) = piezas.first_mut() {
            primera.insert(0, "caídos: ".into());
        }
        envolver(piezas, ", ", ancho)
    }

    /// Regla 8: el más atrasado y, si avisa, cuál es. Uno que nunca salió bien es el que más. Vacío: no tiene quien lo copie.
    fn respaldo(&self, host: &Host) -> (Dato, String) {
        let lista = host.respaldos.as_deref().unwrap_or_default();
        let atraso = |h: Option<f64>| h.unwrap_or(f64::INFINITY);
        let Some(peor) = lista
            .iter()
            .max_by(|a, b| atraso(a.hace_h).total_cmp(&atraso(b.hace_h)))
        else {
            let dato = if self.nombre == SIN_RESPALDO {
                (String::new(), Nivel::Bien)
            } else {
                (RAYA.to_owned(), Nivel::NoSeSabe)
            };
            return (dato, String::new());
        };
        let texto = match peor.hace_h {
            // Llega en horas enteras.
            Some(h) if h < 1.0 => "hace 0 h".to_owned(),
            h => hace(h.map(|h| h * 3600.0)),
        };
        if atraso(peor.hace_h) < RESPALDO_H {
            return ((texto, Nivel::Bien), String::new());
        }
        let cual = format!(" ({})", nombre(peor.nombre.as_ref(), 12));
        ((texto, Nivel::Ambar), cual)
    }
}

fn pintar((texto, nivel): &Dato) -> Span<'static> {
    nivel.cifra(texto)
}

/// En una columna alineada a la izquierda, el hueco de la marca si no la lleva.
fn alinear(mut cifra: Span<'static>, nivel: Nivel) -> Span<'static> {
    if nivel >= Nivel::NoSeSabe {
        cifra.content = format!(" {}", cifra.content).into();
    }
    cifra
}

/// Regla 6.
fn temperatura(grados: Option<f64>) -> Dato {
    let nivel = match grados {
        None => Nivel::NoSeSabe,
        Some(g) if g >= CPU_C.1 => Nivel::Rojo,
        Some(g) if g >= CPU_C.0 => Nivel::Ambar,
        Some(_) => Nivel::Bien,
    };
    (con_unidad(grados, "°C"), nivel)
}

/// Regla 6: uno sin montar o, si no lo hay, el más lleno. Con él, su punto de montaje.
fn disco(lista: &[Fs]) -> (Dato, String) {
    let punto = |fs: &Fs| nombre(fs.punto.as_ref(), SERVICIO);
    if let Some(fuera) = lista.iter().find(|fs| fs.montado == Some(0.0)) {
        return (("sin montar".to_owned(), Nivel::Rojo), punto(fuera));
    }
    let libre = |fs: &Fs| {
        let tamano = fs.tamano_bytes.filter(|t| *t > 0.0)?;
        Some(fs.libre_bytes? / tamano)
    };
    let con_dato = lista.iter().filter_map(|fs| Some((libre(fs)?, fs)));
    let Some((libre, fs)) = con_dato.min_by(|a, b| a.0.total_cmp(&b.0)) else {
        return ((RAYA.to_owned(), Nivel::NoSeSabe), String::new());
    };
    let nivel = if libre < LIBRE.1 {
        Nivel::Rojo
    } else if libre < LIBRE.0 {
        Nivel::Ambar
    } else {
        Nivel::Bien
    };
    let ocupado = format!("{} %", entero(100.0 - 100.0 * libre));
    ((ocupado, nivel), punto(fs))
}

/// Regla 9: la última que salió bien, y si la última falló.
fn actualizado(host: &Host) -> Dato {
    let Some(ultima) = &host.actualizacion else {
        return (RAYA.to_owned(), Nivel::NoSeSabe);
    };
    let texto = hace(ultima.hace_s);
    match (ultima.resultado, ultima.hace_s) {
        (Some(0.0), _) => (format!("{texto} (falló)"), Nivel::Ambar),
        (_, Some(s)) if s > ACTUALIZACION_S => (texto, Nivel::Ambar),
        (_, Some(_)) => (texto, Nivel::Bien),
        (_, None) => (texto, Nivel::NoSeSabe),
    }
}
